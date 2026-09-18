"""Blind confidence diagnostics for conditional anchor correction; never reads PQTZ."""
from __future__ import annotations
import hashlib,json,sys
from datetime import datetime,timezone
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np
from scipy.signal import find_peaks,peak_widths
ROOT_HINT=Path(__file__).resolve().parents[2]
if str(ROOT_HINT) not in sys.path:sys.path.insert(0,str(ROOT_HINT))
from scripts.research_archive.extract_anchor_refinement_blind import ROOT,OUT as SOURCE_OUT,FEATURES,envelopes,beats_from,robust_scale

OUT=ROOT/"output/conditional_anchor_study";BLIND=OUT/"blind";SOURCE=SOURCE_OUT/"blind_features";TOL=.035;BLOCK=30.
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""):h.update(b)
 return h.hexdigest()
def cd(a,b,p):return abs((a-b+p/2)%p-p/2)
def medoid(xs,p):return float(min(xs,key=lambda x:sum(cd(x,y,p) for y in xs)))
def shape(shifts,curve):
 z=robust_scale(np.asarray(curve));peaks,_=find_peaks(z)
 if not len(peaks):peaks=np.array([int(np.argmax(z))])
 order=peaks[np.argsort(z[peaks])[::-1]];top=int(order[0]);second=float(z[order[1]]) if len(order)>1 else float(np.median(z));prom=float(z[top]-second)
 widths=peak_widths(z,[top],rel_height=.5)[0] if 0<top<len(z)-1 else np.array([0.])
 competitive=int(np.sum(z[peaks]>=z[top]-.5));dist=float(cd(shifts[order[0]],shifts[order[1]],shifts[-1]-shifts[0])) if len(order)>1 else None
 return {"peak_prominence_z":prom,"half_height_width_ms":float(widths[0]*(shifts[1]-shifts[0])*1000),"competitive_peaks":competitive,"top_two_distance_ms":None if dist is None else dist*1000}
def main():
 if OUT.exists():raise RuntimeError(f"refusing to overwrite {OUT}")
 BLIND.mkdir(parents=True);idx=json.loads((SOURCE/"index.json").read_text(encoding="utf-8"));files=[];reports=[]
 for t in idx["tracks"]:
  src=SOURCE/t["track"]/"features.json";d=json.loads(src.read_text(encoding="utf-8"));p=d["period_seconds"];sh=np.asarray(d["shift_grid_seconds"]);curves={f:np.asarray(d["features"][f]["blockwise_median"]) for f in FEATURES};peaks={f:d["peak_locations_seconds"][f]["blockwise_median"] for f in FEATURES};alt=medoid(list(peaks.values()),p)
  agreement=sum(cd(v,alt,p)<=TOL for v in peaks.values())/len(peaks);pair=np.array([cd(a,b,p) for i,a in enumerate(peaks.values()) for b in list(peaks.values())[i+1:]])
  evid={}
  for f,c in curves.items():
   z=robust_scale(c);fi=int(np.argmin(abs(sh)));ai=int(np.argmin(abs(sh-alt)));positive=z-z.min()+1e-6;evid[f]={"frozen_z":float(z[fi]),"alternative_z":float(z[ai]),"difference_z":float(z[ai]-z[fi]),"positive_ratio":float(positive[ai]/positive[fi]),**shape(sh,c)}
  audio=ROOT/t["audio_path"];lattice=beats_from(ROOT/t["lattice_path"]);_,ft,env=envelopes(audio);valid=lattice[(lattice>p)&(lattice<ft[-1]-p)];block_peaks={f:[] for f in ("low_frequency_onset","low_frequency_derivative","broadband_onset","percussive_onset")}
  for bi in range(int(ft[-1]//BLOCK)+1):
   bb=valid[(valid>=bi*BLOCK)&(valid<(bi+1)*BLOCK)]
   if len(bb)<12:continue
   for f in block_peaks:
    vals=[]
    for s in sh:vals.append(float(np.median(np.interp(bb+s,ft,env[f]))))
    block_peaks[f].append(float(sh[int(np.argmax(vals))]))
  flat=[x for a in block_peaks.values() for x in a];block_alt_fraction=float(np.mean([cd(x,alt,p)<=TOL for x in flat])) if flat else 0.;block_disp=float(np.median([cd(x,alt,p) for x in flat])) if flat else None
  report={"track":t["track"],"audio_sha256":t["audio_sha256"],"source_features_sha256":sha(src),"period_seconds":p,"alternative_shift_ms":alt*1000,"candidate_peaks_ms":{f:v*1000 for f,v in peaks.items()},"distances_from_frozen_ms":{f:cd(v,0,p)*1000 for f,v in peaks.items()},"signal_consensus":{"fraction_within_35ms":agreement,"median_pairwise_distance_ms":float(np.median(pair)*1000),"max_pairwise_distance_ms":float(np.max(pair)*1000)},"evidence":evid,"multimodality":{"mean_competitive_peaks":float(np.mean([e["competitive_peaks"] for e in evid.values()])),"max_competitive_peaks":max(e["competitive_peaks"] for e in evid.values())},"blocks":{"seconds":BLOCK,"peaks_ms":{f:[v*1000 for v in a] for f,a in block_peaks.items()},"candidate_fraction_within_35ms":block_alt_fraction,"median_distance_to_alternative_ms":None if block_disp is None else block_disp*1000,"observations":len(flat)},"reference_data_read":False}
  td=BLIND/t["track"];td.mkdir();jf=td/"confidence.json";jf.write_text(json.dumps(report,indent=2),encoding="utf-8");files.append(jf)
  fig,ax=plt.subplots(figsize=(11,5))
  for f,c in curves.items():ax.plot(sh*1000,robust_scale(c),label=f,lw=.8)
  ax.axvline(0,color="k",ls="--",label="frozen");ax.axvline(alt*1000,color="r",ls=":",label="blind medoid");ax.legend(fontsize=6,ncol=2);ax.set_xlabel("shift ms");fig.tight_layout();pf=td/"confidence_curves.png";fig.savefig(pf,dpi=140);plt.close(fig);files.append(pf);reports.append(report);print(t["track"],flush=True)
 summary=BLIND/"summary.json";summary.write_text(json.dumps({"status":"CONDITIONAL ANCHOR FEATURES FROZEN","tracks":reports,"definitions":{"candidate":"circular medoid of eight blockwise-median feature peaks","signal_tolerance_ms":35,"block_seconds":30,"no_threshold_optimization":True},"reference_data_read":False},indent=2),encoding="utf-8");files.append(summary)
 script=Path(__file__).resolve();source_manifest=SOURCE_OUT/"freeze_manifest.json";manifest={"status":"CONDITIONAL ANCHOR FEATURES FROZEN","timestamp":datetime.now(timezone.utc).isoformat(),"script_sha256":sha(script),"source_freeze_manifest_sha256":sha(source_manifest),"files":[{"path":str(f.relative_to(ROOT)),"sha256":sha(f),"size":f.stat().st_size} for f in files]}
 (OUT/"freeze_manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8");print(json.dumps({"tracks":len(reports),"files":len(files)}))
if __name__=="__main__":main()
