"""Build the frozen six-pair, file:// human Peak Appropriateness session."""
from __future__ import annotations

import hashlib, json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
SELECT=ROOT/'output'/'peak_appropriateness_active_elicitation_v1'/'selection.json'
TRACKS=ROOT/'output'/'rhythmic_energy_batch_v1'/'playlist_rating_validation_manifest.json'
OUT=ROOT/'output'/'peak_appropriateness_active_labels_v1'
SEED='peak_active_labels_v1_20260914'
SESSION_ID='peak_active_labels_v1_20260914'
QUESTION='Imaginá que armás un set de Progressive House con tu estilo, con un arco de warm-up a peak. Entre estos dos tracks, ¿cuál reservarías para un momento más cercano al peak del set?'

def token(v):return int(hashlib.sha256((SEED+v).encode()).hexdigest()[:16],16)
def identity(t):return (f"{t['artist']} — {t['title']}").strip(' —')
def main():
 OUT.mkdir(parents=True,exist_ok=True)
 select=json.loads(SELECT.read_text(encoding='utf-8')); tracks={str(x['content_id']):x for x in json.loads(TRACKS.read_text(encoding='utf-8'))['entries']}
 canonical=[]
 for row in select['selection']:
  ids=sorted((row['track_A_content_id'],row['track_B_content_id']),key=int); one,two=(tracks[i] for i in ids)
  if not Path(one['folder_path']).is_file() or not Path(two['folder_path']).is_file():raise RuntimeError(f'missing audio for {ids}')
  canonical.append({'pair_id':row['pair_id'],'original_track_1':{'content_id':str(one['content_id']),'artist':one['artist'],'title':one['title'],'path':one['folder_path']},'original_track_2':{'content_id':str(two['content_id']),'artist':two['artist'],'title':two['title'],'path':two['folder_path']}})
 if len(canonical)!=6 or len({x['pair_id'] for x in canonical})!=6:raise RuntimeError('expected exactly six selected pairs')
 shown=[]
 for item in canonical:
  swap=bool(token(item['pair_id']+'__swap')%2); a,b=(item['original_track_2'],item['original_track_1']) if swap else (item['original_track_1'],item['original_track_2'])
  shown.append({**item,'display_swap':swap,'display_A':{**a,'audio_url':Path(a['path']).as_uri()},'display_B':{**b,'audio_url':Path(b['path']).as_uri()}})
 shown.sort(key=lambda x:(token(x['pair_id']+'__order'),x['pair_id']))
 for n,x in enumerate(shown,1):x['presentation_index']=n
 manifest={'schema_version':'peak_appropriateness_active_labels_v1','session_id':SESSION_ID,'seed':SEED,'pair_count':6,'question':QUESTION,'source_selection':str(SELECT),'pairs':shown,'constraints':{'no_training':True,'no_rekordbox_writes':True,'historical_responses_modified':False}}
 (OUT/'session_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 (OUT/'responses.json').write_text(json.dumps({'schema_version':'peak_appropriateness_active_labels_v1_responses','session_id':SESSION_ID,'status':'PENDING_HUMAN_LABELING','responses':[]},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 summary={'schema_version':'peak_appropriateness_active_labels_v1','session_id':SESSION_ID,'status':'PENDING_HUMAN_LABELING','pair_count':6,'counts':{'A':0,'B':0,'SIMILAR':0},'graph_after_labeling':select['expected_graph_after_answers'],'no_model_training_performed':True,'no_rekordbox_writes':True,'historical_responses_unchanged':True}
 (OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 payload=json.dumps({'session_id':SESSION_ID,'question':QUESTION,'pairs':shown},ensure_ascii=False).replace('</','<\\/')
 html=f'''<!doctype html><meta charset="utf-8"><title>Peak Appropriateness</title>
<style>body{{font-family:system-ui;max-width:980px;margin:32px auto;padding:0 18px;background:#121417;color:#f4f4f5}}.pair{{display:grid;grid-template-columns:1fr 1fr;gap:18px}}.card{{background:#1c2026;padding:18px;border-radius:12px}}h1{{font-size:22px}}h2{{font-size:18px;margin:0 0 12px}}audio{{width:100%}}button{{cursor:pointer;border:0;border-radius:8px;padding:11px 17px;font-weight:700;margin:6px;background:#343a40;color:#fff}}button.answer{{font-size:18px;background:#395f88}}button.active{{outline:3px solid #ffe066}}.controls{{display:flex;justify-content:space-between;align-items:center;margin:18px 0}}.hidden{{display:none}}#question{{font-size:19px;line-height:1.45;margin:18px 0;padding:16px;background:#1c2026;border-radius:10px}}#complete{{font-size:20px;color:#8ce99a;font-weight:700}}</style>
<h1>Peak Appropriateness</h1><div id="status"></div><div id="question"></div><div id="complete" class="hidden">Respuestas completas.</div><div id="session"><div class="pair"><section class="card"><h2 id="aName"></h2><audio id="audioA" controls preload="metadata"></audio><button id="playA">Play / Pause A</button></section><section class="card"><h2 id="bName"></h2><audio id="audioB" controls preload="metadata"></audio><button id="playB">Play / Pause B</button></section></div><div style="text-align:center;margin:20px"><button class="answer" id="answerA">A</button><button class="answer" id="answerB">B</button><button class="answer" id="answerSimilar">SIMILAR</button></div><div class="controls"><button id="previous">◀ Anterior</button><button id="next">Siguiente ▶</button></div><button id="exportJson">Export JSON</button></div>
<script>const DATA={payload},KEY='pha_'+DATA.session_id;let responses=JSON.parse(localStorage.getItem(KEY)||'{{}}'),index=0;const a=document.querySelector('#audioA'),b=document.querySelector('#audioB');function pair(){{return DATA.pairs[index]}}function render(){{let p=pair(),r=responses[p.pair_id];document.querySelector('#status').textContent=`Par ${{index+1}} de ${{DATA.pairs.length}}`;document.querySelector('#question').textContent=DATA.question;document.querySelector('#aName').textContent='A — '+`${{p.display_A.artist? p.display_A.artist+' — ':''}}${{p.display_A.title}}`;document.querySelector('#bName').textContent='B — '+`${{p.display_B.artist? p.display_B.artist+' — ':''}}${{p.display_B.title}}`;a.src=p.display_A.audio_url;b.src=p.display_B.audio_url;for(const x of ['A','B','SIMILAR'])document.querySelector('#answer'+(x==='SIMILAR'?'Similar':x)).classList.toggle('active',r&&r.answer===x);document.querySelector('#complete').classList.toggle('hidden',Object.keys(responses).length!==DATA.pairs.length)}}function choose(answer){{let p=pair(),chosen=answer==='A'?p.display_A:answer==='B'?p.display_B:null;responses[p.pair_id]={{session_id:DATA.session_id,presentation_index:p.presentation_index,pair_id:p.pair_id,track_A_content_id:p.display_A.content_id,track_A_artist:p.display_A.artist,track_A_title:p.display_A.title,track_A_path:p.display_A.path,track_B_content_id:p.display_B.content_id,track_B_artist:p.display_B.artist,track_B_title:p.display_B.title,track_B_path:p.display_B.path,display_swap:p.display_swap,answer,selected_track_identity:chosen?chosen.content_id:null,timestamp:new Date().toISOString()}};localStorage.setItem(KEY,JSON.stringify(responses));render()}}function download(){{let u=URL.createObjectURL(new Blob([JSON.stringify({{schema_version:'peak_appropriateness_active_labels_v1_responses',session_id:DATA.session_id,responses:Object.values(responses)}},null,2)],{{type:'application/json'}})),x=document.createElement('a');x.href=u;x.download='peak_active_labels_v1_responses.json';x.click();URL.revokeObjectURL(u)}}a.onplay=()=>b.pause();b.onplay=()=>a.pause();document.querySelector('#playA').onclick=()=>a.paused?a.play():a.pause();document.querySelector('#playB').onclick=()=>b.paused?b.play():b.pause();document.querySelector('#answerA').onclick=()=>choose('A');document.querySelector('#answerB').onclick=()=>choose('B');document.querySelector('#answerSimilar').onclick=()=>choose('SIMILAR');document.querySelector('#previous').onclick=()=>{{index=Math.max(0,index-1);render()}};document.querySelector('#next').onclick=()=>{{index=Math.min(DATA.pairs.length-1,index+1);render()}};document.querySelector('#exportJson').onclick=download;let first=DATA.pairs.findIndex(p=>!responses[p.pair_id]);index=first<0?0:first;render()</script>'''
 (OUT/'active_preference.html').write_text(html,encoding='utf-8')
if __name__=='__main__':main()
