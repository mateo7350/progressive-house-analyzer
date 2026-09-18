import csv,json,hashlib
from pathlib import Path
from pyrekordbox import Rekordbox6Database
from pyrekordbox.db6 import tables
R=Path(__file__).resolve().parents[2];O=R/'output/peak_rating_mvp_v1/anchor_elicitation';DB=Path.home()/'AppData/Roaming/Pioneer/rekordbox/master.db';before=hashlib.sha256(DB.read_bytes()).hexdigest();db=Rekordbox6Database(path=DB,db_dir=DB.parent);db.session.autoflush=False
try:
 all=db.session.query(tables.DjmdContent).all(); usable=[]
 for x in all:
  p=Path(str(x.FolderPath or ''))
  if p.is_file():usable.append({'content_id':str(x.ID),'artist':str(x.ArtistName or ''),'title':str(x.Title or ''),'folder_path':str(p),'duration_seconds':int(x.Length or 0),'bpm':float(x.BPM or 0)/100,'key_id':str(x.KeyID or '')})
 finally_:None
except Exception: raise
finally: db.session.close()
# Deterministic neutral spread: sorted BPM bins, rotating unique artists; no ratings/tags/history.
usable.sort(key=lambda r:(r['bpm'],r['artist'].casefold(),r['content_id']));sel=[];artists=set()
for i in [round(j*(len(usable)-1)/29) for j in range(30)]:
 r=usable[i]
 if r['artist'].casefold() in artists:
  for z in usable:
   if z['artist'].casefold() not in artists:r=z;break
 artists.add(r['artist'].casefold());sel.append(r)
for i,r in enumerate(sel,1):r['presentation_order']=i;r['audio_url']='file:///'+r['folder_path'].replace(' ','%20')
with (O/'candidate_manifest.csv').open('w',newline='',encoding='utf8') as f:w=csv.DictWriter(f,fieldnames=list(sel[0]));w.writeheader();w.writerows(sel)
(O/'anchor_responses.json').write_text(json.dumps({'responses':[]},indent=2));(O/'selection_audit.json').write_text(json.dumps({'total_tracks':len(all),'usable_tracks':len(usable),'candidates':len(sel),'unique_artists':len(artists),'method':'deterministic neutral BPM-spread plus artist diversity over all resolvable DB6 tracks','historical_rating_used':False,'tags_used':False,'peak_predictions_used':False,'db_sha256_unchanged':before==hashlib.sha256(DB.read_bytes()).hexdigest()},indent=2))
