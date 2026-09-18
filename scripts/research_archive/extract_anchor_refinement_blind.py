"""Blind acoustic feature study around frozen beat-clock anchors (no reference data)."""
from __future__ import annotations
import csv, hashlib, json, platform, sys
from datetime import datetime, timezone
from pathlib import Path
import librosa
import matplotlib.pyplot as plt
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/anchor_refinement_study"
BLIND = OUT / "blind_features"
SR, HOP, NFFT = 22050, 256, 2048
FEATURES = ("low_frequency_energy", "low_frequency_onset", "low_frequency_derivative", "broadband_onset", "percussive_onset", "spectral_flux", "low_frequency_spectral_flux", "combined_attack_evidence")
AGGS = ("median", "trimmed_mean", "p75", "p90", "blockwise_median", "blockwise_trimmed")

def specs():
    items=[("Escape Velocity",ROOT/"audio/test.wav",ROOT/"output/audio_clock_validation/lattice_lowfreq.csv")]
    nv=ROOT/"audio/newvalidation"; nb=ROOT/"output/audio_clock_multitrack_blind"
    for audio in sorted(nv.iterdir()): items.append((audio.stem,audio,nb/audio.stem/"beat_grid.csv"))
    h=ROOT/"output/downbeat_holdout2/blind"; a2=ROOT/"audio/newvalidation2"
    for audio in sorted(a2.iterdir()):
        if audio.stem not in {"plastic_dream","simon_vuarambon___diafana"}: items.append((audio.stem,audio,h/audio.stem/"beats.csv"))
    return items

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1<<20),b""):h.update(b)
    return h.hexdigest()

def beats_from(path):
    with path.open(newline="",encoding="utf-8") as f:return np.array([float(r["timestamp"]) for r in csv.DictReader(f)])

def robust_scale(x):
    med=np.median(x); mad=np.median(np.abs(x-med)); return (x-med)/(1.4826*mad+1e-9)

def trimmed(x):
    x=np.sort(np.asarray(x)); n=int(.1*len(x)); return float(np.mean(x[n:len(x)-n] if n else x))

def aggregate(values,times):
    values=np.asarray(values); result={"median":float(np.median(values)),"trimmed_mean":trimmed(values),"p75":float(np.percentile(values,75)),"p90":float(np.percentile(values,90))}
    blocks=[]
    for b in range(int(times[-1]//30)+1):
        v=values[(times>=b*30)&(times<(b+1)*30)]
        if len(v)>=4:blocks.append(v)
    result["blockwise_median"]=float(np.median([np.median(v) for v in blocks]))
    result["blockwise_trimmed"]=float(np.median([trimmed(v) for v in blocks]))
    return result

def envelopes(audio):
    y,_=librosa.load(audio,sr=SR,mono=True); D=np.abs(librosa.stft(y,n_fft=NFFT,hop_length=HOP)); power=D**2
    freqs=librosa.fft_frequencies(sr=SR,n_fft=NFFT); low=(freqs>=30)&(freqs<=180)
    lf_energy=np.mean(power[low],axis=0); lf_log=np.log1p(D[low]); full_log=np.log1p(D)
    lf_flux=np.mean(np.maximum(np.diff(lf_log,axis=1,prepend=lf_log[:,:1]),0),axis=0)
    flux=np.mean(np.maximum(np.diff(full_log,axis=1,prepend=full_log[:,:1]),0),axis=0)
    lf_onset=librosa.onset.onset_strength(S=np.abs(D[low]),sr=SR,hop_length=HOP)
    broadband=librosa.onset.onset_strength(S=D,sr=SR,hop_length=HOP)
    _,P=librosa.decompose.hpss(D); percussive=librosa.onset.onset_strength(S=P,sr=SR,hop_length=HOP)
    derivative=np.maximum(np.gradient(np.log1p(lf_energy)),0)
    base={"low_frequency_energy":lf_energy,"low_frequency_onset":lf_onset,"low_frequency_derivative":derivative,"broadband_onset":broadband,"percussive_onset":percussive,"spectral_flux":flux,"low_frequency_spectral_flux":lf_flux}
    attack=np.mean([robust_scale(base[k]) for k in ("low_frequency_onset","low_frequency_derivative","broadband_onset","percussive_onset","spectral_flux","low_frequency_spectral_flux")],axis=0)
    base["combined_attack_evidence"]=attack
    return y,librosa.frames_to_time(np.arange(D.shape[1]),sr=SR,hop_length=HOP),base

def main():
    if OUT.exists(): raise RuntimeError(f"refusing to overwrite {OUT}")
    BLIND.mkdir(parents=True)
    script=Path(__file__).resolve(); generated=[]; tracks=[]
    for name,audio,lattice in specs():
        beats=beats_from(lattice); period=float(np.median(np.diff(beats))); y,ft,env=envelopes(audio)
        step=HOP/SR; shifts=np.arange(-period/2,period/2+step/2,step); curves={f:{g:[] for g in AGGS} for f in FEATURES}
        valid=beats[(beats>period)&(beats<len(y)/SR-period)]
        for shift in shifts:
            t=valid+shift
            for feature in FEATURES:
                vals=np.interp(t,ft,env[feature]); stats=aggregate(vals,t)
                for agg in AGGS:curves[feature][agg].append(stats[agg])
        peaks={f:{g:float(shifts[int(np.argmax(curves[f][g]))]) for g in AGGS} for f in FEATURES}
        td=BLIND/name;td.mkdir(); payload={"track":name,"audio_path":str(audio.relative_to(ROOT)),"lattice_path":str(lattice.relative_to(ROOT)),"audio_sha256":sha(audio),"lattice_sha256":sha(lattice),"period_seconds":period,"frozen_anchor_seconds":float(beats[0]%period),"shift_step_seconds":step,"shift_grid_seconds":shifts.tolist(),"features":{f:{g:[float(v) for v in curves[f][g]] for g in AGGS} for f in FEATURES},"peak_locations_seconds":peaks,"definitions":{"low_band_hz":[30,180],"trim_fraction":.1,"block_seconds":30,"combined_attack":"equal mean of robust-scaled LF onset, LF derivative, broadband onset, percussive onset, spectral flux, LF spectral flux"},"reference_data_read":False}
        jf=td/"features.json";jf.write_text(json.dumps(payload,indent=2),encoding="utf-8");generated.append(jf)
        fig,axs=plt.subplots(4,2,figsize=(13,12),sharex=True)
        for ax,f in zip(axs.flat,FEATURES):
            for g in AGGS:ax.plot(shifts*1000,robust_scale(np.asarray(curves[f][g])),label=g,lw=.8)
            ax.axvline(0,color="k",ls="--",lw=.7);ax.set_title(f)
        axs[0,0].legend(fontsize=7,ncol=2);fig.supxlabel("shift from frozen anchor (ms)");fig.tight_layout();pf=td/"phase_curves.png";fig.savefig(pf,dpi=140);plt.close(fig);generated.append(pf)
        if name=="voodoo_man__movement_recordings_":
            fig,axs=plt.subplots(4,1,figsize=(12,9)); centers=np.linspace(.15,.85,4)*len(y)/SR
            keys=("low_frequency_energy","low_frequency_onset","low_frequency_derivative","percussive_onset")
            for ax,c in zip(axs,centers):
                mask=(ft>=c-1.5)&(ft<=c+1.5)
                for k in keys:ax.plot(ft[mask],robust_scale(env[k])[mask],label=k,lw=.7)
                for b in beats[(beats>=c-1.5)&(beats<=c+1.5)]:ax.axvline(b,color="k",alpha=.25,lw=.6)
            axs[0].legend(fontsize=7,ncol=2);fig.tight_layout();vf=td/"representative_envelopes.png";fig.savefig(vf,dpi=150);plt.close(fig);generated.append(vf)
        tracks.append({k:payload[k] for k in ("track","audio_path","lattice_path","audio_sha256","lattice_sha256","period_seconds","frozen_anchor_seconds")});print(name,flush=True)
    index=BLIND/"index.json";index.write_text(json.dumps({"blind":True,"reference_data_read":False,"tracks":tracks},indent=2),encoding="utf-8");generated.append(index)
    manifest={"status":"BLIND ANCHOR FEATURES FROZEN BEFORE PQTZ","timestamp":datetime.now(timezone.utc).isoformat(),"script":{"path":str(script.relative_to(ROOT)),"sha256":sha(script)},"files":[{"path":str(p.relative_to(ROOT)),"sha256":sha(p),"size":p.stat().st_size} for p in generated],"audio_hashes":{t["track"]:t["audio_sha256"] for t in tracks}}
    (OUT/"freeze_manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    print(json.dumps({"tracks":len(tracks),"files":len(generated)}))
if __name__=="__main__":main()
