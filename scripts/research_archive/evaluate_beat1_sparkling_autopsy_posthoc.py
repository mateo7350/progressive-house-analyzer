"""Post-freeze PQTZ/PSSI diagnostic for the Sparkling Beat 1 failure."""
from __future__ import annotations
import csv, hashlib, json, sys
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from scripts.research_archive.benchmark_stable_lattice import load_pqtz
from scripts.rekordbox_readers.study_pssi import parse_pssi
from src.beatgrid_validation import match_beat_grids, summarize_matches

OUT=ROOT/"output/beat1_sparkling_autopsy";BLIND=OUT/"blind";OLD=ROOT/"output/downbeat_holdout2/blind";REF=ROOT/"reference/rekordbox/newvalidation2"
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def verify(m):return [x["path"] for x in m["files"] if not (ROOT/x["path"]).is_file() or sha(ROOT/x["path"])!=x["sha256"]]
def read_v2_beats(stem,shift):
 with (OLD/stem/"beats.csv").open(newline="",encoding="utf-8") as f:return np.array([float(r["timestamp"])+shift for r in csv.DictReader(f)])
def gini(values):
 x=np.sort(np.maximum(np.asarray(values,dtype=float),0));return 0.0 if not len(x) or np.sum(x)==0 else float((2*np.sum((np.arange(len(x))+1)*x)/(len(x)*np.sum(x)))-(len(x)+1)/len(x))
def concentration(values,fraction):
 x=np.sort(np.maximum(np.asarray(values,dtype=float),0));n=max(1,int(np.ceil(len(x)*fraction)));return float(np.sum(x[-n:])/max(np.sum(x),1e-12)*100)
def phase_aggregations(blocks):
 out={}
 for o in range(4):
  v=np.array([b["phases"][str(o)]["combined"] for b in blocks]);n=int(len(v)*.1);trim=np.sort(v)[n:len(v)-n] if n else v
  out[str(o)]={"mean":float(np.mean(v)),"median":float(np.median(v)),"trimmed_mean":float(np.mean(trim)),"block_median":float(np.median(v))}
 return out
def main():
 manifest=json.loads((OUT/"blind_freeze_manifest.json").read_text(encoding="utf-8"));bad=verify(manifest)
 if bad:raise RuntimeError(f"blind freeze broken before GT: {bad}")
 blind=json.loads((BLIND/"summary.json").read_text(encoding="utf-8"));reports=[]
 for d in blind["tracks"]:
  stem=Path(d["track"]).stem;rb=load_pqtz(REF/stem/"ANLZ0000.DAT");pssi=parse_pssi(REF/stem/"ANLZ0000.EXT");beats=read_v2_beats(stem,d["anchor_v2_shift_ms"]/1000)
  grid=[{"beat_index":i,"beat_time":float(t),"beat_in_bar":1} for i,t in enumerate(beats)];matches,extra,missing=match_beat_grids(grid,rb);required=[(m["our_beat_index"]-(m["rekordbox_beat_in_bar"]-1))%4 for m in matches];oracle=max(range(4),key=lambda o:required.count(o));phase_changes=sum(a!=b for a,b in zip(required,required[1:]));pred=int(d["ranking"][0]);blocks=d["blocks"]["items"]
  starts=[rb[e["start_beat"]-1]["timestamp"] for e in pssi["entries"] if 1<=e["start_beat"]<=len(rb)];fill_times=[rb[e["fill_start_beat"]-1]["timestamp"] for e in pssi["entries"] if e["fill_flag"] and e["fill_start_beat"] and 1<=e["fill_start_beat"]<=len(rb)];competitor=pred if pred!=oracle else next(o for o in d["ranking"] if o!=oracle)
  impacts=[]
  for b in blocks:
   pc=b["phases"][str(competitor)];oc=b["phases"][str(oracle)];mid=(b["start_time"]+b["end_time"])/2;near_starts=[t for t in starts if b["start_time"]<=t<b["end_time"]];near_fills=[t for t in fill_times if b["start_time"]<=t<b["end_time"]]
   impacts.append({"block_index":b["block_index"],"start_time":b["start_time"],"end_time":b["end_time"],"duration":b["duration"],"predicted_minus_oracle":float(pc["combined"]-oc["combined"]),"lf_difference":float(pc["lf"]-oc["lf"]),"pre_context_difference":float(pc["pre_context"]-oc["pre_context"]),"novelty_difference":float(pc["novelty"]-oc["novelty"]),"waveform_rms":b["waveform_rms"],"waveform_peak":b["waveform_peak"],"phrase_starts":near_starts,"fills":near_fills,"structural_role":"boundary/fill" if near_starts or near_fills else "structurally neutral by PSSI"})
  ranked=sorted(impacts,key=lambda x:x["predicted_minus_oracle"],reverse=True);diff=[x["predicted_minus_oracle"] for x in impacts];boundary=[x for x in impacts if x["phrase_starts"]];neutral=[x for x in impacts if not x["phrase_starts"] and not x["fills"]];intro_outro=[x for x in impacts if x["block_index"] in {0,len(impacts)-1}]
  aggs=phase_aggregations(blocks);agg_winners={name:max(range(4),key=lambda o:aggs[str(o)][name]) for name in ("mean","median","trimmed_mean","block_median")}
  phase_table=[]
  for o in range(4):
   c=d["phase_components"][str(o)];phase_table.append({"phase":o,"lf":c["lf"],"pre_context":c["pre_context"],"novelty":c["novelty"],"combined":c["combined"],"rank":d["ranking"].index(o)+1,"is_oracle":o==oracle})
  timing=summarize_matches(matches);report={"track":d["track"],"predicted_phase":pred,"oracle_phase":oracle,"comparison_phase":competitor,"comparison_definition":"predicted phase for failures; strongest global non-oracle phase for successes","correct":pred==oracle,"margin":d["margin"],"phase_table":phase_table,"clock":{"bpm":d["bpm"],"period_seconds":d["period_seconds"],"beat_count":d["beat_count"],"matched":len(matches),"missing":len(missing),"extra":len(extra),"timing_mae_ms":timing["mean_absolute_error_ms"],"timing_p95_ms":timing["p95_absolute_error_ms"],"internal_phase_changes":phase_changes},"dominant_regions":ranked[:max(5,int(np.ceil(len(ranked)*.1)))],"concentration":{"top_5_percent":concentration(diff,.05),"top_10_percent":concentration(diff,.10),"top_20_percent":concentration(diff,.20),"positive_gini":gini(diff),"block_differential_std":float(np.std(diff))},"structure":{"phrase_starts":len(starts),"fills":len(fill_times),"boundary_predicted_minus_oracle_mean":float(np.mean([x["predicted_minus_oracle"] for x in boundary])) if boundary else None,"neutral_predicted_minus_oracle_mean":float(np.mean([x["predicted_minus_oracle"] for x in neutral])) if neutral else None,"fill_predicted_minus_oracle_mean":float(np.mean([x["predicted_minus_oracle"] for x in impacts if x["fills"]])) if fill_times else None,"intro_outro_positive_share_percent":float(sum(max(x["predicted_minus_oracle"],0) for x in intro_outro)/max(sum(max(x["predicted_minus_oracle"],0) for x in impacts),1e-12)*100)},"aggregation_diagnostic":{"phase_values":aggs,"winners":agg_winners},"all_block_impacts":impacts}
  reports.append(report);print(json.dumps({"track":stem,"pred":pred,"oracle":oracle,"phase_changes":phase_changes}),flush=True)
 spark=reports[0];blocks=spark["all_block_impacts"]
 phases=spark["phase_table"];fig,ax=plt.subplots(figsize=(9,4));bottom=np.zeros(4)
 for key,color in (("lf","tab:blue"),("pre_context","tab:orange"),("novelty","tab:green")):
  vals=np.array([p[key] for p in phases]);ax.bar(range(4),vals,bottom=bottom,label=key,color=color);bottom+=vals
 ax.axvline(spark["oracle_phase"],color="black",ls="--",label="oracle");ax.set_xticks(range(4));ax.legend();fig.tight_layout();fig.savefig(OUT/"phase_component_scores.png",dpi=160);plt.close(fig)
 t=np.array([(b["start_time"]+b["end_time"])/2 for b in blocks]);v=np.array([b["predicted_minus_oracle"] for b in blocks]);fig,ax=plt.subplots(figsize=(12,4));ax.plot(t,v,marker="o",ms=3);ax.axhline(0,color="black",lw=.8);fig.tight_layout();fig.savefig(OUT/"oracle_predicted_differential.png",dpi=160);plt.close(fig)
 top=spark["dominant_regions"][:10];fig,ax=plt.subplots(figsize=(10,4));ax.bar([f"{x['start_time']:.0f}s" for x in top],[x["predicted_minus_oracle"] for x in top]);ax.tick_params(axis="x",rotation=45);fig.tight_layout();fig.savefig(OUT/"dominant_regions.png",dpi=160);plt.close(fig)
 fig,ax=plt.subplots(figsize=(12,4));ax.plot(t,v,color="tab:purple");
 for x in blocks:
  for q in x["phrase_starts"]:ax.axvline(q,color="tab:green",alpha=.25,lw=.7)
  for q in x["fills"]:ax.axvline(q,color="tab:red",alpha=.4,lw=.8)
 fig.tight_layout();fig.savefig(OUT/"structural_boundaries_posthoc.png",dpi=160);plt.close(fig)
 final_bad=verify(manifest);payload={"blind_freeze_verified_before":True,"blind_freeze_modified_after":len(final_bad),"tracks":reports};(OUT/"analysis.json").write_text(json.dumps(payload,indent=2),encoding="utf-8");print(json.dumps({"tracks":len(reports),"freeze_bad":len(final_bad)}))
if __name__=="__main__":main()
