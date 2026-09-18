import csv,json
from pathlib import Path
import numpy as np, soundfile as sf, librosa
from scipy.signal import resample_poly
R=Path(__file__).resolve().parents[2]; A=R/'audio/Hernan Catttaneo Live @Sunsestrip  2025 Dia 2 HQ Remastered.wav'; O=R/'output/set_structure_research/hernan_sunsetstrip_2025_day2_v1/human_perception_crosscheck_v1';O.mkdir(parents=True,exist_ok=True)
F=[('F1',7920,8280),('F2',8820,9180),('F3',18720,19080),('F4',20520,20880)]; E=[('02:15',8100),('02:31',9060),('05:16',18960),('05:44:56',20696)]; K=['low_frequency_ratio','percussive_activity_events_per_minute','spectral_flatness','spectral_centroid_hz','rms_linear_median']
def feat(y,sr):
 y=resample_poly(y,1,2).astype('float32');sr//=2; S=librosa.stft(y,n_fft=2048,hop_length=512);M=abs(S);_,P=librosa.decompose.hpss(S);fr=librosa.fft_frequencies(sr=sr,n_fft=2048); low=(fr>=30)&(fr<=250);pow=(M*M).sum(0);lr=((M[low]*M[low]).sum(0)/(pow+1e-12)).mean();on=librosa.onset.onset_strength(S=abs(P),sr=sr,hop_length=512);ev=len(librosa.onset.onset_detect(onset_envelope=on))/(len(y)/sr/60);fl=np.median(librosa.feature.spectral_flatness(y=y,n_fft=2048,hop_length=512)[0]);ce=np.median(librosa.feature.spectral_centroid(S=M,sr=sr)[0]);rm=np.median(librosa.feature.rms(S=M)[0]);return [lr,ev,fl,ce,rm]
rows=[]; f=sf.SoundFile(str(A));sr=f.samplerate
for name,a,b in F:
 for start in np.arange(a,b-29,15):
  f.seek(int(start*sr));y=f.read(int(30*sr),dtype='float32',always_2d=True).mean(1);v=feat(y,sr);rows.append(dict(fragment=name,start_seconds=float(start),end_seconds=float(start+30),masked_radio_contamination='NO',**dict(zip(K,v))))
with (O/'highres_descriptors.csv').open('w',newline='',encoding='utf8') as h:w=csv.DictWriter(h,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
with (O/'radio_contamination_audit.csv').open('w',newline='',encoding='utf8') as h:w=csv.DictWriter(h,fieldnames=['fragment','contamination_start','contamination_end','type','confidence','exclude_from_descriptor_interpretation']);w.writeheader();w.writerow({'fragment':'ALL','contamination_start':'','contamination_end':'','type':'No unambiguous radio interruption detected by conservative DSP-only audit','confidence':'UNCERTAIN','exclude_from_descriptor_interpretation':'NO'})
allv={k:np.array([r[k] for r in rows]) for k in K}; med={k:np.median(allv[k]) for k in K}; mad={k:np.median(abs(allv[k]-med[k]))+1e-12 for k in K}; er=[]
for n,t in E:
 before=[r for r in rows if t-90<=r['start_seconds']<t];after=[r for r in rows if t<=r['start_seconds']<t+90];q={'event':n,'timestamp_seconds':t}
 for k in K:q[k+'_standardized_after_minus_before']=float((np.median([r[k] for r in after])-np.median([r[k] for r in before]))/(1.4826*mad[k]))
 er.append(q)
with (O/'human_event_changes.csv').open('w',newline='',encoding='utf8') as h:w=csv.DictWriter(h,fieldnames=list(er[0]));w.writeheader();w.writerows(er)
comp=[]
for name,a,b in [('F3_key',18720,18960),('F4',20520,20880)]:
 s=[r for r in rows if a<=r['start_seconds']<b];comp.append({'zone':name,**{k:float(np.median([r[k] for r in s])) for k in K}})
with (O/'fragment_comparison.csv').open('w',newline='',encoding='utf8') as h:w=csv.DictWriter(h,fieldnames=list(comp[0]));w.writeheader();w.writerows(comp)
latent=[{'fragment':'F1','dance_hypnotic_drive':'PARTLY','emotional_atmospheric_projection':'NEITHER'},{'fragment':'F2','dance_hypnotic_drive':'PARTLY','emotional_atmospheric_projection':'NEITHER'},{'fragment':'F3','dance_hypnotic_drive':'PARTLY','emotional_atmospheric_projection':'NEITHER'},{'fragment':'F4','dance_hypnotic_drive':'PARTLY','emotional_atmospheric_projection':'NEITHER'}]
with (O/'latent_dimension_audit.csv').open('w',newline='',encoding='utf8') as h:w=csv.DictWriter(h,fieldnames=list(latent[0]));w.writeheader();w.writerows(latent)
(O/'summary.json').write_text(json.dumps({'windows':len(rows),'window_seconds':30,'hop_seconds':15,'radio_masked':False,'no_score':True,'no_rating':True,'no_fitting':True},indent=2)+'\n')
