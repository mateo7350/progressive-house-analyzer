"""Build a read-only Element Map quadrature prototype from preserved Rezident evidence."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "element_map_v1_prototype"
INTEGRATED = ROOT / "output" / "v1_integrated_vm_poc" / "track_analysis.json"
MELODY = ROOT / "output" / "v1_integrated_vm_poc" / "raw" / "melody.npz"
CONTINUOUS = ROOT / "output" / "continuous_evidence_rezident_poc_v1" / "evidence.json"
MASTER = ROOT / "output" / "master_physical_features_poc_v1" / "evidence.json"
WAVE = ROOT / "output" / "melody_human_audit_v1" / "audit_data.json"


def overlap_coverage(regions: list[dict], start: float, end: float) -> float:
    return sum(max(0.0, min(end, r["end_seconds"]) - max(start, r["start_seconds"])) for r in regions) / (end - start)


def melody_regions_and_frames(
    winning_bins: np.ndarray,
    times: np.ndarray,
    frequencies: np.ndarray,
    winning_probability: np.ndarray,
    no_melody_probability: np.ndarray,
) -> tuple[list[dict], list[dict]]:
    """Expose the official argmax decoder data without a new decision rule."""
    state = winning_bins != 0
    step = float(np.median(np.diff(times)))
    out: list[dict] = []
    frames = [
        {
            "time_seconds": float(times[i]),
            "winning_pitch_bin": int(winning_bins[i]),
            "f0_hz": float(frequencies[winning_bins[i]]),
            "winning_probability": float(winning_probability[i]),
            "no_melody_probability": float(no_melody_probability[i]),
        }
        for i in np.flatnonzero(state)
    ]
    start_index: int | None = None
    for i, on in enumerate(state):
        if on and start_index is None:
            start_index = i
        if start_index is not None and (not on or i == len(state) - 1):
            end_index = i if not on else i + 1
            indices = np.arange(start_index, end_index)
            f0 = frequencies[winning_bins[indices]]
            wp = winning_probability[indices]
            p0 = no_melody_probability[indices]
            out.append({
                "start_seconds": float(times[start_index] - step / 2),
                "end_seconds": float(times[end_index - 1] + step / 2),
                "duration_seconds": float((end_index - start_index) * step),
                "frame_count": int(end_index - start_index),
                "winning_pitch_bins": np.unique(winning_bins[indices]).astype(int).tolist(),
                "f0_hz_min": float(np.min(f0)),
                "f0_hz_max": float(np.max(f0)),
                "winning_probability_min": float(np.min(wp)),
                "winning_probability_max": float(np.max(wp)),
                "no_melody_probability_min": float(np.min(p0)),
                "no_melody_probability_max": float(np.max(p0)),
            })
            start_index = None
    return out, frames


def html(data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return f'''<!doctype html><meta charset="utf-8"><title>Element Map V1 - Rezident</title>
<style>
:root{{color-scheme:dark}}body{{font:14px system-ui,sans-serif;background:#0f1720;color:#edf3fa;margin:18px;max-width:1550px}}h1{{margin:0}}p,.muted,small{{color:#aebed0}}audio{{width:100%;margin:12px 0}}button{{background:#223248;color:#edf3fa;border:1px solid #49647f;border-radius:6px;padding:7px 11px;margin:2px;cursor:pointer}}button.active{{background:#fbbf24;color:#13202d;font-weight:700}}#layout{{display:grid;grid-template-columns:minmax(0,1fr) 350px;gap:18px}}#map{{background:#172230;border:1px solid #2d4055;border-radius:9px;padding:12px}}#quadbar{{height:42px;display:flex;margin:8px 0 4px;overflow:hidden;border-radius:6px}}.quad{{position:relative;flex:1;min-width:0;border:0;border-right:1px solid #0c121a;border-radius:0;background:#2a3d52;padding:2px;color:#cbd5e1;font-size:10px}}.quad.selected{{background:#fbbf24;color:#13202d;font-weight:800}}#wave,#lanes{{position:relative}}.track{{height:58px;position:relative;background:#111b28;border-bottom:1px solid #33465d;cursor:pointer;overflow:hidden}}.name{{position:absolute;left:8px;top:5px;z-index:5;font-size:11px;font-weight:700;text-shadow:0 1px 2px #000}}canvas{{position:absolute;inset:0;width:100%;height:100%}}.grid{{position:absolute;top:0;bottom:0;border-left:1px solid #93a4b533;pointer-events:none;z-index:4}}#playhead{{position:absolute;width:2px;top:0;bottom:0;background:#fff;z-index:10;pointer-events:none}}#side{{background:#172230;border:1px solid #2d4055;border-radius:9px;padding:12px;max-height:78vh;overflow:auto}}table{{border-collapse:collapse;width:100%;font-size:12px}}th,td{{padding:5px;border-bottom:1px solid #30445c;text-align:left}}tr.sel{{background:#314b65}}.coverage{{font-variant-numeric:tabular-nums}}.legend{{display:flex;gap:12px;flex-wrap:wrap;margin:6px 0;color:#bdcce0;font-size:12px}}.dot{{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:4px}}#selected{{padding:9px;background:#11263a;border-left:3px solid #fbbf24;margin:10px 0}}@media(max-width:980px){{#layout{{grid-template-columns:1fr}}#side{{max-height:none}}}}
</style>
<h1>Element Map V1</h1><p>Rezident - It’s All On You (Ezequiel Arias Extended Mix). Evidencia por cuadraturas de 32 beats / 8 bars. La app describe; el DJ decide.</p>
<audio id="audio" controls src="../../v1_poc_input/Rezident%20-%20It%27s%20All%20On%20You%20%28Ezequiel%20Arias%20Extended%20Mix%29%20%28feat.%20Malou%29.wav"></audio>
<div><button id="play">PLAY QUADRATURE</button><button id="loop">LOOP QUADRATURE: OFF</button><span id="now" class="muted"></span></div>
<div id="selected"></div><div id="layout"><main id="map"><h3>Quadrature timeline</h3><div id="quadbar"></div><small>Click una cuadratura para ir a su inicio. Q1 comienza en el primer beat del Anchor; la última termina en el final del audio.</small><h3>Audio</h3><div id="wave"></div><h3>Evidence lanes</h3><div class="legend"><span><i class="dot" style="background:#f472b6"></i>Vocal coverage</span><span><i class="dot" style="background:#38bdf8"></i>Melody RAW coverage</span><span><i class="dot" style="background:#facc15"></i>HPSS energy</span><span><i class="dot" style="background:#a78bfa"></i>Harmonic ratio</span><span><i class="dot" style="background:#34d399"></i>Chroma / sustain</span><span><i class="dot" style="background:#fb923c"></i>Rhythmic onset / flux</span></div><div id="lanes"></div><p class="muted">Las curvas Harmonic Texture y Rhythmic están autoescaladas sólo para visualización. No son estados ON/OFF, no son PAD ni drums, y no se comparan entre tracks.</p></main><aside id="side"><h3>Product view</h3><p class="muted">Sólo Vocal y Melody RAW muestran cobertura. Ningún porcentaje declara “presencia” por sí mismo.</p><table><thead><tr><th>Q</th><th>Start - End</th><th>VOCAL</th><th>MELODY RAW</th></tr></thead><tbody id="rows"></tbody></table></aside></div>
<script>
const D={payload},A=document.querySelector('#audio');let selected=0,loop=false,raf=0;const full=D.duration_seconds;
const fmt=t=>Math.floor(t/60)+':'+(t%60).toFixed(1).padStart(4,'0');const pct=x=>(x*100).toFixed(1)+'%';
const clamp=x=>Math.max(0,Math.min(1,x));const rel=t=>clamp(t/full);
function grid(parent){{for(const q of D.quadratures){{let x=document.createElement('i');x.className='grid';x.style.left=(rel(q.start_seconds)*100)+'%';parent.append(x)}}}}
function canvasTrack(parent,name,curves,opts={{}}){{let row=document.createElement('div');row.className='track';row.title=opts.title||name;row.innerHTML='<span class="name">'+name+'</span><canvas></canvas>';parent.append(row);let c=row.querySelector('canvas'),d=devicePixelRatio||1,w=c.width=c.clientWidth*d,h=c.height=c.clientHeight*d,g=c.getContext('2d');g.scale(d,d);w=c.clientWidth;h=c.clientHeight;
 for(const curve of curves){{let a=curve.values,lo=Math.min(...a),hi=Math.max(...a),den=Math.max(hi-lo,1e-12);g.strokeStyle=curve.color;g.lineWidth=1.15;g.beginPath();for(let i=0;i<a.length;i++){{let x=i/(a.length-1)*w,y=h-3-(a[i]-lo)/den*(h-7);i?g.lineTo(x,y):g.moveTo(x,y)}}g.stroke()}}grid(row);row.onclick=e=>{{let r=row.getBoundingClientRect();A.currentTime=clamp((e.clientX-r.left)/r.width)*full;update()}};return row}}
function coverageTrack(parent,name,key,color){{let row=document.createElement('div');row.className='track';row.title=name+' coverage per Anchor beat; intensity is exact fraction 0-1.';row.innerHTML='<span class="name">'+name+'</span>';D.beats.forEach((b,i)=>{{let e=document.createElement('i');e.style.cssText='position:absolute;top:19px;bottom:3px;left:'+(rel(b.start_seconds)*100)+'%;width:'+((b.end_seconds-b.start_seconds)/full*100)+'%;background:'+color+';opacity:'+D.beat_coverage[key][i]+';';row.append(e)}});grid(row);row.onclick=e=>{{let r=row.getBoundingClientRect();A.currentTime=clamp((e.clientX-r.left)/r.width)*full;update()}};return row}}
function build(){{let qb=document.querySelector('#quadbar');D.quadratures.forEach((q,i)=>{{let b=document.createElement('button');b.className='quad';b.textContent='Q'+String(q.number).padStart(2,'0');b.title='Q'+q.number+' '+fmt(q.start_seconds)+' - '+fmt(q.end_seconds);b.onclick=()=>select(i);qb.append(b)}});let w=document.querySelector('#wave');canvasTrack(w,'WAVEFORM',[{{values:D.waveform.values,color:'#94a3b8'}}],{{title:'Waveform; click to seek'}});let lanes=document.querySelector('#lanes');coverageTrack(lanes,'VOCAL - frozen-state coverage','vocal','#f472b6');coverageTrack(lanes,'MELODY RAW - official argmax coverage','melody_raw','#38bdf8');canvasTrack(lanes,'HARMONIC TEXTURE - HPSS energy / ratio / chroma / sustain',[{{values:D.tonal.harmonic_energy_dbfs,color:'#facc15'}},{{values:D.tonal.harmonic_to_mixture_ratio,color:'#a78bfa'}},{{values:D.tonal.chroma_persistence_500ms,color:'#34d399'}},{{values:D.tonal.harmonic_sustain_100ms,color:'#5eead4'}}],{{title:'Continuous HPSS/chroma/sustain evidence; independently visual-scaled.'}});canvasTrack(lanes,'RHYTHMIC - master onset / positive flux',[{{values:D.rhythmic.onset_strength,color:'#fb923c'}},{{values:D.rhythmic.positive_spectral_flux,color:'#fbbf24'}}],{{title:'Continuous master transient evidence; independently visual-scaled.'}});let p=document.createElement('i');p.id='playhead';document.querySelector('#map').append(p);renderRows();update()}}
function renderRows(){{let body=document.querySelector('#rows');body.innerHTML='';D.quadratures.forEach((q,i)=>{{let tr=document.createElement('tr');if(i===selected)tr.className='sel';tr.innerHTML='<td><button>Q'+String(q.number).padStart(2,'0')+'</button></td><td>'+fmt(q.start_seconds)+' - '+fmt(q.end_seconds)+'</td><td class="coverage">'+pct(q.vocal_coverage)+'</td><td class="coverage">'+pct(q.melody_raw_coverage)+'</td>';tr.querySelector('button').onclick=()=>select(i);body.append(tr)}})}}
function select(i){{selected=i;A.currentTime=D.quadratures[i].start_seconds;renderRows();document.querySelectorAll('.quad').forEach((x,j)=>x.classList.toggle('selected',j===selected));update()}}
function update(){{let q=D.quadratures[selected];document.querySelector('#selected').innerHTML='<b>Q'+String(q.number).padStart(2,'0')+'</b> &nbsp; '+fmt(q.start_seconds)+' - '+fmt(q.end_seconds)+' &nbsp; | &nbsp; Vocal coverage <b>'+pct(q.vocal_coverage)+'</b> &nbsp; | &nbsp; Melody RAW coverage <b>'+pct(q.melody_raw_coverage)+'</b>';document.querySelector('#now').textContent='Now '+fmt(A.currentTime);document.querySelector('#playhead').style.left=(rel(A.currentTime)*100)+'%';if(!A.paused)raf=requestAnimationFrame(update)}}
function playQuadrature(){{A.currentTime=D.quadratures[selected].start_seconds;A.play()}}document.querySelector('#play').onclick=playQuadrature;document.querySelector('#loop').onclick=()=>{{loop=!loop;document.querySelector('#loop').textContent='LOOP QUADRATURE: '+(loop?'ON':'OFF');if(loop)playQuadrature()}};A.ontimeupdate=()=>{{let q=D.quadratures[selected];if(A.currentTime>=q.end_seconds){{if(loop)A.currentTime=q.start_seconds;else A.pause()}}}};A.onplay=()=>{{cancelAnimationFrame(raf);update()}};A.onseeked=update;A.onpause=update;build();select(0);
</script>'''


def redesigned_html(data: dict) -> str:
    """DJ-first presentation; all technical curves are opt-in debug content."""
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    page = r'''<!doctype html><meta charset="utf-8"><title>Element Map V1 - Rezident</title>
<style>
:root{color-scheme:dark}body{font:15px system-ui,sans-serif;background:#0d131d;color:#f0f5fa;margin:0 auto;padding:28px;max-width:1420px}h1{font-size:24px;margin:0}h2{font-size:16px;margin:0 0 10px}.sub{color:#9dafc3;margin:5px 0 18px}audio{width:100%;margin:10px 0}button{background:#25364c;color:#f4f7fb;border:1px solid #526a84;border-radius:6px;padding:8px 12px;cursor:pointer;margin-right:5px}button.active{background:#fbbf24;color:#102033;font-weight:700}.panel{background:#151f2c;border:1px solid #2b3d52;border-radius:10px;padding:15px;margin-top:14px}.muted{color:#a9b9ca;font-size:13px}#current{background:#102a3e;border-left:4px solid #fbbf24;padding:10px 12px;margin:12px 0;font-size:16px}.timeline{position:relative;background:#101925;cursor:pointer;overflow:hidden}.wave{height:150px;border-radius:7px 7px 0 0}.lane{height:46px;border-top:1px solid #2a3b50}.lane-name{position:absolute;top:7px;left:10px;z-index:8;font-size:12px;font-weight:800;text-shadow:0 1px 2px #000}.region{position:absolute;top:20px;bottom:5px;border-radius:3px;z-index:3;pointer-events:none}.vocal{background:#ec4899}.melody{background:#38bdf8}.grid{position:absolute;top:0;bottom:0;border-left:1px solid #9aaec555;z-index:6;pointer-events:none}.qlabel{position:absolute;top:4px;z-index:7;color:#cdd9e8;font-size:10px;background:#101925cc;padding:1px 3px;border-radius:2px;cursor:pointer}.qlabel.current{background:#fbbf24;color:#132234;font-weight:800}.playhead{position:absolute;width:2px;top:0;bottom:0;background:#fff;z-index:12;pointer-events:none}canvas{position:absolute;inset:0;width:100%;height:100%}#debug{display:none}.debug-lane{height:48px;position:relative;background:#101925;border-top:1px solid #2a3b50}.debug-lane b{position:absolute;left:8px;top:6px;z-index:2;font-size:11px}pre{white-space:pre-wrap;color:#b9c7d8;font-size:12px;margin:0}@media(max-width:700px){body{padding:14px}.wave{height:110px}.qlabel{font-size:8px}}
</style>
<h1>Element Map</h1><p class="sub">Rezident — It’s All On You (Ezequiel Arias Extended Mix)</p>
<audio id="audio" controls src="../../v1_poc_input/Rezident%20-%20It%27s%20All%20On%20You%20%28Ezequiel%20Arias%20Extended%20Mix%29%20%28feat.%20Malou%29.wav"></audio>
<div><button id="playq">PLAY QUADRATURE</button><button id="loopq">LOOP QUADRATURE: OFF</button><button id="debugbtn">SHOW DEBUG</button></div>
<div id="current"></div>
<main class="panel"><h2>Timeline</h2><p class="muted">Click cualquier punto para buscar. Click Q01, Q02… para ir al inicio de esa cuadratura.</p><div id="main" class="timeline"><div id="wave" class="wave"></div><div id="vocal" class="lane"><span class="lane-name">VOCAL</span></div><div id="melody" class="lane"><span class="lane-name">MELODY</span></div><i id="playhead" class="playhead"></i></div></main>
<section id="debug" class="panel"><h2>Debug evidence</h2><p class="muted">Desarrollo solamente. Curvas autoescaladas para visualización; no son estados ni comparables entre tracks.</p><div id="coverage"></div><div id="debugcurves"></div><h3>Provenance</h3><pre id="provenance"></pre></section>
<script>
const D=__PAYLOAD__,A=document.querySelector('#audio'),full=D.duration_seconds;let loop=false,raf=0;
const fmt=t=>Math.floor(t/60)+':'+(t%60).toFixed(1).padStart(4,'0'),rel=t=>Math.max(0,Math.min(1,t/full)),pct=x=>(x*100).toFixed(1)+'%';
function grid(parent){for(const [i,q] of D.quadratures.entries()){let g=document.createElement('i');g.className='grid';g.style.left=(rel(q.start_seconds)*100)+'%';parent.append(g);let l=document.createElement('button');l.className='qlabel';l.textContent='Q'+String(q.number).padStart(2,'0');l.title=fmt(q.start_seconds)+' → '+fmt(q.end_seconds);l.style.left=(rel(q.start_seconds)*100)+'%';l.onclick=e=>{e.stopPropagation();A.currentTime=q.start_seconds;update()};parent.append(l)}}
function drawWave(){let box=document.querySelector('#wave'),c=document.createElement('canvas');box.append(c);let scale=devicePixelRatio||1,w=c.width=c.clientWidth*scale,h=c.height=c.clientHeight*scale,g=c.getContext('2d');g.scale(scale,scale);let v=D.waveform.values,lo=D.waveform.range.min,hi=D.waveform.range.max,den=Math.max(hi-lo,1e-12);g.strokeStyle='#9aafc4';g.lineWidth=1;g.beginPath();v.forEach((x,i)=>{let xx=i/(v.length-1)*w,yy=h/2-(x-lo)/den*(h*.78)+h*.39;i?g.lineTo(xx,yy):g.moveTo(xx,yy)});g.stroke()}
function addRegions(id,regions,klass){let box=document.querySelector(id);for(const r of regions){let e=document.createElement('i');e.className='region '+klass;e.style.left=(rel(r.start_seconds)*100)+'%';e.style.width=Math.max((r.end_seconds-r.start_seconds)/full*100,.12)+'%';e.title=fmt(r.start_seconds)+' → '+fmt(r.end_seconds)+' (actual duration '+(r.end_seconds-r.start_seconds).toFixed(3)+' s)';box.append(e)}}
function buildMain(){drawWave();addRegions('#vocal',D.vocal_regions,'vocal');addRegions('#melody',D.melody_raw_regions,'melody');grid(document.querySelector('#main'));document.querySelector('#main').onclick=e=>{let r=e.currentTarget.getBoundingClientRect();A.currentTime=rel((e.clientX-r.left)/r.width*full)*full;update()}}
function currentQ(t){if(t<D.quadratures[0].start_seconds)return D.quadratures[0];return D.quadratures.find(q=>t>=q.start_seconds&&t<q.end_seconds)||D.quadratures[D.quadratures.length-1]}
function update(){let q=currentQ(A.currentTime),hasV=q.vocal_coverage>0,hasM=q.melody_raw_coverage>0;document.querySelector('#current').innerHTML='<b>Q'+String(q.number).padStart(2,'0')+'</b> &nbsp; '+fmt(q.start_seconds)+' → '+fmt(q.end_seconds)+'<br><span class="muted">VOCAL: <b>'+ (hasV?'detected':'not detected') +'</b> &nbsp; · &nbsp; MELODY: <b>'+ (hasM?'detected':'not detected') +'</b></span>';document.querySelector('#playhead').style.left=(rel(A.currentTime)*100)+'%';document.querySelectorAll('.qlabel').forEach((x,i)=>x.classList.toggle('current',D.quadratures[i]===q));if(!A.paused)raf=requestAnimationFrame(update)}
function playQ(){A.currentTime=currentQ(A.currentTime).start_seconds;A.play()}document.querySelector('#playq').onclick=playQ;document.querySelector('#loopq').onclick=()=>{loop=!loop;document.querySelector('#loopq').textContent='LOOP QUADRATURE: '+(loop?'ON':'OFF');if(loop)playQ()};A.ontimeupdate=()=>{let q=currentQ(A.currentTime);if(A.currentTime>=q.end_seconds){if(loop)A.currentTime=q.start_seconds;else A.pause()}};A.onplay=()=>{cancelAnimationFrame(raf);update()};A.onpause=update;A.onseeked=update;
function curve(parent,name,values,color){let row=document.createElement('div');row.className='debug-lane';row.innerHTML='<b>'+name+'</b><canvas></canvas>';parent.append(row);let c=row.querySelector('canvas'),s=devicePixelRatio||1,w=c.width=c.clientWidth*s,h=c.height=c.clientHeight*s,g=c.getContext('2d');g.scale(s,s);let lo=Math.min(...values),hi=Math.max(...values),den=Math.max(hi-lo,1e-12);g.strokeStyle=color;g.beginPath();values.forEach((v,i)=>{let x=i/(values.length-1)*w,y=h-3-(v-lo)/den*(h-7);i?g.lineTo(x,y):g.moveTo(x,y)});g.stroke();grid(row)}
function buildDebug(){let c=document.querySelector('#coverage');let rows='<h3>Coverage by quadrature</h3><pre>';for(const q of D.quadratures)rows+='Q'+String(q.number).padStart(2,'0')+'  '+fmt(q.start_seconds)+' → '+fmt(q.end_seconds)+'   Vocal '+pct(q.vocal_coverage)+'   Melody RAW '+pct(q.melody_raw_coverage)+'\n';c.innerHTML=rows+'</pre>';let d=document.querySelector('#debugcurves');curve(d,'HPSS harmonic energy (dBFS)',D.tonal.harmonic_energy_dbfs,'#facc15');curve(d,'Harmonic ratio',D.tonal.harmonic_to_mixture_ratio,'#a78bfa');curve(d,'Chroma persistence',D.tonal.chroma_persistence_500ms,'#34d399');curve(d,'Harmonic sustain',D.tonal.harmonic_sustain_100ms,'#5eead4');curve(d,'Master onset strength',D.rhythmic.onset_strength,'#fb923c');curve(d,'Positive spectral flux',D.rhythmic.positive_spectral_flux,'#f97316');document.querySelector('#provenance').textContent=JSON.stringify(D.provenance,null,2)}
document.querySelector('#debugbtn').onclick=()=>{let d=document.querySelector('#debug'),on=d.style.display!=='block';d.style.display=on?'block':'none';document.querySelector('#debugbtn').textContent=on?'HIDE DEBUG':'SHOW DEBUG';if(on&&!d.dataset.built){buildDebug();d.dataset.built='1'}};buildMain();update();
</script>'''
    return page.replace("__PAYLOAD__", payload)


def zoomed_html(data: dict) -> str:
    """Single-scroll, horizontally zoomable DJ-first rendering."""
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    page = r'''<!doctype html><meta charset="utf-8"><title>Element Map V1 - Rezident</title>
<style>
:root{color-scheme:dark}body{font:15px system-ui,sans-serif;background:#0d131d;color:#f0f5fa;margin:0 auto;padding:28px;max-width:1420px}h1{font-size:24px;margin:0}h2{font-size:16px;margin:0 0 9px}.sub,.muted{color:#aab9c9}.sub{margin:5px 0 16px}audio{width:100%;margin:8px 0}button{background:#25364c;color:#f4f7fb;border:1px solid #526a84;border-radius:6px;padding:8px 12px;cursor:pointer;margin:2px 5px 2px 0}button.active{background:#fbbf24;color:#102033;font-weight:700}.panel{background:#151f2c;border:1px solid #2b3d52;border-radius:10px;padding:15px;margin-top:14px}#current{background:#102a3e;border-left:4px solid #fbbf24;padding:10px 12px;margin:12px 0;font-size:16px}.scroll{overflow-x:auto;overflow-y:hidden;border:1px solid #2c4056;border-radius:7px;background:#0f1824}.content{position:relative;min-width:100%}.qheader{height:31px;position:relative;background:#1b2a3c;border-bottom:1px solid #405974}.qheader.beat-labels{height:48px}.qbutton{position:absolute;top:3px;transform:translateX(2px);font-size:10px;padding:3px 5px;margin:0;border-radius:3px;background:#344b64;color:#dce7f3;white-space:nowrap;z-index:9}.qbutton.current{background:#fbbf24;color:#102033;font-weight:800}.beat-label{position:absolute;bottom:2px;font-size:9px;color:#92a9c2;transform:translateX(-2px);z-index:8}.body{position:relative}.wave{height:154px;position:relative;background:#101925}.lane{height:48px;position:relative;background:#111c29;border-top:1px solid #2c4157}.lane-name{position:absolute;top:6px;left:10px;z-index:10;font-size:12px;font-weight:800;text-shadow:0 1px 2px #000}.help{display:inline-block;margin-left:6px;width:15px;height:15px;line-height:15px;border:1px solid #91a9c2;border-radius:50%;text-align:center;font-size:10px;font-weight:700;color:#dce7f3;cursor:help}.region{position:absolute;top:20px;bottom:5px;border-radius:3px;z-index:3;pointer-events:none}.vocal{background:#ec4899}.melody{background:#38bdf8}.beat{position:absolute;top:0;bottom:0;border-left:1px solid #a6b9cf;z-index:5;pointer-events:none;opacity:.08}.downbeat{border-left-width:1px;border-left-color:#cdd9e8;opacity:.28}.quadgrid{position:absolute;top:0;bottom:0;border-left:2px solid #fbbf24;z-index:7;pointer-events:none;opacity:.9}.playhead{position:absolute;width:2px;top:0;bottom:0;background:#fff;z-index:20;pointer-events:none;box-shadow:0 0 4px #fff}canvas{position:absolute;inset:0;width:100%;height:100%}#debug{display:none;margin-top:0;border-top:1px solid #395069}.debughead{padding:12px 15px 4px}.debug-lane{height:120px;position:relative;background:#101925;border-top:1px solid #2a3b50}.debug-lane b{position:absolute;left:8px;top:6px;z-index:10;font-size:11px}pre{white-space:pre-wrap;color:#b9c7d8;font-size:12px;margin:0;padding:0 15px 15px}.coverage{padding:0 15px 12px}@media(max-width:700px){body{padding:14px}.wave{height:110px}.qbutton{font-size:8px;padding:2px}.lane{height:44px}}
</style>
<h1>Element Map</h1><p class="sub">Rezident — It’s All On You (Ezequiel Arias Extended Mix)</p>
<audio id="audio" controls src="../../v1_poc_input/Rezident%20-%20It%27s%20All%20On%20You%20%28Ezequiel%20Arias%20Extended%20Mix%29%20%28feat.%20Malou%29.wav"></audio>
<div><button id="playq">PLAY QUADRATURE</button><button id="loopq">LOOP QUADRATURE: OFF</button><button id="zoomout">ZOOM −</button><button id="zoomin">ZOOM +</button><button id="zoomreset">RESET ZOOM</button><button id="debugbtn">SHOW DEBUG</button><span id="zoomlabel" class="muted"></span></div>
<div id="current"></div><main class="panel"><h2>Timeline</h2><p class="muted">Click cualquier punto para seek. Waveform y Vocal comparten el mismo eje temporal. Click Q01, Q02… para ir al comienzo.</p><div id="scroll" class="scroll"><div id="content" class="content"><div id="qheader" class="qheader"></div><div id="body" class="body"><div id="wave" class="wave"></div><div id="vocal" class="lane"><span class="lane-name">VOCAL</span></div><i id="playhead" class="playhead"></i></div><section id="debug"><div class="debughead"><h2>Debug evidence</h2><p class="muted"><b>Melodic SegNet research signal — rejected for product Melody V1.</b> Curvas autoescaladas: no son estados ni comparables entre tracks.</p></div><div id="coverage" class="coverage"></div><div id="debugcurves"></div><h3 style="padding:0 15px">Provenance</h3><pre id="provenance"></pre></section></div></div></main>
<script>
const D=__PAYLOAD__,A=document.querySelector('#audio'),full=D.duration_seconds,MAX_ZOOM=8;let zoom=1,loop=false,raf=0,debugBuilt=false;
const fmt=t=>Math.floor(t/60)+':'+(t%60).toFixed(1).padStart(4,'0'),rel=t=>Math.max(0,Math.min(1,t/full)),pct=x=>(x*100).toFixed(1)+'%';
const scroll=document.querySelector('#scroll'),content=document.querySelector('#content'),body=document.querySelector('#body');
function currentQ(t){if(t<D.quadratures[0].start_seconds)return D.quadratures[0];return D.quadratures.find(q=>t>=q.start_seconds&&t<q.end_seconds)||D.quadratures[D.quadratures.length-1]}
function addTimingGrid(parent,labels=false){let beatOpacity=zoom>=4?.55:zoom>=2?.25:.08;for(const b of D.beats){let e=document.createElement('i');e.className='beat '+(b.beat_in_bar===1?'downbeat':'');e.style.left=(rel(b.start_seconds)*100)+'%';e.style.opacity=b.beat_in_bar===1?Math.max(beatOpacity,.28):beatOpacity;parent.append(e);if(labels&&zoom>=4){let x=document.createElement('i');x.className='beat-label';x.textContent=b.beat_in_bar;x.style.left=(rel(b.start_seconds)*100)+'%';parent.append(x)}}for(const q of D.quadratures){let e=document.createElement('i');e.className='quadgrid';e.style.left=(rel(q.start_seconds)*100)+'%';parent.append(e)}}
function buildHeader(){let h=document.querySelector('#qheader');h.innerHTML='';h.classList.toggle('beat-labels',zoom>=4);for(const q of D.quadratures){let b=document.createElement('button');b.className='qbutton';b.textContent='Q'+String(q.number).padStart(2,'0');b.title='Q'+String(q.number).padStart(2,'0')+'\n'+fmt(q.start_seconds)+' → '+fmt(q.end_seconds);b.style.left=(rel(q.start_seconds)*100)+'%';b.onclick=()=>{A.currentTime=q.start_seconds;update()};h.append(b)}addTimingGrid(h,true)}
function drawWave(){let box=document.querySelector('#wave');box.querySelectorAll('canvas,.beat,.quadgrid').forEach(x=>x.remove());let c=document.createElement('canvas');box.append(c);let scale=devicePixelRatio||1,w=c.width=c.clientWidth*scale,h=c.height=c.clientHeight*scale,g=c.getContext('2d');g.scale(scale,scale);let v=D.waveform.values,lo=D.waveform.range.min,hi=D.waveform.range.max,den=Math.max(hi-lo,1e-12);g.strokeStyle='#9aafc4';g.lineWidth=1;g.beginPath();v.forEach((x,i)=>{let xx=i/(v.length-1)*w,yy=h*.89-(x-lo)/den*h*.78;i?g.lineTo(xx,yy):g.moveTo(xx,yy)});g.stroke();addTimingGrid(box)}
function addRegions(id,regions,klass,label){let box=document.querySelector(id);box.querySelectorAll('.region,.beat,.quadgrid').forEach(x=>x.remove());let minPct=2/Math.max(box.clientWidth,1)*100;for(const r of regions){let duration=r.duration_seconds??(r.end_seconds-r.start_seconds),e=document.createElement('i');e.className='region '+klass;e.style.left=(rel(r.start_seconds)*100)+'%';e.style.width=Math.max((r.end_seconds-r.start_seconds)/full*100,minPct)+'%';let meta='';if(klass==='melody'&&r.winning_pitch_bins){let bins=r.winning_pitch_bins.join(', '),f0=r.f0_hz_min===r.f0_hz_max?r.f0_hz_min.toFixed(1):r.f0_hz_min.toFixed(1)+'–'+r.f0_hz_max.toFixed(1);meta='\nwinning pitch bin: '+bins+'\nestimated F0: '+f0+' Hz\nwinning P: '+r.winning_probability_min.toFixed(4)+'–'+r.winning_probability_max.toFixed(4)+'\nP(NO_MELODY): '+r.no_melody_probability_min.toFixed(4)+'–'+r.no_melody_probability_max.toFixed(4)}e.title=label+'\nstart: '+fmt(r.start_seconds)+'\nend: '+fmt(r.end_seconds)+'\nduration: '+duration.toFixed(3)+' s'+meta;box.append(e)}addTimingGrid(box)}
function redrawMain(){drawWave();addRegions('#vocal',D.vocal_regions,'vocal','VOCAL');if(debugBuilt)buildDebug()}
function applyZoom(keepTime=true){let before=A.currentTime;let width=Math.max(scroll.clientWidth,scroll.clientWidth*zoom);content.style.width=width+'px';document.querySelector('#zoomlabel').textContent='Zoom '+zoom.toFixed(1)+'×';buildHeader();redrawMain();update(false);if(keepTime)ensureVisible(before,false)}
function ensureVisible(t,smooth=true){let x=rel(t)*content.clientWidth,left=scroll.scrollLeft,right=left+scroll.clientWidth;if(x<left+35||x>right-35)scroll.scrollTo({left:Math.max(0,x-scroll.clientWidth*.45),behavior:smooth?'smooth':'auto'})}
function update(auto=true){let q=currentQ(A.currentTime),hasV=q.vocal_coverage>0;document.querySelector('#current').innerHTML='<b>Q'+String(q.number).padStart(2,'0')+'</b> &nbsp; '+fmt(q.start_seconds)+' → '+fmt(q.end_seconds)+'<br><span class="muted">VOCAL: <b>'+ (hasV?'detected':'not detected') +'</b></span>';document.querySelector('#playhead').style.left=(rel(A.currentTime)*100)+'%';document.querySelectorAll('.qbutton').forEach((x,i)=>x.classList.toggle('current',D.quadratures[i]===q));if(auto&&!A.paused){ensureVisible(A.currentTime);raf=requestAnimationFrame(update)}}
function seekAt(e){let r=body.getBoundingClientRect();A.currentTime=rel((e.clientX-r.left)/r.width*full)*full;update(false)}body.onclick=seekAt;
function playQ(){A.currentTime=currentQ(A.currentTime).start_seconds;A.play()}document.querySelector('#playq').onclick=playQ;document.querySelector('#loopq').onclick=()=>{loop=!loop;document.querySelector('#loopq').textContent='LOOP QUADRATURE: '+(loop?'ON':'OFF');if(loop)playQ()};document.querySelector('#zoomin').onclick=()=>{zoom=Math.min(MAX_ZOOM,zoom*2);applyZoom()};document.querySelector('#zoomout').onclick=()=>{zoom=Math.max(1,zoom/2);applyZoom()};document.querySelector('#zoomreset').onclick=()=>{zoom=1;applyZoom()};scroll.addEventListener('wheel',e=>{if(e.shiftKey){scroll.scrollLeft+=e.deltaY;return}e.preventDefault();let oldWidth=content.clientWidth,cursor=(e.clientX-scroll.getBoundingClientRect().left+scroll.scrollLeft)/oldWidth,oldZoom=zoom;zoom=Math.max(1,Math.min(MAX_ZOOM,zoom*(e.deltaY<0?1.25:0.8)));if(zoom===oldZoom)return;applyZoom(false);let newLeft=cursor*content.clientWidth-(e.clientX-scroll.getBoundingClientRect().left);scroll.scrollLeft=Math.max(0,newLeft)},{passive:false});A.ontimeupdate=()=>{let q=currentQ(A.currentTime);if(A.currentTime>=q.end_seconds){if(loop)A.currentTime=q.start_seconds;else A.pause()}};A.onplay=()=>{cancelAnimationFrame(raf);update()};A.onpause=()=>update(false);A.onseeked=()=>{update(false);ensureVisible(A.currentTime)};
function curve(parent,name,values,color){let row=document.createElement('div');row.className='debug-lane';row.innerHTML='<b>'+name+'</b><canvas></canvas>';parent.append(row);let c=row.querySelector('canvas'),s=devicePixelRatio||1,w=c.width=c.clientWidth*s,h=c.height=c.clientHeight*s,g=c.getContext('2d');g.scale(s,s);let lo=Math.min(...values),hi=Math.max(...values),den=Math.max(hi-lo,1e-12);g.strokeStyle=color;g.beginPath();values.forEach((v,i)=>{let x=i/(values.length-1)*w,y=h-3-(v-lo)/den*(h-7);i?g.lineTo(x,y):g.moveTo(x,y)});g.stroke();addTimingGrid(row)}
function pitchTrace(parent){let row=document.createElement('div');row.className='debug-lane';row.innerHTML='<b>MELODY PITCH TRACE — raw winning frames only</b><canvas></canvas>';parent.append(row);let c=row.querySelector('canvas'),s=devicePixelRatio||1,w=c.width=c.clientWidth*s,h=c.height=c.clientHeight*s,g=c.getContext('2d');g.scale(s,s);let f=D.melody_raw_frames,lo=Math.min(...f.map(x=>x.f0_hz)),hi=Math.max(...f.map(x=>x.f0_hz)),den=Math.max(hi-lo,1e-12);g.fillStyle='#38bdf8';for(const x of f){let px=rel(x.time_seconds)*w,py=h-4-(x.f0_hz-lo)/den*(h-10);g.fillRect(px,py,1.4,1.4)}addTimingGrid(row)}
function buildDebug(){let c=document.querySelector('#coverage');let rows='<h3>Coverage by quadrature</h3><pre>';for(const q of D.quadratures)rows+='Q'+String(q.number).padStart(2,'0')+'  '+fmt(q.start_seconds)+' → '+fmt(q.end_seconds)+'   Vocal '+pct(q.vocal_coverage)+'   Melody RAW '+pct(q.melody_raw_coverage)+'\n';c.innerHTML=rows+'</pre>';let d=document.querySelector('#debugcurves');d.innerHTML='';pitchTrace(d);curve(d,'HPSS harmonic energy (dBFS)',D.tonal.harmonic_energy_dbfs,'#facc15');curve(d,'Harmonic ratio',D.tonal.harmonic_to_mixture_ratio,'#a78bfa');curve(d,'Chroma persistence',D.tonal.chroma_persistence_500ms,'#34d399');curve(d,'Harmonic sustain',D.tonal.harmonic_sustain_100ms,'#5eead4');curve(d,'Master onset strength',D.rhythmic.onset_strength,'#fb923c');curve(d,'Positive spectral flux',D.rhythmic.positive_spectral_flux,'#f97316');document.querySelector('#provenance').textContent=JSON.stringify(D.provenance,null,2)}
document.querySelector('#debugbtn').onclick=()=>{let d=document.querySelector('#debug'),on=d.style.display!=='block';d.style.display=on?'block':'none';document.querySelector('#debugbtn').textContent=on?'HIDE DEBUG':'SHOW DEBUG';if(on){debugBuilt=true;buildDebug()}};window.addEventListener('resize',()=>applyZoom(false));buildHeader();applyZoom(false);update(false);
</script>'''
    return page.replace("__PAYLOAD__", payload)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    analysis = json.loads(INTEGRATED.read_text(encoding="utf-8"))
    continuous = json.loads(CONTINUOUS.read_text(encoding="utf-8"))
    master = json.loads(MASTER.read_text(encoding="utf-8"))
    wave = json.loads(WAVE.read_text(encoding="utf-8"))
    raw = np.load(MELODY)
    beats = np.asarray(analysis["timing"]["beat_times"], dtype=float)
    duration = float(analysis["track"]["duration_seconds"])
    frame_times = raw["times"].astype(float)
    winning_bins = np.argmax(raw["class_probability"], axis=0)
    frame_on = winning_bins != 0
    frequencies = raw["frequencies"].astype(float).copy()
    # Upstream MelodyExtraction maps class 0 to 0 Hz before its F0 output.
    frequencies[0] = 0.0
    winning_probability = raw["class_probability"][winning_bins, np.arange(len(winning_bins))]
    no_melody_probability = raw["class_probability"][0]
    melody_regions, melody_frames = melody_regions_and_frames(
        winning_bins, frame_times, frequencies, winning_probability, no_melody_probability
    )
    regions = analysis["vocal"]["regions"]
    beat_rows, vocal_beat, melody_beat = [], [], []
    for i, (start, end) in enumerate(zip(beats[:-1], beats[1:])):
        mask = (frame_times >= start) & (frame_times < end)
        vocal = overlap_coverage(regions, float(start), float(end))
        melody = float(np.mean(frame_on[mask])) if mask.any() else 0.0
        beat_rows.append({"index": i, "beat_number": i + 1, "bar_number": i // 4 + 1, "beat_in_bar": i % 4 + 1, "start_seconds": float(start), "end_seconds": float(end)})
        vocal_beat.append(vocal); melody_beat.append(melody)
    quads = []
    for qstart in range(0, len(beat_rows), 32):
        cells = beat_rows[qstart:qstart + 32]
        start = cells[0]["start_seconds"]
        end = duration if qstart + 32 >= len(beat_rows) else cells[-1]["end_seconds"]
        cell_indices = range(qstart, qstart + len(cells))
        total_cell_seconds = sum(beat_rows[j]["end_seconds"] - beat_rows[j]["start_seconds"] for j in cell_indices)
        vocal = sum(vocal_beat[j] * (beat_rows[j]["end_seconds"] - beat_rows[j]["start_seconds"]) for j in range(qstart, qstart + len(cells))) / total_cell_seconds
        # raw frames use their native support, so its coverage is a frame fraction, never a new threshold.
        mask = (frame_times >= start) & (frame_times < end)
        melody = float(np.mean(frame_on[mask])) if mask.any() else 0.0
        quads.append({"number": len(quads) + 1, "start_seconds": float(start), "end_seconds": float(end), "vocal_coverage": float(vocal), "melody_raw_coverage": melody})
    tonal = continuous["signals"]["tonal"]["values"]
    transients = master["master_transients"]["values"]
    data = {
        "schema_version": "element_map_v1_prototype",
        "scope": "read-only evidence display; no new state, threshold, tuning, model, or cue export",
        "track": analysis["track"]["name"], "duration_seconds": duration,
        "timing": {"pipeline": "LF Clock V1 + Anchor V2", "quadrature_beats": 32, "quadrature_bars": 8, "note": "global Beat-1 remains provisional"},
        "quadratures": quads, "beats": beat_rows,
        "vocal_regions": regions, "melody_raw_regions": melody_regions, "melody_raw_frames": melody_frames,
        "beat_coverage": {"vocal": vocal_beat, "melody_raw": melody_beat},
        "tonal": {k: tonal[k] for k in ("harmonic_energy_dbfs", "harmonic_to_mixture_ratio", "chroma_persistence_500ms", "harmonic_sustain_100ms")},
        "rhythmic": {"onset_strength": transients["onset_strength"], "positive_spectral_flux": transients["spectral_flux"]},
        "waveform": wave["display"]["waveform"],
        "provenance": {"vocal": "v1_integrated_vm_poc/track_analysis.json: frozen SingingVoiceDetection threshold 0.554449", "melody": "v1_integrated_vm_poc/raw/melody.npz: official argmax != class 0", "harmonic": "continuous_evidence_rezident_poc_v1/evidence.json", "rhythmic": "master_physical_features_poc_v1/evidence.json"},
        "limitations": ["Vocal coverage is a frozen existing state coverage, not prominence.", "Melody RAW coverage is a raw official argmax frame fraction; no one-bar persistence.", "Harmonic Texture and Rhythmic are continuous evidence, not ON/OFF categories.", "Canvas scaling is visual-only and must not be compared across tracks."]
    }
    (OUT / "data.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT / "element_map.html").write_text(zoomed_html(data), encoding="utf-8")
    report = """# Element Map V1 — first product-facing quadrature prototype

Read-only local prototype for Rezident. It reuses frozen LF Clock V1 + Anchor V2 and groups its 748 anchored beat cells into 24 quadratures of 32 beats/8 bars (the final quadrature is partial at the audio end).

- **Vocal** is coverage of the existing SingingVoiceDetection state using the frozen `0.554449` threshold and unchanged postprocess.
- **Melody RAW** is native-frame coverage from Melodic SegNet official `argmax != class 0`; no one-bar persistence is applied.
- **Harmonic Texture** exposes HPSS ratio plus chroma/sustain curves only. It is not PAD, background, or an ON/OFF state.
- **Rhythmic** exposes direct-master onset and positive spectral flux only. It is not drum detection, event count, or an ON/OFF state.

Canvas lanes are independently auto-scaled for readability; raw values and provenance remain in `data.json`. This prototype intentionally makes no claim about prominence, compatibility, clash, mixing, Energy, or whether a coverage percentage equals “presence.” No Rekordbox XML is produced.
"""
    (OUT / "report.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
