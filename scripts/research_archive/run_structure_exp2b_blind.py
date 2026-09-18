"""Blind broad-peak localization over frozen Structure Experiment 2 candidates."""
from __future__ import annotations
import hashlib,json
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2];SRC=ROOT/"output/structure_exp2";OUT=ROOT/"output/structure_exp2b";BLIND=OUT/"blind";MARKER="STRUCTURE EXP2B LOCALIZERS FROZEN BEFORE PSSI"
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def verify():
 p=SRC/"freeze_manifest.json";m=json.loads(p.read_text(encoding="utf-8"));bad=[x["path"] for x in m["files"] if sha(ROOT/x["path"])!=x["sha256"]]
 if bad:raise RuntimeError(f"Structure Experiment 2 freeze mismatch: {bad}")
 return sha(p)
def round_half_up(x):return int(np.floor(float(x)+.5))
def plateau(curve,peak,prominence):
 threshold=float(curve[peak]-.5*prominence);left=right=int(peak)
 while left>0 and curve[left-1]>=threshold:left-=1
 while right+1<len(curve) and curve[right+1]>=threshold:right+=1
 center=round_half_up((left+right)/2);weights=np.asarray(curve[left:right+1],dtype=float);indices=np.arange(left,right+1);centroid=round_half_up(np.sum(indices*weights)/np.sum(weights)) if np.sum(weights)>0 else center
 return {"left_beat":left,"right_beat":right,"threshold":threshold,"width_beats":right-left+1,"CURRENT_MAX":int(peak),"PLATEAU_CENTER":center,"NOVELTY_CENTROID":centroid}
def item(loc,beats,salience,prominence):return {"beat_index":int(loc),"timestamp":float(beats[loc]),"salience":float(salience),"source_prominence":float(prominence)}
def main():
 if OUT.exists():raise RuntimeError(f"refusing to overwrite {OUT}")
 source_sha=verify();BLIND.mkdir(parents=True);source=json.loads((SRC/"blind/summary.json").read_text(encoding="utf-8"));files=[];reports=[]
 snap=OUT/"method_snapshot.md";snap.write_text(f"""# Structure Experiment 2B — frozen broad-peak localization

**{MARKER}.**

- Input: frozen COMBINED_V2 novelty and candidates only; Structure Experiment 2 manifest SHA256 `{source_sha}`.
- Plateau for each existing peak: maximal contiguous integer-beat region containing the peak where novelty >= peak height − 0.5 × its frozen prominence (half-prominence region).
- CURRENT_MAX: unchanged frozen peak beat.
- PLATEAU_CENTER: nearest integer beat to the arithmetic midpoint of plateau bounds; exact .5 rounds right/up.
- NOVELTY_CENTROID: nearest integer beat to the raw-novelty weighted center of mass over the plateau; exact .5 rounds right/up.
- Count and identity of candidate regions are invariant. Each localized beat must remain inside its own plateau.
- No feature/novelty recomputation, PSSI/PQTZ, threshold search, weight change, peak-detector change, Beat1, or production input.
""",encoding="utf-8");files.append(snap)
 for meta in source["tracks"]:
  name=meta["track"];d=json.loads((SRC/"blind"/name/"prediction.json").read_text(encoding="utf-8"));curve=np.asarray(d["systems"]["COMBINED_V2"]["curve"]);beats=np.asarray(d["beat_times"]);old=d["systems"]["COMBINED_V2"]["candidates"]["items"];regions=[];systems={k:[] for k in ("CURRENT_MAX","PLATEAU_CENTER","NOVELTY_CENTROID")}
  for rid,x in enumerate(old):
   r=plateau(curve,int(x["beat_index"]),float(x["prominence"]));r["region_id"]=rid;r["source_salience"]=float(x["salience"]);r["source_prominence"]=float(x["prominence"]);regions.append(r)
   for k in systems:systems[k].append({"region_id":rid,**item(r[k],beats,x["salience"],x["prominence"])})
  n=len(old)
  if any(len(v)!=n for v in systems.values()) or any(not r["left_beat"]<=r[k]<=r["right_beat"] for r in regions for k in systems):raise RuntimeError(f"localization invariant failed: {name}")
  report={"track":name,"audio_sha256":d["audio_sha256"],"beat_times":beats.tolist(),"source_candidate_count":n,"plateau_regions":regions,"systems":systems,"reference_data_read":False};td=BLIND/name;td.mkdir();p=td/"localizations.json";p.write_text(json.dumps(report,indent=2),encoding="utf-8");files.append(p);reports.append({k:report[k] for k in ("track","audio_sha256","source_candidate_count","plateau_regions","systems")});print(name,flush=True)
 summary=BLIND/"summary.json";summary.write_text(json.dumps({"status":MARKER,"tracks":reports},indent=2),encoding="utf-8");files.append(summary)
 manifest={"status":MARKER,"timestamp":datetime.now(timezone.utc).isoformat(),"structure_exp2_manifest_sha256":source_sha,"script_sha256":sha(Path(__file__)),"parameters":{"plateau_level":"peak_height - 0.5 * frozen_prominence","rounding":"nearest integer; half up/right"},"files":[{"path":str(p.relative_to(ROOT)),"sha256":sha(p),"size":p.stat().st_size} for p in files]};(OUT/"freeze_manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8");print(json.dumps({"tracks":len(reports),"files":len(files),"regions":sum(x["source_candidate_count"] for x in reports)}))
if __name__=="__main__":main()
