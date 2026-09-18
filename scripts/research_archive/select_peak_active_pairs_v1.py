"""Deterministic unsupervised first batch of six Peak preference comparisons."""
from __future__ import annotations

import csv, json
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
MERT=ROOT/'output'/'peak_appropriateness_mert_poc_v1'
LABELS=MERT/'unique_pair_labels.csv'
OUT=ROOT/'output'/'peak_appropriateness_active_elicitation_v1'

def components(ids, edges):
 adj={x:set() for x in ids}
 for a,b in edges:adj[a].add(b);adj[b].add(a)
 seen=set();out=[]
 for node in ids:
  if node in seen:continue
  stack=[node];seen.add(node);part=[]
  while stack:
   x=stack.pop();part.append(x)
   for y in adj[x]:
    if y not in seen:seen.add(y);stack.append(y)
  out.append(sorted(part,key=int))
 return sorted(out,key=lambda x:(-len(x),tuple(map(int,x)))) ,adj

def name(r):return (f"{r['artist']} — {r['title']}").strip(' —')
def main():
 OUT.mkdir(parents=True,exist_ok=True)
 pca=list(csv.DictReader((MERT/'track_pca_coordinates.csv').open(encoding='utf-8-sig')))
 labels=list(csv.DictReader(LABELS.open(encoding='utf-8-sig')))
 ids=[r['content_id'] for r in pca]; row={r['content_id']:r for r in pca}; z={i:np.array([float(row[i][f'zPC{k}']) for k in (1,2,3)]) for i in ids}
 asked={tuple(sorted((r['track_i_content_id'],r['track_j_content_id']),key=int)) for r in labels}
 comps,adj=components(ids,asked); main=set(comps[0]);isolated=[i for i in ids if not adj[i]]
 # Deterministic farthest-first coverage over isolated tracks in standardized PCA space.
 # Seed: farthest from main-component centroid; then maximize distance from selected isolates.
 centroid=np.mean([z[i] for i in main],axis=0)
 candidates=sorted(isolated,key=int); chosen=[]
 while len(chosen)<6:
  def key(i):
   coverage=float(np.linalg.norm(z[i]-centroid)) if not chosen else min(float(np.linalg.norm(z[i]-z[j])) for j in chosen)
   return (-coverage,int(i))
  pick=sorted((i for i in candidates if i not in chosen),key=key)[0];chosen.append(pick)
 # For each selected isolate, select a distinct low-degree main anchor at a non-extreme
 # cross-component PCA distance: closest to the median feasible bridge distance.
 available=set(main); selected=[]
 for iso in chosen:
  options=[]
  for anchor in available:
   pair=tuple(sorted((iso,anchor),key=int))
   if pair not in asked: options.append((anchor,float(np.linalg.norm(z[iso]-z[anchor]))))
  distances=sorted(d for _,d in options); target=float(np.median(distances))
  anchor,distance=sorted(options,key=lambda x:(abs(x[1]-target),len(adj[x[0]]),int(x[0])))[0]
  available.remove(anchor)
  selected.append((iso,anchor,distance,target))
 # Fixed presentation permutation avoids source/order bias, independent of labels.
 rng=np.random.default_rng(20260914); perm=rng.permutation(len(selected))
 presentation=[]
 for n,idx in enumerate(perm,1):
  iso,anchor,distance,target=selected[int(idx)]
  # Random A/B assignment with same fixed RNG.
  if bool(rng.integers(0,2)):a,b=iso,anchor
  else:a,b=anchor,iso
  presentation.append({'pair_id':f'peak_active_v1_{n:02d}','track_A_content_id':a,'track_A':name(row[a]),'track_B_content_id':b,'track_B':name(row[b]),
                       'degree_A_current':len(adj[a]),'degree_B_current':len(adj[b]),'component_A_current':1 if a in main else next(k+1 for k,c in enumerate(comps) if a in c),'component_B_current':1 if b in main else next(k+1 for k,c in enumerate(comps) if b in c),
                       'pca_z_euclidean_distance':distance,'bridge_distance_target_median':target,
                       'selection_reason':'bridge isolated track to main component; selected by unsupervised PCA coverage and non-extreme bridge distance; distinct anchor'})
 # expected graph adds six bridges regardless of answers.
 after_edges=asked|{tuple(sorted((x[0],x[1]),key=int)) for x in selected};after,_=components(ids,after_edges)
 payload={'schema_version':'peak_active_preference_selection_v1','seed':20260914,'selection_uses_label_predictions':False,
          'geometry':'Standardized transductive MERT PCA 3-D coordinates; no supervised classifier scores used.',
          'current_graph':{'components':[{'component':k+1,'size':len(c),'tracks':c} for k,c in enumerate(comps)],'largest_component_size':len(comps[0]),'isolated_tracks':[{'content_id':i,'track':name(row[i])} for i in isolated],'degree_1_tracks':[{'content_id':i,'track':name(row[i])} for i in ids if len(adj[i])==1]},
          'selection':presentation,'expected_graph_after_answers':{'connected_components':len(after),'largest_component_size':len(after[0]),'isolated_tracks_remaining':sum(1 for i in ids if all(i not in e for e in after_edges)),'selected_isolated_degree_change':'six selected isolated tracks: 0→1; remaining isolated tracks stay 0'}}
 (OUT/'selection.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps(payload,ensure_ascii=True,indent=2))
if __name__=='__main__':main()
