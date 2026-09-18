"""Local-MIR PAD POC 1 and minimal read-only listening audit."""

from __future__ import annotations

import hashlib
import json
import time
import wave
from pathlib import Path

import librosa
import numpy as np


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/pad_poc1"
CASES = [
    {"id":"pad","title":"A — PAD / harmonic-background candidate","track":"John Moblack - Sofia (Ewan Rill Remix).wav","source_start":192.256240,"audio":OUT/"audio/pad_candidate.wav","melody":OUT/"raw/melodic_segnet_pad_candidate.npz"},
    {"id":"lead","title":"B — foreground melody candidate","track":"Maze 28 - Quantum Touch.mp3","source_start":143.081673,"audio":ROOT/"output/melody_poc1/audio/lead_clear.wav","melody":ROOT/"output/melody_poc1/raw/melodic_segnet_lead_clear.npz"},
    {"id":"groove","title":"C — groove / low sustained-harmony candidate","track":"Will DeKeizer - Dixieland.mp3","source_start":16.257540,"audio":ROOT/"output/melody_poc1/audio/no_clear_lead.wav","melody":ROOT/"output/melody_poc1/raw/melodic_segnet_no_clear_lead.npz"},
]
N_FFT=2048
HOP=512


def sha(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()


def cosine_lag(x: np.ndarray, lag: int) -> np.ndarray:
    x=x/(np.linalg.norm(x,axis=0,keepdims=True)+1e-12)
    out=np.ones(x.shape[1],dtype=np.float32)
    out[lag:]=np.sum(x[:,lag:]*x[:,:-lag],axis=0)
    return np.clip(out,0,1)


started=time.perf_counter()
computed=[]
all_onsets=[]
for c in CASES:
    y,sr=librosa.load(c["audio"],sr=44100,mono=True)
    stft=librosa.stft(y,n_fft=N_FFT,hop_length=HOP)
    harmonic,percussive=librosa.decompose.hpss(stft)
    hmag=np.abs(harmonic)
    mmag=np.abs(stft)
    harmonic_rms=librosa.feature.rms(S=hmag,frame_length=N_FFT,hop_length=HOP)[0]
    mixture_rms=librosa.feature.rms(S=mmag,frame_length=N_FFT,hop_length=HOP)[0]
    harmonic_db=20*np.log10(harmonic_rms+1e-8)
    harmonic_ratio=harmonic_rms/(mixture_rms+1e-8)
    chroma=librosa.feature.chroma_stft(S=hmag,sr=sr,n_fft=N_FFT,hop_length=HOP)
    chroma_persistence=cosine_lag(chroma,max(1,round(0.5*sr/HOP)))
    sustain=cosine_lag(hmag,max(1,round(0.1*sr/HOP)))
    onset=librosa.onset.onset_strength(S=librosa.amplitude_to_db(np.abs(percussive),ref=np.max),sr=sr,hop_length=HOP)
    positive=np.maximum(hmag[:,1:]-hmag[:,:-1],0)
    flux=np.r_[0,np.sqrt(np.sum(positive*positive,axis=0))/(np.sqrt(np.sum(hmag[:,:-1]**2,axis=0))+1e-8)]
    times=librosa.frames_to_time(np.arange(hmag.shape[1]),sr=sr,hop_length=HOP)
    mel=np.load(c["melody"])
    melody=np.interp(times,mel["times"],mel["melody_existence"],left=float(mel["melody_existence"][0]),right=float(mel["melody_existence"][-1]))
    item={**c,"sr":sr,"times":times,"harmonic_db":harmonic_db,"harmonic_ratio":harmonic_ratio,"chroma_persistence":chroma_persistence,"sustain":sustain,"onset":onset,"spectral_flux":flux,"melody_existence":melody}
    computed.append(item); all_onsets.append(onset)

onset_scale=float(np.median(np.concatenate(all_onsets)[np.concatenate(all_onsets)>0]))
summaries=[]
for x in computed:
    onset_sparsity=np.exp(-x["onset"]/(onset_scale+1e-12))
    raw_path=OUT/"raw"/f'{x["id"]}_mir.npz'
    np.savez_compressed(raw_path,times=x["times"],harmonic_energy_dbfs=x["harmonic_db"],harmonic_to_mixture_ratio=x["harmonic_ratio"],chroma_persistence_500ms=x["chroma_persistence"],harmonic_sustain_100ms=x["sustain"],percussive_onset_strength=x["onset"],onset_sparsity=onset_sparsity,harmonic_positive_spectral_flux=x["spectral_flux"],melody_existence=x["melody_existence"])
    s={"id":x["id"],"title":x["title"],"track":x["track"],"source_start":x["source_start"],"duration":float(x["times"][-1]),"audio_sha256":sha(x["audio"]),"mir_raw":str(raw_path.relative_to(ROOT)).replace('\\','/'),"harmonic_energy_dbfs_mean":float(np.mean(x["harmonic_db"])),"harmonic_ratio_mean":float(np.mean(x["harmonic_ratio"])),"chroma_persistence_mean":float(np.mean(x["chroma_persistence"])),"sustain_mean":float(np.mean(x["sustain"])),"onset_sparsity_mean":float(np.mean(onset_sparsity)),"harmonic_flux_mean":float(np.mean(x["spectral_flux"])),"melody_existence_mean":float(np.mean(x["melody_existence"]))}
    summaries.append(s)

summary={"status":"PAD_POC1_LOCAL_MIR_READY_FOR_HUMAN_AUDIT","dataset":"DEVELOPMENT_CONTAMINATED_NOT_FRESH_HOLDOUT","parameters":{"sample_rate":44100,"n_fft":N_FFT,"hop_length":HOP,"frame_step_seconds":HOP/44100,"hpss":"librosa.decompose.hpss defaults","chroma_persistence":"cosine similarity of L2-normalized harmonic chroma at 500 ms lag","sustain":"cosine similarity of L2-normalized harmonic magnitude spectrum at 100 ms lag","onset_sparsity":f"exp(-percussive_onset_strength / pooled_positive_median); pooled median={onset_scale:.12g}","spectral_flux":"L2 norm of positive harmonic magnitude difference divided by previous-frame L2 norm","harmonic_background_evidence":None},"fragments":summaries,"runtime_seconds":time.perf_counter()-started,"interpretation":"No composite PAD score. Curves remain independent and Melodic SegNet is descriptive foreground evidence only."}
(OUT/"summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")

def ds(a,n=1000):
    e=np.linspace(0,len(a),min(n,len(a))+1).astype(int)
    return [float(np.mean(a[e[i]:e[i+1]])) for i in range(len(e)-1)]
def wave_points(path,n=1000):
    with wave.open(str(path),'rb') as w: sig=np.frombuffer(w.readframes(w.getnframes()),dtype=np.int16).reshape(-1,w.getnchannels()).mean(1)
    e=np.linspace(0,len(sig),min(n,len(sig))+1).astype(int); p=np.array([np.max(np.abs(sig[e[i]:e[i+1]])) for i in range(len(e)-1)])
    return (p/(p.max()+1e-12)).tolist()
payload=[]
for x,s in zip(computed,summaries):
    curves={"Harmonic energy (display-normalized)":ds(np.clip((x["harmonic_db"]+80)/80,0,1)),"Harmonic / mixture ratio":ds(np.clip(x["harmonic_ratio"],0,1)),"Chroma persistence 500 ms":ds(x["chroma_persistence"]),"Harmonic sustain 100 ms":ds(x["sustain"]),"Onset sparsity":ds(np.exp(-x["onset"]/(onset_scale+1e-12))),"Melodic SegNet existence":ds(x["melody_existence"])}
    rel=Path(x["audio"]).relative_to(OUT) if Path(x["audio"]).is_relative_to(OUT) else Path('..')/Path(x["audio"]).relative_to(ROOT/'output')
    payload.append({**s,"audio":str(rel).replace('\\','/'),"waveform":wave_points(x["audio"]),"curves":curves})
template=r'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>PAD POC 1</title><style>body{margin:0;background:#101118;color:#eee;font:14px system-ui}main{max-width:1100px;margin:auto;padding:22px}.case{padding:18px;margin:20px 0;background:#191b25;border:1px solid #303342;border-radius:10px}audio,canvas{width:100%}canvas{height:95px;background:#0b0c11;display:block;cursor:pointer;margin:4px 0 10px}.wave{height:110px}.label{color:#c8cad7}.note{color:#aaaec1}</style></head><body><main><h1>PAD POC 1 — human listening audit</h1><p class="note">Independent raw/derived MIR curves; no PAD score, threshold, tuning or fusion. Melody existence is foreground context only.</p><div id="root"></div></main><script>const D=__DATA__;const colors=['#62b8ff','#53d6a6','#f3c969','#ff9671','#9be564','#b56cff'];function draw(cv,v,color,p=0){let q=devicePixelRatio||1,w=cv.clientWidth,h=cv.clientHeight;cv.width=w*q;cv.height=h*q;let c=cv.getContext('2d');c.scale(q,q);c.strokeStyle=color;c.beginPath();v.forEach((y,i)=>{let x=i/(v.length-1)*w,Y=h-(Math.max(0,Math.min(1,y))*h*.9+h*.05);i?c.lineTo(x,Y):c.moveTo(x,Y)});c.stroke();c.strokeStyle='#fff';c.beginPath();c.moveTo(p*w,0);c.lineTo(p*w,h);c.stroke()}for(const x of D){let e=document.createElement('section');e.className='case';e.innerHTML=`<h2>${x.title}</h2><div>${x.track} · source ${x.source_start.toFixed(3)} s</div><audio controls preload="metadata" src="${x.audio}"></audio><div class=label>Waveform</div><canvas class=wave></canvas><div class=plots></div>`;root.appendChild(e);let a=e.querySelector('audio'),can=[];let w=e.querySelector('.wave');can.push([w,x.waveform,colors[0]]);let i=0;for(const [name,v] of Object.entries(x.curves)){let l=document.createElement('div');l.className='label';l.textContent=name;let c=document.createElement('canvas');e.querySelector('.plots').append(l,c);can.push([c,v,colors[(++i)%colors.length]])}let paint=()=>can.forEach(z=>draw(z[0],z[1],z[2],a.duration?a.currentTime/a.duration:0));can.forEach(z=>z[0].onclick=ev=>{let r=z[0].getBoundingClientRect();a.currentTime=(ev.clientX-r.left)/r.width*(a.duration||x.duration);paint()});a.ontimeupdate=paint;a.onloadedmetadata=paint;addEventListener('resize',paint);paint()}</script></body></html>'''.replace('__DATA__',json.dumps(payload,separators=(',',':')))
(OUT/'pad_audit.html').write_text(template,encoding='utf-8')
print(json.dumps({"fragments":summaries,"runtime_seconds":summary["runtime_seconds"]},indent=2))
