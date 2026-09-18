import csv,json,os
from pathlib import Path
from pyrekordbox import Rekordbox6Database
from pyrekordbox.db6 import tables
R=Path(__file__).resolve().parents[2];O=R/'output/peak_rating_mvp_v1';A=O/'anchor_elicitation';A.mkdir(parents=True,exist_ok=True);DB=Path(os.environ['APPDATA'])/'Pioneer/rekordbox/master.db'
db=Rekordbox6Database(path=DB,db_dir=DB.parent);db.session.autoflush=False
try:
 xs=db.session.query(tables.DjmdContent).all();rows=[]
 for x in xs:
  p=str(x.FolderPath or '');rows.append({'ContentID':str(x.ID),'artist':str(x.ArtistName or ''),'title':str(x.Title or ''),'path':p,'audio_resolvable':Path(p).is_file(),'duration_seconds':int(x.Length or 0),'bpm':float(x.BPM or 0)/100,'key_id':str(x.KeyID or ''),'genre_id':str(x.GenreID or ''),'date_added':str(x.DateCreated or '')})
finally: db.session.close()
with (O/'full_corpus_inventory.csv').open('w',newline='',encoding='utf8') as f:w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
usable=[r for r in rows if r['audio_resolvable'] and r['path'].lower().endswith(('.wav','.mp3','.aiff','.flac'))];usable.sort(key=lambda r:(r['bpm'],r['duration_seconds'],r['artist'].casefold(),r['ContentID']))
sel=[];artists={};n=30
for j in range(n):
 target=round(j*(len(usable)-1)/(n-1)); choices=sorted(usable,key=lambda r:(abs(usable.index(r)-target),artists.get(r['artist'].casefold(),0),r['ContentID']))
 pick=next((r for r in choices if artists.get(r['artist'].casefold(),0)<2 and r not in sel),next(r for r in choices if r not in sel));sel.append(pick);artists[pick['artist'].casefold()]=artists.get(pick['artist'].casefold(),0)+1
old={r['content_id'] for r in csv.DictReader((R/'output/peak_appropriateness_mert_poc_v1/track_pca_coordinates.csv').open(encoding='utf8'))}
for i,r in enumerate(sel,1):r['presentation_order']=i;r['audio_url']='file:///'+r['path'].replace(' ','%20')
fields=['presentation_order','ContentID','artist','title','path','audio_url'];
with (A/'candidate_manifest.csv').open('w',newline='',encoding='utf8') as f:w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows([{k:r[k] for k in fields} for r in sel])
(A/'anchor_responses.json').write_text(json.dumps({'responses':[]},indent=2))
public=[{k:r[k] for k in fields} for r in sel];html='''<!doctype html><meta charset="utf-8"><title>Peak anchors</title><h1>Peak Appropriateness — anchors</h1><p>Pensando únicamente en tu propio criterio de Progressive House: ¿este track es un ejemplo CLARO de alguno de estos niveles de Peak Appropriateness?</p><div id="x"></div><button id="e">EXPORT JSON</button><script>const D='''+json.dumps(public,ensure_ascii=False)+''',O=['★1 — claramente warm/opening','★2 — bajo, todavía lejos del peak','★3 — desarrollo / zona media','★4 — claramente cerca del peak','★5 — claramente material de peak','NOT CLEAR / SKIP'],A={};D.forEach(t=>{let s=document.createElement('section');s.innerHTML='<h2>'+t.artist+' — '+t.title+'</h2><audio controls src="'+t.audio_url+'"></audio>';O.forEach((o,i)=>{let b=document.createElement('button');b.textContent=o;b.onclick=()=>A[t.ContentID]=i<5?i+1:'SKIP';s.append(b)});x.append(s)});e.onclick=()=>{let r=D.map(t=>({ContentID:t.ContentID,artist:t.artist,title:t.title,path:t.path,selected_star:A[t.ContentID]||null,presentation_order:t.presentation_order,timestamp:new Date().toISOString()}));let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify({responses:r},null,2)]));a.download='anchor_responses.json';a.click()}</script>''';(A/'anchor_elicitation.html').write_text(html,encoding='utf8')
audit={'total_tracks':len(rows),'unique_content_ids':len({r['ContentID'] for r in rows}),'resolvable_audio':len(usable),'missing_audio':len(rows)-len(usable),'duplicate_paths':len(usable)-len({r['path'].casefold() for r in usable}),'candidates':30,'unique_artists':len(artists),'candidates_from_validation30':sum(r['ContentID'] in old for r in sel),'bpm_corpus':[min(r['bpm'] for r in usable),max(r['bpm'] for r in usable)],'bpm_candidates':[min(r['bpm'] for r in sel),max(r['bpm'] for r in sel)],'duration_corpus':[min(r['duration_seconds'] for r in usable),max(r['duration_seconds'] for r in usable)],'duration_candidates':[min(r['duration_seconds'] for r in sel),max(r['duration_seconds'] for r in sel)],'key_coverage':len({r['key_id'] for r in sel if r['key_id']}),'method':'deterministic neutral BPM/duration stratification, artist cap 2, key coverage incidental; all 264 DB6 rows universe','historical_rating_used':False,'tags_used':False,'peak_predictions_used':False,'model_trained':False,'rekordbox_writes':False};(A/'selection_audit.json').write_text(json.dumps(audit,indent=2))
