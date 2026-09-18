"""Bounded post-hoc alignment diagnostic over frozen Structure Experiment 2 outputs."""
from __future__ import annotations
import hashlib,json,sys
from collections import Counter,defaultdict
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np
from scipy.signal import find_peaks
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from scripts.research_archive.benchmark_stable_lattice import load_pqtz
from scripts.rekordbox_readers.study_pssi import parse_pssi
SRC=ROOT/"output/structure_exp2";BLIND=SRC/"blind";OUT=ROOT/"output/structure_exp2_alignment";REF=ROOT/"reference/rekordbox";SYSTEMS=("RHYTHMIC_ENERGY_ONLY","COMBINED_V2")
FEATURES=("percussive","broadband_onset","lf_bass","local_intensity")
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def verify_manifest(p):
 m=json.loads(p.read_text(encoding="utf-8"));bad=[]
 for x in m["files"]:
  q=ROOT/(x.get("path") or x.get("relative_path"))
  if not q.exists() or sha(q)!=x["sha256"]:bad.append(str(q))
 return len(m["files"]),bad
def refs(name):
 b=REF if name=="Escape Velocity" else REF/"newvalidation"/name
 return b/"ANLZ0000.DAT",b/"ANLZ0000.EXT"
def nearest_offsets(pred,truth):
 out=[]
 for p in pred:
  if len(truth):
   j=int(np.argmin(abs(truth-p)));o=int(p-truth[j])
   if abs(o)<=4:out.append({"pred":int(p),"truth_index":j,"truth":int(truth[j]),"offset":o})
 return out
def stats(offsets):
 a=np.asarray(offsets,dtype=float);dist={str(k):int(np.sum(a==k)) for k in range(-4,5)}
 return {"matched_peaks":len(a),"distribution":dist,"absolute_bins":{"0":int(np.sum(abs(a)==0)),"1":int(np.sum(abs(a)==1)),"2":int(np.sum(abs(a)==2)),"3":int(np.sum(abs(a)==3)),"4":int(np.sum(abs(a)==4))},"early":int(np.sum(a<0)),"exact":int(np.sum(a==0)),"late":int(np.sum(a>0)),"mean_signed":float(np.mean(a)) if len(a) else None,"median_signed":float(np.median(a)) if len(a) else None,"median_absolute":float(np.median(abs(a))) if len(a) else None,"p90_absolute":float(np.percentile(abs(a),90)) if len(a) else None}
def one_to_one(pred,truth,tol=1):
 pairs=sorted((abs(p-t),i,j) for i,p in enumerate(pred) for j,t in enumerate(truth) if abs(p-t)<=tol);pi=set();ti=set()
 for _,i,j in pairs:
  if i not in pi and j not in ti:pi.add(i);ti.add(j)
 tp=len(pi);fp=len(pred)-tp;fn=len(truth)-tp;p=tp/(tp+fp) if tp+fp else 0;r=tp/(tp+fn) if tp+fn else 0
 return {"tp":tp,"fp":fp,"fn":fn,"precision":p,"recall":r,"f1":2*p*r/(p+r) if p+r else 0}
def shape(curve,center):
 lo=max(0,center-4);hi=min(len(curve),center+5);x=np.asarray(curve[lo:hi]);span=float(np.max(x)-np.min(x));mx=float(np.max(x));peaks,_=find_peaks(x)
 strong=[i for i in peaks if x[i]>=.6*mx]
 if span<.15 or mx<.25:return "weak/noisy"
 if len(strong)>=2 and max(strong)-min(strong)>=2:return "double peak"
 if int(np.sum(x>=.8*mx))>=3:return "broad plateau"
 c=min(4,center-lo);left=float(np.sum(np.diff(x[:c+1]))) if c else 0;right=float(np.sum(np.diff(x[c:]))) if c<len(x)-1 else 0
 if abs(left+right)>.3*span:return "asymmetric rise/fall"
 return "sharp single peak"
def boundary_type(feat,base_curve,rhythm_curve,i):
 lo=max(0,i-4);hi=min(len(feat),i+4);left=np.mean(feat[lo:i],axis=0) if i>lo else feat[i];right=np.mean(feat[i:hi],axis=0) if hi>i else feat[i];d=right-left;strength=abs(d);order=int(np.argmax(strength))
 if np.sum(strength>.9)>=2 and order in (2,3):return "breakdown/drop"
 if strength[2]>.75:return "bass entry/exit"
 if max(strength[0],strength[1])>.75:return "kick/percussion entry/exit"
 if strength[3]>.75:return "intensity change"
 if base_curve[i]>rhythm_curve[i]:return "harmonic/timbral transition"
 return "other/ambiguous"
def main():
 n2,b2=verify_manifest(SRC/"freeze_manifest.json");n1,b1=verify_manifest(ROOT/"output/structure_exp1/freeze_manifest.json")
 if b1 or b2:raise RuntimeError(f"freeze mismatches: {b1+b2}")
 OUT.mkdir(exist_ok=True);blind=json.loads((BLIND/"summary.json").read_text(encoding="utf-8"));overall={s:[] for s in SYSTEMS};track_rows=[];feature_offsets=defaultdict(list);types={s:defaultdict(list) for s in SYSTEMS};shapes={s:Counter() for s in SYSTEMS};oracle={s:{1:[0,0,0],2:[0,0,0]} for s in SYSTEMS};examples=[]
 for meta in blind["tracks"]:
  name=meta["track"];d=json.loads((BLIND/name/"prediction.json").read_text(encoding="utf-8"));beats=np.asarray(d["beat_times"]);dat,ext=refs(name);rb=load_pqtz(dat);pssi=parse_pssi(ext);tt=np.asarray([rb[e["start_beat"]-1]["timestamp"] for e in pssi["entries"][1:] if 1<=e["start_beat"]<=len(rb)]);tb=np.asarray([int(np.argmin(abs(beats-t))) for t in tt]);raw=np.load(BLIND/name/"rhythmic_energy_features.npz")["beat_features"];med=np.median(raw,axis=0);mad=np.median(abs(raw-med),axis=0);feat=(raw-med)/(1.4826*mad+1e-9);bc=np.asarray(d["systems"]["STRUCTURE_BASELINE_V1"]["curve"]);rc=np.asarray(d["systems"]["RHYTHMIC_ENERGY_ONLY"]["curve"])
  # Feature response timing: largest adjacent change within ±4 beats of every GT boundary.
  delta=np.vstack([np.zeros((1,4)),abs(np.diff(feat,axis=0))])
  for t in tb:
   lo=max(0,t-4);hi=min(len(delta),t+5)
   for k,f in enumerate(FEATURES):feature_offsets[f].append(int(lo+np.argmax(delta[lo:hi,k])-t))
   feature_offsets["rhythmic_energy_novelty"].append(int(lo+np.argmax(rc[lo:hi])-t))
  row={"track":name,"boundaries":len(tb),"systems":{}}
  fig,axes=plt.subplots(2,1,figsize=(14,7),sharex=True)
  for ax,s in zip(axes,SYSTEMS):
   curve=np.asarray(d["systems"][s]["curve"]);pb=np.asarray([x["beat_index"] for x in d["systems"][s]["candidates"]["items"]],dtype=int);matches=nearest_offsets(pb,tb);offs=[x["offset"] for x in matches];overall[s]+=offs;row["systems"][s]=stats(offs)
   for m in matches:
    cat=boundary_type(feat,bc,rc,m["truth"]);types[s][cat].append(m["offset"]);shapes[s][shape(curve,m["truth"])]+=1
   local=set(int(x) for x in find_peaks(curve)[0])
   for radius in (1,2):
    moved=[]
    for p in pb:
     if len(tb) and np.min(abs(tb-p))<=4:
      lo=max(0,int(p)-radius);hi=min(len(curve),int(p)+radius+1);choices=np.asarray([q for q in range(lo,hi) if q in local or curve[q]>=.8*curve[p]],dtype=int);moved.append(int(choices[np.argmin(abs(choices-tb[np.argmin(abs(tb-p))]))]) if len(choices) else int(p))
     else:moved.append(int(p))
    m=one_to_one(np.asarray(moved),tb,1);oracle[s][radius]=[oracle[s][radius][i]+m[k] for i,k in enumerate(("tp","fp","fn"))]
   ax.plot(beats,curve,color="#e07a1f" if s==SYSTEMS[0] else "#279e68");ax.scatter(beats[pb],curve[pb],s=12,color="black",label="frozen peaks");
   for i,t in enumerate(tt):ax.axvline(t,color="steelblue",alpha=.25,label="PSSI" if i==0 else None)
   ax.set(ylabel=s);ax.legend(fontsize=8)
  axes[-1].set_xlabel("seconds");fig.suptitle(name);fig.tight_layout();fig.savefig(OUT/f"{name}_boundary_neighborhoods.png",dpi=140);plt.close(fig);track_rows.append(row)
 # Aggregate plots.
 fig,ax=plt.subplots(figsize=(8,4));bins=np.arange(-4.5,5.5,1);ax.hist([overall[s] for s in SYSTEMS],bins=bins,label=SYSTEMS,alpha=.65);ax.set(xticks=range(-4,5),xlabel="predicted beat − nearest PSSI beat",ylabel="matched peaks");ax.legend(fontsize=8);fig.tight_layout();fig.savefig(OUT/"offset_histogram.png",dpi=150);plt.close(fig)
 fig,ax=plt.subplots(figsize=(12,5));names=[r["track"] for r in track_rows];x=np.arange(len(names));w=.35
 for q,s in enumerate(SYSTEMS):ax.bar(x+(q-.5)*w,[r["systems"][s]["median_signed"] or 0 for r in track_rows],w,label=s)
 ax.axhline(0,color="black",lw=.8);ax.set(xticks=x,xticklabels=names,ylabel="median signed offset (beats)");ax.tick_params(axis="x",labelrotation=25);ax.legend(fontsize=8);fig.tight_layout();fig.savefig(OUT/"offset_by_track.png",dpi=150);plt.close(fig)
 oracle_metrics={s:{str(rad):one_to_one([],[],1) for rad in (1,2)} for s in SYSTEMS}
 for s in SYSTEMS:
  for rad in (1,2):oracle_metrics[s][str(rad)]=one_to_one([],[],1);oracle_metrics[s][str(rad)].update(dict(zip(("tp","fp","fn"),oracle[s][rad])));oracle_metrics[s][str(rad)].update(one_to_one_from_counts(*oracle[s][rad]))
 result={"posthoc_only":True,"freeze_integrity":{"experiment1_files":n1,"experiment2_files":n2,"mismatches":0},"offsets":{s:stats(overall[s]) for s in SYSTEMS},"track_level":track_rows,"feature_response_offsets":{k:stats(v) for k,v in feature_offsets.items()},"boundary_types":{s:{k:{"count":len(v),"median_offset":float(np.median(v))} for k,v in d.items()} for s,d in types.items()},"peak_shapes":{s:dict(v) for s,v in shapes.items()},"oracle_local_snap_definition":"Post-hoc choose nearest-to-GT point within ±1/±2 of each frozen peak when it is either an unfiltered local maximum or a same-curve shoulder >=80% of frozen peak height.","oracle_local_snap":oracle_metrics}
 (OUT/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8");write_report(result);print(json.dumps({k:result[k] for k in ("offsets","feature_response_offsets","boundary_types","peak_shapes","oracle_local_snap")},indent=2))
def one_to_one_from_counts(tp,fp,fn):
 p=tp/(tp+fp) if tp+fp else 0;r=tp/(tp+fn) if tp+fn else 0;return {"precision":p,"recall":r,"f1":2*p*r/(p+r) if p+r else 0}
def write_report(r):
 lines=["# Structure Experiment 2 — temporal alignment diagnostic","","Post-hoc only; no frozen input was modified.",""]
 for s in SYSTEMS:lines += [f"## {s}","",json.dumps(r["offsets"][s],indent=2),""]
 lines += ["## Track-level","","| Track | Rhythmic early/exact/late; median | Combined early/exact/late; median |","|---|---:|---:|"]
 for t in r["track_level"]:
  a=t["systems"][SYSTEMS[0]];b=t["systems"][SYSTEMS[1]];lines.append(f"| {t['track']} | {a['early']}/{a['exact']}/{a['late']}; {a['median_signed']} | {b['early']}/{b['exact']}/{b['late']}; {b['median_signed']} |")
 lines += ["","## Feature timing","",json.dumps(r["feature_response_offsets"],indent=2),"","## Boundary types","",json.dumps(r["boundary_types"],indent=2),"","## Peak shapes","",json.dumps(r["peak_shapes"],indent=2),"","## Oracle local-snap upper bound","",json.dumps(r["oracle_local_snap"],indent=2)]
 (OUT/"diagnostic.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
if __name__=="__main__":main()
