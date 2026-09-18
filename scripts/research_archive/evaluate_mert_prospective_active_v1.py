"""Frozen historical MERT model evaluated prospectively on six active labels only."""
from __future__ import annotations

import csv,json
from pathlib import Path
import numpy as np
from sklearn.linear_model import LogisticRegression

ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'output'/'peak_appropriateness_mert_poc_v1'
ACTIVE=ROOT/'output'/'peak_appropriateness_active_labels_v1'
OUT=BASE/'prospective_active_v1'
def read_csv(p):return list(csv.DictReader(p.open(encoding='utf-8-sig')))
def write_csv(p,rows):
 with p.open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def name(r):return (f"{r.get('artist') or ''} — {r.get('title') or ''}").strip(' —')
def main():
 OUT.mkdir(parents=True,exist_ok=True)
 config=json.loads((BASE/'config.json').read_text(encoding='utf-8'))
 coords=read_csv(BASE/'track_pca_coordinates.csv'); by_id={r['content_id']:r for r in coords}
 z={i:np.array([float(r[f'zPC{k}']) for k in (1,2,3)]) for i,r in by_id.items()}
 historic=read_csv(BASE/'unique_pair_labels.csv'); train=[r for r in historic if r['relation']=='DIRECTIONAL']
 if len(train)!=13:raise RuntimeError(f'expected 13 historical directional pairs, got {len(train)}')
 X=[];y=[]
 for r in train:
  d=z[r['track_i_content_id']]-z[r['track_j_content_id']]; target=int(r['target_i_preferred'])
  X.extend((d,-d));y.extend((target,1-target))
 clf=LogisticRegression(penalty='l2',C=0.1,fit_intercept=False,solver='lbfgs',max_iter=1000,random_state=0).fit(np.asarray(X),y)
 manifest=json.loads((ACTIVE/'session_manifest.json').read_text(encoding='utf-8')); responses=json.loads((ACTIVE/'peak_active_labels_v1_responses.json').read_text(encoding='utf-8'))['responses']
 response_by_id={r['pair_id']:r for r in responses}
 if len(response_by_id)!=6 or len(manifest['pairs'])!=6 or any(r['answer'] not in ('A','B') for r in responses):raise RuntimeError('expected exactly six unique directional active responses')
 rows=[]
 for m in manifest['pairs']:
  response=response_by_id.get(m['pair_id'])
  if not response:raise RuntimeError(f'missing response {m["pair_id"]}')
  # canonical orientation is frozen manifest original_track_1/2, not display A/B.
  i,j=m['original_track_1']['content_id'],m['original_track_2']['content_id']
  human=response['selected_track_identity']
  if human not in (i,j):raise RuntimeError(f'invalid selected identity {m["pair_id"]}')
  d=z[i]-z[j]; decision=float(clf.decision_function(d.reshape(1,-1))[0]);prob=float(clf.predict_proba(d.reshape(1,-1))[0,1])
  predicted=i if prob>=0.5 else j
  rows.append({'pair_id':m['pair_id'],'track_A_canonical_content_id':i,'track_A_canonical':name(by_id[i]),'track_B_canonical_content_id':j,'track_B_canonical':name(by_id[j]),'human_preferred_content_id':human,'human_preferred_track':name(by_id[human]),'model_predicted_preferred_content_id':predicted,'model_predicted_preferred_track':name(by_id[predicted]),'decision_value_A_minus_B':decision,'probability_A_preferred':prob,'absolute_decision_margin':abs(decision),'correct':predicted==human,'training_includes_new_label':False})
 write_csv(OUT/'prospective_predictions.csv',rows)
 correct=sum(bool(r['correct']) for r in rows)
 summary={'schema_version':'peak_appropriateness_mert_prospective_active_v1','training_pairs':13,'training_source':str(BASE/'unique_pair_labels.csv'),'new_test_pairs':6,'new_label_source':str(ACTIVE/'peak_active_labels_v1_responses.json'),'pca_coordinates_reused':str(BASE/'track_pca_coordinates.csv'),'frozen_model':config['logistic_regression'],'correct':correct,'incorrect':len(rows)-correct,'accuracy':correct/len(rows),'random_baseline':0.5,'new_labels_used_in_training':False,'historical_similar_used_in_training':False,'technical_issues':[]}
 (OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
if __name__=='__main__':main()
