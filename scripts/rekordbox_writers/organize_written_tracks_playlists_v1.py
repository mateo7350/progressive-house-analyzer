"""Create Rekordbox playlists from existing My Tags for successfully written PHA tracks."""
from __future__ import annotations
import hashlib,json,os,shutil,sys
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from pyrekordbox import Rekordbox6Database
from pyrekordbox.db6 import tables
from pyrekordbox.db6.database import get_rekordbox_pid
DB=Path(os.environ['APPDATA'])/'Pioneer'/'rekordbox'/'master.db'; XML=DB.parent/'masterPlaylists6.xml'; OUT=ROOT/'output'/'memory_cue_library_preparation_v1'/'playlist_organization_v1'; LABELS=('Warm','Groove','Peak','Close')
def sha(p):
 h=hashlib.sha256();
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def dump(p,x): p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def ids():
 base=ROOT/'output'/'memory_cue_library_preparation_v1'/'direct_write_v1'
 return [x['content_id'] for x in json.loads((base/'test_result.json').read_text())['results']]+[x['content_id'] for x in json.loads((base/'batch_result.json').read_text())['results']]
def classify(db):
 groups={x:[] for x in LABELS};manual=[]
 for ident in ids():
  t=db.session.query(tables.DjmdContent).filter_by(ID=ident).one(); found=[x for x in t.MyTagNames if x in LABELS]
  if len(found)==1: groups[found[0]].append(str(t.ID))
  else: manual.append({'content_id':str(t.ID),'track':((getattr(t.Artist,'Name',None) or '')+' — '+t.Title),'my_tags':list(t.MyTagNames),'reason':'MISSING_LABEL' if not found else 'MULTIPLE_LABELS'})
 return groups,manual
def playlist_snapshot(db):
 rows=[]
 for p in db.session.query(tables.DjmdPlaylist).all():
  rows.append({'id':str(p.ID),'name':p.Name,'parent':p.ParentID,'attribute':int(p.Attribute),'songs':sorted(str(x.ContentID) for x in db.session.query(tables.DjmdSongPlaylist).filter_by(PlaylistID=p.ID).all())})
 return sorted(rows,key=lambda x:x['id'])
def main():
 if get_rekordbox_pid(): raise RuntimeError('BLOCKED_REKORDBOX_OPEN')
 db=Rekordbox6Database(path=DB,db_dir=DB.parent)
 try:
  groups,manual=classify(db)
  if sum(map(len,groups.values()))+len(manual)!=107: raise RuntimeError('DRY_RUN_TOTAL_MISMATCH')
  if db.session.query(tables.DjmdPlaylist).filter_by(Name='Marcados').count(): raise RuntimeError('MARCADOS_ALREADY_EXISTS')
  before_playlists=playlist_snapshot(db); tracks={str(t.ID):t.to_dict() for t in db.session.query(tables.DjmdContent).filter(tables.DjmdContent.ID.in_(ids())).all()}
 finally: db.close()
 stamp=datetime.now().strftime('%Y%m%d_%H%M%S'); backup=DB.with_name(f'master.db.pha_marked_playlists_{stamp}.bak');shutil.copy2(DB,backup)
 xml_backup=None
 if XML.is_file(): xml_backup=XML.with_name(f'masterPlaylists6.xml.pha_marked_playlists_{stamp}.bak');shutil.copy2(XML,xml_backup)
 if sha(backup)!=sha(DB): raise RuntimeError('BACKUP_HASH_MISMATCH')
 db=Rekordbox6Database(path=DB,db_dir=DB.parent)
 try:
  folder=db.create_playlist_folder('Marcados'); children={label:db.create_playlist(label,parent=folder) for label in LABELS}
  for label,content_ids in groups.items():
   for ident in content_ids: db.add_to_playlist(children[label],ident)
  if get_rekordbox_pid(): raise RuntimeError('BLOCKED_REKORDBOX_OPEN_BEFORE_COMMIT')
  try: db.commit()
  except Exception: db.rollback();raise
 finally: db.close()
 db=Rekordbox6Database(path=DB,db_dir=DB.parent)
 try:
  after_playlists=playlist_snapshot(db); folder=[p for p in after_playlists if p['name']=='Marcados' and p['parent'] is None]
  if len(folder)!=1: raise RuntimeError('POST_FOLDER_MISMATCH')
  fid=folder[0]['id']; child={p['name']:p for p in after_playlists if p['parent']==fid}; expected_ids=set(ids()); ok_children=set(child)==set(LABELS) and all(set(child[x]['songs'])==set(groups[x]) for x in LABELS)
  members=[i for x in LABELS for i in child.get(x,{}).get('songs',[])]; extra=not set(members)<=expected_ids
  existing_after=[p for p in after_playlists if p['id'] not in {fid,*[child[x]['id'] for x in child]}]; other_playlists_changed=existing_after!=before_playlists
  after_tracks={str(t.ID):t.to_dict() for t in db.session.query(tables.DjmdContent).filter(tables.DjmdContent.ID.in_(ids())).all()}; metadata_changed={k:True for k in tracks if tracks[k]!=after_tracks[k]}
  result={'folder_created':len(folder)==1,'counts':{x:len(groups[x]) for x in LABELS},'manual_review':manual,'total_memberships':len(members),'all_members_from_written_107':not extra,'extra_tracks_present':extra,'other_playlists_changed':other_playlists_changed,'other_metadata_changed':bool(metadata_changed),'backup_path':str(backup),'backup_sha256':sha(backup),'xml_backup_path':str(xml_backup) if xml_backup else None,'rollback_available':backup.is_file() and (xml_backup is None or xml_backup.is_file()),'passed':ok_children and not extra and not other_playlists_changed and not metadata_changed}
  dump(OUT/'result.json',result)
  if not result['passed']: raise RuntimeError('POST_WRITE_VALIDATION_FAILED')
  print(json.dumps(result,ensure_ascii=False))
 finally: db.close()
if __name__=='__main__': main()
