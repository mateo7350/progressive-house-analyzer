"""Post-freeze PQTZ evaluation of Beat This anchor phase predictions."""
from __future__ import annotations
import csv,hashlib,json,sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from scripts.research_archive.benchmark_stable_lattice import load_pqtz
OUT=ROOT/"output/beatthis_anchor_study";BLIND=OUT/"blind"
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def verify(m):return [x["path"] for x in m["files"] if sha(ROOT/x["path"])!=x["sha256"]]
def beats(p):
 with p.open(newline="",encoding="utf-8") as f:return np.array([float(r["timestamp"]) for r in csv.DictReader(f)])
def ref(name):
 if name=="Escape Velocity":return ROOT/"reference/rekordbox/ANLZ0000.DAT"
 p=ROOT/"reference/rekordbox/newvalidation"/name/"ANLZ0000.DAT";return p if p.exists() else ROOT/"reference/rekordbox/newvalidation2"/name/"ANLZ0000.DAT"
def errors(grid,rb,p):
 r=np.array([x["timestamp"] for x in rb]);e=[]
 for x in grid:
  j=int(np.argmin(abs(r-x)))
  if abs(r[j]-x)<p*.45:e.append((x-r[j])*1000)
 return np.asarray(e)
def main():
 m=json.loads((OUT/"freeze_manifest.json").read_text(encoding="utf-8"));bad=verify(m)
 if bad:raise RuntimeError(str(bad))
 blind=json.loads((BLIND/"summary.json").read_text(encoding="utf-8"));rows=[]
 for d in blind["tracks"]:
  b=beats(ROOT/d["lattice_path"]);p=d["period_seconds"];rb=load_pqtz(ref(d["track"]));e=errors(b,rb,p);oracle=-float(np.median(e));shift=d["predicted_shift_ms"];ce=errors(b+shift/1000,rb,p);fm=float(np.mean(abs(e)));cm=float(np.mean(abs(ce)));pm=d["peak_metrics"]["blockwise_robust"]
  rows.append({"track":d["track"],"frozen_mae_ms":fm,"oracle_shift_ms":oracle,"beatthis_shift_ms":shift,"shift_error_ms":abs((shift-oracle+p*500)%(p*1000)-p*500),"diagnostic_corrected_mae_ms":cm,"outcome":"IMPROVES" if cm<fm-1e-6 else "WORSENS" if cm>fm+1e-6 else "UNCHANGED","peak_prominence":pm["prominence"],"second_peak_shift_ms":pm["second_peak_shift_ms"],"peak_ratio":pm["best_second_ratio"],"peak_width_ms":pm["half_height_width_ms"],"competitive_peaks":pm["competitive_peaks"],"block_consistency_percent":d["blocks"]["support_global_within_40ms_percent"],"block_dispersion_ms":d["blocks"]["circular_dispersion_ms"],"block_stable":d["blocks"]["stable"]})
 f=np.array([x["frozen_mae_ms"] for x in rows]);c=np.array([x["diagnostic_corrected_mae_ms"] for x in rows]);under=[x for x in rows if x["frozen_mae_ms"]<10];agg={"tracks":len(rows),"median_frozen_mae_ms":float(np.median(f)),"median_corrected_mae_ms":float(np.median(c)),"corrected_p90_ms":float(np.percentile(c,90)),"corrected_worst_ms":float(np.max(c)),"improves_n":sum(x["outcome"]=="IMPROVES" for x in rows),"worsens_n":sum(x["outcome"]=="WORSENS" for x in rows),"under_10ms":{"n":len(under),"improves_n":sum(x["outcome"]=="IMPROVES" for x in under),"worsens_n":sum(x["outcome"]=="WORSENS" for x in under),"results":under}}
 result={"freeze_verified_before":True,"freeze_modified_after":len(verify(m)),"tracks":rows,"aggregate":agg,"classification":"B - improves Voodoo and most tracks but materially degrades some already-good anchors"};(OUT/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8");print(json.dumps(agg,indent=2))
if __name__=="__main__":main()
