"""Blind acoustic feature extraction over frozen beat lattices; no PQTZ/PSSI imports."""
from __future__ import annotations
import csv, hashlib, json, platform, sys
from pathlib import Path
import librosa, numpy as np, soundfile as sf
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/"output/downbeat_feature_study/blind"; SR=22050; HOP=256; NFFT=2048
TRACKS=[
 ("Escape Velocity",ROOT/"audio/test.wav",ROOT/"output/audio_clock_validation/lattice_lowfreq.csv",ROOT/"output/fusion_validation/beatthis_downbeat_frames.csv"),
 ("anzoo",ROOT/"audio/newvalidation/anzoo__original_mix_.mp3",ROOT/"output/audio_clock_multitrack_blind/anzoo__original_mix_/beat_grid.csv",ROOT/"output/audio_clock_multitrack_blind/anzoo__original_mix_/beatthis_downbeat_frames.csv"),
 ("Thunderbird",ROOT/"audio/newvalidation/John Digweed - Randall Jones & Ariaano - Thunderbird.wav",ROOT/"output/audio_clock_multitrack_blind/John Digweed - Randall Jones & Ariaano - Thunderbird/beat_grid.csv",ROOT/"output/audio_clock_multitrack_blind/John Digweed - Randall Jones & Ariaano - Thunderbird/beatthis_downbeat_frames.csv"),
 ("Loveland",ROOT/"audio/newvalidation/Nick Warren - Loveland.wav",ROOT/"output/audio_clock_multitrack_blind/Nick Warren - Loveland/beat_grid.csv",ROOT/"output/audio_clock_multitrack_blind/Nick Warren - Loveland/beatthis_downbeat_frames.csv"),
 ("Spacious",ROOT/"audio/newvalidation/spacious__original_mix_.mp3",ROOT/"output/audio_clock_multitrack_blind/spacious__original_mix_/beat_grid.csv",ROOT/"output/audio_clock_multitrack_blind/spacious__original_mix_/beatthis_downbeat_frames.csv"),
 ("The Control",ROOT/"audio/newvalidation/the_control__extended_mix_.mp3",ROOT/"output/audio_clock_multitrack_blind/the_control__extended_mix_/beat_grid.csv",ROOT/"output/audio_clock_multitrack_blind/the_control__extended_mix_/beatthis_downbeat_frames.csv")]
BASE=["low_frequency_onset","broadband_onset","percussive_onset","spectral_flux","low_frequency_change","spectral_energy_change","harmonic_change","novelty","beat_this_downbeat_probability","transient_attack_strength","previous_beat_activity","previous_to_candidate_change","previous_2beat_activity","previous_bar_activity","pre_fill_transient_density","pre_low_frequency_drop"]
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""):h.update(b)
 return h.hexdigest()
def read_times(p):
 with p.open(newline="",encoding="utf-8") as f:return np.array([float(r["timestamp"]) for r in csv.DictReader(f)])
def norm(x):
 lo,hi=np.percentile(x,[10,99]);return np.clip((x-lo)/max(hi-lo,np.finfo(float).eps),0,1)
def meanwin(x,ft,a,b):
 m=(ft>=a)&(ft<b);return float(np.mean(x[m])) if np.any(m) else 0.
def maxwin(x,ft,t,w):
 m=np.abs(ft-t)<=w;return float(np.max(x[m])) if np.any(m) else 0.
def cosine(a,b):return float(1-np.dot(a,b)/(np.linalg.norm(a)*np.linalg.norm(b)+1e-12))
def trimmed(x):
 a=np.sort(np.asarray(x));n=int(len(a)*.1);return float(np.mean(a[n:len(a)-n] if n else a))
def process(name,audio_path,lattice_path,bt_path):
 td=OUT/name;td.mkdir(parents=True,exist_ok=True); beats=read_times(lattice_path); period=float(np.median(np.diff(beats)))
 y,native=sf.read(audio_path,dtype="float32",always_2d=False);y=np.mean(y,axis=1) if y.ndim==2 else y
 if native!=SR:y=librosa.resample(y,orig_sr=native,target_sr=SR)
 D=librosa.stft(y,n_fft=NFFT,hop_length=HOP);mag=np.abs(D);power=mag**2;ft=librosa.frames_to_time(np.arange(mag.shape[1]),sr=SR,hop_length=HOP);freq=librosa.fft_frequencies(sr=SR,n_fft=NFFT)
 log=np.log1p(mag);pos=np.maximum(np.diff(log,axis=1,prepend=log[:,:1]),0);low=(freq>=30)&(freq<=180);low_on=norm(np.mean(pos[low],axis=0));broad_on=norm(np.mean(pos[(freq>=30)&(freq<=16000)],axis=0));flux=norm(np.sum(np.maximum(np.diff(mag,axis=1,prepend=mag[:,:1]),0),axis=0));low_energy=norm(np.mean(power[low],axis=0));total_energy=norm(np.mean(power,axis=0))
 _,P=librosa.decompose.hpss(mag);perc_flux=norm(np.sum(np.maximum(np.diff(P,axis=1,prepend=P[:,:1]),0),axis=0));H=np.maximum(mag-P,0);chroma=librosa.feature.chroma_stft(S=H**2,sr=SR,n_fft=NFFT,hop_length=HOP);mel=librosa.power_to_db(librosa.feature.melspectrogram(S=power,sr=SR,n_mels=64),ref=np.max)
 with bt_path.open(newline="",encoding="utf-8") as f: rr=list(csv.DictReader(f));btt=np.array([float(r["timestamp"]) for r in rr]);btp=np.array([float(r["downbeat_probability"]) for r in rr])
 fill_threshold=float(np.percentile(perc_flux,75));rows=[]
 for i,t in enumerate(beats):
  q=period*.25; pre=(ft>=t-period)&(ft<t); post=(ft>=t)&(ft<t+period); prev4=(ft>=t-4*period)&(ft<t); prev2=(ft>=t-2*period)&(ft<t)
  cpre=np.mean(chroma[:,pre],axis=1) if np.any(pre) else np.zeros(12);cpost=np.mean(chroma[:,post],axis=1) if np.any(post) else np.zeros(12);mpre=np.mean(mel[:,pre],axis=1) if np.any(pre) else np.zeros(64);mpost=np.mean(mel[:,post],axis=1) if np.any(post) else np.zeros(64)
  cand=maxwin(broad_on,ft,t,.05); prevact=meanwin(broad_on,ft,t-period,t)
  row={"beat_index":i,"timestamp":f"{t:.9f}","low_frequency_onset":maxwin(low_on,ft,t,.05),"broadband_onset":cand,"percussive_onset":maxwin(perc_flux,ft,t,.05),"spectral_flux":maxwin(flux,ft,t,.05),"low_frequency_change":meanwin(low_energy,ft,t,t+q)-meanwin(low_energy,ft,t-q,t),"spectral_energy_change":meanwin(total_energy,ft,t,t+q)-meanwin(total_energy,ft,t-q,t),"harmonic_change":cosine(cpre,cpost),"novelty":cosine(mpre,mpost),"beat_this_downbeat_probability":float(np.max(btp[np.abs(btt-t)<=.05])) if np.any(np.abs(btt-t)<=.05) else 0.,"transient_attack_strength":maxwin(broad_on,ft,t,.03),"previous_beat_activity":prevact,"previous_to_candidate_change":cand-prevact,"previous_2beat_activity":float(np.mean(broad_on[prev2])) if np.any(prev2) else 0.,"previous_bar_activity":float(np.mean(broad_on[prev4])) if np.any(prev4) else 0.,"pre_fill_transient_density":float(np.mean(perc_flux[prev4]>fill_threshold)) if np.any(prev4) else 0.,"pre_low_frequency_drop":meanwin(low_energy,ft,t-period,t-period/2)-meanwin(low_energy,ft,t-period/4,t)};rows.append(row)
 with (td/"features_per_beat.csv").open("w",newline="",encoding="utf-8") as f:w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
 stats=[]
 for off in range(4):
  selected=[r for r in rows if r["beat_index"]%4==off]
  for feature in BASE:
   a=np.array([float(r[feature]) for r in selected]);means=[np.mean([float(r[feature]) for r in rows if r["beat_index"]%4==o]) for o in range(4)];med=np.median(means);mad=np.median(np.abs(np.array(means)-med));z=(means[off]-med)/(1.4826*mad+1e-12)
   stats.append({"offset":off,"feature":feature,"count":len(a),"mean":float(np.mean(a)),"median":float(np.median(a)),"trimmed_mean":trimmed(a),"p75":float(np.percentile(a,75)),"p90":float(np.percentile(a,90)),"robust_z_vs_phases":float(z)})
 with (td/"offset_statistics.csv").open("w",newline="",encoding="utf-8") as f:w=csv.DictWriter(f,fieldnames=list(stats[0]));w.writeheader();w.writerows(stats)
 meta={"track":name,"blind_feature_extraction":True,"reference_data_read":False,"audio":str(audio_path.resolve()),"audio_sha256":sha(audio_path),"lattice":str(lattice_path.resolve()),"lattice_sha256":sha(lattice_path),"beat_this_frames_sha256":sha(bt_path),"beats":len(beats),"period_seconds":period,"sample_rate":SR,"hop_length":HOP,"n_fft":NFFT,"features":BASE,"definitions":{"local_onset_window_seconds":.05,"attack_window_seconds":.03,"change_window":"quarter-period pre versus post","harmonic_change":"cosine distance of mean chroma over previous versus following beat","novelty":"cosine distance of mean 64-band log-mel over previous versus following beat","previous_bar":"four preceding beats","fill_density":"fraction of percussive-flux frames above track P75 in preceding four beats"},"python":platform.python_version(),"python_executable":sys.executable}
 (td/"metadata.json").write_text(json.dumps(meta,indent=2),encoding="utf-8");return meta
def main():
 metas=[process(*x) for x in TRACKS];(OUT/"metadata.json").write_text(json.dumps(metas,indent=2),encoding="utf-8");files=[]
 for p in sorted(OUT.rglob("*")):
  if p.is_file() and p.name!="BLIND_FEATURE_EXTRACTION_FROZEN.json":files.append({"path":str(p.relative_to(ROOT)).replace("\\","/"),"sha256":sha(p),"size":p.stat().st_size})
 (OUT/"BLIND_FEATURE_EXTRACTION_FROZEN.json").write_text(json.dumps({"status":"BLIND FEATURE EXTRACTION FROZEN","reference_data_read":False,"tracks":len(metas),"files":files},indent=2),encoding="utf-8");print(json.dumps({"status":"frozen","tracks":len(metas),"files":len(files)}))
if __name__=="__main__":main()
