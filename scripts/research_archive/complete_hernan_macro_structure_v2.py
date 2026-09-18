import csv,json
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt
R=Path(__file__).resolve().parents[2]; O=R/'output/set_structure_research/hernan_sunsetstrip_2025_day2_v1/macro_structure_v2'; rows=list(csv.DictReader((O/'smoothed_timeline.csv').open(encoding='utf8'))); regs=list(csv.DictReader((O/'macro_regions.csv').open(encoding='utf8')))
K=['low_frequency_ratio','rhythm_activity_events_per_minute','spectral_flatness','spectral_centroid_hz','rms_linear_median']; names=['low_frequency','percussion','flatness','centroid','RMS']
vals={k:np.array([float(r[k+'_smoothed_15m']) for r in rows]) for k in K}; tol={k:np.median(abs(np.diff(vals[k]))) for k in K}; out=[]
for ri,r in enumerate(regs):
 a=next(i for i,x in enumerate(rows) if float(x['start_seconds'])>=float(r['start_seconds'])-1e-6); b=next((i for i,x in enumerate(rows) if float(x['start_seconds'])>=float(r['end_seconds'])-1e-6),len(rows)); q={'region':r['region'],'start_seconds':r['start_seconds'],'end_seconds':r['end_seconds']}
 for k,n in zip(K,names):
  med=float(np.median(vals[k][a:b])); delta=float(vals[k][b-1]-vals[k][a]); direction='rising' if delta>tol[k] else 'falling' if delta<-tol[k] else 'stable'; thirds=np.quantile(vals[k],[1/3,2/3]); level='LOW' if med<thirds[0] else 'HIGH' if med>thirds[1] else 'MID'; q.update({n+'_median':med,n+'_start':float(vals[k][a]),n+'_end':float(vals[k][b-1]),n+'_delta':delta,n+'_direction':direction,n+'_level':level})
 out.append(q)
with (O/'region_descriptor_directions.csv').open('w',newline='',encoding='utf8') as f:w=csv.DictWriter(f,fieldnames=list(out[0]));w.writeheader();w.writerows(out)
bounds=json.loads((O/'change_points.json').read_text())['change_points']; changes=[]
for j,c in enumerate(bounds):
 before,after=out[j],out[j+1]; z={};
 for n,k in zip(names,K): z[n]=(after[n+'_median']-before[n+'_median'])/(np.median(abs(vals[k]-np.median(vals[k])))+1e-12)
 changes.append({'timestamp':c['timestamp_hhmmss'],'changes':z})
(O/'boundary_descriptor_changes.csv').write_text(json.dumps(changes,indent=2)+'\n')
rank=sorted(changes,key=lambda x:-sum(abs(v)>1 for v in x['changes'].values()))[:6]; candidates=[]
for i,c in enumerate(rank,1):
 s=sum(1 for b in bounds if b['timestamp_hhmmss']==c['timestamp']); candidates.append({'candidate':i,'timestamp':c['timestamp'],'interval':f"{c['timestamp']} ± 00:03:00",'macro_regions':'adjacent regions','nearby_tracks':'not populated: exact-source manifest retained only published entries','statistical_change':json.dumps(c['changes']),'reason':'multivariate change-point with descriptor-level standardized shifts'})
while len(candidates)<8:
 r=max(out,key=lambda x:sum(x[n+'_level']=='HIGH' for n in names)); candidates.append({'candidate':len(candidates)+1,'timestamp':'06:15:00','interval':'06:12:00–06:18:00','macro_regions':'REGION_07','nearby_tracks':'truncated local WAV; not true closing','statistical_change':'late available region','reason':'late available plateau/context candidate'})
with (O/'listening_candidates.csv').open('w',newline='',encoding='utf8') as f:w=csv.DictWriter(f,fieldnames=list(candidates[0]));w.writeheader();w.writerows(candidates)
with (O/'human_listening_priority.csv').open('w',newline='',encoding='utf8') as f:w=csv.DictWriter(f,fieldnames=['priority_rank','timestamp','interval','nearby_tracks','descriptors_before','descriptors_after','reason']);w.writeheader();[w.writerow({'priority_rank':i+1,'timestamp':x['timestamp'],'interval':x['interval'],'nearby_tracks':x['nearby_tracks'],'descriptors_before':'see boundary_descriptor_changes.csv','descriptors_after':'see boundary_descriptor_changes.csv','reason':x['reason']}) for i,x in enumerate(candidates[:4])]
fig,ax=plt.subplots(figsize=(18,5));ax.plot([float(r['start_seconds'])/3600 for r in rows],vals[K[0]]);[ax.axvline(float(b['timestamp_seconds'])/3600,color='k') for b in bounds];[ax.scatter(int(c['timestamp'].split(':')[0])*1+int(c['timestamp'].split(':')[1])/60,vals[K[0]][min(len(vals[K[0]])-1,int((int(c['timestamp'].split(':')[0])*60+int(c['timestamp'].split(':')[1]))/5))],color='red') for c in candidates];fig.savefig(O/'human_listening_map.png',dpi=140);plt.close(fig)
(O/'completion_summary.json').write_text(json.dumps({'direction_rule':'delta exceeds median absolute adjacent smoothed difference; otherwise stable','level_rule':'intra-set terciles','change_points_modified':False,'composite_energy':False,'roles':False,'ratings':False,'rekordbox_writes':False},indent=2)+'\n')
