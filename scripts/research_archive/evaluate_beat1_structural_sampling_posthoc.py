"""Post-freeze PQTZ/PSSI evaluation of structural sampling candidates."""
from __future__ import annotations
import csv,hashlib,json,sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from scripts.research_archive.benchmark_stable_lattice import load_pqtz
from scripts.rekordbox_readers.study_pssi import parse_pssi
from src.beatgrid_validation import match_beat_grids
OUT=ROOT/"output/beat1_structural_sampling_study";BLIND=OUT/"blind";METHODS=("baseline","A_uniform_32beat_blocks","B_stable_80pct_blocks","C_five_strata_median")
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def verify(m):return [x["path"] for x in m["files"] if not(ROOT/x["path"]).is_file() or sha(ROOT/x["path"])!=x["sha256"]]
def refs(d):
 stem=Path(d["audio_path"]).stem
 if d["track"]=="Escape Velocity":return ROOT/"reference/rekordbox/ANLZ0000.DAT",ROOT/"reference/rekordbox/ANLZ0000.EXT"
 group="newvalidation2" if "newvalidation2" in d["audio_path"] else "newvalidation";base=ROOT/"reference/rekordbox"/group/stem;return base/"ANLZ0000.DAT",base/"ANLZ0000.EXT"
def beats(d):
 with (ROOT/d["lattice_path"]).open(newline="",encoding="utf-8") as f:return np.array([float(r["timestamp"])+d["anchor_v2_shift_ms"]/1000 for r in csv.DictReader(f)])
def oracle(d,rb):
 b=beats(d);grid=[{"beat_index":i,"beat_time":float(t),"beat_in_bar":1} for i,t in enumerate(b)];matches,_,_=match_beat_grids(grid,rb);required=[(m["our_beat_index"]-(m["rekordbox_beat_in_bar"]-1))%4 for m in matches];return max(range(4),key=lambda o:required.count(o)),sum(a!=b for a,b in zip(required,required[1:]))
def method(d,name):return d["baseline"] if name=="baseline" else d["candidates"][name]
def main():
 manifest=json.loads((OUT/"freeze_manifest.json").read_text(encoding="utf-8"));bad=verify(manifest)
 if bad:raise RuntimeError(f"freeze broken before GT: {bad}")
 blind=json.loads((BLIND/"summary.json").read_text(encoding="utf-8"));tracks=[]
 for d in blind["tracks"]:
  dat,ext=refs(d);rb=load_pqtz(dat);pssi=parse_pssi(ext);o,changes=oracle(d,rb);starts=[rb[e["start_beat"]-1]["timestamp"] for e in pssi["entries"] if 1<=e["start_beat"]<=len(rb)];fills=[rb[e["fill_start_beat"]-1]["timestamp"] for e in pssi["entries"] if e["fill_flag"] and e["fill_start_beat"] and 1<=e["fill_start_beat"]<=len(rb)];per={}
  duration=d["blocks"][-1]["end_time"] if d["blocks"] else 0
  for name in METHODS:
   m=method(d,name);selected=set(m.get("selected_blocks",[x["index"] for x in d["blocks"]]));chosen=[x for x in d["blocks"] if x["index"] in selected];boundary=sum(any(x["start_time"]<=t<=x["end_time"] for t in starts) for x in chosen);fill=sum(any(x["start_time"]<=t<=x["end_time"] for t in fills) for x in chosen);intro=sum(x["start_time"]<duration*.1 or x["end_time"]>duration*.9 for x in chosen);per[name]={"prediction":m["prediction"],"oracle_rank":m["ranking"].index(o)+1,"margin":m["margin"],"correct":m["prediction"]==o,"selected_blocks":len(chosen),"pssi_posthoc":{"boundary_weight_percent":boundary/max(len(chosen),1)*100,"fill_weight_percent":fill/max(len(chosen),1)*100,"neutral_weight_percent":sum(not any(x["start_time"]<=t<=x["end_time"] for t in starts+fills) for x in chosen)/max(len(chosen),1)*100,"intro_outro_weight_percent":intro/max(len(chosen),1)*100}}
  tracks.append({"track":d["track"],"oracle_phase":o,"internal_phase_changes":changes,"methods":per});print(d["track"],flush=True)
 aggregates={}
 baseline_success={t["track"] for t in tracks if t["methods"]["baseline"]["correct"]}
 for name in METHODS:
  margins=np.array([t["methods"][name]["margin"] for t in tracks]);median=float(np.median(margins));fail=[t for t in tracks if not t["methods"][name]["correct"]];aggregates[name]={"correct":sum(t["methods"][name]["correct"] for t in tracks),"total":len(tracks),"accuracy_percent":sum(t["methods"][name]["correct"] for t in tracks)/len(tracks)*100,"failures":[t["track"] for t in fail],"oracle_mean_rank":float(np.mean([t["methods"][name]["oracle_rank"] for t in tracks])),"median_margin":median,"low_margin_failures":[{"track":t["track"],"margin":t["methods"][name]["margin"]} for t in fail if t["methods"][name]["margin"]<=median],"high_margin_failures":[{"track":t["track"],"margin":t["methods"][name]["margin"]} for t in fail if t["methods"][name]["margin"]>median],"baseline_successes_broken":[t["track"] for t in tracks if t["track"] in baseline_success and not t["methods"][name]["correct"]],"sensitivity_excluding_sparkling_running":{"correct":sum(t["methods"][name]["correct"] for t in tracks if t["track"] not in {"sparkling__dub_mix_","running_in_circles__dion_paola_aus_remix_"}),"total":len(tracks)-2}}
 candidates=[aggregates[x] for x in METHODS[1:]];classification="A" if any(x["correct"]>aggregates["baseline"]["correct"] and not x["baseline_successes_broken"] for x in candidates) else "B" if any(x["correct"]>aggregates["baseline"]["correct"] for x in candidates) else "C"
 result={"dataset":[t["track"] for t in tracks],"tracks":tracks,"aggregate":aggregates,"classification":classification,"blind_freeze_verified_before":True,"blind_freeze_modified_after":len(verify(manifest))};(OUT/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
 lines=["# Beat 1 structural sampling study","",f"Conclusion: **{classification}**.","","Dataset: 14 previously contaminated and resolved tracks; no anchor_holdout3, unresolved or new tracks.","","| Method | Correct | Accuracy | Oracle mean rank | Median margin | Failures | Broken baseline successes |","|---|---:|---:|---:|---:|---|---|"]
 for name in METHODS:
  x=aggregates[name];lines.append(f"| {name} | {x['correct']}/{x['total']} | {x['accuracy_percent']:.1f}% | {x['oracle_mean_rank']:.2f} | {x['median_margin']:.3f} | {', '.join(x['failures']) or 'none'} | {', '.join(x['baseline_successes_broken']) or 'none'} |")
 lines += ["","## Sparkling and Running in Circles",""]
 for target in ("sparkling__dub_mix_","running_in_circles__dion_paola_aus_remix_"):
  t=next(x for x in tracks if x["track"]==target);lines.append(f"- {target}: oracle {t['oracle_phase']}; "+"; ".join(f"{n}={t['methods'][n]['prediction']} ({'correct' if t['methods'][n]['correct'] else 'wrong'}, margin {t['methods'][n]['margin']:.3f})" for n in METHODS)+".")
 lines += ["","## PSSI post-hoc",""]
 for name in METHODS:
  vals=[t["methods"][name]["pssi_posthoc"] for t in tracks];lines.append(f"- {name}: boundary {np.mean([x['boundary_weight_percent'] for x in vals]):.1f}%, fills {np.mean([x['fill_weight_percent'] for x in vals]):.1f}%, neutral {np.mean([x['neutral_weight_percent'] for x in vals]):.1f}%, intro/outro {np.mean([x['intro_outro_weight_percent'] for x in vals]):.1f}% of selected-block weight.")
 lines += ["","Rules were frozen audio-only before PQTZ/PSSI. PSSI figures are descriptive and did not alter any candidate.",""];(OUT/"diagnostic.md").write_text("\n".join(lines),encoding="utf-8");print(json.dumps({"classification":classification,"aggregate":aggregates},indent=2))
if __name__=="__main__":main()
