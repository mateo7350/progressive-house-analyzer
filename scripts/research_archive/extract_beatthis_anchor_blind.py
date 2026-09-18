"""Blind Beat This beat-activation phase curves over frozen lattices; no PQTZ."""
from __future__ import annotations
import csv,hashlib,importlib.metadata,json,platform,sys
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
import torch
from beat_this.inference import Audio2Frames
from beat_this.preprocessing import load_audio

ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/"output/beatthis_anchor_study";BLIND=OUT/"blind";FPS=50.;BLOCK=30.;TRIM=.10
CHECKPOINT=Path.home()/".cache/torch/hub/checkpoints/beat_this-final0.ckpt"
AGGS=("mean","median","trimmed_mean","p75","p90","blockwise_robust")
def specs():
 x=[("Escape Velocity",ROOT/"audio/test.wav",ROOT/"output/audio_clock_validation/lattice_lowfreq.csv")]
 for a in sorted((ROOT/"audio/newvalidation").iterdir()):x.append((a.stem,a,ROOT/"output/audio_clock_multitrack_blind"/a.stem/"beat_grid.csv"))
 for a in sorted((ROOT/"audio/newvalidation2").iterdir()):
  if a.stem not in {"plastic_dream","simon_vuarambon___diafana"}:x.append((a.stem,a,ROOT/"output/downbeat_holdout2/blind"/a.stem/"beats.csv"))
 return x
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def beats(p):
 with p.open(newline="",encoding="utf-8") as f:return np.array([float(r["timestamp"]) for r in csv.DictReader(f)])
def trim(v):
 v=np.sort(v);n=int(len(v)*TRIM);return float(np.mean(v[n:len(v)-n] if n else v))
def stats(v,t):
 blocks=[]
 for b in range(int(t[-1]//BLOCK)+1):
  q=v[(t>=b*BLOCK)&(t<(b+1)*BLOCK)]
  if len(q)>=8:blocks.append(trim(q))
 return {"mean":float(np.mean(v)),"median":float(np.median(v)),"trimmed_mean":trim(v),"p75":float(np.percentile(v,75)),"p90":float(np.percentile(v,90)),"blockwise_robust":float(np.median(blocks))}
def shape(sh,c):
 c=np.asarray(c);local=np.array([i for i in range(1,len(c)-1) if c[i]>=c[i-1] and c[i]>=c[i+1]])
 if not len(local):local=np.array([int(np.argmax(c))])
 order=local[np.argsort(c[local])[::-1]];top=int(order[0]);second=int(order[1]) if len(order)>1 else int(np.argmin(c));base=float(np.min(c));half=base+(float(c[top])-base)/2;left=top;right=top
 while left>0 and c[left]>=half:left-=1
 while right<len(c)-1 and c[right]>=half:right+=1
 return {"peak_shift_ms":float(sh[top]*1000),"peak_value":float(c[top]),"second_peak_shift_ms":float(sh[second]*1000),"second_peak_value":float(c[second]),"prominence":float(c[top]-c[second]),"best_second_ratio":float(c[top]/max(c[second],1e-12)),"half_height_width_ms":float((right-left)*(sh[1]-sh[0])*1000),"competitive_peaks":int(np.sum(c[local]>=c[top]-.05*max(c[top]-base,1e-12)))}
def main():
 if OUT.exists():raise RuntimeError(f"refusing to overwrite {OUT}")
 if not CHECKPOINT.exists():raise RuntimeError(f"missing checkpoint {CHECKPOINT}")
 BLIND.mkdir(parents=True);model=Audio2Frames(checkpoint_path="final0",device="cpu",float16=False);files=[];reports=[]
 for name,audio,lattice in specs():
  b=beats(lattice);p=float(np.median(np.diff(b)));signal,sr=load_audio(str(audio.resolve()))
  with torch.inference_mode():beat_logits,_=model(signal,sr)
  logits=beat_logits.cpu().numpy().astype(float);probs=torch.sigmoid(beat_logits).cpu().numpy().astype(float);ft=np.arange(len(probs))/FPS;step=1/FPS;sh=np.arange(-p/2,p/2+step/2,step);valid=b[(b>p)&(b<ft[-1]-p)];curves={g:[] for g in AGGS}
  for s in sh:
   t=valid+s;v=np.interp(t,ft,probs);q=stats(v,t)
   for g in AGGS:curves[g].append(q[g])
  shapes={g:shape(sh,c) for g,c in curves.items()};pred=sh[int(np.argmax(curves["blockwise_robust"]))];bp=[]
  for bi in range(int(ft[-1]//BLOCK)+1):
   bb=valid[(valid>=bi*BLOCK)&(valid<(bi+1)*BLOCK)]
   if len(bb)>=12:bp.append(float(sh[int(np.argmax([np.median(np.interp(bb+s,ft,probs)) for s in sh]))]))
  support=float(np.mean([abs((x-pred+p/2)%p-p/2)<=.04 for x in bp]));disp=float(np.median([abs((x-pred+p/2)%p-p/2) for x in bp]))
  report={"track":name,"audio_path":str(audio.relative_to(ROOT)),"lattice_path":str(lattice.relative_to(ROOT)),"audio_sha256":sha(audio),"lattice_sha256":sha(lattice),"period_seconds":p,"frozen_anchor_seconds":float(b[0]%p),"frame_rate_hz":FPS,"shift_grid_seconds":sh.tolist(),"representation":{"model_output":"raw beat logit, first Audio2Frames output","stored_curve_input":"sigmoid(raw beat logit)","downbeat_output_used":False},"aggregation_curves":{g:[float(v) for v in c] for g,c in curves.items()},"peak_metrics":shapes,"predicted_shift_ms":float(pred*1000),"blocks":{"seconds":BLOCK,"preferred_shifts_ms":[x*1000 for x in bp],"median_shift_ms":float(np.median(bp)*1000),"circular_dispersion_ms":disp*1000,"support_global_within_40ms_percent":support*100,"stable":support>=.7},"reference_data_read":False}
  td=BLIND/name;td.mkdir();jf=td/"activation.json";jf.write_text(json.dumps(report,indent=2),encoding="utf-8");files.append(jf);reports.append(report);print(name,flush=True)
 summary=BLIND/"summary.json";summary.write_text(json.dumps({"status":"BEAT THIS ANCHOR FEATURES FROZEN BEFORE PQTZ","tracks":reports,"predicted_aggregation":"blockwise_robust fixed before reference","reference_data_read":False},indent=2),encoding="utf-8");files.append(summary)
 manifest={"status":"BEAT THIS ANCHOR FEATURES FROZEN BEFORE PQTZ","timestamp":datetime.now(timezone.utc).isoformat(),"script_sha256":sha(Path(__file__).resolve()),"beat_this_version":importlib.metadata.version("beat-this"),"python":platform.python_version(),"checkpoint_path":str(CHECKPOINT),"checkpoint_sha256":sha(CHECKPOINT),"files":[{"path":str(f.relative_to(ROOT)),"sha256":sha(f),"size":f.stat().st_size} for f in files],"audio_hashes":{r["track"]:r["audio_sha256"] for r in reports}}
 (OUT/"freeze_manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8");print(json.dumps({"tracks":len(reports),"files":len(files),"checkpoint":manifest["checkpoint_sha256"]}))
if __name__=="__main__":main()
