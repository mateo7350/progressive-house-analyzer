"""Post-freeze PSSI evaluation for Structure Experiment 2."""
from __future__ import annotations
import hashlib,json,sys
from collections import Counter
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from scripts.research_archive.benchmark_stable_lattice import load_pqtz
from scripts.rekordbox_readers.study_pssi import parse_pssi
OUT=ROOT/"output/structure_exp2";BLIND=OUT/"blind";REF=ROOT/"reference/rekordbox";SYSTEMS=("STRUCTURE_BASELINE_V1","RHYTHMIC_ENERGY_ONLY","COMBINED_V2")
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def verify():
 p=OUT/"freeze_manifest.json";m=json.loads(p.read_text(encoding="utf-8"));bad=[x["path"] for x in m["files"] if sha(ROOT/x["path"])!=x["sha256"]]
 if bad:raise RuntimeError(f"freeze mismatch: {bad}")
 if sha(ROOT/"output/structure_exp1/freeze_manifest.json")!=m["experiment1_freeze_manifest_sha256"]:raise RuntimeError("Experiment 1 manifest changed")
 return {"files":len(m["files"]),"mismatches":0,"experiment1_manifest_matches":True}
def refs(name):
 b=REF if name=="Escape Velocity" else REF/"newvalidation"/name
 return b/"ANLZ0000.DAT",b/"ANLZ0000.EXT"
def match(pred,truth,tol):
 pairs=sorted((abs(p-t),i,j) for i,p in enumerate(pred) for j,t in enumerate(truth) if abs(p-t)<=tol);pi=set();ti=set();chosen=[]
 for e,i,j in pairs:
  if i not in pi and j not in ti:pi.add(i);ti.add(j);chosen.append((i,j,float(e)))
 return len(chosen),len(pred)-len(chosen),len(truth)-len(chosen),chosen
def metric(tp,fp,fn):
 p=tp/(tp+fp) if tp+fp else 0;r=tp/(tp+fn) if tp+fn else 0
 return {"tp":tp,"fp":fp,"fn":fn,"precision":p,"recall":r,"f1":2*p*r/(p+r) if p+r else 0}
def robust(x):
 med=np.median(x,axis=0);mad=np.median(abs(x-med),axis=0);return (x-med)/(1.4826*mad+1e-9)
def recovered_type(features,i):
 a=max(0,i-4);b=min(len(features),i+4);left=np.mean(features[a:i],axis=0) if i>a else features[i];right=np.mean(features[i:b],axis=0) if b>i else features[i];d=right-left;order=int(np.argmax(abs(d)))
 if sum(abs(d)>1)>=2 and order in (2,3):return "breakdown/drop"
 return ("kick/percussion entry/exit","kick/percussion entry/exit","bass entry/exit","intensity change")[order]
def main():
 integrity=verify();blind=json.loads((BLIND/"summary.json").read_text(encoding="utf-8"));agg={s:{"beats":{str(t):[0,0,0] for t in (1,2,4)},"seconds":{str(t):[0,0,0] for t in (.5,3)}} for s in SYSTEMS};tracks=[];fills_total=0;fill_fp=Counter();base_fn_total=0;rec_r=0;rec_c=0;remaining_types=Counter();recovered_types=Counter()
 for meta in blind["tracks"]:
  name=meta["track"];d=json.loads((BLIND/name/"prediction.json").read_text(encoding="utf-8"));beats=np.asarray(d["beat_times"]);dat,ext=refs(name);rb=load_pqtz(dat);pssi=parse_pssi(ext);truth_t=np.asarray([rb[e["start_beat"]-1]["timestamp"] for e in pssi["entries"][1:] if 1<=e["start_beat"]<=len(rb)]);truth_b=np.asarray([int(np.argmin(abs(beats-t))) for t in truth_t]);fills=np.asarray([rb[e["fill_start_beat"]-1]["timestamp"] for e in pssi["entries"] if e["fill_flag"] and e["fill_start_beat"] and 1<=e["fill_start_beat"]<=len(rb)]);fills_total+=len(fills);per={};strict={}
  for s in SYSTEMS:
   items=d["systems"][s]["candidates"]["items"];pb=np.asarray([x["beat_index"] for x in items],dtype=int);pt=np.asarray([x["timestamp"] for x in items]);per[s]={"predicted":len(pb),"beats":{},"seconds":{}};strict[s]=match(pb,truth_b,1)
   for tol in (1,2,4):
    z=match(pb,truth_b,tol);per[s]["beats"][str(tol)]=metric(*z[:3]);agg[s]["beats"][str(tol)]=[agg[s]["beats"][str(tol)][i]+z[i] for i in range(3)]
   for tol in (.5,3):
    z=match(pt,truth_t,tol);per[s]["seconds"][str(tol)]=metric(*z[:3]);agg[s]["seconds"][str(tol)]=[agg[s]["seconds"][str(tol)][i]+z[i] for i in range(3)]
   mp={i for i,_,_ in strict[s][3]};ff=int(sum(bool(i not in mp and len(fills) and np.min(abs(fills-t))<=np.median(np.diff(beats))) for i,t in enumerate(pt)));fill_fp[s]+=ff;per[s]["fill_fp"]=ff
  base_matched={j for _,j,_ in strict["STRUCTURE_BASELINE_V1"][3]};r_matched={j for _,j,_ in strict["RHYTHMIC_ENERGY_ONLY"][3]};c_matched={j for _,j,_ in strict["COMBINED_V2"][3]};base_fn=sorted(set(range(len(truth_b)))-base_matched);rr=sorted(set(base_fn)&r_matched);rc=sorted(set(base_fn)&c_matched);still=sorted(set(base_fn)-c_matched);base_fn_total+=len(base_fn);rec_r+=len(rr);rec_c+=len(rc)
  feats=robust(np.load(BLIND/name/"rhythmic_energy_features.npz")["beat_features"]);bc=np.asarray(d["systems"]["STRUCTURE_BASELINE_V1"]["curve"]);rh=np.asarray(d["systems"]["RHYTHMIC_ENERGY_ONLY"]["curve"]);bp=d["systems"]["STRUCTURE_BASELINE_V1"]["candidates"]["prominence_threshold"];rp=d["systems"]["RHYTHMIC_ENERGY_ONLY"]["candidates"]["prominence_threshold"]
  for j in rc:recovered_types[recovered_type(feats,int(truth_b[j]))]+=1
  local_types=Counter()
  for j in still:
   i=int(truth_b[j]);bv=float(np.max(bc[max(0,i-1):i+2]));rv=float(np.max(rh[max(0,i-1):i+2]));
   if bv>=.5*bp and rv<.5*rp:k="subtle harmonic/timbral"
   elif rv>=.5*rp and bv<.5*bp:k="subtle rhythmic/energy"
   elif bv<.25*bp and rv<.25*rp:k="possible PSSI-specific semantic boundary"
   elif bv<.5*bp and rv<.5*rp:k="repetition/arrangement change without large local contrast"
   else:k="ambiguous"
   local_types[k]+=1;remaining_types[k]+=1
  tracks.append({"track":name,"pssi_boundaries":len(truth_b),"systems":per,"baseline_fn":len(base_fn),"recovered_by_rhythmic_only":len(rr),"recovered_by_combined_v2":len(rc),"still_missed_by_combined_v2":len(still),"remaining_fn_types":dict(local_types)})
  fig,ax=plt.subplots(figsize=(14,5));colors={"STRUCTURE_BASELINE_V1":"#2878b5","RHYTHMIC_ENERGY_ONLY":"#e07a1f","COMBINED_V2":"#279e68"}
  for s in SYSTEMS:ax.plot(beats,d["systems"][s]["curve"],label=s,color=colors[s],alpha=.8)
  for n,j in enumerate(rc):ax.axvline(truth_t[j],color="limegreen",lw=1.5,label="baseline FN recovered by V2" if n==0 else None)
  for n,j in enumerate(still):ax.axvline(truth_t[j],color="crimson",ls=":",alpha=.5,label="still missed" if n==0 else None)
  ax.set(title=f"{name}: baseline FN recovery",xlabel="seconds",ylabel="novelty",ylim=(-.03,1.08));ax.legend(fontsize=8,ncol=3);fig.tight_layout();fig.savefig(OUT/f"{name}_fn_recovery.png",dpi=140);plt.close(fig)
 metrics={s:{kind:{k:metric(*v) for k,v in vals.items()} for kind,vals in d.items()} for s,d in agg.items()};base=metrics["STRUCTURE_BASELINE_V1"]["beats"]["1"];v2=metrics["COMBINED_V2"]["beats"]["1"]
 delta={k:v2[k]-base[k] for k in ("precision","recall","f1","tp","fp","fn")};cost={"new_true_positives":delta["tp"],"new_false_positives":delta["fp"],"additional_tp_per_additional_fp":delta["tp"]/delta["fp"] if delta["fp"]>0 else None}
 fill={s:{"count":fill_fp[s],"rate_among_strict_fp":fill_fp[s]/metrics[s]["beats"]["1"]["fp"] if metrics[s]["beats"]["1"]["fp"] else 0,"rate_per_pssi_fill":fill_fp[s]/fills_total if fills_total else 0} for s in SYSTEMS}
 result={"postfreeze_only":True,"freeze_integrity":integrity,"aggregate":metrics,"strict_delta_baseline_to_v2":delta,"fn_recovery":{"baseline_fn":base_fn_total,"rhythmic_energy_only":rec_r,"rhythmic_energy_only_rate":rec_r/base_fn_total,"combined_v2":rec_c,"combined_v2_rate":rec_c/base_fn_total,"still_missed":base_fn_total-rec_c,"recovered_observable_types":dict(recovered_types)},"new_tp_vs_fp":cost,"fill_analysis":{"pssi_fills":fills_total,"systems":fill},"remaining_fn_classification":dict(remaining_types),"tracks":tracks}
 (OUT/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
 lines=["# Structure Experiment 2 — post-freeze diagnostic","",f"Freeze: {integrity['files']} files, 0 mismatches; Experiment 1 manifest unchanged.",""]
 for s in SYSTEMS:
  lines += [f"## {s}",""]+[f"- ±{k} beats: P {v['precision']:.3f}, R {v['recall']:.3f}, F1 {v['f1']:.3f} ({v['tp']} TP, {v['fp']} FP, {v['fn']} FN)" for k,v in metrics[s]["beats"].items()]+[""]
 lines += ["## Track-level strict comparison","","| Track | GT | Base pred/TP/FP/FN | V2 pred/TP/FP/FN | Base FN recovered V2 | Still missed |","|---|---:|---:|---:|---:|---:|"]
 for t in tracks:
  a=t["systems"]["STRUCTURE_BASELINE_V1"];c=t["systems"]["COMBINED_V2"];am=a["beats"]["1"];cm=c["beats"]["1"];lines.append(f"| {t['track']} | {t['pssi_boundaries']} | {a['predicted']}/{am['tp']}/{am['fp']}/{am['fn']} | {c['predicted']}/{cm['tp']}/{cm['fp']}/{cm['fn']} | {t['recovered_by_combined_v2']} | {t['still_missed_by_combined_v2']} |")
 lines += ["","## FN recovery and diagnostic", "",json.dumps(result["fn_recovery"],indent=2),"",json.dumps(result["remaining_fn_classification"],indent=2),"","## FP cost and fills","",json.dumps({"cost":cost,"fills":fill},indent=2)]
 (OUT/"diagnostic.md").write_text("\n".join(lines)+"\n",encoding="utf-8");print(json.dumps({"metrics":metrics,"delta":delta,"fn_recovery":result["fn_recovery"],"cost":cost,"fills":fill,"remaining":dict(remaining_types)},indent=2))
if __name__=="__main__":main()
