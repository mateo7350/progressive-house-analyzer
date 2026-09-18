"""Build a read-only, local human audit from existing Rezident melody diagnostics."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "output" / "melody_rezident_zero_diagnostic_v1" / "evidence.json"
RAW = ROOT / "output" / "v1_integrated_vm_poc" / "raw" / "melody.npz"
TIMING = ROOT / "output" / "v1_integrated_vm_poc" / "raw" / "timing.json"
OUT = ROOT / "output" / "melody_human_audit_v1"
LABELS = {
    "A": "MELODÍA PROTAGONISTA CLARA",
    "B": "MELODÍA PRESENTE PERO DE FONDO / SECUNDARIA",
    "C": "ELEMENTO TONAL PERO NO LO CONSIDERO MELODÍA",
    "D": "NO ESCUCHO MELODÍA RELEVANTE",
    "E": "NO ESTOY SEGURO",
}


def raw_runs(state: np.ndarray, times: np.ndarray) -> list[dict]:
    step = float(np.median(np.diff(times))); answer, begin = [], None
    for i, value in enumerate(state):
        if value and begin is None: begin = i
        if begin is not None and (not value or i == len(state) - 1):
            end = i if not value else i + 1
            answer.append({"start_seconds": float(times[begin] - step / 2), "end_seconds": float(times[end - 1] + step / 2), "duration_seconds": float((end - begin) * step), "duration_frames": int(end - begin)})
            begin = None
    return answer


def marker_context(top: dict, runs: list[dict], edges: np.ndarray) -> dict:
    peak = float(top["peak_seconds"])
    run = next((item for item in runs if item["start_seconds"] <= peak <= item["end_seconds"]), None)
    beat = int(np.searchsorted(edges, peak, side="right") - 1)
    beat = max(0, min(beat, len(edges) - 2)); bar = beat // 4; quad = beat // 32
    return {**top, "raw_on_duration_seconds": float(run["duration_seconds"]) if run else None, "raw_on_start_seconds": float(run["start_seconds"]) if run else None, "raw_on_end_seconds": float(run["end_seconds"]) if run else None, "beat_index_zero_based": beat, "beat_number_display": beat + 1, "bar_index_zero_based": bar, "bar_number_display": bar + 1, "quadrature_index_zero_based": quad, "quadrature_number_display": quad + 1, "quadrature_start_seconds": float(edges[quad * 32]), "quadrature_end_seconds": float(edges[min((quad + 1) * 32, len(edges) - 1)])}


def write_audit(data: dict) -> None:
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = f'''<!doctype html><meta charset="utf-8"><title>Melody Human Audit V1 — Rezident</title>
<style>
body{{font:14px system-ui;background:#10141c;color:#eaf0f8;margin:18px;max-width:1500px}}h1{{margin-bottom:4px}}p,small{{color:#b7c3d3}}audio{{width:100%}}button,select{{background:#253346;color:#eaf0f8;border:1px solid #4a607a;border-radius:5px;padding:7px 10px;margin:3px;cursor:pointer}}button.active{{background:#f59e0b;color:#10141c;font-weight:700}}#overview,#detail{{position:relative;background:#182433;cursor:pointer;margin-top:9px}}.lane{{height:42px;border-bottom:1px solid #334155;position:relative}}.lane b{{position:absolute;z-index:5;left:7px;top:4px;font-size:11px;text-shadow:0 1px #000}}canvas{{position:absolute;inset:0;width:100%;height:100%}}.playhead{{position:absolute;width:2px;top:0;bottom:0;background:#fff;z-index:8;pointer-events:none}}.cue{{position:absolute;width:2px;top:0;bottom:0;background:#fbbf24;z-index:7;cursor:pointer}}.cue::before{{content:attr(data-label);position:absolute;top:1px;left:-10px;color:#10141c;background:#fbbf24;font:bold 10px system-ui;padding:1px 2px;border-radius:2px}}.region{{position:absolute;top:18px;bottom:2px;background:#38bdf8aa;z-index:3;pointer-events:none}}.quad{{position:absolute;top:0;bottom:0;border-left:1px dashed #94a3b855;z-index:2;pointer-events:none}}#layout{{display:grid;grid-template-columns:minmax(0,1fr) 410px;gap:18px}}#side{{background:#17212e;padding:12px;border-radius:8px}}table{{border-collapse:collapse;width:100%;font-size:12px}}th,td{{border-bottom:1px solid #344458;padding:5px;text-align:left;vertical-align:top}}tr.selected{{background:#31445a}}.markerbtn{{min-width:39px}}.labels button{{font-size:11px;padding:4px 6px}}#instructions{{background:#162b3f;border-left:3px solid #38bdf8;padding:9px;margin:10px 0}}@media(max-width:980px){{#layout{{grid-template-columns:1fr}}}}
</style>
<h1>Melodic SegNet — human audit de evidencia cruda</h1><p>Auditoría local, sin reclasificación: <b>raw ON</b> significa que un bin melódico ganó el argmax del modelo en ese instante. No significa automáticamente lead ni protagonista.</p>
<div id="instructions"><b>Cómo escuchar:</b> elegí M1–M10, usá <b>PLAY CONTEXT</b> (−4 s a +6 s) o <b>LOOP CONTEXT</b>, y registrá A–E. Las respuestas se guardan sólo en este navegador y no cambian el modelo.</div>
<audio id="audio" controls src="../../v1_poc_input/Rezident%20-%20It%27s%20All%20On%20You%20%28Ezequiel%20Arias%20Extended%20Mix%29%20%28feat.%20Malou%29.wav"></audio>
<div id="controls"><button id="prev">◀ PREV</button><button id="next">NEXT ▶</button><button id="playctx">PLAY CONTEXT</button><button id="loopctx">LOOP CONTEXT: OFF</button><button id="export">Export labels JSON</button><span id="now"></span></div>
<div id="layout"><main><h3>Overview completo</h3><small>Click para seek. Marcadores dorados M1–M10; líneas punteadas = cuadraturas de 32 beats / 8 bars. Curvas autoescaladas sólo para visualización.</small><div id="overview"></div><h3>Zoom del marker seleccionado (−4 s a +6 s)</h3><div id="detail"></div><div id="context"></div></main><aside id="side"><h3>Markers / evidencia</h3><table><thead><tr><th>M</th><th>Timestamp / grid</th><th>Modelo</th><th>Human label</th></tr></thead><tbody id="rows"></tbody></table></aside></div>
<script>
const D={payload},A=document.querySelector('#audio'),KEY='melody_human_audit_v1_labels';let selected=0,loop=false,raf=0;const full=D.duration_seconds;
const fmt=t=>Math.floor(t/60)+':'+(t%60).toFixed(1).padStart(4,'0'); const rel=(t,a=0,b=full)=>(t-a)/(b-a);
function labels(){{return JSON.parse(localStorage.getItem(KEY)||'{{}}')}}function saveLabel(id,v){{let x=labels();x[id]=v;localStorage.setItem(KEY,JSON.stringify(x));renderRows()}}
function lane(parent,title,curve,start=0,end=full,regions=false){{let row=document.createElement('div');row.className='lane';row.innerHTML='<b>'+title+'</b><canvas></canvas>';parent.append(row);let c=row.querySelector('canvas'),q=devicePixelRatio||1,w=c.width=c.clientWidth*q,h=c.height=c.clientHeight*q,g=c.getContext('2d');g.scale(q,q);w=c.clientWidth;h=c.clientHeight;let den=Math.max(curve.range.max-curve.range.min,1e-12);g.strokeStyle='#63d6f5';g.lineWidth=1.1;g.beginPath();curve.values.forEach((v,i)=>{{let t=i/(curve.values.length-1)*full;if(t<start||t>end)return;let X=rel(t,start,end)*w,Y=h-3-(v-curve.range.min)/den*(h-6);if(i===0||i/(curve.values.length-1)*full<start)g.moveTo(X,Y);else g.lineTo(X,Y)}});g.stroke();if(regions)for(const r of D.raw_regions){{let l=Math.max(start,r.start_seconds),rr=Math.min(end,r.end_seconds);if(rr>l){{let e=document.createElement('i');e.className='region';e.style.left=(rel(l,start,end)*100)+'%';e.style.width=(rel(rr,start,end)-rel(l,start,end))*100+'%';row.append(e)}}}}for(const qd of D.quadrature_starts)if(qd>start&&qd<end){{let x=document.createElement('i');x.className='quad';x.style.left=(rel(qd,start,end)*100)+'%';row.append(x)}}return row}}
function playhead(parent,start=0,end=full){{let p=document.createElement('i');p.className='playhead';parent.append(p);function tick(){{p.style.left=(Math.max(0,Math.min(1,rel(A.currentTime,start,end)))*100)+'%';if(!A.paused)requestAnimationFrame(tick)}};tick();return p}}
function markerLines(parent,start,end){{for(const [i,m] of D.markers.entries())if(m.peak_seconds>=start&&m.peak_seconds<=end){{let e=document.createElement('i');e.className='cue';e.dataset.label='M'+m.rank;e.style.left=(rel(m.peak_seconds,start,end)*100)+'%';e.title='M'+m.rank+' '+fmt(m.peak_seconds);e.onclick=x=>{{x.stopPropagation();select(i,true)}};parent.append(e)}}}}
function seekFrom(parent,start,end){{parent.onclick=e=>{{let r=parent.getBoundingClientRect();A.currentTime=start+(e.clientX-r.left)/r.width*(end-start);update()}}}}
function renderMain(){{let o=document.querySelector('#overview');o.innerHTML='';lane(o,'MASTER WAVEFORM',D.display.waveform);lane(o,'PREDOMINANT MELODY — RAW ON/OFF',D.display.frame_argmax,0,full,true);lane(o,'P(NO_MELODY)',D.display.p_no_melody);lane(o,'MAX P(MELODY BIN)',D.display.max_p_melody_bin);lane(o,'MARGIN: P(no) − max P(melody)',D.display.margin);markerLines(o,0,full);playhead(o);seekFrom(o,0,full);renderZoom()}}
function renderZoom(){{let m=D.markers[selected],s=Math.max(0,m.peak_seconds-4),e=Math.min(full,m.peak_seconds+6),z=document.querySelector('#detail');z.innerHTML='';lane(z,'MASTER WAVEFORM',D.display.waveform,s,e);lane(z,'RAW ON/OFF',D.display.frame_argmax,s,e,true);lane(z,'P(NO_MELODY)',D.display.p_no_melody,s,e);lane(z,'MAX P(MELODY BIN)',D.display.max_p_melody_bin,s,e);lane(z,'MARGIN',D.display.margin,s,e);markerLines(z,s,e);playhead(z,s,e);seekFrom(z,s,e);document.querySelector('#context').innerHTML='<p><b>M'+m.rank+'</b> · peak '+fmt(m.peak_seconds)+' · contexto '+fmt(s)+'–'+fmt(e)+' · beat '+m.beat_number_display+' · bar '+m.bar_number_display+' · cuadratura '+m.quadrature_number_display+' ('+fmt(m.quadrature_start_seconds)+'–'+fmt(m.quadrature_end_seconds)+').<br><small>Beat/bar/cuadratura provienen de LF Clock V1 + Anchor V2; Beat-1 global sigue siendo provisional.</small></p>'}}
function renderRows(){{let body=document.querySelector('#rows'),saved=labels();body.innerHTML='';D.markers.forEach((m,i)=>{{let tr=document.createElement('tr');if(i===selected)tr.className='selected';let duration=m.raw_on_duration_seconds===null?'—':m.raw_on_duration_seconds.toFixed(3)+' s';tr.innerHTML='<td><button class="markerbtn">M'+m.rank+'</button></td><td>'+fmt(m.peak_seconds)+'<br><small>B'+m.beat_number_display+' · bar '+m.bar_number_display+' · Q'+m.quadrature_number_display+'</small></td><td><small>P(no) '+m.p_no_melody.toFixed(6)+'<br>max M '+m.max_p_melody_bin.toFixed(6)+'<br>margin '+m.margin.toFixed(6)+'<br>raw ON '+duration+'</small></td><td class="labels"></td>';tr.querySelector('.markerbtn').onclick=()=>select(i,true);let cell=tr.querySelector('.labels');for(const code of ['A','B','C','D','E']){{let b=document.createElement('button');b.textContent=code;b.title=D.label_definitions[code];if(saved['M'+m.rank]===code)b.className='active';b.onclick=()=>saveLabel('M'+m.rank,code);cell.append(b)}}body.append(tr)}})}}
function select(i,autoplay=false){{selected=(i+D.markers.length)%D.markers.length;let m=D.markers[selected];A.currentTime=Math.max(0,m.peak_seconds-2);if(autoplay)A.play();renderRows();renderZoom();update()}}
function context(){{let m=D.markers[selected];return [Math.max(0,m.peak_seconds-4),Math.min(full,m.peak_seconds+6)]}}function playContext(){{let [s,]=context();A.currentTime=s;A.play()}}function update(){{document.querySelector('#now').textContent='Now '+fmt(A.currentTime)+' · selected M'+D.markers[selected].rank;if(!A.paused)raf=requestAnimationFrame(update)}}
document.querySelector('#prev').onclick=()=>select(selected-1,true);document.querySelector('#next').onclick=()=>select(selected+1,true);document.querySelector('#playctx').onclick=playContext;document.querySelector('#loopctx').onclick=()=>{{loop=!loop;document.querySelector('#loopctx').textContent='LOOP CONTEXT: '+(loop?'ON':'OFF');if(loop)playContext()}};document.querySelector('#export').onclick=()=>{{let blob=new Blob([JSON.stringify(labels(),null,2)],{{type:'application/json'}}),a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='melody_human_audit_labels.json';a.click()}};A.ontimeupdate=()=>{{let [s,e]=context();if(A.currentTime>=e){{if(loop)A.currentTime=s;else A.pause()}}}};A.onplay=()=>{{cancelAnimationFrame(raf);update()}};A.onpause=()=>update();A.onseeked=()=>update();document.addEventListener('keydown',e=>{{if(e.key==='ArrowLeft')select(selected-1,true);if(e.key==='ArrowRight')select(selected+1,true)}});renderMain();renderRows();update();
</script>'''
    (OUT / "audit.html").write_text(html, encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    source = json.loads(SOURCE.read_text(encoding="utf-8")); raw = np.load(RAW); timing = json.loads(TIMING.read_text(encoding="utf-8"))
    cp, times = raw["class_probability"], raw["times"].astype(float); state = (np.argmax(cp, axis=0) != 0)
    edges = np.asarray(timing["timing"]["beat_times"], dtype=float); regions = raw_runs(state, times)
    markers = [marker_context(item, regions, edges) for item in source["rezident"]["top_evidence_regions"]]
    display = source["audit_display"]["display"]
    data = {"schema_version": "melody_human_audit_v1", "scope": "read-only human audit; labels never alter model, argmax, aggregation, persistence, or track_analysis", "audio": {"relative_path": "../../v1_poc_input/Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav", "duration_seconds": float(source["pipeline_qa"]["audio_duration_seconds"])}, "source_provenance": {"diagnostic": str(SOURCE.relative_to(ROOT)).replace("\\", "/"), "raw_softmax": str(RAW.relative_to(ROOT)).replace("\\", "/"), "timing": str(TIMING.relative_to(ROOT)).replace("\\", "/"), "checkpoint_sha256": source["pipeline_qa"]["checkpoint_sha256"]}, "display": display, "raw_regions": regions, "quadrature_starts": edges[::32].tolist(), "markers": markers, "label_definitions": LABELS, "timing_note": "LF Clock V1 + Anchor V2; global Beat-1 remains provisional.", "model_semantics": {"predominant_melody": "the Melodic SegNet per-frame F0/unvoiced estimate; it is not a lead or general foreground classifier", "no_melody": "class 0, the upstream decoder's unvoiced/no-melody bin", "raw_on": "a pitch bin, rather than class 0, won the per-frame argmax", "raw_on_not": ["proof of lead identity", "proof of perceptual protagonism", "instrument identity", "claim that the whole surrounding region is melodic"]}}
    (OUT / "audit_data.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_audit(data)
    report = """# Melody Human Audit V1 — model semantics\n\nThis audit exposes existing raw Melodic SegNet evidence only. It does not change argmax, beat aggregation, persistence, or `track_analysis.json`.\n\n## What the model is detecting\n\n**Predominant melody** is the model's per-frame F0/unvoiced estimate for its decoded melodic line. Class 0 is the upstream decoder's unvoiced/no-melody bin: `MSnet/MelodyExtraction.py` sets the first centre frequency to 0 Hz before mapping the argmax to F0. A raw ON frame occurs when a pitch bin wins the official argmax over that class-0 bin.\n\nThis does **not** prove that the audible source is a lead, perceptually foreground/protagonist, an identifiable instrument, or that the full surrounding musical region is melodic. Raw ON runs can last only 0.1–0.4 s because the model makes a local frame-level F0 decision; brief pitched attacks, short contours, competing material, or unstable estimates can make a pitch bin win only briefly. The audit is intended to hear what those local decisions correspond to before any temporal-projection decision is made.\n\n## Use\n\nSelect M1–M10, use PLAY CONTEXT or LOOP CONTEXT (−4 s to +6 s), then assign one local A–E label. Labels persist only in browser localStorage and can be exported; they are human sanity feedback, not ground truth or training data.\n\nTiming labels use the frozen LF Clock V1 + Anchor V2. Quadratures are 32-beat/8-bar navigation groups; global Beat-1 remains provisional.\n"""
    (OUT / "report.md").write_text(report, encoding="utf-8")


if __name__ == "__main__": main()
