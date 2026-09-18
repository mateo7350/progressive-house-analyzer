"""Post-freeze PQTZ evaluation of blind anchor feature curves."""
from __future__ import annotations
import csv, hashlib, json, sys
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from scripts.research_archive.benchmark_stable_lattice import load_pqtz
OUT=ROOT/"output/anchor_refinement_study";BLIND=OUT/"blind_features"
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def verify(m):return [x["path"] for x in m["files"] if sha(ROOT/x["path"])!=x["sha256"]]
def beats(path):
 with path.open(newline="",encoding="utf-8") as f:return np.array([float(r["timestamp"]) for r in csv.DictReader(f)])
def ref_path(t):
 name=t["track"]
 if name=="Escape Velocity":return ROOT/"reference/rekordbox/ANLZ0000.DAT"
 p=ROOT/"reference/rekordbox/newvalidation"/name/"ANLZ0000.DAT"
 return p if p.exists() else ROOT/"reference/rekordbox/newvalidation2"/name/"ANLZ0000.DAT"
def circular_error(a,b,p):return abs((a-b+p/2)%p-p/2)
def main():
 m=json.loads((OUT/"freeze_manifest.json").read_text(encoding="utf-8"));bad=verify(m)
 if bad:raise RuntimeError(f"freeze mismatch before PQTZ: {bad}")
 index=json.loads((BLIND/"index.json").read_text(encoding="utf-8"));rows=[];controls={}
 for t in index["tracks"]:
  d=json.loads((BLIND/t["track"]/"features.json").read_text(encoding="utf-8"));b=beats(ROOT/t["lattice_path"]); rb=load_pqtz(ref_path(t)); rbt=np.array([x["timestamp"] for x in rb]); n=min(len(b),len(rbt)); signed=[]
  for x in b:
   j=int(np.argmin(np.abs(rbt-x)))
   if abs(rbt[j]-x)<d["period_seconds"]*.45:signed.append((x-rbt[j])*1000)
  frozen_mae=float(np.mean(np.abs(signed)));oracle=-float(np.median(signed))/1000;shifted=float(np.mean(np.abs(np.asarray(signed)+oracle*1000)))
  errors={f:{g:circular_error(s,oracle,d["period_seconds"])*1000 for g,s in a.items()} for f,a in d["peak_locations_seconds"].items()}
  best=min((v,f,g,d["peak_locations_seconds"][f][g]) for f,a in errors.items() for g,v in a.items())
  row={"track":t["track"],"frozen_mae_ms":frozen_mae,"oracle_shift_ms":oracle*1000,"oracle_shifted_mae_ms":shifted,"peak_shifts_ms":{f:{g:v*1000 for g,v in a.items()} for f,a in d["peak_locations_seconds"].items()},"peak_errors_ms":errors,"best_diagnostic":{"error_ms":best[0],"feature":best[1],"aggregation":best[2],"shift_ms":best[3]*1000}}
  rows.append(row)
  for f,a in errors.items():
   for g,e in a.items():controls.setdefault((f,g),[]).append((e,row, d["peak_locations_seconds"][f][g]*1000))
 summary=[]
 for (f,g),vals in controls.items():
  es=np.array([x[0] for x in vals]);im=sum(x[0]<abs(x[1]["oracle_shift_ms"])-1e-6 for x in vals);wo=sum(x[0]>abs(x[1]["oracle_shift_ms"])+1e-6 for x in vals);v=next(x[0] for x in vals if x[1]["track"]=="voodoo_man__movement_recordings_")
  summary.append({"feature":f,"aggregation":g,"median_shift_error_ms":float(np.median(es)),"p90_ms":float(np.percentile(es,90)),"worst_ms":float(np.max(es)),"improves_n":im,"worsens_n":wo,"voodoo_error_ms":v})
 summary.sort(key=lambda x:(x["median_shift_error_ms"],x["p90_ms"]))
 final_bad=verify(m)
 result={"freeze_verified_before":True,"freeze_modified_after":len(final_bad),"tracks":rows,"feature_controls":summary,"classification":"B - signal promising but not sufficiently robust"};(OUT/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
 print(json.dumps({"tracks":len(rows),"best_controls":summary[:8]},indent=2))
 print("freeze_after",len(final_bad))
if __name__=="__main__":main()
