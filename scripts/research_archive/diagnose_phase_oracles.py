"""Post-hoc constant phase-oracle diagnosis. Never changes frozen predictions."""
from __future__ import annotations
import csv, hashlib, json, sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.research_archive.benchmark_stable_lattice import load_pqtz
from src.beatgrid_validation import match_beat_grids, summarize_matches
BLIND=ROOT/"output/audio_clock_multitrack_blind"; REFS=ROOT/"reference/rekordbox/newvalidation"; OUT=ROOT/"output/phase_oracle_diagnostic"

def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""): h.update(b)
 return h.hexdigest()
def read_grid(path):
 with path.open(newline="",encoding="utf-8") as f:
  return [{"beat_index":int(r["beat_index"]),"beat_time":float(r["timestamp"]),"beat_in_bar":int(r["beat_position"])} for r in csv.DictReader(f)]
def shifted(pos,offset): return (pos-1+offset)%4+1
def phase_metrics(offset,matches,grid,rb):
 correct=sum(shifted(m["our_beat_in_bar"],offset)==m["rekordbox_beat_in_bar"] for m in matches)
 predicted=sum(shifted(r["beat_in_bar"],offset)==1 for r in grid); truth=sum(r["beat_in_bar"]==1 for r in rb)
 tp=sum(shifted(m["our_beat_in_bar"],offset)==1 and m["rekordbox_beat_in_bar"]==1 for m in matches)
 precision=tp/predicted if predicted else 0.; recall=tp/truth if truth else 0.; f1=2*precision*recall/(precision+recall) if precision+recall else 0.
 return {"offset":offset,"accuracy_percent":100*correct/len(matches),"downbeat_precision_percent":100*precision,"downbeat_recall_percent":100*recall,"downbeat_f1_percent":100*f1}
def pair_starts(pred,truth,tol=.250):
 candidates=[]
 for i,t in enumerate(pred):
  for j,r in enumerate(truth):
   d=t-r
   if abs(d)<=tol: candidates.append((abs(d),i,j,d))
 usedp=set(); usedr=set(); diffs=[]
 for _,i,j,d in sorted(candidates):
  if i not in usedp and j not in usedr: usedp.add(i); usedr.add(j); diffs.append(d*1000)
 return {"correct":len(diffs),"predicted":len(pred),"reference":len(truth),"mae_ms":float(np.mean(np.abs(diffs))) if diffs else None}
def main():
 marker=json.loads((BLIND/"BLIND_PREDICTIONS_FROZEN.json").read_text(encoding="utf-8"))
 for x in marker["files"]:
  if sha(ROOT/x["path"])!=x["sha256"]: raise RuntimeError(f"frozen file changed: {x['path']}")
 OUT.mkdir(parents=True,exist_ok=True); summaries=[]
 for meta in json.loads((BLIND/"blind_summary.json").read_text(encoding="utf-8")):
  stem=Path(meta["track"]).stem; grid=read_grid(BLIND/stem/"beat_grid.csv"); rb=load_pqtz(REFS/stem/"ANLZ0000.DAT"); matches,uo,ur=match_beat_grids(grid,rb); timing=summarize_matches(matches)
  phases=[phase_metrics(o,matches,grid,rb) for o in range(4)]; oracle=max(phases,key=lambda x:(x["accuracy_percent"],x["downbeat_f1_percent"],-x["offset"])); required=[(m["rekordbox_beat_in_bar"]-m["our_beat_in_bar"])%4 for m in matches]; phase_changes=sum(a!=b for a,b in zip(required,required[1:])); bar_constant=len(set(required))==1
  corrected_downbeats=[r for r in grid if shifted(r["beat_in_bar"],oracle["offset"])==1]; first_idx=corrected_downbeats[0]["beat_index"]
  pred_bars=[{"time":r["beat_time"],"ordinal":(r["beat_index"]-first_idx)//4,"index":r["beat_index"]} for r in corrected_downbeats]
  truth_down=[r for r in rb if r["beat_in_bar"]==1]; truth_bar_ord={r["rekordbox_beat_index"]:i for i,r in enumerate(truth_down)}; truth_quad=[r["timestamp"] for i,r in enumerate(truth_down) if i%8==0]
  quads=[]
  for o in range(8):
   starts=[r["time"] for r in pred_bars if (r["ordinal"]+o)%8==0]; quads.append({"offset":o,**pair_starts(starts,truth_quad)})
  qoracle=max(quads,key=lambda x:(x["correct"],-(x["mae_ms"] if x["mae_ms"] is not None else 1e99),-x["offset"])); current=quads[0]
  bar_pairs=[]
  for m in matches:
   if shifted(m["our_beat_in_bar"],oracle["offset"])==1 and m["rekordbox_beat_in_bar"]==1 and m["rekordbox_beat_index"] in truth_bar_ord:
    po=(m["our_beat_index"]-first_idx)//4; ro=truth_bar_ord[m["rekordbox_beat_index"]]; bar_pairs.append((po,ro,(ro-po)%8))
  qrequired=[x[2] for x in bar_pairs]; qchanges=sum(a!=b for a,b in zip(qrequired,qrequired[1:])); qconstant=len(set(qrequired))==1
  reliable=timing["p95_absolute_error_ms"]<=50 and len(matches)/len(rb)>=.95
  current_phase=phases[0]["accuracy_percent"]>=99.; current_quad=current["correct"]==len(truth_quad) and current["predicted"]==len(truth_quad)
  if not reliable: etype="E"
  elif not bar_constant or not qconstant: etype="D"
  elif not current_phase and qoracle["offset"]!=0: etype="C"
  elif not current_phase: etype="A"
  else: etype="B"
  item={"track":meta["track"],"timing":{"status":"reliable" if reliable else "unreliable","matches":len(matches),"missing":len(ur),"extra":len(uo),**timing},"bar_phase":{"current_model_offset":meta["winning_metric_offset"],"current_evaluation_offset":0,"oracle_offset":oracle["offset"],"current":phases[0],"oracle":oracle,"all_offsets":phases,"constant":bar_constant,"required_offset_changes":phase_changes,"required_offsets_seen":sorted(set(required))},"quadrature_phase":{"current_offset":0,"oracle_offset":qoracle["offset"],"current":current,"oracle":qoracle,"all_offsets":quads,"constant":qconstant,"required_offset_changes":qchanges,"required_offsets_seen":sorted(set(qrequired)),"reference_quadratures":len(truth_quad)},"error_type":etype}
  td=OUT/stem; td.mkdir(parents=True,exist_ok=True); (td/"diagnostic.json").write_text(json.dumps(item,indent=2),encoding="utf-8"); summaries.append(item)
 (OUT/"summary.json").write_text(json.dumps({"post_hoc_oracle_only":True,"predictions_modified":False,"tracks":summaries},indent=2),encoding="utf-8")
 lines=["# Constant phase oracle diagnostic","","Offsets are post-hoc diagnostics only; no frozen prediction was changed.","","| Track | Timing | Current 4/4 | Oracle 4/4 | Constant? | Current quadratures | Oracle quadratures | Quad offset | Constant? | Type |","|---|---|---:|---:|---|---:|---:|---:|---|---|"]
 for x in summaries:
  b=x["bar_phase"]; q=x["quadrature_phase"]; lines.append(f"| {x['track']} | {x['timing']['status']} (MAE {x['timing']['mean_absolute_error_ms']:.2f} ms) | {b['current']['accuracy_percent']:.2f}% | {b['oracle']['accuracy_percent']:.2f}% (offset {b['oracle_offset']}) | {'yes' if b['constant'] else 'no'} | {q['current']['correct']}/{q['current']['reference']} | {q['oracle']['correct']}/{q['oracle']['reference']} | {q['oracle_offset']} | {'yes' if q['constant'] else 'no'} | {x['error_type']} |")
 lines += ["","Types: A timing correct + wrong constant 4/4; B correct 4/4 + constant quadrature phase (offset 0 means already correct); C both phases wrong but constant; D internal phase instability; E timing unreliable."]
 (OUT/"diagnostic.md").write_text("\n".join(lines)+"\n",encoding="utf-8"); print("\n".join(lines))
 for x in marker["files"]:
  if sha(ROOT/x["path"])!=x["sha256"]: raise RuntimeError(f"frozen file changed after diagnosis: {x['path']}")
if __name__=="__main__": main()
