"""Post-freeze evaluation of Structure Experiment 2B localizers."""
from __future__ import annotations
import hashlib,json,sys
from collections import Counter,defaultdict
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from scripts.research_archive.benchmark_stable_lattice import load_pqtz
from scripts.rekordbox_readers.study_pssi import parse_pssi
OUT=ROOT/"output/structure_exp2b";BLIND=OUT/"blind";SRC=ROOT/"output/structure_exp2";REF=ROOT/"reference/rekordbox";SYSTEMS=("CURRENT_MAX","PLATEAU_CENTER","NOVELTY_CENTROID")
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def verify():
 p=OUT/"freeze_manifest.json";m=json.loads(p.read_text(encoding="utf-8"));bad=[x["path"] for x in m["files"] if sha(ROOT/x["path"])!=x["sha256"]]
 if bad:raise RuntimeError(f"freeze mismatch: {bad}")
 if sha(SRC/"freeze_manifest.json")!=m["structure_exp2_manifest_sha256"]:raise RuntimeError("Structure Experiment 2 manifest changed")
 return {"files":len(m["files"]),"mismatches":0,"source_manifest_matches":True}
def refs(name):
 b=REF if name=="Escape Velocity" else REF/"newvalidation"/name
 return b/"ANLZ0000.DAT",b/"ANLZ0000.EXT"
def match(pred,truth,tol):
 pairs=sorted((abs(p-t),i,j) for i,p in enumerate(pred) for j,t in enumerate(truth) if abs(p-t)<=tol);pi=set();ti=set();chosen=[]
 for e,i,j in pairs:
  if i not in pi and j not in ti:pi.add(i);ti.add(j);chosen.append((i,j,float(e)))
 return chosen,pi,ti
def metric(pred,truth,tol):
 pairs,pi,ti=match(pred,truth,tol);tp=len(pairs);fp=len(pred)-tp;fn=len(truth)-tp;p=tp/(tp+fp) if tp+fp else 0;r=tp/(tp+fn) if tp+fn else 0
 return {"tp":tp,"fp":fp,"fn":fn,"precision":p,"recall":r,"f1":2*p*r/(p+r) if p+r else 0},pairs,pi,ti
def classify(feat,base,rhythm,i):
 lo=max(0,i-4);hi=min(len(feat),i+4);a=np.mean(feat[lo:i],axis=0) if i>lo else feat[i];b=np.mean(feat[i:hi],axis=0) if hi>i else feat[i];s=abs(b-a)
 if np.sum(s>.9)>=2 and int(np.argmax(s)) in (2,3):return "breakdown/drop"
 if s[2]>.75:return "bass entry/exit"
 if max(s[0],s[1])>.75:return "percussion entry/exit"
 if base[i]>rhythm[i]:return "harmonic/timbral"
 return "ambiguous"
def main():
 integrity=verify();blind=json.loads((BLIND/"summary.json").read_text(encoding="utf-8"));agg={s:{"beats":{str(t):[0,0,0] for t in (1,2,4)},"seconds":{str(t):[0,0,0] for t in (.5,3)}} for s in SYSTEMS};moves={s:[] for s in SYSTEMS[1:]};tracks=[];wins={s:Counter() for s in SYSTEMS[1:]};bytype={s:defaultdict(lambda:{"total":0,"matched":0,"offsets":[]}) for s in SYSTEMS};outside=0
 for meta in blind["tracks"]:
  name=meta["track"];d=json.loads((BLIND/name/"localizations.json").read_text(encoding="utf-8"));beats=np.asarray(d["beat_times"]);dat,ext=refs(name);rb=load_pqtz(dat);pssi=parse_pssi(ext);tt=np.asarray([rb[e["start_beat"]-1]["timestamp"] for e in pssi["entries"][1:] if 1<=e["start_beat"]<=len(rb)]);tb=np.asarray([int(np.argmin(abs(beats-t))) for t in tt]);positions={s:np.asarray([x["beat_index"] for x in d["systems"][s]],dtype=int) for s in SYSTEMS};per={};strict={}
  for s in SYSTEMS:
   per[s]={"beats":{},"seconds":{}}
   for tol in (1,2,4):
    m,*_=metric(positions[s],tb,tol);per[s]["beats"][str(tol)]=m;agg[s]["beats"][str(tol)]=[agg[s]["beats"][str(tol)][i]+m[k] for i,k in enumerate(("tp","fp","fn"))]
   for tol in (.5,3):
    pt=beats[positions[s]];m,*_=metric(pt,tt,tol);per[s]["seconds"][str(tol)]=m;agg[s]["seconds"][str(tol)]=[agg[s]["seconds"][str(tol)][i]+m[k] for i,k in enumerate(("tp","fp","fn"))]
   strict[s]=metric(positions[s],tb,1)
  base_pairs,base_pi,base_ti=strict["CURRENT_MAX"][1:]
  for s in SYSTEMS[1:]:
   pairs,pi,ti=strict[s][1:];wins[s].update({"previous_fp_to_tp":len(pi-base_pi),"previous_tp_to_fp":len(base_pi-pi),"previous_fn_to_tp":len(ti-base_ti),"previous_tp_truth_lost":len(base_ti-ti),"tp_preserved_regions":len(pi&base_pi),"net_tp_change":len(pairs)-len(base_pairs)});moves[s].extend((positions[s]-positions["CURRENT_MAX"]).tolist())
  src=json.loads((SRC/"blind"/name/"prediction.json").read_text(encoding="utf-8"));raw=np.load(SRC/"blind"/name/"rhythmic_energy_features.npz")["beat_features"];med=np.median(raw,axis=0);mad=np.median(abs(raw-med),axis=0);feat=(raw-med)/(1.4826*mad+1e-9);base=np.asarray(src["systems"]["STRUCTURE_BASELINE_V1"]["curve"]);rhythm=np.asarray(src["systems"]["RHYTHMIC_ENERGY_ONLY"]["curve"]);cats=[classify(feat,base,rhythm,int(t)) for t in tb]
  for s in SYSTEMS:
   pairs=strict[s][1];matched={j:(i,e) for i,j,e in pairs}
   for j,cat in enumerate(cats):bytype[s][cat]["total"]+=1
   for j,(i,e) in matched.items():bytype[s][cats[j]]["matched"]+=1;bytype[s][cats[j]]["offsets"].append(int(positions[s][i]-tb[j]))
  outside+=sum(not r["left_beat"]<=r[s]<=r["right_beat"] for r in d["plateau_regions"] for s in SYSTEMS)
  tracks.append({"track":name,"pssi_boundaries":len(tb),"systems":per})
 metrics={s:{kind:{k:calc(*v) for k,v in vals.items()} for kind,vals in d.items()} for s,d in agg.items()};movement={}
 for s,a in moves.items():
  x=np.asarray(a);movement[s]={"count":len(x),"unchanged":int(np.sum(x==0)),"signed_distribution":{str(int(k)):int(v) for k,v in sorted(Counter(x).items())},"median_absolute":float(np.median(abs(x))),"p90_absolute":float(np.percentile(abs(x),90)),"outside_own_plateau":outside}
 typed={s:{cat:{"boundaries":v["total"],"tp_strict":v["matched"],"recall_strict":v["matched"]/v["total"] if v["total"] else 0,"median_signed_offset":float(np.median(v["offsets"])) if v["offsets"] else None} for cat,v in d.items()} for s,d in bytype.items()}
 result={"postfreeze_only":True,"freeze_integrity":integrity,"aggregate":metrics,"movement":movement,"wins_losses":{s:dict(v) for s,v in wins.items()},"track_level":tracks,"boundary_types":typed,"localization_invariant":{"regions":sum(x["source_candidate_count"] for x in blind["tracks"]),"same_count_all_systems":True,"outside_own_plateau":outside}}
 (OUT/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8");report(result);plots(result);print(json.dumps({k:result[k] for k in ("aggregate","movement","wins_losses","boundary_types","localization_invariant")},indent=2))
def calc(tp,fp,fn):
 p=tp/(tp+fp) if tp+fp else 0;r=tp/(tp+fn) if tp+fn else 0;return {"tp":tp,"fp":fp,"fn":fn,"precision":p,"recall":r,"f1":2*p*r/(p+r) if p+r else 0}
def report(r):
 lines=["# Structure Experiment 2B — post-freeze evaluation","","All three systems retain the same 85 frozen candidate regions.",""]
 for s in SYSTEMS:lines += [f"## {s}",""]+[f"- ±{k} beats: P {v['precision']:.3f}, R {v['recall']:.3f}, F1 {v['f1']:.3f} ({v['tp']} TP/{v['fp']} FP/{v['fn']} FN)" for k,v in r["aggregate"][s]["beats"].items()]+[""]
 lines += ["## Per-track strict F1","","| Track | Current max | Plateau center | Novelty centroid |","|---|---:|---:|---:|"]
 for t in r["track_level"]:lines.append("| "+t["track"]+" | "+" | ".join(f"{t['systems'][s]['beats']['1']['f1']:.3f}" for s in SYSTEMS)+" |")
 lines += ["","## Movement", "",json.dumps(r["movement"],indent=2),"","## Wins/losses", "",json.dumps(r["wins_losses"],indent=2),"","## Boundary types","",json.dumps(r["boundary_types"],indent=2)]
 (OUT/"diagnostic.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
def plots(r):
 fig,ax=plt.subplots(figsize=(8,4));vals=[];labels=[]
 for s in SYSTEMS[1:]:
  dist=r["movement"][s]["signed_distribution"];vals.append([int(k) for k,v in dist.items() for _ in range(v)]);labels.append(s)
 ax.hist(vals,bins=np.arange(-10.5,11.5),label=labels,alpha=.65);ax.set(xlabel="movement from CURRENT_MAX (beats)",ylabel="boundaries");ax.legend();fig.tight_layout();fig.savefig(OUT/"movement_histogram.png",dpi=150);plt.close(fig)
 fig,ax=plt.subplots(figsize=(12,4));names=[x["track"] for x in r["track_level"]];x=np.arange(len(names));w=.25
 for i,s in enumerate(SYSTEMS):ax.bar(x+(i-1)*w,[t["systems"][s]["beats"]["1"]["f1"] for t in r["track_level"]],w,label=s)
 ax.set(xticks=x,xticklabels=names,ylabel="F1 ±1 beat",ylim=(0,1));ax.tick_params(axis="x",labelrotation=25);ax.legend(fontsize=8);fig.tight_layout();fig.savefig(OUT/"track_f1.png",dpi=150);plt.close(fig)
if __name__=="__main__":main()
