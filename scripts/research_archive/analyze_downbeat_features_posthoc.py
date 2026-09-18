"""Post-freeze PQTZ/PSSI discrimination analysis for blind downbeat features."""
from __future__ import annotations
import csv, hashlib, json, sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from scripts.research_archive.benchmark_stable_lattice import load_pqtz
from src.beatgrid_validation import match_beat_grids
BLIND=ROOT/"output/downbeat_feature_study/blind"; OUT=ROOT/"output/downbeat_feature_study"
SPECS=[("Escape Velocity",ROOT/"reference/rekordbox/ANLZ0000.DAT","Escape Velocity"),("anzoo",ROOT/"reference/rekordbox/newvalidation/anzoo__original_mix_/ANLZ0000.DAT","anzoo__original_mix_"),("Thunderbird",ROOT/"reference/rekordbox/newvalidation/John Digweed - Randall Jones & Ariaano - Thunderbird/ANLZ0000.DAT","John Digweed - Randall Jones & Ariaano - Thunderbird"),("Loveland",ROOT/"reference/rekordbox/newvalidation/Nick Warren - Loveland/ANLZ0000.DAT","Nick Warren - Loveland"),("Spacious",ROOT/"reference/rekordbox/newvalidation/spacious__original_mix_/ANLZ0000.DAT","spacious__original_mix_"),("The Control",ROOT/"reference/rekordbox/newvalidation/the_control__extended_mix_/ANLZ0000.DAT","the_control__extended_mix_")]
COMBOS={"A_equal_beatthis_lowfreq":["beat_this_downbeat_probability","low_frequency_onset"],"B_equal_beatthis_lowfreq_novelty":["beat_this_downbeat_probability","low_frequency_onset","novelty"],"C_equal_lowfreq_precontext_novelty":["low_frequency_onset","low_frequency_change","pre_fill_transient_density","novelty"]}
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""):h.update(b)
 return h.hexdigest()
def csvrows(p):
 with p.open(newline="",encoding="utf-8") as f:return list(csv.DictReader(f))
def verify(marker):
 for x in marker["files"]:
  if sha(ROOT/x["path"])!=x["sha256"]:raise RuntimeError(f"blind file changed: {x['path']}")
def main():
 marker=json.loads((BLIND/"BLIND_FEATURE_EXTRACTION_FROZEN.json").read_text(encoding="utf-8"));verify(marker); tracks=[]
 for name,dat,pssi_name in SPECS:
  feats=csvrows(BLIND/name/"features_per_beat.csv");stats=csvrows(BLIND/name/"offset_statistics.csv");grid=[{"beat_index":int(r["beat_index"]),"beat_time":float(r["timestamp"]),"beat_in_bar":1} for r in feats];rb=load_pqtz(dat);matches,_,_=match_beat_grids(grid,rb); downmods=[m["our_beat_index"]%4 for m in matches if m["rekordbox_beat_in_bar"]==1];oracle=max(range(4),key=lambda o:downmods.count(o))
  features=sorted(set(r["feature"] for r in stats));disc=[]
  for feature in features:
   rr=[r for r in stats if r["feature"]==feature];scores={int(r["offset"]):float(r["trimmed_mean"]) for r in rr};ranked=sorted(scores,key=lambda o:scores[o],reverse=True);disc.append({"feature":feature,"oracle_offset":oracle,"winning_offset":ranked[0],"oracle_rank":ranked.index(oracle)+1,"oracle_score":scores[oracle],"best_wrong_score":max(v for o,v in scores.items() if o!=oracle),"margin":scores[oracle]-max(v for o,v in scores.items() if o!=oracle),"correct_phase_wins":ranked[0]==oracle,"ranking":ranked})
  combos=[]
  for cname,featureset in COMBOS.items():
   scores={o:float(np.mean([float(next(r for r in stats if r["feature"]==f and int(r["offset"])==o)["robust_z_vs_phases"]) for f in featureset])) for o in range(4)};ranked=sorted(scores,key=lambda o:scores[o],reverse=True);combos.append({"combination":cname,"features":featureset,"oracle_offset":oracle,"winning_offset":ranked[0],"oracle_rank":ranked.index(oracle)+1,"margin":scores[oracle]-max(v for o,v in scores.items() if o!=oracle),"correct_phase_wins":ranked[0]==oracle,"scores":scores,"ranking":ranked})
  # PSSI is secondary post-hoc: nearest frozen beat at every phrase start.
  pssi=json.loads((ROOT/"output/pssi_study"/pssi_name/"phrases.json").read_text(encoding="utf-8"));times=np.array([float(r["timestamp"]) for r in feats]);idx=np.array([int(np.argmin(np.abs(times-float(p["start_timestamp"])))) for p in pssi["phrases"]]);psig=[]
  for feature in features:
   vals=np.array([float(r[feature]) for r in feats]);pv=vals[idx];psig.append({"feature":feature,"phrase_mean":float(np.mean(pv)),"all_beats_mean":float(np.mean(vals)),"mean_difference":float(np.mean(pv)-np.mean(vals)),"phrase_median_percentile":float(np.mean(vals<=np.median(pv))*100)})
  # Beat This mean versus trimmed mean, to isolate aggregation effects.
  btr=[r for r in stats if r["feature"]=="beat_this_downbeat_probability"];bt_mean={int(r["offset"]):float(r["mean"]) for r in btr};bt_trim={int(r["offset"]):float(r["trimmed_mean"]) for r in btr}
  item={"track":name,"oracle_offset":oracle,"oracle_consensus_percent":100*downmods.count(oracle)/len(downmods),"feature_discrimination":disc,"combinations":combos,"beat_this_aggregation":{"mean_ranking":sorted(bt_mean,key=bt_mean.get,reverse=True),"trimmed_mean_ranking":sorted(bt_trim,key=bt_trim.get,reverse=True),"mean_scores":bt_mean,"trimmed_mean_scores":bt_trim},"pssi_phrase_signature":psig};(OUT/name/"posthoc.json").parent.mkdir(parents=True,exist_ok=True);(OUT/name/"posthoc.json").write_text(json.dumps(item,indent=2),encoding="utf-8");tracks.append(item)
 features=[x["feature"] for x in tracks[0]["feature_discrimination"]];global_features=[]
 for f in features:
  rr=[next(x for x in t["feature_discrimination"] if x["feature"]==f) for t in tracks];global_features.append({"feature":f,"wins":sum(x["correct_phase_wins"] for x in rr),"mean_margin":float(np.mean([x["margin"] for x in rr])),"tracks":[{"track":t["track"],**r} for t,r in zip(tracks,rr)]})
 global_combos=[]
 for c in COMBOS:
  rr=[next(x for x in t["combinations"] if x["combination"]==c) for t in tracks];global_combos.append({"combination":c,"features":COMBOS[c],"wins":sum(x["correct_phase_wins"] for x in rr),"mean_margin":float(np.mean([x["margin"] for x in rr])),"tracks":[{"track":t["track"],**r} for t,r in zip(tracks,rr)]})
 best_feature=max(x["wins"] for x in global_features);best_combo=max(x["wins"] for x in global_combos);screening=("A" if max(best_feature,best_combo)==6 else "B" if max(best_feature,best_combo)>=4 else "C");classification=("A" if best_feature==6 else "B" if max(best_feature,best_combo)>=4 else "C");summary={"blind_manifest_verified":True,"primary_statistic":"trimmed_mean","combinations_predefined_equal_weight_robust_z":COMBOS,"tracks":tracks,"features":sorted(global_features,key=lambda x:(-x["wins"],-x["mean_margin"])),"combinations":sorted(global_combos,key=lambda x:(-x["wins"],-x["mean_margin"])),"screening_classification":screening,"classification":classification,"classification_reason":"B: one predefined combination wins 6/6, but no individual feature exceeds 4/6 and robustness is not established on six tracks"};(OUT/"summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
 lines=["# Global beat-1 / downbeat feature study","","Blind features were frozen and hash-verified before PQTZ/PSSI access. Primary phase score: trimmed mean. All combinations use equal weights over per-feature robust phase z-scores.","","| Feature | Escape | Anzoo | Thunderbird | Loveland | Spacious | Control | Wins | Mean margin |","|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
 for g in summary["features"]:
  cells=[("W" if x["correct_phase_wins"] else f"r{x['oracle_rank']}")+f" ({x['margin']:+.4f})" for x in g["tracks"]];lines.append(f"| {g['feature']} | " + " | ".join(cells)+f" | {g['wins']}/6 | {g['mean_margin']:+.4f} |")
 lines += ["","## Equal-weight combinations","","| Combination | Features | Wins | Mean margin |","|---|---|---:|---:|"]
 for g in summary["combinations"]:lines.append(f"| {g['combination']} | {', '.join(g['features'])} | {g['wins']}/6 | {g['mean_margin']:+.3f} |")
 lines += ["",f"Screening result: **{screening}** because a predefined combination wins 6/6. Scientific conclusion: **{classification} - promising signal, but it needs better modeling/validation**. No individual feature exceeds 4/6; the six-track in-sample result and four-phase MAD scaling are insufficient to claim robustness."]
 (OUT/"diagnostic.md").write_text("\n".join(lines)+"\n",encoding="utf-8");verify(marker);print(json.dumps({"classification":classification,"top_features":[(x["feature"],x["wins"],x["mean_margin"]) for x in summary["features"][:5]],"combinations":[(x["combination"],x["wins"],x["mean_margin"]) for x in summary["combinations"]]},indent=2))
if __name__=="__main__":main()
