"""Audio-only Beat 1 evidence on Anchor V2 lattices; no PQTZ/PSSI."""
from __future__ import annotations
import csv, hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import soundfile as sf

ROOT=Path(__file__).resolve().parents[2]; AUDIO=ROOT/"audio/newvalidation2"; OLD=ROOT/"output/downbeat_holdout2/blind"; BT=ROOT/"output/beatthis_anchor_study/blind"; OUT=ROOT/"output/beat1_sparkling_autopsy"; BLIND=OUT/"blind"
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from scripts.research_archive.run_downbeat_holdout2_blind import FEATURES, extract_scores
from src.beat_anchor import apply_anchor_shift
TRACKS=("sparkling__dub_mix_","always__tinlicker_extended_mix_","glass_nations__original_mix_","reset__original_mix_","running_in_circles__dion_paola_aus_remix_","slice_of_life__extended_mix_","the_truth__jp_mantero_remix_")
BLOCK_BEATS=32
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def trimmed(x):
 a=np.sort(np.asarray(x));n=int(len(a)*.1);return float(np.mean(a[n:len(a)-n] if n else a))
def read_beats(stem):
 with (OLD/stem/"beats.csv").open(newline="",encoding="utf-8") as f:return np.array([float(r["timestamp"]) for r in csv.DictReader(f)])
def phase_model(rows):
 means={f:[trimmed([r[f] for r in rows if r["beat_index"]%4==o]) for o in range(4)] for f in FEATURES};params={}
 for f in FEATURES:
  med=float(np.median(means[f]));mad=float(np.median(np.abs(np.asarray(means[f])-med)));params[f]=(med,1.4826*mad+1e-12)
 components={}
 for o in range(4):
  z={f:(means[f][o]-params[f][0])/params[f][1] for f in FEATURES};components[o]={"lf":float((z["low_frequency_onset"]+z["low_frequency_change"])/4),"pre_context":float(z["pre_fill_transient_density"]/4),"novelty":float(z["novelty"]/4)};components[o]["combined"]=sum(components[o].values())
 return means,params,components
def block_rows(rows,params,audio,sr):
 out=[]
 for start in range(0,len(rows),BLOCK_BEATS):
  q=rows[start:start+BLOCK_BEATS]
  if len(q)<16:continue
  phases={}
  for o in range(4):
   qq=[r for r in q if r["beat_index"]%4==o];c={}
   z={f:float(np.mean([r[f] for r in qq])-params[f][0])/params[f][1] for f in FEATURES}
   c.update({"lf":(z["low_frequency_onset"]+z["low_frequency_change"])/4,"pre_context":z["pre_fill_transient_density"]/4,"novelty":z["novelty"]/4});c["combined"]=sum(c.values());phases[str(o)]={k:float(v) for k,v in c.items()}
  t0=float(q[0]["timestamp"]);t1=float(q[-1]["timestamp"]+(q[-1]["timestamp"]-q[-2]["timestamp"]));segment=audio[max(0,int(t0*sr)):min(len(audio),int(t1*sr))]
  out.append({"block_index":len(out),"start_beat":start,"start_time":t0,"end_time":t1,"duration":t1-t0,"phases":phases,"waveform_rms":float(np.sqrt(np.mean(np.square(segment,dtype=np.float64)))) if len(segment) else 0.0,"waveform_peak":float(np.max(np.abs(segment))) if len(segment) else 0.0})
 return out
def main():
 if OUT.exists():raise RuntimeError(f"refusing to overwrite {OUT}")
 BLIND.mkdir(parents=True);reports=[];files=[]
 for stem in TRACKS:
  audio=next(p for p in AUDIO.iterdir() if p.stem==stem);v1=read_beats(stem);bt=json.loads((BT/stem/"activation.json").read_text(encoding="utf-8"));period=float(bt["period_seconds"]);shift=float(bt["predicted_shift_ms"])/1000
  clock={"bpm":60/period,"period_seconds":period,"anchor_seconds":float(v1[0]),"beat_times":v1,"beat_count":len(v1),"anchor_method":"lf_clock_v1"};v2=apply_anchor_shift(clock,shift);rows,scores,ranking=extract_scores(audio,v2["beat_times"],period);means,params,components=phase_model(rows);signal,sr=sf.read(audio,dtype="float32",always_2d=False);signal=np.mean(signal,axis=1) if signal.ndim==2 else signal;blocks=block_rows(rows,params,signal,sr)
  report={"track":audio.name,"audio_sha256":sha(audio),"anchor_method":"beatthis_v2","bpm":v2["bpm"],"period_seconds":period,"beat_count":len(v2["beat_times"]),"anchor_v2_shift_ms":shift*1000,"internal_period_std_seconds":float(np.std(np.diff(v2["beat_times"]))),"selector":"LF + pre-context + novelty frozen","phase_feature_trimmed_means":means,"phase_components":{str(k):v for k,v in components.items()},"combined_scores":{str(k):float(v) for k,v in scores.items()},"ranking":ranking,"margin":float(scores[ranking[0]]-scores[ranking[1]]),"blocks":{"size_beats":BLOCK_BEATS,"items":blocks},"reference_data_read":False}
  td=BLIND/stem;td.mkdir();p=td/"evidence.json";p.write_text(json.dumps(report,indent=2),encoding="utf-8");files.append(p);reports.append(report);print(stem,flush=True)
 summary=BLIND/"summary.json";summary.write_text(json.dumps({"status":"SPARKLING AUTOPSY AUDIO-ONLY FROZEN BEFORE PQTZ/PSSI","tracks":reports},indent=2),encoding="utf-8");files.append(summary)
 manifest={"status":"SPARKLING AUTOPSY AUDIO-ONLY FROZEN BEFORE PQTZ/PSSI","timestamp":datetime.now(timezone.utc).isoformat(),"script_sha256":sha(Path(__file__)),"files":[{"path":str(p.relative_to(ROOT)),"sha256":sha(p),"size":p.stat().st_size} for p in files]};m=OUT/"blind_freeze_manifest.json";m.write_text(json.dumps(manifest,indent=2),encoding="utf-8");print(json.dumps({"tracks":len(reports),"files":len(files),"manifest_sha256":sha(m)}))
if __name__=="__main__":main()
