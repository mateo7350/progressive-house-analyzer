"""Real holdout blind predictor: frozen low-frequency clock + frozen combo C."""
from __future__ import annotations
import csv, hashlib, json, platform, sys
from datetime import datetime, timezone
from pathlib import Path
import librosa, numpy as np, soundfile as sf
ROOT=Path(__file__).resolve().parents[2]; AUDIO=ROOT/"audio/newvalidation2"; OUT=ROOT/"output/downbeat_holdout2"; BLIND=OUT/"blind"
# Frozen clock constants from run_audio_clock_multitrack_blind.py.
CLOCK_SR=44100;CLOCK_HOP=128;CLOCK_NFFT=2048;LOW=(30.,180.);WIDTH=6.;BPM_STEP=.01;PHASE_STEP=.005;REFINE_RADIUS=.02;REFINE_STEP=.0005;REFINE_PHASE_RADIUS=.008;REFINE_PHASE_STEP=.00025;BLOCK=30.;TRIM=.10
# Frozen feature constants from extract_downbeat_features_blind.py.
SR=22050;HOP=256;NFFT=2048;FEATURES=("low_frequency_onset","low_frequency_change","pre_fill_transient_density","novelty")
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""):h.update(b)
 return h.hexdigest()
def norm(x):
 lo,hi=np.percentile(x,[10,99]);return np.clip((x-lo)/max(hi-lo,np.finfo(float).eps),0,1)
def clock_score(times,ft,env):
 vals=np.interp(times,ft,env);ids=np.floor(times/BLOCK).astype(int);a=np.sort(np.array([np.mean(vals[ids==i]) for i in np.unique(ids)]));n=int(np.floor(len(a)*TRIM));return float(np.mean(a[n:len(a)-n] if n else a))
def search(bpms,phase_fn,dur,ft,env):
 best=None
 for bpm in bpms:
  local=None
  for phase in phase_fn(float(bpm)):
   s=clock_score(np.arange(float(phase)%(60/bpm),dur,60/bpm),ft,env);cand=(s,float(phase))
   if local is None or cand[0]>local[0]:local=cand
  row={"bpm":float(bpm),"phase":local[1],"score":local[0]}
  if best is None or row["score"]>best["score"]:best=row
 return best
def frozen_lattice(path):
 y,native=sf.read(path,dtype="float32",always_2d=False);y=np.mean(y,axis=1) if y.ndim==2 else y
 if native!=CLOCK_SR:y=librosa.resample(y,orig_sr=native,target_sr=CLOCK_SR)
 dur=len(y)/CLOCK_SR;prior=float(np.asarray(librosa.beat.beat_track(y=y,sr=CLOCK_SR)[0]).reshape(-1)[0]);lo,hi=prior-WIDTH/2,prior+WIDTH/2
 mag=np.abs(librosa.stft(y,n_fft=CLOCK_NFFT,hop_length=CLOCK_HOP,center=True));freq=librosa.fft_frequencies(sr=CLOCK_SR,n_fft=CLOCK_NFFT);log=np.log1p(mag);flux=np.maximum(np.diff(log,axis=1,prepend=log[:,:1]),0);raw=np.mean(flux[(freq>=LOW[0])&(freq<=LOW[1])],axis=0);env=norm(raw);ft=librosa.frames_to_time(np.arange(len(env)),sr=CLOCK_SR,hop_length=CLOCK_HOP)
 coarse=search(np.arange(lo,hi+BPM_STEP/2,BPM_STEP),lambda bpm:np.arange(0,60/bpm,PHASE_STEP),dur,ft,env);final=search(np.arange(coarse["bpm"]-REFINE_RADIUS,coarse["bpm"]+REFINE_RADIUS+REFINE_STEP/2,REFINE_STEP),lambda bpm:np.mod(np.arange(coarse["phase"]-REFINE_PHASE_RADIUS,coarse["phase"]+REFINE_PHASE_RADIUS+REFINE_PHASE_STEP/2,REFINE_PHASE_STEP),60/bpm),dur,ft,env)
 bpm=final["bpm"];period=60/bpm;anchor=final["phase"]%period;return np.arange(anchor,dur,period),{"duration_seconds":dur,"coarse_prior_bpm":prior,"search_range_bpm":[lo,hi],"bpm":bpm,"period_seconds":period,"anchor_seconds":anchor}
def meanwin(x,ft,a,b):
 m=(ft>=a)&(ft<b);return float(np.mean(x[m])) if np.any(m) else 0.
def maxwin(x,ft,t,w):
 m=np.abs(ft-t)<=w;return float(np.max(x[m])) if np.any(m) else 0.
def cosine(a,b):return float(1-np.dot(a,b)/(np.linalg.norm(a)*np.linalg.norm(b)+1e-12))
def trimmed(x):
 a=np.sort(np.asarray(x));n=int(len(a)*.1);return float(np.mean(a[n:len(a)-n] if n else a))
def extract_scores(path,beats,period):
 y,native=sf.read(path,dtype="float32",always_2d=False);y=np.mean(y,axis=1) if y.ndim==2 else y
 if native!=SR:y=librosa.resample(y,orig_sr=native,target_sr=SR)
 mag=np.abs(librosa.stft(y,n_fft=NFFT,hop_length=HOP));power=mag**2;ft=librosa.frames_to_time(np.arange(mag.shape[1]),sr=SR,hop_length=HOP);freq=librosa.fft_frequencies(sr=SR,n_fft=NFFT);log=np.log1p(mag);pos=np.maximum(np.diff(log,axis=1,prepend=log[:,:1]),0);low=(freq>=30)&(freq<=180);low_on=norm(np.mean(pos[low],axis=0));low_energy=norm(np.mean(power[low],axis=0));_,P=librosa.decompose.hpss(mag);perc_flux=norm(np.sum(np.maximum(np.diff(P,axis=1,prepend=P[:,:1]),0),axis=0));mel=librosa.power_to_db(librosa.feature.melspectrogram(S=power,sr=SR,n_mels=64),ref=np.max);threshold=float(np.percentile(perc_flux,75));rows=[]
 for i,t in enumerate(beats):
  q=period*.25;pre=(ft>=t-period)&(ft<t);post=(ft>=t)&(ft<t+period);prev4=(ft>=t-4*period)&(ft<t);mpre=np.mean(mel[:,pre],axis=1) if np.any(pre) else np.zeros(64);mpost=np.mean(mel[:,post],axis=1) if np.any(post) else np.zeros(64);rows.append({"beat_index":i,"timestamp":float(t),"low_frequency_onset":maxwin(low_on,ft,t,.05),"low_frequency_change":meanwin(low_energy,ft,t,t+q)-meanwin(low_energy,ft,t-q,t),"pre_fill_transient_density":float(np.mean(perc_flux[prev4]>threshold)) if np.any(prev4) else 0.,"novelty":cosine(mpre,mpost)})
 stats={}
 for feature in FEATURES:
  means=[]
  for o in range(4):means.append(trimmed([r[feature] for r in rows if r["beat_index"]%4==o]))
  med=np.median(means);mad=np.median(np.abs(np.array(means)-med));stats[feature]=[(v-med)/(1.4826*mad+1e-12) for v in means]
 scores={o:float(np.mean([stats[f][o] for f in FEATURES])) for o in range(4)};ranking=sorted(scores,key=lambda o:scores[o],reverse=True);return rows,scores,ranking
def main():
 files=sorted([p for p in AUDIO.iterdir() if p.suffix.lower() in {".wav",".mp3"}],key=lambda p:p.name.lower())
 if len(files)!=10:raise RuntimeError(f"expected 10 tracks, found {len(files)}")
 BLIND.mkdir(parents=True,exist_ok=False);predictions=[]
 for audio in files:
  td=BLIND/audio.stem;td.mkdir();beats,clock=frozen_lattice(audio);rows,scores,ranking=extract_scores(audio,beats,clock["period_seconds"])
  with (td/"beats.csv").open("w",newline="",encoding="utf-8") as f:w=csv.writer(f);w.writerow(["beat_index","timestamp"]);w.writerows((i,f"{t:.9f}") for i,t in enumerate(beats))
  with (td/"phase_scores.csv").open("w",newline="",encoding="utf-8") as f:w=csv.writer(f);w.writerow(["offset","score","rank"]);w.writerows((o,f"{scores[o]:.12f}",ranking.index(o)+1) for o in range(4))
  pred={"track":audio.name,"audio_sha256":sha(audio),**clock,"beats":len(beats),"features":list(FEATURES),"aggregation":"equal mean of four per-feature robust z-scores across phase trimmed means","scores":scores,"predicted_offset":ranking[0],"margin_winner_second":scores[ranking[0]]-scores[ranking[1]],"ranking":ranking,"blind":True,"reference_data_read":False,"python":platform.python_version(),"predictor_sha256":sha(Path(__file__))};(td/"prediction.json").write_text(json.dumps(pred,indent=2),encoding="utf-8");predictions.append(pred);print(json.dumps({"track":audio.name,"done":True}))
 timestamp=datetime.now(timezone.utc).isoformat();files_out=[]
 for p in sorted(BLIND.rglob("*")):
  if p.is_file():
   pred=next(x for x in predictions if Path(x["track"]).stem==p.parent.name);files_out.append({"relative_path":str(p.relative_to(ROOT)).replace("\\","/"),"sha256":sha(p),"size":p.stat().st_size,"timestamp":timestamp,"audio_sha256":pred["audio_sha256"]})
 manifest={"status":"BLIND HOLDOUT PREDICTIONS FROZEN","timestamp":timestamp,"tracks":10,"files":files_out,"predictor_sha256":sha(Path(__file__))};(OUT/"freeze_manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8");(OUT/"BLIND_FROZEN.txt").write_text("BLIND HOLDOUT PREDICTIONS FROZEN\n"+timestamp+"\n"+"\n".join(f"{p['track']}: offset {p['predicted_offset']} margin {p['margin_winner_second']:.12f}" for p in predictions)+"\n",encoding="utf-8");print("BLIND HOLDOUT PREDICTIONS FROZEN")
if __name__=="__main__":main()
