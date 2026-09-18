"""Structure Experiment 2: blind rhythmic/energy novelty and frozen V2 fusion."""
from __future__ import annotations
import hashlib,json,sys
from datetime import datetime,timezone
from pathlib import Path
import librosa,numpy as np,soundfile as sf
from scipy.signal import find_peaks
ROOT=Path(__file__).resolve().parents[2];EXP1=ROOT/"output/structure_exp1";OUT=ROOT/"output/structure_exp2";BLIND=OUT/"blind"
SR=22050;HOP=256;NFFT=2048;CONTEXT=1;SHORT=4;LONG=16;MIN_DISTANCE=8
MARKER="STRUCTURE EXP2 AUDIO-ONLY OUTPUTS FROZEN BEFORE PSSI"
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def verify_exp1():
 m=json.loads((EXP1/"freeze_manifest.json").read_text(encoding="utf-8"));bad=[]
 for x in m["files"]:
  p=ROOT/x["path"]
  if not p.exists() or sha(p)!=x["sha256"]:bad.append(x["path"])
 if bad:raise RuntimeError(f"Experiment 1 freeze mismatch: {bad}")
 return sha(EXP1/"freeze_manifest.json")
def robust_dims(x):
 med=np.median(x,axis=0);mad=np.median(np.abs(x-med),axis=0);return np.clip((x-med)/(1.4826*mad+1e-9),-5,5)
def robust_curve(x):
 x=np.asarray(x);med=float(np.median(x));mad=float(np.median(np.abs(x-med)));z=(x-med)/(1.4826*mad+1e-9);lo,hi=np.percentile(z,[5,95]);return np.clip((z-lo)/max(hi-lo,1e-9),0,1)
def sync(matrix,times,beats):
 edges=np.r_[max(0,beats[0]-(beats[1]-beats[0])/2),(beats[:-1]+beats[1:])/2,beats[-1]+(beats[-1]-beats[-2])/2]
 return np.asarray([[float(np.mean(row[(times>=a)&(times<c)])) if np.any((times>=a)&(times<c)) else 0 for row in matrix] for a,c in zip(edges[:-1],edges[1:])])
def embed(x):
 x=robust_dims(x);pad=np.pad(x,((CONTEXT,CONTEXT),(0,0)),mode="edge");y=np.concatenate([pad[i:i+len(x)] for i in range(2*CONTEXT+1)],axis=1);return y/(np.linalg.norm(y,axis=1,keepdims=True)+1e-12)
def novelty(ssm,half):
 out=np.zeros(len(ssm))
 for i in range(half,len(ssm)-half):
  pre=ssm[i-half:i,i-half:i];post=ssm[i:i+half,i:i+half];cross=ssm[i-half:i,i:i+half];out[i]=max(0,float(np.mean(pre)+np.mean(post)-2*np.mean(cross)))
 return robust_curve(out)
def candidates(curve,beats):
 med=float(np.median(curve));mad=float(np.median(np.abs(curve-med)));prom=med+1.4826*mad;idx,props=find_peaks(curve,prominence=max(prom,1e-9),distance=MIN_DISTANCE)
 return {"prominence_threshold":prom,"items":[{"beat_index":int(i),"timestamp":float(beats[i]),"salience":float(curve[i]),"prominence":float(p)} for i,p in zip(idx,props["prominences"])]}
def main():
 if OUT.exists():raise RuntimeError(f"refusing to overwrite {OUT}")
 exp1_manifest_sha=verify_exp1();BLIND.mkdir(parents=True);base=json.loads((EXP1/"blind/summary.json").read_text(encoding="utf-8"));files=[];reports=[]
 snap=OUT/"method_snapshot.md";snap.write_text(f"""# Structure Experiment 2 — frozen method

**{MARKER}.**

- Dataset/grid: the same six PSSI-study audio files and each frozen LF Clock V1 → Anchor V2 beat lattice used by Experiment 1; no Beat1.
- Immutable baseline: STRUCTURE_BASELINE_V1 is read directly from Experiment 1 frozen combined curve/candidates; Experiment 1 manifest SHA256 `{exp1_manifest_sha}`.
- Audio analysis: mono {SR} Hz, STFT n_fft={NFFT}, hop={HOP}.
- Per-beat state vector: log percussive-component RMS, log broadband onset strength, log 30–180 Hz power, log full-band RMS. These describe local state, not Energy 0–100.
- Beat synchronization: mean frame values inside midpoint-to-midpoint beat cells.
- Robust normalization: per-track, per-dimension median/MAD, clipped ±5.
- Temporal context: previous/current/next beat stacking, exactly as Experiment 1.
- Self-similarity and novelty: cosine SSM; within-before + within-after − 2×cross mean.
- Multiscale: exactly Experiment 1, 4 beats/side short and 16 beats/side long; equal average after robust curve normalization.
- RHYTHMIC_ENERGY_ONLY uses that multiscale curve.
- COMBINED_V2 = 0.5 × robust(STRUCTURE_BASELINE_V1 curve) + 0.5 × robust(rhythmic-energy curve).
- Candidate detector unchanged: scipy local peaks, minimum distance 8 beats, minimum prominence = curve median + 1.4826×MAD.
- No PSSI/PQTZ, weights tuning, grid search, Beat1, Track Energy V3, or production input.
""",encoding="utf-8");files.append(snap)
 for meta in base["tracks"]:
  name=meta["track"];p1=EXP1/"blind"/name/"prediction.json";old=json.loads(p1.read_text(encoding="utf-8"));beats=np.asarray(old["beat_times"]);audio=ROOT/old["audio_path"]
  y,native=sf.read(audio,dtype="float32",always_2d=False);y=np.mean(y,axis=1) if y.ndim==2 else y
  if native!=SR:y=librosa.resample(y,orig_sr=native,target_sr=SR)
  stft=librosa.stft(y,n_fft=NFFT,hop_length=HOP);mag=np.abs(stft);power=mag**2;_,per=librosa.decompose.hpss(mag);mel=librosa.feature.melspectrogram(S=power,sr=SR,n_mels=64);onset=librosa.onset.onset_strength(S=librosa.power_to_db(mel,ref=np.max),sr=SR,hop_length=HOP);freq=librosa.fft_frequencies(sr=SR,n_fft=NFFT);lf=(freq>=30)&(freq<=180)
  frame=np.vstack([np.log1p(np.sqrt(np.mean(per**2,axis=0))),np.log1p(onset),np.log1p(np.sum(power[lf],axis=0)),np.log1p(np.sqrt(np.mean(power,axis=0)))])
  times=librosa.frames_to_time(np.arange(mag.shape[1]),sr=SR,hop_length=HOP);features=sync(frame,times,beats);emb=embed(features);ssm=emb@emb.T;short=novelty(ssm,SHORT);long=novelty(ssm,LONG);rh=.5*short+.5*long;base_curve=robust_curve(old["curves"]["combined"]["multiscale"]);rh_curve=robust_curve(rh);v2=.5*base_curve+.5*rh_curve
  systems={"STRUCTURE_BASELINE_V1":{"curve":old["curves"]["combined"]["multiscale"],"candidates":old["candidates"]["combined"]},"RHYTHMIC_ENERGY_ONLY":{"curve":rh.tolist(),"candidates":candidates(rh,beats)},"COMBINED_V2":{"curve":v2.tolist(),"candidates":candidates(v2,beats)}}
  td=BLIND/name;td.mkdir();npz=td/"rhythmic_energy_features.npz";np.savez_compressed(npz,beat_features=features,context_embedding=emb,rhythmic_energy_ssm=ssm.astype("float32"),short_novelty=short,long_novelty=long);files.append(npz)
  report={"track":name,"audio_path":old["audio_path"],"audio_sha256":sha(audio),"beat_times":beats.tolist(),"feature_names":["log_percussive_rms","log_broadband_onset","log_30_180hz_power","log_fullband_rms"],"systems":systems,"reference_data_read":False};p=td/"prediction.json";p.write_text(json.dumps(report,indent=2),encoding="utf-8");files.append(p);reports.append({k:report[k] for k in ("track","audio_path","audio_sha256","feature_names","systems")});print(name,flush=True)
 summary=BLIND/"summary.json";summary.write_text(json.dumps({"status":MARKER,"tracks":reports},indent=2),encoding="utf-8");files.append(summary)
 manifest={"status":MARKER,"timestamp":datetime.now(timezone.utc).isoformat(),"experiment1_freeze_manifest_sha256":exp1_manifest_sha,"script_sha256":sha(Path(__file__)),"parameters":{"short_half_window_beats":SHORT,"long_half_window_beats":LONG,"context_each_side_beats":CONTEXT,"minimum_peak_distance_beats":MIN_DISTANCE,"combined_weights":[.5,.5]},"files":[{"path":str(p.relative_to(ROOT)),"sha256":sha(p),"size":p.stat().st_size} for p in files]};(OUT/"freeze_manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8");print(json.dumps({"tracks":len(reports),"files":len(files)}))
if __name__=="__main__":main()
