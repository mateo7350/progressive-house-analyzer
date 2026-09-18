"""Independent post-freeze benchmark; never recomputes holdout features or scores."""
from __future__ import annotations
import csv, hashlib, json, statistics, sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from scripts.research_archive.benchmark_stable_lattice import load_pqtz
from scripts.rekordbox_readers.study_pssi import parse_pssi
from src.beatgrid_validation import match_beat_grids, summarize_matches
BASE=ROOT/"output/downbeat_holdout2";BLIND=BASE/"blind";REF=ROOT/"reference/rekordbox/newvalidation2"
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""):h.update(b)
 return h.hexdigest()
def verify(manifest):return [x["relative_path"] for x in manifest["files"] if not (ROOT/x["relative_path"]).is_file() or sha(ROOT/x["relative_path"])!=x["sha256"]]
def main():
 manifest=json.loads((BASE/"freeze_manifest.json").read_text(encoding="utf-8"));before=verify(manifest)
 if before:raise RuntimeError(f"blind files changed before benchmark: {before}")
 mapping=json.loads((REF/"mapping.json").read_text(encoding="utf-8"));results=[]
 for item in mapping:
  stem=Path(item["track"]).stem
  if item["status"]!="resolved":results.append({"track":item["track"],"status":"unresolved","reason":"no unequivocal SongFilePath -> AnalyzeFilePath mapping"});continue
  pred=json.loads((BLIND/stem/"prediction.json").read_text(encoding="utf-8"));
  with (BLIND/stem/"beats.csv").open(newline="",encoding="utf-8") as f:grid=[{"beat_index":int(r["beat_index"]),"beat_time":float(r["timestamp"]),"beat_in_bar":1} for r in csv.DictReader(f)]
  rb=load_pqtz(REF/stem/"ANLZ0000.DAT");matches,uo,ur=match_beat_grids(grid,rb);timing=summarize_matches(matches);required=[(m["our_beat_index"]-(m["rekordbox_beat_in_bar"]-1))%4 for m in matches];oracle=max(range(4),key=lambda o:required.count(o));phase_changes=sum(a!=b for a,b in zip(required,required[1:]));scores={int(k):float(v) for k,v in pred["scores"].items()};ranking=pred["ranking"]
  pssi=parse_pssi(REF/stem/"ANLZ0000.EXT");phrase_positions=[rb[e["start_beat"]-1]["beat_in_bar"] for e in pssi["entries"] if 1<=e["start_beat"]<=len(rb)]
  results.append({"track":item["track"],"status":"resolved","predicted_offset":pred["predicted_offset"],"oracle_offset":oracle,"correct":pred["predicted_offset"]==oracle,"scores":scores,"margin":pred["margin_winner_second"],"oracle_rank":ranking.index(oracle)+1,"ranking":ranking,"bpm":pred["bpm"],"predicted_beats":len(grid),"rekordbox_beats":len(rb),"beat_timing":timing,"missing":len(ur),"extra":len(uo),"phase_changes_internal":phase_changes,"required_offsets_seen":sorted(set(required)),"pqtz_pssi_all_phrase_starts_downbeat":all(x==1 for x in phrase_positions),"pqtz_pssi_phrase_positions_seen":sorted(set(phrase_positions))})
 resolved=[x for x in results if x["status"]=="resolved"];correct=sum(x["correct"] for x in resolved);margins=[x["margin"] for x in resolved];after=verify(manifest);classification="D" if len(resolved)!=10 or after else ("A" if correct>=9 else "B" if correct>=7 else "C")
 summary={"tracks_total":10,"tracks_resolved":len(resolved),"tracks_unresolved":10-len(resolved),"correct_resolved":correct,"accuracy_resolved_percent":100*correct/len(resolved) if resolved else None,"accuracy_all_tracks_percent":100*correct/10,"errors":[x["track"] for x in resolved if not x["correct"]],"unresolved":[x["track"] for x in results if x["status"]=="unresolved"],"mean_margin":statistics.mean(margins) if margins else None,"median_margin":statistics.median(margins) if margins else None,"mean_oracle_rank":statistics.mean(x["oracle_rank"] for x in resolved) if resolved else None,"aggregate_timing_mae_ms":statistics.mean(x["beat_timing"]["mean_absolute_error_ms"] for x in resolved) if resolved else None,"total_missing":sum(x["missing"] for x in resolved),"total_extra":sum(x["extra"] for x in resolved),"total_internal_phase_changes":sum(x["phase_changes_internal"] for x in resolved),"modified_after_freeze":len(after),"modified_paths":after,"predictor_hash_unchanged":sha(ROOT/"scripts/run_downbeat_holdout2_blind.py")==manifest["predictor_sha256"],"classification":classification,"classification_reason":"D: ground truth mapping unresolved for one or more tracks" if classification=="D" else "predefined accuracy criterion","tracks":results};(BASE/"summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
 lines=["# Holdout 2 benchmark","",f"Resolved: {len(resolved)}/10. Correct among resolved: {correct}/{len(resolved)}. Modified after freeze: {len(after)}. Classification: **{classification}**.","","| Track | Predicted | Oracle | Correct | Score0 | Score1 | Score2 | Score3 | Margin | Oracle rank | Beat MAE |","|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|"]
 for x in results:
  if x["status"]!="resolved":lines.append(f"| {x['track']} | — | — | UNRESOLVED | — | — | — | — | — | — | — |")
  else:lines.append(f"| {x['track']} | {x['predicted_offset']} | {x['oracle_offset']} | {'yes' if x['correct'] else 'no'} | {x['scores'][0]:.4f} | {x['scores'][1]:.4f} | {x['scores'][2]:.4f} | {x['scores'][3]:.4f} | {x['margin']:.4f} | {x['oracle_rank']} | {x['beat_timing']['mean_absolute_error_ms']:.2f} ms |")
 lines += ["","The two unresolved tracks are retained in the denominator/status and were not guessed or silently excluded. Per-feature phase components were not persisted in the frozen prediction artifact, so error attribution to one feature cannot be reconstructed without prohibited recomputation."]
 (BASE/"diagnostic.md").write_text("\n".join(lines)+"\n",encoding="utf-8");print(json.dumps({k:v for k,v in summary.items() if k!="tracks"},indent=2))
if __name__=="__main__":main()
