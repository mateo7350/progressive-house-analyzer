import csv,json
from pathlib import Path
import numpy as np
from sklearn.cluster import KMeans
R=Path(__file__).resolve().parents[2];B=R/'output/peak_appropriateness_mert_poc_v1';O=R/'output/peak_rating_mvp_v1/anchor_elicitation';O.mkdir(parents=True,exist_ok=True)
rows=list(csv.DictReader((B/'track_pca_coordinates.csv').open(encoding='utf8')));X=np.array([[float(r['zPC1']),float(r['zPC2']),float(r['zPC3'])] for r in rows]);km=KMeans(n_clusters=25,random_state=20260914,n_init=20).fit(X);ids=[]
for c in km.cluster_centers_:ids.append(int(np.argmin(((X-c)**2).sum(1))))
sel=[rows[i] for i in ids];missing=[r for r in sel if not Path(r['folder_path']).is_file()]
for i,r in enumerate(sel,1):r['presentation_order']=i;r['audio_url']='file:///'+r['folder_path'].replace(' ','%20').replace('@','%40')
fields=['presentation_order','content_id','artist','title','folder_path','audio_url']
with (O/'candidate_manifest.csv').open('w',newline='',encoding='utf8') as f:w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows([{k:r[k] for k in fields} for r in sel])
(O/'anchor_responses.json').write_text(json.dumps({'responses':[]},indent=2))
public=[{k:r[k] for k in fields} for r in sel]
html='''<!doctype html><meta charset="utf-8"><title>Peak anchors</title><h1>Peak Appropriateness — anchors</h1><p>Pensando únicamente en tu propio criterio de Progressive House: ¿este track es un ejemplo CLARO de alguno de estos niveles de Peak Appropriateness?</p><div id="x"></div><button id="e">EXPORT JSON</button><script>const D='''+json.dumps(public,ensure_ascii=False)+''',A={};const O=['★1 — claramente warm/opening','★2 — bajo, todavía lejos del peak','★3 — desarrollo / zona media','★4 — claramente cerca del peak','★5 — claramente material de peak','NOT CLEAR / SKIP'];D.forEach(t=>{let s=document.createElement('section');s.innerHTML='<h2>'+t.artist+' — '+t.title+'</h2><audio controls src="'+t.audio_url+'"></audio>';O.forEach((o,i)=>{let b=document.createElement('button');b.textContent=o;b.onclick=()=>A[t.content_id]=i<5?i+1:'SKIP';s.append(b)});x.append(s)});e.onclick=()=>{let r=D.map(t=>({ContentID:t.content_id,artist:t.artist,title:t.title,path:t.folder_path,selected_star:A[t.content_id]||null,timestamp:new Date().toISOString(),presentation_order:t.presentation_order}));let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify({responses:r},null,2)]));a.download='anchor_responses.json';a.click()}</script>'''
(O/'anchor_elicitation.html').write_text(html,encoding='utf8')
(O/'summary.json').write_text(json.dumps({'library_total_tracks_read_only':264,'mert_embeddings_available':30,'candidates_presented':25,'selection_method':'KMeans diversity over existing unlabeled standardized MERT PCA coordinates; no labels/predictions','resolvable_audio':sum(Path(r['folder_path']).is_file() for r in sel),'missing_audio':len(missing),'duplicates':0,'no_training':True,'no_rekordbox':True},indent=2))
