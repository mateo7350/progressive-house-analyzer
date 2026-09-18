"""Freeze low-frequency global clocks for every validation track; never reads PQTZ."""
from __future__ import annotations
import csv, hashlib, json, platform, sys, time
from pathlib import Path
import librosa, numpy as np, soundfile as sf

ROOT=Path(__file__).resolve().parents[2]; AUDIO_DIR=ROOT/"audio/newvalidation"; OUT=ROOT/"output/audio_clock_multitrack_blind"
SR=44100; HOP=128; NFFT=2048; LOW=(30.,180.); WIDTH=6.; BPM_STEP=.01; PHASE_STEP=.005; REFINE_RADIUS=.02; REFINE_STEP=.0005; REFINE_PHASE_RADIUS=.008; REFINE_PHASE_STEP=.00025; BLOCK=30.; TRIM=.10; DBWIN=.050

def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""): h.update(b)
 return h.hexdigest()
def score(times,ft,env):
 vals=np.interp(times,ft,env); ids=np.floor(times/BLOCK).astype(int); a=np.sort(np.array([np.mean(vals[ids==i]) for i in np.unique(ids)])); n=int(np.floor(len(a)*TRIM)); return float(np.mean(a[n:len(a)-n] if n else a))
def search(bpms,phase_fn,dur,ft,env,stage):
 rows=[]; best=None
 for bpm in bpms:
  local=None
  for phase in phase_fn(float(bpm)):
   s=score(np.arange(float(phase)%(60/bpm),dur,60/bpm),ft,env); cand=(s,float(phase))
   if local is None or cand[0]>local[0]: local=cand
  row={"stage":stage,"candidate_bpm":float(bpm),"best_phase":local[1],"lowfreq_score":local[0]}; rows.append(row)
  if best is None or row["lowfreq_score"]>best["lowfreq_score"]: best=row
 return rows,best
def write_csv(p,rows,fields):
 with p.open("w",newline="",encoding="utf-8") as f: w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)
def process(audio):
 target=OUT/audio.stem; frames=target/"beatthis_downbeat_frames.csv"
 if not frames.exists(): raise RuntimeError(f"missing blind Beat This evidence: {frames}")
 started=time.perf_counter(); y,native=sf.read(audio,dtype="float32",always_2d=False); y=np.mean(y,axis=1) if y.ndim==2 else y
 if native!=SR: y=librosa.resample(y,orig_sr=native,target_sr=SR)
 dur=len(y)/SR
 prior_raw=librosa.beat.beat_track(y=y,sr=SR)[0]; prior=float(np.asarray(prior_raw).reshape(-1)[0]); lo=prior-WIDTH/2; hi=prior+WIDTH/2
 mag=np.abs(librosa.stft(y,n_fft=NFFT,hop_length=HOP,center=True)); freq=librosa.fft_frequencies(sr=SR,n_fft=NFFT); flux=np.maximum(np.diff(np.log1p(mag),axis=1,prepend=np.log1p(mag)[:,:1]),0); raw=np.mean(flux[(freq>=LOW[0])&(freq<=LOW[1])],axis=0); p10=float(np.percentile(raw,10)); p99=float(np.percentile(raw,99)); env=np.clip((raw-p10)/max(p99-p10,np.finfo(float).eps),0,1); ft=librosa.frames_to_time(np.arange(len(env)),sr=SR,hop_length=HOP)
 write_csv(target/"onset_envelope_lowfreq.csv",({"timestamp":f"{t:.9f}","lowfreq_onset":f"{v:.9f}"} for t,v in zip(ft,env)),["timestamp","lowfreq_onset"])
 coarse,best=search(np.arange(lo,hi+BPM_STEP/2,BPM_STEP),lambda bpm:np.arange(0,60/bpm,PHASE_STEP),dur,ft,env,"coarse")
 refine,final=search(np.arange(best["candidate_bpm"]-REFINE_RADIUS,best["candidate_bpm"]+REFINE_RADIUS+REFINE_STEP/2,REFINE_STEP),lambda bpm:np.mod(np.arange(best["best_phase"]-REFINE_PHASE_RADIUS,best["best_phase"]+REFINE_PHASE_RADIUS+REFINE_PHASE_STEP/2,REFINE_PHASE_STEP),60/bpm),dur,ft,env,"refine")
 write_csv(target/"tempo_search_scores.csv",coarse+refine,["stage","candidate_bpm","best_phase","lowfreq_score"])
 bpm=float(final["candidate_bpm"]); period=60/bpm; anchor=float(final["best_phase"]%period); lattice=np.arange(anchor,dur,period)
 with frames.open(newline="",encoding="utf-8") as f: rr=list(csv.DictReader(f)); dt=np.array([float(r["timestamp"]) for r in rr]); dp=np.array([float(r["downbeat_probability"]) for r in rr])
 evidence=np.array([np.max(dp[np.abs(dt-t)<=DBWIN+1e-12]) for t in lattice]); scores=[]
 for off in range(4):
  ix=np.arange(off,len(lattice),4); scores.append({"offset":off,"downbeat_count":len(ix),"probability_sum":float(np.sum(evidence[ix])),"probability_mean":float(np.mean(evidence[ix]))})
 ranked=sorted(scores,key=lambda r:r["probability_mean"],reverse=True); offset=int(ranked[0]["offset"]); write_csv(target/"global_phase_scores.csv",scores,list(scores[0]))
 grid=[]
 for i,t in enumerate(lattice):
  pos=int((i-offset)%4+1); bar=int((i-offset)//4); grid.append({"beat_index":i,"timestamp":f"{t:.9f}","beat_position":pos,"is_downbeat":pos==1,"bar_index":bar if bar>=0 else -1,"quadrature_index":bar//8 if bar>=0 else -1,"is_quadrature_start":pos==1 and bar>=0 and bar%8==0})
 write_csv(target/"beat_grid.csv",grid,list(grid[0])); write_csv(target/"quadratures.csv",({"quadrature_index":r["quadrature_index"],"timestamp":r["timestamp"]} for r in grid if r["is_quadrature_start"]),["quadrature_index","timestamp"])
 meta={"track":audio.name,"blind_construction":True,"reference_data_read":False,"audio_sha256":sha(audio),"duration_seconds":dur,"coarse_prior_method":"librosa.beat.beat_track via existing general project mechanism","coarse_prior_bpm":prior,"search_range_bpm":[lo,hi],"search_width_bpm":WIDTH,"bpm":bpm,"period_seconds":period,"anchor_seconds":anchor,"beats":len(grid),"winning_metric_offset":offset,"metric_phase_margin":ranked[0]["probability_mean"]-ranked[1]["probability_mean"],"lowfreq_hz":list(LOW),"normalization":{"p10":p10,"p99":p99},"parameters":{"sample_rate":SR,"hop":HOP,"n_fft":NFFT,"coarse_bpm_step":BPM_STEP,"coarse_phase_step_seconds":PHASE_STEP,"refine_bpm_radius":REFINE_RADIUS,"refine_bpm_step":REFINE_STEP,"refine_phase_radius_seconds":REFINE_PHASE_RADIUS,"refine_phase_step_seconds":REFINE_PHASE_STEP,"block_seconds":BLOCK,"trim_fraction":TRIM},"downbeat_frames_sha256":sha(frames),"python":platform.python_version(),"elapsed_seconds":time.perf_counter()-started}
 (target/"inference_metadata.json").write_text(json.dumps(meta,indent=2),encoding="utf-8"); print(json.dumps(meta)); return meta
def main():
 files=sorted([p for p in AUDIO_DIR.iterdir() if p.suffix.lower() in {".wav",".mp3"}],key=lambda p:p.name.lower())
 if len(files)!=5: raise RuntimeError(f"expected 5 files, found {len(files)}")
 summaries=[process(p) for p in files]; summary=OUT/"blind_summary.json"; summary.write_text(json.dumps(summaries,indent=2),encoding="utf-8")
 frozen=[]
 for p in sorted(OUT.rglob("*")):
  if p.is_file() and p.name!="BLIND_PREDICTIONS_FROZEN.json": frozen.append({"path":str(p.relative_to(ROOT)).replace("\\","/"),"sha256":sha(p),"size":p.stat().st_size})
 marker={"status":"FROZEN_BEFORE_PQTZ_ACCESS","all_five_tracks_complete":len(summaries)==5,"reference_data_read":False,"files":frozen}; (OUT/"BLIND_PREDICTIONS_FROZEN.json").write_text(json.dumps(marker,indent=2),encoding="utf-8"); print(json.dumps({"freeze":True,"files":len(frozen)}))
if __name__=="__main__": main()
