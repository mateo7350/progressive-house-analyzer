"""Post-freeze PSSI evaluation for Structure Experiment 1."""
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
OUT=ROOT/"output/structure_exp1";BLIND=OUT/"blind";FAMILIES=("harmonic","timbral","combined")
REF=ROOT/"reference/rekordbox"
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def verify():
 m=json.loads((OUT/"freeze_manifest.json").read_text(encoding="utf-8"))
 assert m["status"]=="STRUCTURE EXP1 AUDIO-ONLY OUTPUTS FROZEN BEFORE PSSI"
 bad=[x["path"] for x in m["files"] if sha(ROOT/x["path"])!=x["sha256"]]
 if bad:raise RuntimeError(f"frozen files changed: {bad}")
 return {"files":len(m["files"]),"mismatches":0,"status":m["status"]}
def refs(name):
 base=REF if name=="Escape Velocity" else REF/"newvalidation"/name
 return base/"ANLZ0000.DAT",base/"ANLZ0000.EXT"
def match(pred,truth,tol):
 pairs=sorted((abs(p-t),i,j) for i,p in enumerate(pred) for j,t in enumerate(truth) if abs(p-t)<=tol)
 pi=set();ti=set();chosen=[]
 for error,i,j in pairs:
  if i not in pi and j not in ti:pi.add(i);ti.add(j);chosen.append((i,j,error))
 return len(chosen),len(pred)-len(chosen),len(truth)-len(chosen),chosen
def metric(tp,fp,fn):
 p=tp/(tp+fp) if tp+fp else 0;r=tp/(tp+fn) if tp+fn else 0
 return {"tp":tp,"fp":fp,"fn":fn,"precision":p,"recall":r,"f1":2*p*r/(p+r) if p+r else 0}
def main():
 integrity=verify();summary=json.loads((BLIND/"summary.json").read_text(encoding="utf-8"));tracks=[]
 aggregate={f:{"beats":{str(t):[0,0,0] for t in (1,2,4)},"seconds":{str(t):[0,0,0] for t in (.5,3)}} for f in FAMILIES};lengths=Counter();fill_total=0;fill_fp={f:0 for f in FAMILIES}
 for meta in summary["tracks"]:
  name=meta["track"];pred=json.loads((BLIND/name/"prediction.json").read_text(encoding="utf-8"));beat=np.asarray(pred["beat_times"]);dat,ext=refs(name);rb=load_pqtz(dat);pssi=parse_pssi(ext)
  # Internal PSSI phrase starts only: exclude the first track/analysis start.
  truth_t=np.asarray([rb[e["start_beat"]-1]["timestamp"] for e in pssi["entries"][1:] if 1<=e["start_beat"]<=len(rb)])
  truth_b=np.asarray([int(np.argmin(abs(beat-t))) for t in truth_t]);fills=np.asarray([rb[e["fill_start_beat"]-1]["timestamp"] for e in pssi["entries"] if e["fill_flag"] and e["fill_start_beat"] and 1<=e["fill_start_beat"]<=len(rb)])
  fill_total+=len(fills);per={}
  for fam in FAMILIES:
   items=pred["candidates"][fam]["items"];pb=np.asarray([x["beat_index"] for x in items],dtype=int);pt=np.asarray([x["timestamp"] for x in items]);per[fam]={"candidates":len(pb),"beats":{},"seconds":{}}
   for tol in (1,2,4):
    z=match(pb,truth_b,tol);per[fam]["beats"][str(tol)]=metric(*z[:3]);a=aggregate[fam]["beats"][str(tol)];a[:]=[a[i]+z[i] for i in range(3)]
   for tol in (.5,3):
    z=match(pt,truth_t,tol);per[fam]["seconds"][str(tol)]=metric(*z[:3]);a=aggregate[fam]["seconds"][str(tol)];a[:]=[a[i]+z[i] for i in range(3)]
   strict=match(pb,truth_b,1);matched_pred={i for i,_,_ in strict[3]};fill_hits=int(sum(bool(i not in matched_pred and len(fills) and np.min(abs(fills-t))<=np.median(np.diff(beat))) for i,t in enumerate(pt)));fill_fp[fam]+=fill_hits;per[fam]["fill_false_positives_at_1beat"]=fill_hits
   if fam=="combined":
    edges=np.r_[0,pb,len(beat)-1];lengths.update(int(b-a) for a,b in zip(edges[:-1],edges[1:]) if b>a)
  tracks.append({"track":name,"reference_boundaries":len(truth_b),"fills":len(fills),"families":per})
  fig,ax=plt.subplots(figsize=(14,5));colors={"harmonic":"#2878b5","timbral":"#e07a1f","combined":"#279e68"}
  for fam in FAMILIES:
   curve=np.asarray(pred["curves"][fam]["multiscale"]);ax.plot(beat,curve,label=fam,color=colors[fam],alpha=.8);ax.scatter([x["timestamp"] for x in pred["candidates"][fam]["items"]],[x["salience"] for x in pred["candidates"][fam]["items"]],s=13,color=colors[fam])
  for i,t in enumerate(truth_t):ax.axvline(t,color="black",lw=.8,alpha=.45,label="PSSI boundary" if i==0 else None)
  for i,t in enumerate(fills):ax.axvline(t,color="magenta",ls=":",lw=.8,alpha=.55,label="PSSI fill" if i==0 else None)
  ax.set(title=name,xlabel="seconds",ylabel="robust novelty",ylim=(-.03,1.08));ax.legend(ncol=5,fontsize=8);fig.tight_layout();fig.savefig(OUT/f"{name}_diagnostic.png",dpi=140);plt.close(fig)
 metrics={f:{"beats":{k:metric(*v) for k,v in d["beats"].items()},"seconds":{k:metric(*v) for k,v in d["seconds"].items()}} for f,d in aggregate.items()}
 fill_rates={f:{"count":fill_fp[f],"rate_among_strict_fp":fill_fp[f]/metrics[f]["beats"]["1"]["fp"] if metrics[f]["beats"]["1"]["fp"] else 0,"rate_per_pssi_fill":fill_fp[f]/fill_total if fill_total else 0} for f in FAMILIES}
 buckets={"16":lengths[16],"32":lengths[32],"64":lengths[64],"other":sum(v for k,v in lengths.items() if k not in (16,32,64))}
 result={"postfreeze_only":True,"freeze_integrity":integrity,"tracks":tracks,"aggregate":metrics,"fill_false_positives_at_1beat":fill_rates,"pssi_fill_events":fill_total,"combined_predicted_segment_lengths_raw":dict(sorted(lengths.items())),"combined_predicted_segment_length_buckets":buckets}
 (OUT/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
 lines=["# Structure Experiment 1 — post-freeze diagnostic","",f"Freeze integrity: {integrity['files']} files, 0 mismatches.",""]
 for f in FAMILIES:
  lines += [f"## {f}",""]+[f"- ±{k} beats: {v['precision']:.3f} P / {v['recall']:.3f} R / {v['f1']:.3f} F1 ({v['tp']} TP, {v['fp']} FP, {v['fn']} FN)" for k,v in metrics[f]["beats"].items()]+[f"- Fill-associated strict FP: {fill_fp[f]} / {fill_total} PSSI fills",""]
 lines += ["## Combined per-track strict results","","| Track | PSSI boundaries | Predicted | TP | FP | FN | Precision | Recall | F1 | Fill FP |","|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
 for t in tracks:
  c=t["families"]["combined"];m=c["beats"]["1"];lines.append(f"| {t['track']} | {t['reference_boundaries']} | {c['candidates']} | {m['tp']} | {m['fp']} | {m['fn']} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1']:.3f} | {c['fill_false_positives_at_1beat']} |")
 lines += ["","## Fill analysis","",json.dumps(fill_rates,indent=2),"","## Combined predicted segment lengths","",json.dumps({"buckets":buckets,"raw":dict(sorted(lengths.items()))},indent=2)]
 (OUT/"diagnostic.md").write_text("\n".join(lines)+"\n",encoding="utf-8");print(json.dumps({"metrics":metrics,"fill_fp":fill_fp,"length_buckets":buckets},indent=2))
if __name__=="__main__":main()
