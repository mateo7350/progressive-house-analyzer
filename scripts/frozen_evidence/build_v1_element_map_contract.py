"""Build V1 element-map contract/audit from frozen Unified Layer Map outputs.

Read-only with respect to the existing map: no model, inference, detector or
threshold is invoked.  Display scaling is explicitly visual-only.
"""
from __future__ import annotations
import json, math
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'output/unified_layer_map'
OUT=ROOT/'output/v1_element_map_contract'
TRACKS=['deadly_valentine','neurotransmitter','lane8']

LANES=[
 ('VOCAL','VOCAL','semantic_candidate','vocal_probability','STRONG','Vocal evidence','Vocal-model sigmoid; not calibrated vocal presence or vocal role.'),
 ('KICK_EVIDENCE','K^','source_evidence','kick_rms','PROVISIONAL','Kick-channel source energy','DrumSep source energy; not a discrete kick event or confirmed active kick.'),
 ('BASS_EVIDENCE','B^','source_evidence','bass_rms','PROVISIONAL','Bass-stem source energy','Demucs bass-source energy; shared low-end/bleed can remain.'),
 ('SNARE_EVIDENCE','S^','source_evidence','snare_rms','PROVISIONAL','Snare-channel source energy','DrumSep source energy; not a discrete snare event.'),
 ('HIHAT_EVIDENCE','H^','source_evidence','hh_rms','PROVISIONAL','Hi-hat-channel source energy','DrumSep source energy; no closed/open distinction or hit claim.'),
 ('RIDE_EVIDENCE','R^','source_evidence','ride_rms','PROVISIONAL','Ride-channel source energy','DrumSep source energy; not a discrete ride event.'),
 ('CRASH_EVIDENCE','C^','source_evidence','crash_rms','PROVISIONAL','Crash-channel source energy','DrumSep source energy; not a discrete crash event.'),
 ('TOMS_EVIDENCE','T^','source_evidence','toms_rms','PROVISIONAL','Tom-channel source energy','DrumSep source energy; not a discrete tom event.'),
 ('OTHER_PERCUSSION_EVIDENCE','P^','source_evidence',None,'PROVISIONAL','Other percussion evidence','No independently emitted other-percussion lane exists in the frozen map.'),
 ('MELODY_EVIDENCE','M^','source_evidence','melody_probability','PROVISIONAL','Predominant-melody evidence','Exactly 1-P(no_melody); not foreground prominence, Lead, or melody presence certainty.'),
 ('HARMONIC_BACKGROUND_EVIDENCE','HB^','functional_evidence',None,'PROVISIONAL','Harmonic-background evidence vector','Four HPSS/chroma/sustain descriptors; not PAD, Chords, or Harmony present.')]

def load(): return {x:json.loads((SRC/f'{x}.json').read_text(encoding='utf-8')) for x in TRACKS}
def finite(v): return all(isinstance(x,(int,float)) and math.isfinite(x) for x in v)
def lane_record(name,abbr,level,key,status,display,meaning,data):
    records=[]
    for tid,t in data.items():
        if key:
            md=t['signal_metadata'][key]
            records.append({'track_id':tid,'raw_signal':key,'raw_unit':md['unit'],'source':md['source'],'model':md['model'],'alignment':md['alignment'],'coverage_full':all(x>=0.999999 for x in t['coverage'][key])})
    if name=='HARMONIC_BACKGROUND_EVIDENCE':
        keys=['harmonic_energy_dbfs','harmonic_to_mixture_ratio','chroma_persistence_500ms','harmonic_sustain_100ms']
        records=[{'track_id':tid,'raw_signals':keys,'raw_units':[t['signal_metadata'][k]['unit'] for k in keys],'source':t['signal_metadata'][keys[0]]['source'],'model':t['signal_metadata'][keys[0]]['model'],'alignment':t['signal_metadata'][keys[0]]['alignment'],'coverage_full':all(all(x>=0.999999 for x in t['coverage'][k]) for k in keys)} for tid,t in data.items()]
    return {'display_name':display,'internal_name':name,'abbreviation':abbr,'semantic_level':level,'status':status,'raw_mapping':records,'temporal_resolution':'one beat cell on Frozen LF Clock V1 + Anchor V2 lattice; source-native support is recorded per raw_mapping','aggregation':'duration-weighted overlap mean into [beat_i, beat_i+1)','smoothing':'none added by V1 contract','normalization':'none for contract/output; audit visual scaling only','output_range':'native raw unit/range; no product threshold','known_failure_modes':meaning,'provenance':'output/unified_layer_map/*.json and frozen source metadata','discrete_state':'CONTINUOUS_ONLY','allowed_product_claim':display+' is displayed as continuous evidence only; it is not asserted as confirmed presence, an event, or a functional role.'}
def contract(lanes):
    rows=['# V1 Element Map contract','', 'Frozen from existing Unified Layer Map artifacts. No detector, threshold, smoothing, source separation or model was changed. The DJ interprets this descriptive evidence map.','', '## Common temporal contract','', '- Axis: Frozen LF Clock V1 + Anchor V2; cells are `[beat_i, beat_i+1)` in original-master seconds.', '- Existing alignment: source-native supports are overlap-duration-weighted means into each cell.', '- No V1 temporal smoothing, normalization, threshold, active-layer state, or gap filling is introduced.', '- All lanes are `CONTINUOUS_ONLY`. The map has no defensible generic LOW/MID/HIGH or OFF/ON product state today.','', '## Lane contract','', '| Lane | Status | Level | Raw signal / unit | Product V1 | Discrete |','|---|---|---|---|---|---|']
    for x in lanes:
        raw='; '.join(sorted({r.get('raw_signal','four-component vector')+' / '+(', '.join(r.get('raw_units',[])) if 'raw_units' in r else r.get('raw_unit','not emitted')) for r in x['raw_mapping']})) or 'not emitted'
        product='show' if x['internal_name']=='VOCAL' else ('auxiliary only' if x['internal_name']=='HARMONIC_BACKGROUND_EVIDENCE' else 'broad evidence')
        rows.append(f"| {x['internal_name']} | {x['status']} | {x['semantic_level']} | {raw} | {product} | {x['discrete_state']} |")
    rows += ['', '## Claims and limitations','', '- `VOCAL` is the only relatively strong semantic-candidate lane; its sigmoid is still not calibrated presence.', '- All drum and bass lanes are source-energy evidence, not event timestamps or confirmed source activity. Stem bleed/residual low end is retained.', '- `MELODY_EVIDENCE` is exactly `1-P(no_melody)`: predominant-melody evidence, never Lead or prominence.', '- `HARMONIC_BACKGROUND_EVIDENCE` is an auxiliary vector of harmonic energy/ratio, chroma persistence and sustain. It is never PAD, Chords or Harmony-present.', '- `OTHER_PERCUSSION_EVIDENCE` is defined for contract completeness but is not emitted by the frozen map; it must not be displayed as data.', '', '## Product combinations','', '- Canonical internal notation: `K^`, `B^`, `P^`, `M^`, `V`, `HB^`; `^` means evidence/proxy, not presence.', '- No current combination is discretized: display `COMBINATION NOT YET DISCRETIZED` rather than infer membership.', '- Percussion choice: aggregate `P^` is the least misleading future product representation, but it is **not implemented** because no frozen aggregation/threshold contract exists. Keep subtypes diagnostic-only.', '- `HB^` does not participate in V1 combinations; it remains an auxiliary lane.','', '## Known aggregation inconsistencies','', '- Vocal excerpts mix reused full-track native outputs (Lane8) and bounded-excerpt frozen adapter outputs (Deadly/Neuro); scope is recorded, not normalized away.', '- Rhythmic source extractor uses centered STFT4096/hop2048 half-hop support; harmonic uses centered STFT2048/hop512; melody uses CFP ~5.805 ms; vocal native support is 50 ms. Their common lattice aggregation is consistent, but source-native resolution differs.', '', '## Next blocker','', '**Discretization contract.** It requires pre-registered semantic policy and independent validation, not another model or threshold sweep.']
    return '\n'.join(rows)+'\n'
def audit(data,lanes):
    vis=[]
    for tid,t in data.items():
        sig={x['internal_name']:t['signals'][x['raw_mapping'][0]['raw_signal']] for x in lanes if x['raw_mapping'] and 'raw_signal' in x['raw_mapping'][0]}
        sig['HARMONIC_BACKGROUND_EVIDENCE']=t['signals']['harmonic_to_mixture_ratio'] # display representative only; contract retains vector.
        vis.append({'id':tid,'track':t['track'],'audio':'../unified_layer_map/'+t['audio'],'offset':t['audio_source_offset'],'start':t['sampled_range'][0],'end':t['sampled_range'][1],'edges':t['grid']['beat_start_seconds']+[t['grid']['beat_end_seconds'][-1]],'signals':sig})
    rows=[]
    for x in lanes:
        if x['internal_name']=='OTHER_PERCUSSION_EVIDENCE': continue
        group='strong' if x['status']=='STRONG' else 'provisional'
        rows.append(f'<div class="lane {group}" data-lane="{x["internal_name"]}"><b>{x["display_name"]} <small>{x["abbreviation"]}</small></b><span title="{x["known_failure_modes"]}">what: {x["display_name"]}; not: {x["known_failure_modes"]}</span><canvas></canvas></div>')
    return f'''<!doctype html><meta charset="utf-8"><title>V1 Element Map audit</title><style>body{{font:14px system-ui;background:#11171a;color:#ecf1f1;margin:22px;max-width:1300px}}select,audio,button{{margin:7px 0;width:100%}}.legend{{background:#202b2f;padding:10px;border-radius:6px}}.lane{{border-left:5px solid #9aa6aa;background:#1a2326;margin:7px 0;padding:7px}}.strong{{border-color:#55c9ab}}.provisional{{border-color:#e4b84c}}small{{color:#aebdc1}}span{{display:block;font-size:12px;color:#bfcbce;margin:3px 0}}canvas{{width:100%;height:42px;background:#091013;cursor:pointer}}.hidden{{display:none}}#comb{{font-weight:700;padding:10px;background:#382d17}}#time{{font-variant-numeric:tabular-nums}} </style><h1>V1 Element Map - contract audit</h1><div class="legend"><b>RAW EVIDENCE</b> shows frozen continuous signals. <b>PRODUCT VIEW</b> keeps only proposed V1 dimensions; it does not invent states. Green = strong semantic candidate; amber = provisional source/proxy evidence. Hover lane text for what it does not mean.</div><label>Track<select id="track"></select></label><button id="mode">PRODUCT VIEW</button><audio id="audio" controls></audio><div id="time"></div><p id="comb">CURRENT COMBINATION: COMBINATION NOT YET DISCRETIZED</p><h2>STRONG</h2><div id="strong"></div><h2 class="provhead">PROVISIONAL</h2><div id="provisional"></div><script>const D={json.dumps(vis)};const all=`{''.join(rows)}`;let ti=0,product=false;const tr=document.querySelector('#track'),a=document.querySelector('#audio'),time=document.querySelector('#time');D.forEach((x,i)=>tr.add(new Option(x.track,i)));function draw(){{let t=D[ti], lanes=[...document.querySelectorAll('.lane')];lanes.forEach(n=>{{let k=n.dataset.lane, v=t.signals[k];n.classList.toggle('hidden',product && !['VOCAL','KICK_EVIDENCE','BASS_EVIDENCE','MELODY_EVIDENCE'].includes(k));let c=n.querySelector('canvas'),w=c.width=c.clientWidth*devicePixelRatio,h=c.height=c.clientHeight*devicePixelRatio,ctx=c.getContext('2d');ctx.clearRect(0,0,w,h);if(!v)return;let lo=Math.min(...v),hi=Math.max(...v),r=hi-lo||1;ctx.strokeStyle=n.classList.contains('strong')?'#55c9ab':'#e4b84c';ctx.lineWidth=2*devicePixelRatio;ctx.beginPath();v.forEach((z,i)=>{{let x=i*w/(v.length-1),y=h-(z-lo)/r*h; i?ctx.lineTo(x,y):ctx.moveTo(x,y)}});ctx.stroke();let p=(a.currentTime+t.offset-t.start)/(t.end-t.start);if(p>=0&&p<=1){{ctx.strokeStyle='#fff';ctx.beginPath();ctx.moveTo(p*w,0);ctx.lineTo(p*w,h);ctx.stroke()}};c.onclick=e=>{{let p=e.offsetX/c.clientWidth;a.currentTime=(t.start-t.offset)+p*(t.end-t.start);}}}});time.textContent='Original time: '+(a.currentTime+t.offset).toFixed(3)+' s';}}function mount(){{document.querySelector('#strong').innerHTML=all;document.querySelector('#provisional').append(...document.querySelectorAll('#strong .provisional'));a.src=D[ti].audio;draw()}}tr.onchange=()=>{{ti=+tr.value;mount()}};document.querySelector('#mode').onclick=()=>{{product=!product;document.querySelector('#mode').textContent=product?'RAW EVIDENCE':'PRODUCT VIEW';draw()}};a.ontimeupdate=draw;a.onseeked=draw;mount();</script>'''
def main():
    OUT.mkdir(parents=True,exist_ok=True); data=load(); lanes=[lane_record(*x,data) for x in LANES]
    (OUT/'lanes.json').write_text(json.dumps({'contract_version':'V1','frozen_source':'output/unified_layer_map','lanes':lanes,'combination_state':'COMBINATION NOT YET DISCRETIZED'},indent=2),encoding='utf-8')
    (OUT/'contract.md').write_text(contract(lanes),encoding='utf-8')
    html=audit(data,lanes).replace("document.querySelector('#strong').innerHTML=all;document.querySelector('#provisional').append", "document.querySelector('#strong').innerHTML=all;document.querySelector('#provisional').innerHTML='';document.querySelector('#provisional').append")
    (OUT/'audit.html').write_text(html,encoding='utf-8')
    issues=[]
    for tid,t in data.items():
        edges=t['grid']['beat_start_seconds']+[t['grid']['beat_end_seconds'][-1]]
        assert all(edges[i]<edges[i+1] for i in range(len(edges)-1)); assert len(t['grid']['beat_index'])==len(edges)-1
        for x in lanes:
            for r in x['raw_mapping']:
                if r['track_id']==tid and 'raw_signal' in r: assert finite(t['signals'][r['raw_signal']]) and r['coverage_full']
        issues.append(f'- {tid}: finite raw lanes, full selected-cell coverage, monotonic {len(edges)-1}-cell lattice, no introduced gap/overlap.')
    (OUT/'qa_report.md').write_text('# V1 contract audit QA\n\nPASS - read-only contract build.\n\n'+'\n'.join(issues)+'\n\n- Alignment source is each map JSON lattice metadata: Frozen LF Clock V1 + Anchor V2.\n- Determinism: same frozen JSON + this builder yields byte-stable lanes.json/contract content; audit embeds only those values.\n- No product thresholds or combination discretization were created.\n',encoding='utf-8')
if __name__=='__main__': main()
