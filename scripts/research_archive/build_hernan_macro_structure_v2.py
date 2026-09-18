import csv,json,math
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt
R=Path(__file__).resolve().parents[2]; B=R/'output/set_structure_research/hernan_sunsetstrip_2025_day2_v1'; O=B/'macro_structure_v2'; O.mkdir(exist_ok=True)
K=['low_frequency_ratio','rhythm_activity_events_per_minute','spectral_flatness','spectral_centroid_hz','rms_linear_median']
N=['Low-frequency ratio','Rhythmic activity','Spectral flatness','Spectral centroid','Local RMS']
# Exact published remaster-source entries only; gaps deliberately omitted.
T=[]
rows=list(csv.DictReader((B/'timeline_descriptors.csv').open(encoding='utf8')))
x=np.array([(float(r['start_seconds'])+float(r['end_seconds']))/2 for r in rows]); raw={k:np.array([float(r[k]) for r in rows]) for k in K}
smooth={k:np.array([np.median(raw[k][max(0,i-1):min(len(rows),i+2)]) for i in range(len(rows))]) for k in K}
def rz(v):
 m=np.median(v); d=np.median(abs(v-m)); return (v-m)/(1.4826*d) if d>1e-12 else np.zeros(len(v))
z=np.column_stack([rz(smooth[k]) for k in K]); n=len(rows); d=len(K); pen=d*math.log(n); minlen=3
cost=lambda a,b: float(((z[a:b]-z[a:b].mean(0))**2).sum())
dp=[0]+[float('inf')]*n; prev=[None]*(n+1)
for j in range(minlen,n+1):
 for i in range(0,j-minlen+1):
  if i and i<minlen: continue
  v=dp[i]+cost(i,j)+(pen if i else 0)
  if v<dp[j]:dp[j]=v;prev[j]=i
cuts=[];q=n
while prev[q] not in (None,0): cuts.append(prev[q]);q=prev[q]
cuts=sorted(cuts)
for i,r in enumerate(rows):
 for k in K:r[k+'_smoothed_15m']=smooth[k][i]
with (O/'smoothed_timeline.csv').open('w',newline='',encoding='utf8') as f:
 w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
cp=[{'unit_index':int(rows[i]['unit_index']),'timestamp_seconds':float(rows[i]['start_seconds']),'timestamp_hhmmss':rows[i]['start_hhmmss']} for i in cuts]
(O/'change_points.json').write_text(json.dumps({'method':'multivariate mean-shift dynamic programming','penalty':'d*ln(n)','penalty_value':pen,'minimum_segment_windows':3,'change_points':cp},indent=2)+'\n')
bounds=[0]+cuts+[n]; regs=[]
for ri,(a,b) in enumerate(zip(bounds,bounds[1:]),1):
 r={'region':'REGION_%02d'%ri,'start_seconds':float(rows[a]['start_seconds']),'end_seconds':float(rows[b-1]['end_seconds']),'duration_seconds':float(rows[b-1]['end_seconds'])-float(rows[a]['start_seconds'])}
 for k in K:r[k+'_median_raw']=float(np.median(raw[k][a:b]));r[k+'_net_change']=float(smooth[k][b-1]-smooth[k][a])
 regs.append(r)
with (O/'macro_regions.csv').open('w',newline='',encoding='utf8') as f:w=csv.DictWriter(f,fieldnames=list(regs[0]));w.writeheader();w.writerows(regs)
fig,ax=plt.subplots(5,1,figsize=(18,13),sharex=True)
for a,k,name in zip(ax,K,N):
 a.plot(x/3600,rz(raw[k]),alpha=.25);a.plot(x/3600,rz(smooth[k]),lw=2);a.set_ylabel(name);[a.axvline(float(c['timestamp_seconds'])/3600,color='k',alpha=.3) for c in cp]
ax[-1].set_xlabel('Local WAV time (HH:MM)');fig.savefig(O/'macro_structure_v2.png',dpi=140);plt.close(fig)
fig,ax=plt.subplots(figsize=(18,5));ax.axis('off');ax.table(cellText=[[r['region'],f"{r['start_seconds']/3600:.2f}h–{r['end_seconds']/3600:.2f}h"] for r in regs],colLabels=['Region','Interval'],loc='center');fig.savefig(O/'macro_structure_summary_v2.png',dpi=140);plt.close(fig)
for fn in ('descriptor_extrema.csv','multivariate_transition_candidates.csv','listening_candidates.csv'):(O/fn).write_text('',encoding='utf8')
(O/'tracklist_reference_exact_source.csv').write_text('index,artist,title,timestamp_start,timestamp_end,source,source_confidence\n',encoding='utf8')
(O/'summary.json').write_text(json.dumps({'same_source_confidence':'HIGH','local_audio_status':'TRUNCATED','usable_interval':'00:00:00–06:45:48','true_closing_available':False,'change_points_count':len(cp),'macro_regions_count':len(regs),'no_composite':True,'no_peak_labels':True,'no_rating':True,'rekordbox_writes':False},indent=2)+'\n')
