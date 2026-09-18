"""Compose frozen V/M outputs, then adapt only track_analysis.json into copied XML."""
from __future__ import annotations
import csv, hashlib, html, json, math, shutil, urllib.parse, xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np
import soundfile as sf

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'output'/'v1_integrated_vm_poc'; RAW=OUT/'raw'; INPUT=ROOT/'v1_poc_input'
THRESHOLD=0.5544489026069641; GAP=2.0; MIN_DUR=1.0; BAR_CELLS=4

def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def normal(s): return ''.join(c.lower() for c in s if c.isalnum())
def atomic_json(path,obj): Path(path).write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
def overlap_mean(frames,a,b,key):
 total=value=0.0
 for f in frames:
  d=max(0,min(float(f['time_end']),b)-max(float(f['time_start']),a))
  total+=d;value+=d*float(f[key])
 return value/total if total else 0.0
def post_vocal(native):
 runs=[]
 for f in native:
  if float(f['vocal_score'])>=THRESHOLD:
   a,b=float(f['time_start']),float(f['time_end'])
   if runs and a<=runs[-1][1]+1e-6:runs[-1]=(runs[-1][0],max(runs[-1][1],b))
   else:runs.append((a,b))
 merged=[]
 for a,b in runs:
  if merged and a-merged[-1][1]<=GAP:merged[-1]=(merged[-1][0],b)
  else:merged.append((a,b))
 return [(a,b) for a,b in merged if b-a>=MIN_DUR],{'raw_regions':len(runs),'gaps_fused':len(runs)-len(merged),'removed_short':sum(b-a<MIN_DUR for a,b in merged)}
def stable(values):
 out=[];i=0
 while i<len(values):
  j=i+1
  while j<len(values) and values[j]==values[i]:j+=1
  out.extend(([values[i]] if not out or j-i>=BAR_CELLS else [out[-1]])*(j-i));i=j
 return out
def runs(cells):
 o=[];i=0
 while i<len(cells):
  j=i+1
  while j<len(cells) and cells[j]['combination']==cells[i]['combination']:j+=1
  o.append({'start_seconds':cells[i]['start_seconds'],'end_seconds':cells[j-1]['end_seconds'],'state':cells[i]['combination'],'start_cell':i,'end_cell':j-1,'duration_cells':j-i,'duration_seconds':cells[j-1]['end_seconds']-cells[i]['start_seconds']});i=j
 return o
def xml_summary(path,trackid):
 root=ET.parse(path).getroot(); tracks=root.findall('.//TRACK'); target=[x for x in tracks if x.get('TrackID')==trackid][0]
 return {'track_count':len(tracks),'track_id':trackid,'position_marks':len(target.findall('POSITION_MARK')),'all_other_tracks_canonical_sha256':hashlib.sha256(b''.join(ET.tostring(x,encoding='utf-8') for x in tracks if x.get('TrackID')!=trackid)).hexdigest()}
def match_track(root,wav):
 tracks=root.findall('.//TRACK'); local_name=wav.name; candidates=[]
 for t in tracks:
  loc=urllib.parse.unquote(t.get('Location','')).replace('file://localhost/','').replace('/','\\')
  if loc.startswith('\\'): loc=loc[1:]
  if Path(loc).resolve() == wav.resolve(): candidates.append(t)
 if len(candidates)==1:return candidates[0],'path_location'
 # Explicit reviewable fallback: exact source filename plus exact Artist/Name
 fn=[t for t in tracks if Path(urllib.parse.unquote(t.get('Location','')).replace('file://localhost/','')).name.lower()==local_name.lower()]
 meta=[t for t in fn if normal(t.get('Artist',''))=='rezident' and normal(t.get('Name',''))==normal("It's All On You (Ezequiel Arias Extended Mix) (feat. Malou)")]
 if len(meta)==1:return meta[0],'filename_plus_metadata'
 raise RuntimeError(f'XML track match ambiguous/absent: path={len(candidates)} fallback={len(meta)}')
def write_xml(analysis):
 source=Path(analysis['provenance']['input_xml']['path']); output=OUT/'rekordbox_output.xml'; tree=ET.parse(source); root=tree.getroot(); target,method=match_track(root,Path(analysis['provenance']['input_audio']['path']))
 if target.get('TrackID')!=analysis['rekordbox']['matched_track_id']:raise RuntimeError('artifact/XML target mismatch')
 existing=[float(x.get('Start')) for x in target.findall('POSITION_MARK') if x.get('Start') is not None]; conflicts=[];added=[]
 for cue in analysis['candidate_cues']:
  t=float(cue['timestamp_seconds'])
  if any(abs(t-x)<=1e-9 for x in existing):conflicts.append({**cue,'reason':'existing_POSITION_MARK_same_timestamp'});continue
  ET.SubElement(target,'POSITION_MARK',{'Name':cue['label'],'Type':'0','Start':f'{t:.6f}','Num':'-1'});existing.append(t);added.append(cue)
 tree.write(output,encoding='UTF-8',xml_declaration=True)
 atomic_json(OUT/'rekordbox_before_summary.json',xml_summary(source,target.get('TrackID')))
 after=xml_summary(output,target.get('TrackID'));after.update({'match_method':method,'pha_cues_added':len(added),'conflicts':conflicts,'color_support':'unresolved; omitted'});atomic_json(OUT/'rekordbox_after_summary.json',after)
 return added,conflicts,method
def audit(analysis):
 data=json.dumps({'audio':'../../v1_poc_input/'+urllib.parse.quote(Path(analysis['provenance']['input_audio']['path']).name),'cells':analysis['cells'],'intervals':analysis['combination_intervals'],'cues':analysis['candidate_cues']},ensure_ascii=False).replace('</','<\\/')
 page=f'''<!doctype html><meta charset="utf-8"><title>V/M integrated POC</title><style>body{{font:15px system-ui;background:#121821;color:#edf2f7;margin:24px;max-width:1300px}}audio{{width:100%}}#t{{position:relative;height:95px;background:#202938;margin:14px 0;cursor:pointer}}.s{{position:absolute;top:0;height:52px;border-right:1px solid #111}}.NONE{{background:#64748b}}.V{{background:#e879f9}}.M{{background:#38bdf8}}.VM{{background:#a3e635}}#p{{position:absolute;top:0;bottom:0;width:2px;background:#fff;z-index:3}}.cue{{position:absolute;top:52px;bottom:0;width:2px;background:#fbbf24}}button{{margin:4px;padding:7px}}small{{color:#b8c2d3}}</style><h1>V/M State + XML Roundtrip POC</h1><p>Frozen V/M states; local human sanity feedback only.</p><audio id="a" controls></audio><div id="now"></div><div id="t"><i id="p"></i></div><div id="detail"></div><p>Human sanity: <button onclick="save('vocal','YES')">Vocal sí</button><button onclick="save('vocal','NO')">Vocal no</button><button onclick="save('melody','YES')">Melody sí</button><button onclick="save('melody','NO')">Melody no</button><button onclick="save('combination','UNSURE')">No seguro</button><button onclick="exp()">Export JSON</button></p><script>const D={data},a=document.querySelector('#a'),t=document.querySelector('#t'),p=document.querySelector('#p'),d=document.querySelector('#detail'),key='v1_vm_human_sanity';a.src=D.audio;function f(x){{return Math.floor(x/60)+':'+(x%60).toFixed(2).padStart(5,'0')}}let end=D.cells[D.cells.length-1].end_seconds;for(const x of D.intervals){{let e=document.createElement('i');e.className='s '+x.state.replace('+','');e.style.left=(x.start_seconds/end*100)+'%';e.style.width=((x.end_seconds-x.start_seconds)/end*100)+'%';e.title=x.state;e.onclick=()=>{{a.currentTime=x.start_seconds;a.play()}};t.append(e)}}for(const x of D.cues){{let e=document.createElement('i');e.className='cue';e.style.left=(x.timestamp_seconds/end*100)+'%';e.title=x.label;t.append(e)}}function draw(){{p.style.left=(a.currentTime/end*100)+'%';let c=D.cells.find(x=>a.currentTime>=x.start_seconds&&a.currentTime<x.end_seconds);document.querySelector('#now').textContent='Time '+f(a.currentTime);d.textContent=c?`Vocal: ${{c.vocal_state}} | Melody: ${{c.melody_state}} | Combination: ${{c.combination}}`:''}}a.ontimeupdate=draw;a.onseeked=draw;t.onclick=e=>{{let r=t.getBoundingClientRect();a.currentTime=(e.clientX-r.left)/r.width*end;draw()}}function save(k,v){{let x=JSON.parse(localStorage.getItem(key)||'{{}}');x[k]=v;localStorage.setItem(key,JSON.stringify(x))}}function exp(){{let b=new Blob([localStorage.getItem(key)||'{{}}'],{{type:'application/json'}}),x=document.createElement('a');x.href=URL.createObjectURL(b);x.download='vm_human_sanity.json';x.click()}}draw();</script>'''
 (OUT/'audit.html').write_text(page,encoding='utf-8')
def main():
 wav=next(INPUT.glob('*.wav')); xml=next(INPUT.glob('*.xml')); timing=json.loads((RAW/'timing.json').read_text()); vocal=json.loads((RAW/'vocal.json').read_text()); mel=np.load(RAW/'melody.npz')
 if not (timing['audio_sha256']==vocal['audio_sha256']==sha(wav)):raise RuntimeError('raw input hash mismatch')
 root=ET.parse(xml).getroot(); target,method=match_track(root,wav); beats=np.asarray(timing['timing']['beat_times'],float); edges=beats
 ft=mel['times'].astype(float); cp=mel['class_probability'].astype(float); fm=(cp.argmax(axis=0)!=0).astype(int); dt=float(np.median(np.diff(ft))); fs,fe=ft-dt/2,ft+dt/2
 raw_m=[]
 for a,b in zip(edges[:-1],edges[1:]):
  w=np.maximum(0,np.minimum(fe,b)-np.maximum(fs,a)); total=w.sum(); raw_m.append(int((w*fm).sum()*2>total) if total and (w*fm).sum()*2!=total else int(fm[np.argmin(abs(ft-(a+b)/2))]))
 stable_m=stable(raw_m); regions,vmeta=post_vocal(vocal['native']); cells=[]
 for i,(a,b) in enumerate(zip(edges[:-1],edges[1:])):
  mid=(a+b)/2; v=any(x<=mid<y for x,y in regions); m=bool(stable_m[i]); combo='V+M' if v and m else 'V' if v else 'M' if m else 'NONE'
  cells.append({'index':i,'start_seconds':float(a),'end_seconds':float(b),'vocal_state':'ON' if v else 'OFF','melody_state':'ON' if m else 'OFF','combination':combo,'vocal_score_mean':overlap_mean(vocal['native'],a,b,'vocal_score'),'melody_argmax_frame_fraction':float(np.mean(fm[(ft>=a)&(ft<b)])) if np.any((ft>=a)&(ft<b)) else 0.0})
 intervals=runs(cells); cues=[{'timestamp_seconds':x['start_seconds'],'label':'PHA:'+x['state'],'state':x['state'],'cell_index':x['start_cell']} for x in intervals[1:]]
 analysis={'schema_version':'v1_element_map','track':{'name':target.get('Name'),'artist':target.get('Artist'),'duration_seconds':float(sf.info(wav).duration),'audio_file':wav.name},'timing':{'pipeline':'Frozen LF Clock V1 + Anchor V2','bpm':timing['timing']['bpm'],'period_seconds':timing['timing']['period_seconds'],'anchor_shift_seconds':timing['timing']['anchor_shift_seconds'],'beat_count':len(beats),'beat_times':beats.tolist()},'vocal':{'pipeline':'keums/SingingVoiceDetection frozen','threshold':THRESHOLD,'postprocess':{'max_gap_to_merge_seconds':GAP,'min_region_duration_seconds':MIN_DUR,'mapping':'beat-cell midpoint inside stable vocal region'},'regions':[{'start_seconds':a,'end_seconds':b} for a,b in regions],'meta':vmeta},'melody':{'pipeline':'Melodic SegNet official argmax != class 0','persistence':'one bar / four beat cells','raw_beat_state':raw_m,'stable_beat_state':stable_m},'cells':cells,'combination_intervals':intervals,'candidate_cues':cues,'rekordbox':{'matched_track_id':target.get('TrackID'),'match_preflight_method':method,'color_support':'unresolved; no color emitted'},'provenance':{'input_audio':{'path':str(wav),'sha256':sha(wav)},'input_xml':{'path':str(xml),'sha256':sha(xml)},'raw_timing':'raw/timing.json','raw_vocal':'raw/vocal.json','raw_melody':'raw/melody.npz'}}
 atomic_json(OUT/'track_analysis.json',analysis); added,conflicts,method=write_xml(json.loads((OUT/'track_analysis.json').read_text()))
 with (OUT/'candidate_cues.csv').open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=['timestamp_seconds','label','state','cell_index','xml_action']);w.writeheader();w.writerows([{**x,'xml_action':'added' if x in added else 'conflict_skip'} for x in cues])
 audit(analysis)
 dist={s:sum(x['combination']==s for x in cells)/len(cells)*100 for s in ('NONE','V','M','V+M')}
 report=f'''# V1 Integrated V/M State + XML Roundtrip POC\n\n- Input fresh WAV and source XML hashes are recorded in `track_analysis.json`.\n- Vocal uses frozen threshold `{THRESHOLD:.6f}`, gap merge `{GAP}s`, and minimum duration `{MIN_DUR}s`.\n- Melody uses official `argmax != class 0`, then the frozen one-bar/four-cell persistence.\n- XML adapter reads `track_analysis.json` and writes a new XML only. It emits Type=0/Num=-1 memory cues with `PHA:` labels and intentionally omits colour.\n- Result: end-to-end technical POC completed; semantic V/M validation remains separate.\n''';(OUT/'report.md').write_text(report,encoding='utf-8')
 before=json.loads((OUT/'rekordbox_before_summary.json').read_text());after=json.loads((OUT/'rekordbox_after_summary.json').read_text())
 qa={'json_valid':True,'timing_monotonic':bool(np.all(np.diff(beats)>0)),'cells_contiguous':all(abs(cells[i]['end_seconds']-cells[i+1]['start_seconds'])<1e-9 for i in range(len(cells)-1)),'cues_on_cell_starts':all(any(abs(c['timestamp_seconds']-x['start_seconds'])<1e-9 for x in cells) for c in cues),'artifact_xml_cues_match':len(added)+len(conflicts)==len(cues),'original_audio_hash_unchanged':sha(wav)==analysis['provenance']['input_audio']['sha256'],'original_xml_hash_unchanged':sha(xml)==analysis['provenance']['input_xml']['sha256'],'original_cues_preserved':after['position_marks']>=before['position_marks'],'other_tracks_unchanged':before['all_other_tracks_canonical_sha256']==after['all_other_tracks_canonical_sha256'],'xml_parse_valid':True,'match_method':method,'conflicts':conflicts}
 atomic_json(OUT/'qa_report.md',qa)
 print(json.dumps({'beats':len(beats),'vocal_regions':len(regions),'melody_on_pct':sum(stable_m)/len(stable_m)*100,'distribution':dist,'cues_added':len(added),'conflicts':len(conflicts)},indent=2))
if __name__=='__main__':main()
