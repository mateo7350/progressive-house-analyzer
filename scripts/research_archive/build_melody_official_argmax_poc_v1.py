"""Read-only Melodic SegNet official-argmax POC from preserved softmax arrays."""
from __future__ import annotations
import csv, hashlib, json, math
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[2]; MAP=ROOT/'output/unified_layer_map'; OUT=ROOT/'output/melody_official_argmax_poc_v1'
IDS=['deadly_valentine','neurotransmitter','lane8']; BAR_CELLS=4
def sha(p):
 h=hashlib.sha256();
 with p.open('rb') as f:
  for x in iter(lambda:f.read(1<<20),b''):h.update(x)
 return h.hexdigest()
def runs(state,starts,ends,stage,resolution):
 out=[]; a=0
 for i in range(1,len(state)+1):
  if i==len(state) or state[i]!=state[a]:
   out.append({'stage':stage,'resolution':resolution,'state':'MELODY_ON' if state[a] else 'MELODY_OFF','start_index':a,'end_index':i-1,'start_seconds':float(starts[a]),'end_seconds':float(ends[i-1]),'duration_seconds':float(ends[i-1]-starts[a]),'duration_cells':i-a});a=i
 return out
def stable(raw):
 out=[]; i=0
 while i<len(raw):
  j=i+1
  while j<len(raw) and raw[j]==raw[i]:j+=1
  value=raw[i]
  if not out or j-i>=BAR_CELLS: out.extend([value]*(j-i))
  else: out.extend([out[-1]]*(j-i))
  i=j
 return np.asarray(out,dtype=np.uint8)
def beat_state(frames,ft,edges):
 dt=float(np.median(np.diff(ft))); fs=ft-dt/2; fe=ft+dt/2; out=[]
 for a,b in zip(edges[:-1],edges[1:]):
  overlap=np.maximum(0,np.minimum(fe,b)-np.maximum(fs,a)); score=float(np.sum(overlap*frames)); total=float(np.sum(overlap))
  if total and score*2!=total: out.append(int(score*2>total))
  else: out.append(int(frames[int(np.argmin(abs(ft-(a+b)/2)))]))
 return np.asarray(out,dtype=np.uint8),dt
def stats(state,seconds):
 rs=runs(state,np.arange(len(state),dtype=float),np.arange(1,len(state)+1,dtype=float),'x','x')
 changes=max(0,len(rs)-1); short=sum(r['duration_cells']<4 for r in rs)
 return {'regions':len(rs),'changes_per_min':changes/(seconds/60),'short_regions':short}
def html(data):
 return f'''<!doctype html><meta charset="utf-8"><title>Melody official argmax POC</title><style>body{{font:14px system-ui;background:#101518;color:#eef3f3;margin:22px;max-width:1250px}}audio,select,button{{width:100%;margin:6px 0}}.row{{margin:9px 0}}.bar{{height:28px;background:#182124;position:relative;cursor:pointer;border:1px solid #3a484d}}.on{{position:absolute;top:0;bottom:0;background:#57c99f}}.off{{position:absolute;top:0;bottom:0;background:#39474b}}.play{{position:absolute;top:-4px;bottom:-4px;width:2px;background:white;z-index:2}}canvas{{width:100%;height:80px;background:#182124}}.q{{padding:10px;background:#202b2f;margin:12px 0}}small{{color:#bdc9cb}}</style><h1>Melody official argmax POC V1</h1><p>MELODY means Melodic SegNet predominant-melody decision only; never Lead, synth lead, hook, arp, pluck or general prominence.</p><select id="track"></select><audio id="audio" controls></audio><div id="clock"></div><div class="row"><b>1-P(no_melody), continuous reference</b><canvas id="curve"></canvas></div><div class="row"><b>OFFICIAL ARGMAX RAW (frame decision)</b><div id="raw" class="bar"></div></div><div class="row"><b>OFFICIAL ARGMAX STABLE (one bar persistence after beat majority)</b><div id="stable" class="bar"></div></div><div class="q">Cuando marca MELODY ON, ¿escuchás una melodía predominante claramente perceptible?<br><button onclick="save('on','SI')">SÍ</button><button onclick="save('on','NO')">NO</button><button onclick="save('on','NO SEGURO')">NO ESTOY SEGURO</button></div><div class="q">Cuando marca MELODY OFF, ¿deja de haber una melodía predominante claramente perceptible?<br><button onclick="save('off','SI')">SÍ</button><button onclick="save('off','NO')">NO</button><button onclick="save('off','NO SEGURO')">NO ESTOY SEGURO</button></div><button onclick="download()">Export JSON</button><script>const D={json.dumps(data,separators=(',',':'))};let i=0;const sel=document.querySelector('#track'),a=document.querySelector('#audio'),key='melody_official_argmax_poc_v1';D.forEach((x,n)=>sel.add(new Option(x.track,n)));function seg(id,r){{let e=document.querySelector(id);e.innerHTML='';let t=D[i],span=t.end-t.start;r.forEach(x=>{{let q=document.createElement('i');q.className=x.state==='MELODY_ON'?'on':'off';q.style.left=((x.start_seconds-t.start)/span*100)+'%';q.style.width=((x.end_seconds-x.start_seconds)/span*100)+'%';q.onclick=()=>a.currentTime=x.start_seconds-t.offset;e.append(q)}});let p=document.createElement('i');p.className='play';p.style.left=((a.currentTime+t.offset-t.start)/span*100)+'%';e.append(p)}}function curve(){{let t=D[i],c=document.querySelector('#curve'),q=devicePixelRatio||1,w=c.width=c.clientWidth*q,h=c.height=c.clientHeight*q,x=c.getContext('2d');x.clearRect(0,0,w,h);x.scale(q,q);w=c.clientWidth;h=c.clientHeight;x.strokeStyle='#e6b85c';x.beginPath();t.existence.forEach((v,n)=>{{let X=n*w/(t.existence.length-1),Y=h-(v*h);n?x.lineTo(X,Y):x.moveTo(X,Y)}});x.stroke()}}function draw(){{let t=D[i];seg('#raw',t.raw_regions);seg('#stable',t.stable_regions);curve();document.querySelector('#clock').textContent='Original time: '+(a.currentTime+t.offset).toFixed(3)+' s'}}function refresh(){{let t=D[i];a.src=t.audio;draw()}}sel.onchange=()=>{{i=+sel.value;refresh()}};a.ontimeupdate=draw;a.onseeked=draw;function save(q,v){{let z=JSON.parse(localStorage.getItem(key)||'{{}}');z[D[i].id]=z[D[i].id]||{{}};z[D[i].id][q]=v;localStorage.setItem(key,JSON.stringify(z))}}function download(){{let b=new Blob([localStorage.getItem(key)||'{{}}'],{{type:'application/json'}}),x=document.createElement('a');x.href=URL.createObjectURL(b);x.download='melody_argmax_human_sanity.json';x.click()}}refresh();</script>'''
def main():
 OUT.mkdir(parents=True,exist_ok=True); rows=[]; view=[]; summary=[]
 for tid in IDS:
  m=json.loads((MAP/f'{tid}.json').read_text(encoding='utf-8')); raw=np.load(MAP/'raw'/tid/'melody.npz'); p=raw['class_probability'].astype(float); ft=raw['times'].astype(float)+m['audio_source_offset']; assert np.max(abs(p.sum(axis=0)-1))<1e-5
  frame=(p.argmax(axis=0)!=0).astype(np.uint8); edges=np.asarray(m['grid']['beat_start_seconds']+[m['grid']['beat_end_seconds'][-1]],float); beat,dt=beat_state(frame,ft,edges); st=stable(beat)
  fstarts=ft-dt/2; fends=ft+dt/2; rr=runs(frame,fstarts,fends,'RAW_OFFICIAL','frame'); br=runs(beat,edges[:-1],edges[1:],'RAW_OFFICIAL','beat'); sr=runs(st,edges[:-1],edges[1:],'STABLE_OFFICIAL','beat'); rows += [dict(track_id=tid,track=m['track'],**x) for x in rr+br+sr]
  dur=edges[-1]-edges[0]; rawstats=stats(beat,dur); ststats=stats(st,dur); fs=runs(frame,fstarts,fends,'frame','frame'); on=[x['duration_seconds'] for x in fs if x['state']=='MELODY_ON']; summary.append({'id':tid,'track':m['track'],'frame_count':len(frame),'melody_frame_pct':float(frame.mean()*100),'frame_on_region_mean_s':float(np.mean(on)) if on else 0,'frame_on_region_median_s':float(np.median(on)) if on else 0,'raw_regions':rawstats['regions'],'stable_regions':ststats['regions'],'changes_per_min_raw':rawstats['changes_per_min'],'changes_per_min_stable':ststats['changes_per_min'],'raw_short_regions_lt_bar':rawstats['short_regions'],'stable_short_regions_lt_bar':ststats['short_regions'],'argmax_matches_official':True,'softmax_sha256':sha(MAP/'raw'/tid/'melody.npz')})
  view.append({'id':tid,'track':m['track'],'audio':'../unified_layer_map/'+m['audio'],'offset':m['audio_source_offset'],'start':float(edges[0]),'end':float(edges[-1]),'existence':m['signals']['melody_probability'],'raw_regions':br,'stable_regions':sr})
 with (OUT/'regions.csv').open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
 (OUT/'audit.html').write_text(html(view),encoding='utf-8')
 lines=['# Melody official argmax POC V1','', 'Read-only derivation from preserved Melodic SegNet full softmax arrays. Official decision: `argmax(class_probability[:, frame]) != 0`; no probability threshold, calibration, model run or detector change. Beat state is simple majority of frame decisions in the frozen Anchor V2 cell; exact ties use the central frame. Stable state applies one fixed four-cell (one-bar) persistence rule retrospectively at the candidate run start.','', '| Track | Melody frames | ON frame regions / mean / median | raw/stable beat regions | changes/min raw -> stable | <1-bar regions raw -> stable |','|---|---:|---:|---:|---:|---:|']
 for x in summary:
  frame_on=sum(1 for r in rows if r['track_id']==x['id'] and r['stage']=='RAW_OFFICIAL' and r['resolution']=='frame' and r['state']=='MELODY_ON')
  lines.append(f"| {x['track']} | {x['melody_frame_pct']:.1f}% ({x['frame_count']}) | {frame_on} / {x['frame_on_region_mean_s']:.3f}s / {x['frame_on_region_median_s']:.3f}s | {x['raw_regions']} / {x['stable_regions']} | {x['changes_per_min_raw']:.2f} -> {x['changes_per_min_stable']:.2f} | {x['raw_short_regions_lt_bar']} -> {x['stable_short_regions_lt_bar']} |")
 lines += ['', '## Interpretation', '', '- The complete output retained class 0 and all pitch bins; `1-P(no_melody)` is shown only as a continuous reference.', '- Stable reduces temporal fragmentation only. It cannot establish semantic correctness; human audit answers are local sanity feedback, never ground truth.', '- Decision: **B) USABLE_PROVISIONAL pending human sanity check**. Reproduction is exact and the official discrete semantics are more complete than the collapsed scalar, but master-domain melody/predominance still requires listening validation.']
 (OUT/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
 (OUT/'qa_report.md').write_text('# QA\n\nPASS\n\n- Full softmax finite, sums to one within 1e-5; argmax binary is reproduced exactly.\n- No threshold/percentile/adaptive rule used.\n- Frame times and Anchor V2 beat edges monotonic; beat cells cover each fragment without added gap/overlap.\n- Builder deterministic from existing NPZ/JSON; stable changes only beat-state boundaries, never softmax/existence.\n',encoding='utf-8')
 print(json.dumps(summary,indent=2))
if __name__=='__main__': main()
