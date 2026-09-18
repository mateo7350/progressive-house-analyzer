import csv,json,random
from pathlib import Path
import numpy as np
R=Path(__file__).resolve().parents[2];B=R/'output/set_structure_research/hernan_sunsetstrip_2025_day2_v1';O=B/'blind_latent_dimensions_v2';O.mkdir(exist_ok=True)
rows=list(csv.DictReader((B/'timeline_descriptors.csv').open(encoding='utf8'))); cps=[1500,8100,9000,11700,18900,20700]; exclude=[(7920,8280),(8820,9180),(18720,19080),(20520,20880)]
lf=np.array([float(x['low_frequency_ratio']) for x in rows]);pc=np.array([float(x['rhythm_activity_events_per_minute']) for x in rows]); a,b=np.quantile(lf,[1/3,2/3]);c,d=np.quantile(pc,[1/3,2/3])
pool=[]
for x in rows:
 s=float(x['start_seconds']);e=s+240
 if e>float(x['end_seconds']) or any(s<t<e for t in cps) or any(s<y and e>x for x,y in exclude):continue
 L='HIGH' if float(x['low_frequency_ratio'])>=b else 'LOW' if float(x['low_frequency_ratio'])<=a else 'MID';P='HIGH' if float(x['rhythm_activity_events_per_minute'])>=d else 'LOW' if float(x['rhythm_activity_events_per_minute'])<=c else 'MID';pool.append((x,L,P))
def choose(cond,n):
 z=[p for p in pool if cond(p[1],p[2])];out=[]
 for p in z:
  if len(out)<n and all(abs(float(p[0]['start_seconds'])-float(q[0]['start_seconds']))>=1800 for q in out):out.append(p)
 return out
sel=choose(lambda l,p:l=='HIGH' and p=='HIGH',2)+choose(lambda l,p:l=='LOW' and p=='LOW',2)+choose(lambda l,p:(l,p) in [('HIGH','LOW'),('LOW','HIGH')],2)
if len(sel)!=6:raise RuntimeError('insufficient fixed-profile stable candidates')
random.Random('hernan_blind_latent_v2_seed_20260914').shuffle(sel); audio='file:///C:/progressive-house-analyzer/audio/Hernan%20Catttaneo%20Live%20%40Sunsestrip%20%202025%20Dia%202%20HQ%20Remastered.wav'
pack=[]
for i,(x,L,P) in enumerate(sel,1):pack.append({'fragment_id':f'Fragment {i}','start_seconds':float(x['start_seconds']),'end_seconds':float(x['start_seconds'])+240,'audio':audio,'hidden_metadata':{'physical_profile':f'{L}_LF__{P}_PERCUSSION','descriptors':{k:x[k] for k in x if k in ['low_frequency_ratio','rhythm_activity_events_per_minute','spectral_flatness','spectral_centroid_hz','rms_linear_median']},'selection_reason':'stable fixed-window physical profile; prior listening intervals excluded'}})
with (O/'candidate_selection.csv').open('w',newline='',encoding='utf8') as f:w=csv.DictWriter(f,fieldnames=['fragment_id','start_seconds','end_seconds','physical_profile']);w.writeheader();w.writerows([{k:v for k,v in p.items() if k!='hidden_metadata' and k!='audio'}|{'physical_profile':p['hidden_metadata']['physical_profile']} for p in pack])
(O/'blind_listening_pack_v2.json').write_text(json.dumps({'seed':'hernan_blind_latent_v2_seed_20260914','fragments':pack},ensure_ascii=False,indent=2))
(O/'blind_listening_v2_responses.json').write_text(json.dumps({'responses':[]},indent=2))
public=[{'fragment_id':p['fragment_id'],'start_seconds':p['start_seconds'],'end_seconds':p['end_seconds'],'audio':p['audio']} for p in pack]
html='''<!doctype html><meta charset="utf-8"><title>Blind listening</title><style>body{font:16px system-ui;max-width:850px;margin:28px}section{border:1px solid #ccc;padding:16px;margin:12px 0}button{margin:3px;padding:6px}audio{width:100%}</style><h1>Blind listening</h1><p>Respondé según tu escucha. No hay respuestas correctas.</p><div id="x"></div><button id="e">EXPORT JSON</button><script>const D='''+json.dumps(public)+''',A=[];function add(q,t,opts){let d=document.createElement('div');d.innerHTML='<p>'+q+'</p>';opts.forEach((o,i)=>{let b=document.createElement('button');b.textContent=(i+1)+' '+o;b.onclick=()=>{d.dataset.v=i+1;b.style.background='#9df';});d.append(b)});return d}D.forEach((v,i)=>{let s=document.createElement('section');s.innerHTML='<h2>'+v.fragment_id+'</h2><audio controls src="'+v.audio+'"></audio>';let au=s.querySelector('audio');au.onloadedmetadata=()=>au.currentTime=v.start_seconds;au.ontimeupdate=()=>{if(au.currentTime>=v.end_seconds)au.pause()};s.append(add('¿Cuánto te genera sensación de baile corporal/hipnosis/groove, de dejar de pensar y entrar en el movimiento?','a',['VERY LOW','LOW','MEDIUM','HIGH','VERY HIGH']));s.append(add('¿Cuánto te genera sensación de viaje/emoción/atmósfera/proyección, de cerrar los ojos y entrar en la música?','b',['VERY LOW','LOW','MEDIUM','HIGH','VERY HIGH']));s.append(add('¿Qué tan apropiado te parece este momento para estar cerca del peak narrativo de un set?','c',['FAR','SOMEWHAT FAR','MIDDLE','CLOSE','PEAK']));let n=document.createElement('input');n.placeholder='Nota opcional';n.id='n';s.append(n);document.querySelector('#x').append(s);A.push({v,s})});e.onclick=()=>{let r=A.map(x=>({fragment_id:x.v.fragment_id,dance_hypnotic_drive:+x.s.children[1].dataset.v||null,emotional_atmospheric_projection:+x.s.children[2].dataset.v||null,peak_proximity:+x.s.children[3].dataset.v||null,free_note:x.s.querySelector('#n').value||null}));let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify({responses:r},null,2)]));a.download='blind_listening_v2_responses.json';a.click()}</script>'''
(O/'blind_listening_v2.html').write_text(html,encoding='utf8');(O/'selection_summary.json').write_text(json.dumps({'fragments':6,'labels_used':False,'peak_labels':False,'prior_fragments_excluded':True,'no_training':True,'no_scores':True,'rekordbox_writes':False},indent=2))
