"""Read-only failure autopsy over frozen holdout2 predictions."""
from __future__ import annotations
import csv, hashlib, json, sys
from pathlib import Path
import librosa, matplotlib.pyplot as plt, numpy as np, soundfile as sf
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from scripts.research_archive.benchmark_stable_lattice import load_pqtz
from scripts.research_archive.run_downbeat_holdout2_blind import FEATURES, extract_scores
from scripts.rekordbox_readers.study_pssi import parse_pssi
from src.beatgrid_validation import match_beat_grids, summarize_matches
BASE=ROOT/"output/downbeat_holdout2";BLIND=BASE/"blind";REF=ROOT/"reference/rekordbox/newvalidation2";OUT=BASE/"failure_autopsy";AUDIO=ROOT/"audio/newvalidation2"
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""):h.update(b)
 return h.hexdigest()
def verify(m):return [x["relative_path"] for x in m["files"] if sha(ROOT/x["relative_path"])!=x["sha256"]]
def trimmed(x):
 a=np.sort(np.asarray(x));n=int(len(a)*.1);return float(np.mean(a[n:len(a)-n] if n else a))
def read_beats(stem):
 with (BLIND/stem/"beats.csv").open(newline="",encoding="utf-8") as f:return np.array([float(r["timestamp"]) for r in csv.DictReader(f)])
def decomposition(rows):
 means={};zs={}
 for feature in FEATURES:
  means[feature]=[trimmed([r[feature] for r in rows if r["beat_index"]%4==o]) for o in range(4)];med=np.median(means[feature]);mad=np.median(np.abs(np.asarray(means[feature])-med));zs[feature]=[(v-med)/(1.4826*mad+1e-12) for v in means[feature]]
 scores={o:float(np.mean([zs[f][o] for f in FEATURES])) for o in range(4)};components={o:{"low_frequency":float((zs["low_frequency_onset"][o]+zs["low_frequency_change"][o])/4),"pre_context":float(zs["pre_fill_transient_density"][o]/4),"novelty":float(zs["novelty"][o]/4)} for o in range(4)}
 temporal=[]
 params={}
 for f in FEATURES:
  med=np.median(means[f]);mad=np.median(np.abs(np.asarray(means[f])-med));params[f]=(med,1.4826*mad+1e-12)
 for r in rows:
  c={f:(r[f]-params[f][0])/params[f][1]/4 for f in FEATURES};temporal.append({"beat_index":r["beat_index"],"timestamp":r["timestamp"],"offset":r["beat_index"]%4,"low_frequency":c["low_frequency_onset"]+c["low_frequency_change"],"pre_context":c["pre_fill_transient_density"],"novelty":c["novelty"],"combined":sum(c.values())})
 return means,zs,scores,components,temporal
def clock_metrics(beats,rb):
 grid=[{"beat_index":i,"beat_time":float(t),"beat_in_bar":1} for i,t in enumerate(beats)];matches,uo,ur=match_beat_grids(grid,rb);signed=np.array([m["difference_ms"] for m in matches]);shift=-float(np.median(signed));corrected=signed+shift;required=[(m["our_beat_index"]-(m["rekordbox_beat_in_bar"]-1))%4 for m in matches];oracle=max(range(4),key=lambda o:required.count(o));x=np.array([m["rekordbox_timestamp"] for m in matches]);slope=float(np.polyfit(x,signed,1)[0]) if len(x)>1 else 0.;lags=np.linspace(-250,250,5001);corr=np.array([np.mean(np.exp(-.5*((signed+lag)/10.)**2)) for lag in lags]);return {"matches":matches,"oracle_offset":oracle,"missing":len(ur),"extra":len(uo),"timing":summarize_matches(matches),"signed_start_ms":float(np.mean(signed[:max(1,len(signed)//10)])),"signed_middle_ms":float(np.mean(signed[len(signed)*45//100:len(signed)*55//100])),"signed_end_ms":float(np.mean(signed[-max(1,len(signed)//10):])),"signed_median_ms":float(np.median(signed)),"signed_std_ms":float(np.std(signed)),"error_slope_ms_per_second":slope,"oracle_constant_shift_ms":shift,"shifted_mae_ms":float(np.mean(np.abs(corrected))),"shifted_median_ms":float(np.median(corrected)),"alignment_kernel_best_shift_ms":float(lags[int(np.argmax(corr))]),"alignment_kernel_peak":float(np.max(corr)),"phase_changes":sum(a!=b for a,b in zip(required,required[1:]))}
def pssi_metrics(stem,temporal,oracle,predicted,rb):
 pssi=parse_pssi(REF/stem/"ANLZ0000.EXT");starts=[rb[e["start_beat"]-1]["timestamp"] for e in pssi["entries"] if 1<=e["start_beat"]<=len(rb)];fills=[e for e in pssi["entries"] if e["fill_flag"]];by={o:[r for r in temporal if r["offset"]==o] for o in range(4)}
 def near(rows,t):return min(rows,key=lambda r:abs(r["timestamp"]-t))["combined"]
 ob=np.array([near(by[oracle],t) for t in starts]);pb=np.array([near(by[predicted],t) for t in starts]);return {"phrase_count":len(starts),"fill_count":len(fills),"oracle_boundary_mean":float(np.mean(ob)),"predicted_boundary_mean":float(np.mean(pb)),"oracle_all_candidate_mean":float(np.mean([r["combined"] for r in by[oracle]])),"predicted_all_candidate_mean":float(np.mean([r["combined"] for r in by[predicted]])),"oracle_boundary_minus_neutral":float(np.mean(ob)-np.mean([r["combined"] for r in by[oracle]])),"predicted_boundary_minus_neutral":float(np.mean(pb)-np.mean([r["combined"] for r in by[predicted]])),"pssi_starts":starts}
def temporal_metrics(temporal,oracle,predicted,duration):
 result={}
 for label,o in (("oracle",oracle),("predicted",predicted)):
  a=[r for r in temporal if r["offset"]==o];vals=np.array([r["combined"] for r in a]);zones=[]
  for z in range(10):
   q=[r["combined"] for r in a if duration*z/10<=r["timestamp"]<duration*(z+1)/10];zones.append(float(np.mean(q)) if q else None)
  top=max(1,len(vals)//10);result[label]={"mean":float(np.mean(vals)),"median":float(np.median(vals)),"std":float(np.std(vals)),"p90":float(np.percentile(vals,90)),"top10_fraction_of_positive_evidence":float(np.sum(np.sort(np.maximum(vals,0))[-top:])/max(np.sum(np.maximum(vals,0)),1e-12)),"decile_means":zones}
 return result
def plots(stem,audio,beats,clock,components,temporal,pssi,predicted,oracle):
 td=OUT/stem;td.mkdir(parents=True,exist_ok=True);m=clock["matches"];plt.figure(figsize=(10,3));plt.plot([x["rekordbox_timestamp"] for x in m],[x["difference_ms"] for x in m],lw=.8);plt.axhline(clock["signed_median_ms"],color="r",ls="--");plt.xlabel("time (s)");plt.ylabel("frozen - PQTZ (ms)");plt.tight_layout();plt.savefig(td/"timing_error.png",dpi=150);plt.close()
 labels=range(4);plt.figure(figsize=(9,4));bottom=np.zeros(4)
 for k,c in (("low_frequency","tab:blue"),("pre_context","tab:orange"),("novelty","tab:green")):
  v=np.array([components[o][k] for o in labels]);plt.bar(labels,v,bottom=bottom,label=k,color=c);bottom+=v
 plt.axvline(oracle,color="black",ls="--",label="oracle");plt.xticks(labels);plt.legend();plt.tight_layout();plt.savefig(td/"phase_contributions.png",dpi=150);plt.close()
 plt.figure(figsize=(11,4))
 for label,o,c in (("oracle",oracle,"tab:green"),("predicted",predicted,"tab:red")):
  a=[r for r in temporal if r["offset"]==o];plt.plot([r["timestamp"] for r in a],[r["combined"] for r in a],lw=.7,alpha=.8,label=label,color=c)
 for t in pssi["pssi_starts"]:plt.axvline(t,color="black",alpha=.08,lw=.6)
 plt.legend();plt.xlabel("time (s)");plt.ylabel("combined frozen-rule evidence");plt.tight_layout();plt.savefig(td/"combined_evidence_over_time.png",dpi=150);plt.close()
 y,sr=sf.read(audio,dtype="float32",always_2d=False);y=np.mean(y,axis=1) if y.ndim==2 else y
 if sr!=22050:y=librosa.resample(y,orig_sr=sr,target_sr=22050);sr=22050
 mag=np.abs(librosa.stft(y,n_fft=2048,hop_length=256));freq=librosa.fft_frequencies(sr=sr,n_fft=2048);log=np.log1p(mag);flux=np.maximum(np.diff(log,axis=1,prepend=log[:,:1]),0);lo=np.mean(flux[(freq>=30)&(freq<=180)],axis=0);broad=np.mean(flux[(freq>=30)&(freq<=16000)],axis=0);ft=librosa.frames_to_time(np.arange(len(lo)),sr=sr,hop_length=256);duration=len(y)/sr;centers=[duration*.08,duration*.30,duration*.55,duration*.88];fig,axs=plt.subplots(4,1,figsize=(11,8))
 for ax,center in zip(axs,centers):
  mask=(ft>=center-4)&(ft<=center+4);ax.plot(ft[mask],lo[mask]/max(np.percentile(lo,99),1e-12),label="low",lw=.8);ax.plot(ft[mask],broad[mask]/max(np.percentile(broad,99),1e-12),label="broad",lw=.6,alpha=.7)
  for t in beats[(beats>=center-4)&(beats<=center+4)]:ax.axvline(t,color="k",alpha=.18,lw=.5)
 axs[0].legend();fig.tight_layout();fig.savefig(td/"onset_lattice_segments.png",dpi=150);plt.close(fig)
def main():
 manifest=json.loads((BASE/"freeze_manifest.json").read_text(encoding="utf-8"));bad=verify(manifest)
 if bad:raise RuntimeError(f"freeze mismatch: {bad}")
 benchmark=json.loads((BASE/"summary.json").read_text(encoding="utf-8"));resolved=[x for x in benchmark["tracks"] if x["status"]=="resolved"];OUT.mkdir(parents=True,exist_ok=True);reports=[]
 for b in resolved:
  stem=Path(b["track"]).stem;audio=AUDIO/b["track"];beats=read_beats(stem);pred=json.loads((BLIND/stem/"prediction.json").read_text(encoding="utf-8"));rb=load_pqtz(REF/stem/"ANLZ0000.DAT");clock=clock_metrics(beats,rb);rows,_,_=extract_scores(audio,beats,pred["period_seconds"]);means,zs,scores,components,temporal=decomposition(rows);pssi=pssi_metrics(stem,temporal,clock["oracle_offset"],pred["predicted_offset"],rb);tm=temporal_metrics(temporal,clock["oracle_offset"],pred["predicted_offset"],pred["duration_seconds"]);report={"track":b["track"],"correct":b["correct"],"predicted_offset":pred["predicted_offset"],"oracle_offset":clock["oracle_offset"],"frozen_scores":pred["scores"],"reconstructed_scores":scores,"feature_phase_trimmed_means":means,"feature_phase_robust_z":zs,"phase_components":components,"clock":{k:v for k,v in clock.items() if k!="matches"},"temporal_evidence":tm,"pssi":pssi}
  if stem=="voodoo_man__movement_recordings_":
   shifted=beats+clock["oracle_constant_shift_ms"]/1000;arows,ascores,arank=extract_scores(audio,shifted,pred["period_seconds"]);report["oracle_shift_counterfactual"]={"shift_ms":clock["oracle_constant_shift_ms"],"scores":ascores,"ranking":arank,"predicted_offset":arank[0],"oracle_offset_on_shifted_lattice":clock["oracle_offset"],"oracle_rank":arank.index(clock["oracle_offset"])+1,"diagnostic_only":True}
  if not b["correct"]:plots(stem,audio,beats,clock,components,temporal,pssi,pred["predicted_offset"],clock["oracle_offset"])
  (OUT/stem).mkdir(exist_ok=True);(OUT/stem/"autopsy.json").write_text(json.dumps(report,indent=2),encoding="utf-8");reports.append(report);print(json.dumps({"track":b["track"],"done":True}))
 final_bad=verify(manifest);summary={"freeze_verified_before":True,"modified_after_freeze":len(final_bad),"predictor_hash_unchanged":sha(ROOT/"scripts/run_downbeat_holdout2_blind.py")==manifest["predictor_sha256"],"resolved_tracks_analyzed":len(reports),"unresolved_tracks_untouched":["plastic_dream.mp3","simon_vuarambon___diafana.mp3"],"tracks":reports};(OUT/"summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8");print(json.dumps({"modified_after_freeze":len(final_bad),"reports":len(reports)}))
if __name__=="__main__":main()
