"""Read-only descriptive context for the seven explicit-label comparable pairs."""
from __future__ import annotations

import csv, hashlib, json
from collections import defaultdict
from pathlib import Path
from statistics import median

from pyrekordbox import Rekordbox6Database
from pyrekordbox.db6 import tables

ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'output'/'peak_appropriateness_ground_truth_audit_v1'
OUT=BASE/'incompatibility_audit'
DB=Path.home()/'AppData'/'Roaming'/'Pioneer'/'rekordbox'/'master.db'

def digest(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def csvout(p,rows,fields):
 with p.open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(rows)
def label_source(row):
 x=row['label_sources']; return 'both' if 'MyTag:' in x and 'Comment:' in x else 'MyTag' if 'MyTag:' in x else 'Comment' if 'Comment:' in x else 'none'
def rating_text(raw):
 return '★3 (PHA writer mapping)' if raw==153 else 'NO AVAILABLE UI MAPPING FOR RAW VALUE'

def main():
 OUT.mkdir(parents=True,exist_ok=True);before=digest(DB)
 cross=list(csv.DictReader((BASE/'validation_pair_label_crosscheck.csv').open(encoding='utf-8-sig')))
 labels={r['ContentID']:r for r in csv.DictReader((BASE/'explicit_set_function_labels.csv').open(encoding='utf-8-sig'))}
 pairs=[r for r in cross if r['comparison_status']=='COMPARABLE_PARTIAL_ORDER']
 if len(pairs)!=7:raise RuntimeError(f'expected 7 comparable pairs, got {len(pairs)}')
 db=Rekordbox6Database(path=DB,db_dir=DB.parent);db.session.autoflush=False
 try:
  tracks={str(x.ID):x for x in db.session.query(tables.DjmdContent).all()}
  tag_names={str(x.ID):str(x.Name or '') for x in db.session.query(tables.DjmdMyTag).all()}
  taglinks=defaultdict(list)
  for x in db.session.query(tables.DjmdSongMyTag).all():taglinks[str(x.ContentID)].append(x)
  histories=[]
  for h in db.session.query(tables.DjmdHistory).all():
   links=(db.session.query(tables.DjmdSongHistory).filter_by(HistoryID=h.ID).order_by(tables.DjmdSongHistory.TrackNo,tables.DjmdSongHistory.ID).all())
   if links: histories.append((h,links))
  hist=defaultdict(list)
  for h,links in histories:
   n=len(links)
   for x in links:
    hist[str(x.ContentID)].append({'history_id':str(h.ID),'history_name':str(h.Name or ''),'history_date_created':str(h.DateCreated or ''),'track_no':int(x.TrackNo),'session_track_count':n,'relative_position':(int(x.TrackNo)-1)/(n-1) if n>1 else 0.0})
  def context(cid):
   t=tracks[cid]; l=labels[cid]; appearances=sorted(hist[cid],key=lambda x:(x['history_date_created'],x['history_id'],x['track_no']))
   mytag_times=[str(x.created_at or '') for x in taglinks[cid] if str(tag_names.get(str(x.MyTagID),'')).strip().casefold() in {'warm','build up','peak','after peak','close'}]
   rel=[x['relative_position'] for x in appearances]
   return {'content_id':cid,'track':(f"{t.ArtistName or ''} — {t.Title or ''}").strip(' —'),'explicit_label':l['explicit_set_function_labels'],'label_source':label_source(l),'label_sources_exact':l['label_sources'],'raw_rating':int(t.Rating or 0),'ui_mapping_if_available':rating_text(int(t.Rating or 0)),'history_appearance_count':len(appearances),'first_history_appearance':json.dumps(appearances[0],ensure_ascii=False) if appearances else 'NO AVAILABLE','last_history_appearance':json.dumps(appearances[-1],ensure_ascii=False) if appearances else 'NO AVAILABLE','history_relative_position_min':min(rel) if rel else '','history_relative_position_median':median(rel) if rel else '','history_relative_position_max':max(rel) if rel else '','mytag_membership_created_at':' | '.join(sorted(set(mytag_times))) if mytag_times else 'NO AVAILABLE','comment_specific_timestamp':'NO AVAILABLE','track_record_updated_at':str(t.updated_at or '')}
  rows=[]
  for p in pairs:
   a=context(p['track_a_content_id']);b=context(p['track_b_content_id'])
   rows.append({'pair_id':p['pair_id'],'track_A':a['track'],'explicit_label_A':a['explicit_label'],'label_source_A':a['label_source'],'label_sources_exact_A':a['label_sources_exact'],'track_B':b['track'],'explicit_label_B':b['explicit_label'],'label_source_B':b['label_source'],'label_sources_exact_B':b['label_sources_exact'],'human_peak_preference':p['human_selected_content_id'] if p['human_answer']!='SIMILAR' else 'SIMILAR','expected_direction_under_partial_order':p['partial_order_expected_closer_to_peak_content_id'],'compatible':'YES' if p['partial_order_outcome']=='COMPATIBLE' else 'NO','human_answer':p['human_answer'],'partial_order_outcome':p['partial_order_outcome'],'track_A_raw_rating':a['raw_rating'],'track_A_ui_mapping':a['ui_mapping_if_available'],'track_B_raw_rating':b['raw_rating'],'track_B_ui_mapping':b['ui_mapping_if_available'],'track_A_history_count':a['history_appearance_count'],'track_A_first_history':a['first_history_appearance'],'track_A_last_history':a['last_history_appearance'],'track_A_history_pos_min':a['history_relative_position_min'],'track_A_history_pos_median':a['history_relative_position_median'],'track_A_history_pos_max':a['history_relative_position_max'],'track_B_history_count':b['history_appearance_count'],'track_B_first_history':b['first_history_appearance'],'track_B_last_history':b['last_history_appearance'],'track_B_history_pos_min':b['history_relative_position_min'],'track_B_history_pos_median':b['history_relative_position_median'],'track_B_history_pos_max':b['history_relative_position_max'],'track_A_mytag_created_at':a['mytag_membership_created_at'],'track_A_comment_timestamp':a['comment_specific_timestamp'],'track_B_mytag_created_at':b['mytag_membership_created_at'],'track_B_comment_timestamp':b['comment_specific_timestamp']})
 finally: db.session.close()
 after=digest(DB)
 if before!=after:raise RuntimeError('DB modified during read-only audit')
 fields=list(rows[0]);csvout(OUT/'comparable_pairs.csv',rows,fields);bad=[r for r in rows if r['compatible']=='NO'];csvout(OUT/'incompatible_pairs_context.csv',bad,fields)
 categories={'Warm_vs_Build_up':0,'Warm_vs_Peak':0,'Build_up_vs_Peak':0,'other':0}
 for r in bad:
  key='_vs_'.join(sorted((r['explicit_label_A'],r['explicit_label_B']),key=lambda x:{'Warm':0,'Build_up':1,'Peak':2}[x]))
  categories[key if key in categories else 'other']+=1
 summary={'schema_version':'peak_pair_incompatibility_audit_v1','read_only':True,'db_sha256_before':before,'db_sha256_after':after,'db_mutated':False,'comparable_pairs':len(rows),'compatible_pairs':len(rows)-len(bad),'incompatible_pairs':len(bad),'incompatible_pattern':categories,'label_timestamps':{'reliable_for_all_labels':False,'MyTag_membership_created_at_available':True,'comment_specific_timestamp_available':False},'incompatible_pair_ids':[r['pair_id'] for r in bad],'note':'History positions are descriptive context only and were not used as labels or a monotonic set progression.'}
 (OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
if __name__=='__main__':main()
