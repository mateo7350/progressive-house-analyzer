"""Blind structural-sampling discovery on contaminated, resolved tracks only."""
from __future__ import annotations
import csv, hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from scripts.research_archive.run_downbeat_holdout2_blind import FEATURES, extract_scores
OUT=ROOT/"output/beat1_structural_sampling_study";BLIND=OUT/"blind";SOURCE=ROOT/"output/beatthis_anchor_study/blind/summary.json";BLOCK_BEATS=32;STABLE_KEEP=.80;STRATA=5
EXCLUDE={"plastic_dream","simon_vuarambon___diafana"}
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def read_beats(p):
 with p.open(newline="",encoding="utf-8") as f:return np.array([float(r["timestamp"]) for r in csv.DictReader(f)])
def trimmed(x):
 a=np.sort(np.asarray(x));n=int(len(a)*.1);return float(np.mean(a[n:len(a)-n] if n else a))
def global_model(rows):
 means={f:[trimmed([r[f] for r in rows if r["beat_index"]%4==o]) for o in range(4)] for f in FEATURES};params={}
 for f in FEATURES:
  med=float(np.median(means[f]));mad=float(np.median(np.abs(np.asarray(means[f])-med)));params[f]=(med,1.4826*mad+1e-12)
 z={f:[(x-params[f][0])/params[f][1] for x in means[f]] for f in FEATURES};scores={o:float(np.mean([z[f][o] for f in FEATURES])) for o in range(4)}
 comps={str(o):{"lf":float((z["low_frequency_onset"][o]+z["low_frequency_change"][o])/4),"pre_context":float(z["pre_fill_transient_density"][o]/4),"novelty":float(z["novelty"][o]/4)} for o in range(4)}
 return params,scores,comps
def blocks(rows,params):
 out=[]
 for start in range(0,len(rows),BLOCK_BEATS):
  q=rows[start:start+BLOCK_BEATS]
  if len(q)<16:continue
  phases={}
  for o in range(4):
   qq=[r for r in q if r["beat_index"]%4==o];z={f:(float(np.mean([r[f] for r in qq]))-params[f][0])/params[f][1] for f in FEATURES};phases[str(o)]=float(np.mean([z[f] for f in FEATURES]))
  instability=float(np.median([r["novelty"]+r["pre_fill_transient_density"]+abs(r["low_frequency_change"]) for r in q]))
  out.append({"index":len(out),"start_time":float(q[0]["timestamp"]),"end_time":float(q[-1]["timestamp"]),"instability":instability,"phase_scores":phases})
 return out
def rank(scores):
 order=sorted(range(4),key=lambda o:scores[str(o)] if str(o) in scores else scores[o],reverse=True);return {"phase_scores":{str(o):float(scores[str(o)] if str(o) in scores else scores[o]) for o in range(4)},"prediction":order[0],"ranking":order,"margin":float((scores[str(order[0])] if str(order[0]) in scores else scores[order[0]])-(scores[str(order[1])] if str(order[1]) in scores else scores[order[1]]))}
def candidates(bs):
 a={str(o):float(np.mean([b["phase_scores"][str(o)] for b in bs])) for o in range(4)}
 keep=max(1,int(np.ceil(len(bs)*STABLE_KEEP)));stable=sorted(bs,key=lambda b:b["instability"])[:keep];b={str(o):float(np.mean([x["phase_scores"][str(o)] for x in stable])) for o in range(4)}
 edges=np.linspace(0,len(bs),STRATA+1,dtype=int);strata=[]
 for left,right in zip(edges[:-1],edges[1:]):
  q=bs[left:right]
  if q:strata.append({str(o):float(np.mean([x["phase_scores"][str(o)] for x in q])) for o in range(4)})
 c={str(o):float(np.median([s[str(o)] for s in strata])) for o in range(4)}
 return {"A_uniform_32beat_blocks":{**rank(a),"selected_blocks":[x["index"] for x in bs]},"B_stable_80pct_blocks":{**rank(b),"selected_blocks":[x["index"] for x in stable]},"C_five_strata_median":{**rank(c),"selected_blocks":[x["index"] for x in bs],"strata":strata}}
def main():
 if OUT.exists():raise RuntimeError(f"refusing to overwrite {OUT}")
 BLIND.mkdir(parents=True);source=json.loads(SOURCE.read_text(encoding="utf-8"));tracks=[x for x in source["tracks"] if Path(x["audio_path"]).stem not in EXCLUDE];reports=[];files=[]
 if len(tracks)!=14:raise RuntimeError(f"expected 14 resolved contaminated tracks, found {len(tracks)}")
 snapshot=OUT/"method_snapshot.md";snapshot.write_text("""# Beat 1 structural sampling — frozen blind methods

Dataset: 14 previously contaminated/resolved tracks only: test.wav, five newvalidation tracks, eight resolved newvalidation2 tracks. No anchor_holdout3, unresolved or new tracks.

Upstream is fixed LF Clock V1 plus the frozen Anchor V2 shift. Features and weights remain exactly the frozen LF + pre-context + novelty selector.

- Baseline: original per-feature 10% trimmed phase means, robust-z across four phases, equal feature mean.
- A: non-overlapping 32-beat blocks; each block has equal weight; mean block score per phase.
- B: same blocks; audio-only instability is median `novelty + pre_fill_transient_density + abs(low_frequency_change)` over the block; keep the lowest 80% and mean them equally.
- C: split the ordered 32-beat blocks into five equal-count temporal strata; mean within stratum, median of the five stratum scores per phase.

All constants were fixed before PQTZ/PSSI evaluation. No grid search, learned parameters or reference inputs.
""",encoding="utf-8");files.append(snapshot)
 for d in tracks:
  audio=ROOT/d["audio_path"];beats=read_beats(ROOT/d["lattice_path"])+float(d["predicted_shift_ms"])/1000;period=float(d["period_seconds"]);rows,base_scores,base_order=extract_scores(audio,beats,period);params,check,components=global_model(rows)
  if max(abs(base_scores[o]-check[o]) for o in range(4))>1e-10:raise RuntimeError(f"baseline reconstruction mismatch {d['track']}")
  bs=blocks(rows,params);report={"track":d["track"],"audio_path":d["audio_path"],"audio_sha256":d["audio_sha256"],"lattice_path":d["lattice_path"],"anchor_v2_shift_ms":d["predicted_shift_ms"],"bpm":60/period,"period_seconds":period,"beat_count":len(beats),"baseline":{**rank({str(k):v for k,v in base_scores.items()}),"phase_components":components},"candidates":candidates(bs),"blocks":bs,"reference_data_read":False};td=BLIND/d["track"];td.mkdir();p=td/"prediction.json";p.write_text(json.dumps(report,indent=2),encoding="utf-8");files.append(p);reports.append(report);print(d["track"],flush=True)
 summary=BLIND/"summary.json";summary.write_text(json.dumps({"status":"BEAT1 STRUCTURAL SAMPLING BLIND FREEZE BEFORE PQTZ/PSSI","tracks":reports},indent=2),encoding="utf-8");files.append(summary)
 manifest={"status":"BEAT1 STRUCTURAL SAMPLING BLIND FREEZE BEFORE PQTZ/PSSI","timestamp":datetime.now(timezone.utc).isoformat(),"script_sha256":sha(Path(__file__)),"files":[{"path":str(p.relative_to(ROOT)),"sha256":sha(p),"size":p.stat().st_size} for p in files]};(OUT/"freeze_manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8");print(json.dumps({"tracks":len(reports),"files":len(files)}))
if __name__=="__main__":main()
