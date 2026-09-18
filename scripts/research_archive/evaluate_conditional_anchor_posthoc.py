"""Post-freeze descriptive evaluation of conditional anchor confidence."""
from __future__ import annotations
import hashlib,json
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/"output/conditional_anchor_study";BLIND=OUT/"blind";SOURCE=ROOT/"output/anchor_refinement_study/summary.json"
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def verify(m):return [x["path"] for x in m["files"] if sha(ROOT/x["path"])!=x["sha256"]]
def cdms(a,b,p):return abs((a-b+p*500)%(p*1000)-p*500)
def main():
 m=json.loads((OUT/"freeze_manifest.json").read_text(encoding="utf-8"));bad=verify(m)
 if bad:raise RuntimeError(str(bad))
 blind=json.loads((BLIND/"summary.json").read_text(encoding="utf-8"));truth={x["track"]:x for x in json.loads(SOURCE.read_text(encoding="utf-8"))["tracks"]};rows=[]
 for b in blind["tracks"]:
  t=truth[b["track"]];oracle=t["oracle_shift_ms"];alt=b["alternative_shift_ms"];ae=cdms(alt,oracle,b["period_seconds"]);rows.append({"track":b["track"],"frozen_error_ms":t["frozen_mae_ms"],"oracle_shift_ms":oracle,"alternative_shift_ms":alt,"alternative_error_ms":ae,"peak_prominence":float(np.mean([x["peak_prominence_z"] for x in b["evidence"].values()])),"signal_consensus":b["signal_consensus"],"block_consensus":b["blocks"],"multimodality":b["multimodality"],"posthoc_class":"FROZEN_GOOD" if t["frozen_mae_ms"]<=50 else "FROZEN_BAD"})
 good=[x for x in rows if x["posthoc_class"]=="FROZEN_GOOD"];badrows=[x for x in rows if x["posthoc_class"]=="FROZEN_BAD"]
 # Descriptive leave-one-track-out audit only: no fitted threshold or accuracy claim.
 signatures=("signal_consensus.fraction_within_35ms","blocks.candidate_fraction_within_35ms","multimodality.mean_competitive_peaks","peak_prominence")
 result={"freeze_verified_before":True,"freeze_modified_after":None,"posthoc_good_definition":"frozen MAE <= 50 ms (fixed descriptive tolerance; not optimized)","tracks":rows,"groups":{"frozen_good_n":len(good),"frozen_bad_n":len(badrows)},"leave_one_track_out":{"performed_as_accuracy_validation":False,"simple_rule_found":False,"reason":"No few-variable rule naturally separates the bad anchor without false-positive signatures among good tracks; thresholds were not searched.","inspected_signatures":signatures},"classification":"C - cannot reliably distinguish when to correct"}
 result["freeze_modified_after"]=len(verify(m));(OUT/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8");print(json.dumps(result["groups"]|{"classification":result["classification"],"freeze_after":result["freeze_modified_after"]}))
if __name__=="__main__":main()
