"""Post-freeze multi-track benchmark against Rekordbox PQTZ."""
from __future__ import annotations
import csv, hashlib, json, statistics, sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.research_archive.benchmark_stable_lattice import benchmark, load_pqtz

BLIND=ROOT/"output/audio_clock_multitrack_blind"; REFS=ROOT/"reference/rekordbox/newvalidation"; OUT=ROOT/"output/audio_clock_multitrack_benchmark"
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""): h.update(b)
 return h.hexdigest()
def zone_report(result,duration):
 bounds=[("intro",0,.1),("first_third",.1,1/3),("middle_third",1/3,2/3),("final_third",2/3,.9),("outro",.9,1.)]; rows=[]
 matches=result.pop("_matches"); unmatched_o=result["unmatched_our_timestamps"]; unmatched_r=result["unmatched_rekordbox_timestamps"]
 for name,a,b in bounds:
  lo,hi=duration*a,duration*b; selected=[r for r in matches if lo<=r["rekordbox_timestamp"]<(hi+1e-9)]; err=np.array([r["absolute_difference_ms"] for r in selected])
  rows.append({"zone":name,"start_seconds":lo,"end_seconds":hi,"matched":len(selected),"missing":sum(lo<=x<hi for x in unmatched_r),"extra":sum(lo<=x<hi for x in unmatched_o),"mae_ms":float(np.mean(err)) if len(err) else None,"p95_ms":float(np.percentile(err,95)) if len(err) else None,"beat_position_accuracy_percent":float(np.mean([r["phase_match"] for r in selected])*100) if selected else None})
 return rows
def main():
 marker=json.loads((BLIND/"BLIND_PREDICTIONS_FROZEN.json").read_text(encoding="utf-8"))
 if marker.get("status")!="FROZEN_BEFORE_PQTZ_ACCESS" or not marker.get("all_five_tracks_complete") or marker.get("reference_data_read"): raise RuntimeError("invalid blind freeze marker")
 for item in marker["files"]:
  p=ROOT/item["path"]
  if not p.is_file() or sha(p)!=item["sha256"]: raise RuntimeError(f"frozen output changed: {p}")
 OUT.mkdir(parents=True,exist_ok=True); blind=json.loads((BLIND/"blind_summary.json").read_text(encoding="utf-8")); results=[]
 for meta in blind:
  stem=Path(meta["track"]).stem; dat=REFS/stem/"ANLZ0000.DAT"; rb=load_pqtz(dat); td=OUT/stem; td.mkdir(parents=True,exist_ok=True)
  result=benchmark("lowfreq_global_clock",BLIND/stem/"beat_grid.csv",rb,td)
  with (td/"lowfreq_global_clock_vs_rekordbox.csv").open(newline="",encoding="utf-8") as f: matches=list(csv.DictReader(f))
  for r in matches:
   for k in ("rekordbox_timestamp","absolute_difference_ms"): r[k]=float(r[k])
   r["phase_match"]=str(r["phase_match"]).lower()=="true"
  result["_matches"]=matches; zones=zone_report(result,meta["duration_seconds"])
  with (td/"zones.csv").open("w",newline="",encoding="utf-8") as f: w=csv.DictWriter(f,fieldnames=list(zones[0])); w.writeheader(); w.writerows(zones)
  rb_bpms=[float(r["bpm"]) for r in rb]; rb_bpm=float(np.median(rb_bpms)); clock_error=meta["bpm"]-rb_bpm
  item={"track":meta["track"],"frozen_bpm":meta["bpm"],"rekordbox_median_bpm":rb_bpm,"bpm_error":clock_error,"rekordbox_beats":len(rb),"zones":zones,**result}
  (td/"summary.json").write_text(json.dumps(item,indent=2),encoding="utf-8"); results.append(item)
 maes=[r["timing"]["mean_absolute_error_ms"] for r in results]; acc=[r["beat_position_accuracy_percent"] for r in results]; strong=[r for r in results if r["timing"]["mean_absolute_error_ms"]<=10 and r["beat_position_accuracy_percent"]>=95]
 if len(strong)==5 and all(r["missing"]==0 and r["extra"]==0 for r in results): decision="A - generaliza limpiamente en los cinco tracks"
 elif len(strong)>=4: decision="B - generaliza mayormente, con una excepción localizada"
 elif len(strong)>=2: decision="C - señal útil pero generalización inconsistente"
 else: decision="D - no generaliza de forma fiable"
 aggregate={"blind_predictions_verified_unchanged":True,"tracks":results,"aggregate":{"tracks":5,"mean_mae_ms":statistics.mean(maes),"median_mae_ms":statistics.median(maes),"mean_beat_position_accuracy_percent":statistics.mean(acc),"total_missing":sum(r["missing"] for r in results),"total_extra":sum(r["extra"] for r in results),"strong_tracks":len(strong)},"classification":decision,"classification_rule":{"strong_track":"MAE <= 10 ms and beat-position accuracy >= 95%","A":"5 strong and zero missing/extra","B":"at least 4 strong","C":"at least 2 strong","D":"fewer than 2 strong"},"zones_definition":"intro 0-10%; first third 10-33.33%; middle third 33.33-66.67%; final third 66.67-90%; outro 90-100%"}
 (OUT/"summary.json").write_text(json.dumps(aggregate,indent=2),encoding="utf-8")
 lines=["# Blind multi-track validation","","All five predictions were frozen and hash-verified before PQTZ access.","","| Track | BPM clock / PQTZ | Beats R/P | Missing | Extra | MAE ms | Median ms | P95 ms | ±10/20/50 ms | Beat pos. | Downbeat F1 | Phase changes | Quadratures ±250 ms |","|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
 for r in results:
  t=r["timing"]; p=r["phrases"]; lines.append(f"| {r['track']} | {r['frozen_bpm']:.4f} / {r['rekordbox_median_bpm']:.4f} | {r['rekordbox_beats']}/{r['beats']} | {r['missing']} | {r['extra']} | {t['mean_absolute_error_ms']:.2f} | {t['median_absolute_error_ms']:.2f} | {t['p95_absolute_error_ms']:.2f} | {t['within_10ms_percent']:.1f}/{t['within_20ms_percent']:.1f}/{t['within_50ms_percent']:.1f}% | {r['beat_position_accuracy_percent']:.2f}% | {r['downbeats']['f1_percent']:.2f}% | {r['beat_level_phase_changes']} | {p['correct_within_250ms']}/{p['compared']} |")
 lines += ["",f"Classification: **{decision}**."]
 (OUT/"diagnostic.md").write_text("\n".join(lines)+"\n",encoding="utf-8"); print(json.dumps(aggregate["aggregate"],indent=2)); print(decision)
if __name__=="__main__": main()
