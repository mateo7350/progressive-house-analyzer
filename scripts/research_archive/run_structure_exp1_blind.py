"""Structure Experiment 1: audio-only beat-synchronous novelty freeze."""
from __future__ import annotations
import csv,hashlib,json,sys
from datetime import datetime,timezone
from pathlib import Path
import librosa,numpy as np,soundfile as sf
from scipy.signal import find_peaks
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/"output/structure_exp1";BLIND=OUT/"blind";SOURCE=ROOT/"output/beatthis_anchor_study/blind/summary.json"
SR=22050;HOP=256;NFFT=2048;MELS=64;CONTEXT=1;SHORT=4;LONG=16;MIN_DISTANCE=8
PSSI_TRACKS={"Escape Velocity","anzoo__original_mix_","John Digweed - Randall Jones & Ariaano - Thunderbird","Nick Warren - Loveland","spacious__original_mix_","the_control__extended_mix_"}
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def beats(p):
 with p.open(newline="",encoding="utf-8") as f:return np.array([float(r["timestamp"]) for r in csv.DictReader(f)])
def robust_dims(x):
 med=np.median(x,axis=0);mad=np.median(np.abs(x-med),axis=0);z=(x-med)/(1.4826*mad+1e-9);return np.clip(z,-5,5)
def robust_curve(x):
 med=float(np.median(x));mad=float(np.median(np.abs(x-med)));z=(x-med)/(1.4826*mad+1e-9);lo,hi=np.percentile(z,[5,95]);return np.clip((z-lo)/max(hi-lo,1e-9),0,1)
def sync(matrix,frame_times,b):
 edges=np.r_[max(0,b[0]-(b[1]-b[0])/2),(b[:-1]+b[1:])/2,b[-1]+(b[-1]-b[-2])/2];out=[]
 for a,c in zip(edges[:-1],edges[1:]):
  mask=(frame_times>=a)&(frame_times<c);out.append(np.mean(matrix[:,mask],axis=1) if np.any(mask) else np.zeros(matrix.shape[0]))
 return robust_dims(np.asarray(out))
def embed(x):
 pad=np.pad(x,((CONTEXT,CONTEXT),(0,0)),mode="edge");y=np.concatenate([pad[i:i+len(x)] for i in range(2*CONTEXT+1)],axis=1);return y/(np.linalg.norm(y,axis=1,keepdims=True)+1e-12)
def novelty(ssm,half):
 out=np.zeros(len(ssm))
 for i in range(half,len(ssm)-half):
  pre=ssm[i-half:i,i-half:i];post=ssm[i:i+half,i:i+half];cross=ssm[i-half:i,i:i+half];out[i]=max(0,float(np.mean(pre)+np.mean(post)-2*np.mean(cross)))
 return robust_curve(out)
def candidates(curve,b):
 med=float(np.median(curve));mad=float(np.median(np.abs(curve-med)));prom=med+1.4826*mad;idx,props=find_peaks(curve,prominence=max(prom,1e-9),distance=MIN_DISTANCE)
 return {"prominence_threshold":prom,"items":[{"beat_index":int(i),"timestamp":float(b[i]),"salience":float(curve[i]),"prominence":float(p)} for i,p in zip(idx,props["prominences"])]}
def main():
 if OUT.exists():raise RuntimeError(f"refusing to overwrite {OUT}")
 BLIND.mkdir(parents=True);source=json.loads(SOURCE.read_text(encoding="utf-8"));selected=[x for x in source["tracks"] if x["track"] in PSSI_TRACKS]
 if len(selected)!=6:raise RuntimeError(f"expected 6 PSSI tracks, found {len(selected)}")
 snapshot=OUT/"method_snapshot.md";snapshot.write_text(f"""# Structure Experiment 1 — frozen method

**STRUCTURE EXP1 AUDIO-ONLY OUTPUTS FROZEN BEFORE PSSI.**

- Dataset: exactly the six contaminated tracks in the existing PSSI study.
- Grid: frozen LF Clock V1 lattice plus frozen Anchor V2 shift; no Beat1/downbeat input.
- Audio: mono {SR} Hz, STFT n_fft={NFFT}, hop={HOP}.
- Harmonic representation: HPSS harmonic magnitude → 12-bin chroma STFT.
- Timbral representation: 64-bin log-mel power.
- Beat synchronization: mean frames within midpoint-to-midpoint beat cells.
- Robust normalization: per-dimension median/MAD, clipped to ±5.
- Context embedding: previous/current/next beat concatenation (3 beats), L2 normalized.
- Self-similarity: cosine similarity of context embeddings.
- Foote-style novelty: within-pre + within-post − 2×cross mean, implemented locally.
- Short scale: 4 beats per side. Long scale: 16 beats per side.
- Per-family multiscale curve: equal 0.5 short + 0.5 long after robust curve normalization.
- Combined curve: 0.5 harmonic + 0.5 timbral.
- Candidates: scipy local peaks, minimum distance {MIN_DISTANCE} beats, minimum prominence = curve median + 1.4826×MAD.
- No fixed phrase length, Beat1 snapping, PSSI/PQTZ input, learned model, or tuned feature weights.
""",encoding="utf-8")
 files=[snapshot];reports=[]
 for d in selected:
  audio=ROOT/d["audio_path"];b=beats(ROOT/d["lattice_path"])+float(d["predicted_shift_ms"])/1000;y,native=sf.read(audio,dtype="float32",always_2d=False);y=np.mean(y,axis=1) if y.ndim==2 else y
  if native!=SR:y=librosa.resample(y,orig_sr=native,target_sr=SR)
  mag=np.abs(librosa.stft(y,n_fft=NFFT,hop_length=HOP));_,per=librosa.decompose.hpss(mag);harm=np.maximum(mag-per,0);chroma=librosa.feature.chroma_stft(S=harm**2,sr=SR,n_fft=NFFT,hop_length=HOP);mel=librosa.power_to_db(librosa.feature.melspectrogram(S=mag**2,sr=SR,n_mels=MELS),ref=np.max);ft=librosa.frames_to_time(np.arange(mag.shape[1]),sr=SR,hop_length=HOP)
  he=embed(sync(chroma,ft,b));te=embed(sync(mel,ft,b));hs=he@he.T;ts=te@te.T;curves={}
  for name,ssm in (("harmonic",hs),("timbral",ts)):
   short=novelty(ssm,SHORT);long=novelty(ssm,LONG);curves[name]={"short":short,"long":long,"multiscale":.5*short+.5*long}
  curves["combined"]={"multiscale":.5*curves["harmonic"]["multiscale"]+.5*curves["timbral"]["multiscale"]}
  td=BLIND/d["track"];td.mkdir();npz=td/"representations.npz";np.savez_compressed(npz,harmonic_embedding=he,timbral_embedding=te,harmonic_ssm=hs.astype("float32"),timbral_ssm=ts.astype("float32"));files.append(npz)
  report={"track":d["track"],"audio_path":d["audio_path"],"audio_sha256":sha(audio),"lattice_path":d["lattice_path"],"anchor_v2_shift_ms":d["predicted_shift_ms"],"beat_count":len(b),"beat_times":b.tolist(),"curves":{family:{scale:values.tolist() for scale,values in group.items()} for family,group in curves.items()},"candidates":{family:candidates(curves[family]["multiscale"],b) for family in ("harmonic","timbral","combined")},"reference_data_read":False};p=td/"prediction.json";p.write_text(json.dumps(report,indent=2),encoding="utf-8");files.append(p);reports.append({k:report[k] for k in ("track","audio_path","audio_sha256","lattice_path","anchor_v2_shift_ms","beat_count","candidates")});print(d["track"],flush=True)
 summary=BLIND/"summary.json";summary.write_text(json.dumps({"status":"STRUCTURE EXP1 AUDIO-ONLY OUTPUTS FROZEN BEFORE PSSI","tracks":reports},indent=2),encoding="utf-8");files.append(summary)
 manifest={"status":"STRUCTURE EXP1 AUDIO-ONLY OUTPUTS FROZEN BEFORE PSSI","timestamp":datetime.now(timezone.utc).isoformat(),"script_sha256":sha(Path(__file__)),"parameters":{"short_half_window_beats":SHORT,"long_half_window_beats":LONG,"context_each_side_beats":CONTEXT,"minimum_peak_distance_beats":MIN_DISTANCE},"files":[{"path":str(p.relative_to(ROOT)),"sha256":sha(p),"size":p.stat().st_size} for p in files]};(OUT/"freeze_manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8");print(json.dumps({"tracks":len(reports),"files":len(files)}))
if __name__=="__main__":main()
