"""Build PAD FUNCTION V1 -- PROVISIONAL / UNVALIDATED diagnostic evidence.

This is deliberately an experimental consumer of frozen Unified Layer Map
evidence. It does not alter production code, recompute a separator, train a
model, or treat development intervals/BabySlakh as ground truth.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from scipy.ndimage import median_filter
from scipy.stats import theilslopes


ROOT = Path(__file__).resolve().parents[2]
MAP = ROOT / "output" / "unified_layer_map"
OUT = ROOT / "output" / "pad_v1"
VERSION = "PAD_FUNCTION_V1_PROVISIONAL_UNVALIDATED"

TRACKS = ("deadly_valentine", "neurotransmitter", "lane8")
CONTEXT_START = {
    "deadly_valentine": 57.576848072562356,
    "neurotransmitter": 123.37553287981859,
    "lane8": 74.86823129251701,
}

# These are review-navigation annotations only. They are previous development
# evidence, never training labels or a source of post-hoc rule changes.
HARD_CASES = (
    ("deadly_valentine", 90.000, 100.000, "Deadly impact / reverberant transition"),
    ("deadly_valentine", 106.000, 111.951383, "Deadly impact peak"),
    ("neurotransmitter", 125.376, 135.376, "Existing PAD candidate with groove"),
    ("neurotransmitter", 145.000, 155.000, "Neuro riser / uplift contrast"),
    ("lane8", 138.308230, 153.668228, "Lane8 predominant-melody contrast"),
    ("lane8", 153.669, 163.669, "Existing PAD candidate"),
    ("lane8", 176.000, 199.748221, "Lane8 reverse build"),
)


def clamp01(x: np.ndarray | float) -> np.ndarray:
    return np.clip(np.asarray(x, dtype=np.float64), 0.0, 1.0)


def finite(values: np.ndarray) -> np.ndarray:
    values = np.asarray(values, dtype=np.float64)
    if not np.all(np.isfinite(values)):
        raise ValueError("Frozen input contains non-finite values")
    return values


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def centered_slopes(track: str, beat_start: np.ndarray, beat_end: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Reuse the frozen transition-POC definitions on fixed 8 s beat-centered windows.

    The signal definitions (STFT 2048/hop 512, positive spectral flux, log RMS,
    Theil slope) are unchanged from run_pad_function_sanity_poc_v2.py. The
    8-second window is a neutral fixed temporal support for per-beat display,
    not selected against labels. Edges are reflected only for window indexing;
    each slope still uses available real frames.
    """
    audio, sr = sf.read(MAP / "audio" / f"{track}.wav", always_2d=True)
    y = np.mean(audio, axis=1).astype(np.float32)
    n_fft, hop = 2048, 512
    mag = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop, center=True))
    flux = np.r_[0.0, np.sqrt(np.sum(np.maximum(np.diff(mag, axis=1), 0.0) ** 2, axis=0))]
    log_rms = np.log(np.maximum(librosa.feature.rms(S=mag)[0], 1e-10))
    times = librosa.frames_to_time(np.arange(mag.shape[1]), sr=sr, hop_length=hop, n_fft=n_fft) + CONTEXT_START[track]
    centers = (beat_start + beat_end) / 2.0
    flux_out, rms_out = [], []
    half_window = 4.0
    for center in centers:
        selected = (times >= center - half_window) & (times <= center + half_window)
        # 8 seconds has hundreds of STFT frames. This guard documents the
        # invariant rather than silently emitting an unstable slope.
        if np.count_nonzero(selected) < 8:
            raise ValueError(f"Insufficient transition support at {track} {center:.3f}")
        flux_out.append(float(theilslopes(flux[selected], times[selected])[0]))
        rms_out.append(float(theilslopes(log_rms[selected], times[selected])[0]))
    return finite(np.asarray(flux_out)), finite(np.asarray(rms_out))


def contributions(data: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Apply the one pre-declared V1 scale set; no data-dependent fitting."""
    # Positive evidence uses bounded raw-unit scales consistent with the V1/V2
    # reporting units. Harmonic energy is intentionally a soft fourth term:
    # relative HPSS ratio, chroma and sustain remain meaningful when a real
    # background layer is quiet in the mixture.
    positive = {
        "sustain": clamp01((data["harmonic_sustain_100ms"] - 0.55) / 0.30),
        "harmonic_energy": clamp01((data["harmonic_energy_dbfs"] + 35.0) / 25.0),
        "harmonic_ratio": clamp01((data["harmonic_to_mixture_ratio"] - 0.75) / 0.15),
        "chroma_persistence": clamp01((data["chroma_persistence_500ms"] - 0.85) / 0.13),
    }
    # Melody is only Melodic SegNet's 1-P(no_melody): evidence of predominant
    # melody, never a continuous foreground/prominence estimate.
    negative = {
        "predominant_melody": clamp01((data["melody_probability"] - 0.10) / 0.50),
        "vocal": clamp01((data["vocal_probability"] - 0.05) / 0.55),
        # Directionality is deliberately conservative. Only a concurrent rise
        # in flux and log-RMS becomes FX contradiction; reverse/downward cases
        # stay uncertain rather than receiving an invented transition label.
        "rising_transition": np.minimum(
            clamp01(data["spectral_flux_theil_slope_per_second"] / 1.0),
            clamp01(data["log_rms_theil_slope_per_second"] / 0.02),
        ),
    }
    support = np.mean(np.stack(list(positive.values())), axis=0)
    contradiction = np.mean(np.stack(list(negative.values())), axis=0)
    raw = clamp01(support * (1.0 - contradiction))
    return {**positive, **negative, "support": support, "contradiction": contradiction, "raw_evidence": raw}


def states(evidence: np.ndarray, contradiction: np.ndarray) -> np.ndarray:
    # A genuine third state retains both middling support and conflicting cases.
    # These endpoints are fixed documentation scales, not selected for accuracy.
    result = np.full(len(evidence), "UNCERTAIN", dtype=object)
    result[(evidence >= 0.65) & (contradiction <= 0.35)] = "PAD_CANDIDATE"
    result[(evidence <= 0.35) | (contradiction >= 0.65)] = "NOT_PAD"
    return result


def build_track(track: str) -> tuple[dict[str, np.ndarray], dict]:
    source = MAP / f"{track}.npz"
    frozen = np.load(source)
    keys = (
        "harmonic_sustain_100ms", "harmonic_energy_dbfs", "harmonic_to_mixture_ratio",
        "chroma_persistence_500ms", "melody_probability", "vocal_probability",
        "kick_onset_strength", "hh_onset_strength",
    )
    values = {key: finite(frozen[key]) for key in keys}
    values["beat_index"] = np.asarray(frozen["beat_index"], dtype=int)
    values["beat_start_seconds"] = finite(frozen["beat_start_seconds"])
    values["beat_end_seconds"] = finite(frozen["beat_end_seconds"])
    flux, log_rms = centered_slopes(track, values["beat_start_seconds"], values["beat_end_seconds"])
    values["spectral_flux_theil_slope_per_second"] = flux
    values["log_rms_theil_slope_per_second"] = log_rms
    c = contributions(values)
    values.update(c)
    values["pad_evidence_v1"] = median_filter(values["raw_evidence"], size=3, mode="nearest")
    values["contradiction_smoothed"] = median_filter(values["contradiction"], size=3, mode="nearest")
    values["state"] = states(values["pad_evidence_v1"], values["contradiction_smoothed"])
    payload = {
        "track": track,
        "version": VERSION,
        "audio": f"../unified_layer_map/audio/{track}.wav",
        "source_npz": source.relative_to(ROOT).as_posix(),
        "source_npz_sha256": sha256(source),
        "signals": {key: values[key].tolist() for key in values if key not in {"state"}},
        "state": values["state"].tolist(),
    }
    return values, payload


def make_audit_technical_legacy(tracks: list[dict]) -> str:
    data = json.dumps({"version": VERSION, "tracks": tracks, "hard_cases": HARD_CASES}, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html><meta charset=\"utf-8\"><title>PAD FUNCTION V1 — PROVISIONAL / UNVALIDATED</title>
<style>body{{font:14px system-ui;max-width:1200px;margin:auto;background:#10131b;color:#e9eefb;padding:18px}}h1{{margin-bottom:4px}}.warn{{color:#ffd27c}}select,audio{{width:100%;margin:8px 0}}canvas{{width:100%;height:390px;background:#171c28;border:1px solid #34415d}}table{{border-collapse:collapse;width:100%;margin-top:12px}}td,th{{border:1px solid #34415d;padding:5px;text-align:left}}.pad{{color:#80e1b2}}.uncertain{{color:#ffd27c}}.not{{color:#ff9292}}small{{color:#b7c2da}}</style>
<h1>PAD FUNCTION V1 — PROVISIONAL / UNVALIDATED</h1><p class=warn>Evidence ≠ active layer. Development diagnostic only; not validated, production, ground truth, or reliable detector.</p>
<label>Track <select id=track></select></label><audio id=audio controls></audio><canvas id=plot width=1160 height=390></canvas>
<p><small>Positive: harmonic sustain, HPSS harmonic energy/mixture ratio, chroma persistence. Negative: predominant-melody evidence, vocal evidence, conservative rising-transition evidence. Kick/HH are context only and never veto PAD.</small></p>
<table><thead><tr><th>Hard case / navigation</th><th>Time</th><th>PAD V1</th><th>State</th><th>Why</th></tr></thead><tbody id=cases></tbody></table>
<script>const D={data};const $=q=>document.querySelector(q),sel=$('#track'),aud=$('#audio'),cv=$('#plot'),ctx=cv.getContext('2d');
D.tracks.forEach((t,i)=>sel.add(new Option(t.track,i)));function cur(){{return D.tracks[+sel.value]}}function idx(t,x){{return t.signals.beat_start_seconds.findIndex((a,i)=>x>=a&&x<t.signals.beat_end_seconds[i])}}function line(t,key,color,scale=1,offset=0){{let v=t.signals[key],w=cv.width,h=cv.height;ctx.strokeStyle=color;ctx.beginPath();v.forEach((x,i)=>{{let X=50+(w-65)*i/(v.length-1),Y=25+(h-55)*(1-(x-offset)/scale);i?ctx.lineTo(X,Y):ctx.moveTo(X,Y)}});ctx.stroke()}}function draw(){{let t=cur(),w=cv.width,h=cv.height;ctx.clearRect(0,0,w,h);ctx.fillStyle='#b7c2da';ctx.fillText('PAD V1 (white) · support (green) · contradiction (red) · sustain (cyan) · harmonic ratio (blue) · chroma (purple) · melody (orange) · vocal (pink)',12,15);ctx.strokeStyle='#34415d';for(let y=0;y<5;y++){{let Y=25+y*(h-55)/4;ctx.beginPath();ctx.moveTo(50,Y);ctx.lineTo(w-15,Y);ctx.stroke()}}line(t,'pad_evidence_v1','#fff');line(t,'support','#80e1b2');line(t,'contradiction','#ff9292');line(t,'harmonic_sustain_100ms','#66d8e8');line(t,'harmonic_to_mixture_ratio','#6b8cff');line(t,'chroma_persistence','#c889ff');line(t,'melody_probability','#ffb35c');line(t,'vocal_probability','#ff79b0');t.signals.beat_start_seconds.forEach((x,i)=>{{if(i%32===0){{ctx.fillStyle=t.state[i]==='PAD_CANDIDATE'?'#80e1b2':t.state[i]==='NOT_PAD'?'#ff9292':'#ffd27c';ctx.fillRect(50+(w-65)*i/(t.state.length-1),h-20,Math.max(2,(w-65)/t.state.length),8)}}}})}}function why(t,i){{return `support ${{t.signals.support[i].toFixed(2)}}; contradiction ${{t.signals.contradiction_smoothed[i].toFixed(2)}}; sustain ${{t.signals.harmonic_sustain_100ms[i].toFixed(2)}}; ratio ${{t.signals.harmonic_to_mixture_ratio[i].toFixed(2)}}; chroma ${{t.signals.chroma_persistence_500ms[i].toFixed(2)}}; melody ${{t.signals.melody_probability[i].toFixed(2)}}; vocal ${{t.signals.vocal_probability[i].toFixed(2)}}; FX-rise ${{t.signals.rising_transition[i].toFixed(2)}}; kick/HH context ${{t.signals.kick_onset_strength[i].toFixed(2)}}/${{t.signals.hh_onset_strength[i].toFixed(2)}}`}}function rows(){{let t=cur(),body=$('#cases');body.innerHTML='';D.hard_cases.filter(x=>x[0]===t.track).forEach(x=>{{let i=idx(t,x[1]);if(i<0)return;let tr=document.createElement('tr');tr.innerHTML=`<td>${{x[3]}}</td><td><button>${{x[1].toFixed(3)}}–${{x[2].toFixed(3)}} s</button></td><td>${{t.signals.pad_evidence_v1[i].toFixed(3)}}</td><td class="${{t.state[i]==='PAD_CANDIDATE'?'pad':t.state[i]==='NOT_PAD'?'not':'uncertain'}}">${{t.state[i]}}</td><td>${{why(t,i)}}</td>`;tr.querySelector('button').onclick=()=>aud.currentTime=x[1]-t.signals.beat_start_seconds[0];body.append(tr)}})}}function refresh(){{let t=cur();aud.src=t.audio;draw();rows()}}sel.onchange=refresh;refresh();</script>"""


def make_audit(tracks: list[dict]) -> str:
    """Human-first listening audit; it consumes frozen detector output only."""
    payload = json.dumps({"version": VERSION, "tracks": tracks, "hard_cases": HARD_CASES}, ensure_ascii=False).replace("</", "<\\/")
    html = """<!doctype html>
<html lang="es"><meta charset="utf-8"><title>PAD FUNCTION V1 — Human Sanity Check</title>
<style>
body{font:16px system-ui,sans-serif;max-width:1040px;margin:auto;padding:22px;background:#10131b;color:#eef3ff}h1{margin:0 0 4px}.sub{color:#ffc96b}select,audio{width:100%;margin:10px 0}.timeline{display:flex;height:88px;border:1px solid #435270;border-radius:8px;overflow:hidden;margin:14px 0 4px;position:relative;cursor:crosshair}.segment{border:0;border-right:1px solid #10131b;min-width:3px;cursor:default;position:relative;color:#081019;font-weight:700}.segment.clickable{cursor:pointer}.segment.clickable:hover{outline:3px solid white;z-index:1}.pad{background:#81e5b1}.uncertain{background:#ffd27c}.not{background:#ee8a8a}.playhead{position:absolute;z-index:4;top:0;bottom:0;width:3px;background:#f8fbff;box-shadow:0 0 0 1px #111827,0 0 7px #fff;pointer-events:none;transform:translateX(-50%)}.playhead::before{content:'';position:absolute;top:0;left:50%;transform:translate(-50%,-1px);border-left:7px solid transparent;border-right:7px solid transparent;border-top:9px solid #f8fbff}.axis{display:flex;justify-content:space-between;color:#b8c5dd;font-size:12px}.timeline-time{margin:7px 0 0;color:#eef3ff;font-variant-numeric:tabular-nums;font-weight:700}.nav{display:flex;gap:8px;align-items:center;margin:18px 0}.nav button,.answer button,.hard button{font:inherit;border:1px solid #536788;border-radius:7px;padding:9px 13px;background:#202a3c;color:#f4f7ff;cursor:pointer}.answer{padding:20px;border:1px solid #435270;border-radius:9px;margin:16px 0}.question{font-size:22px;font-weight:700;line-height:1.35}.answer button{font-size:18px;margin:8px 8px 0 0}.answer button.selected{outline:3px solid #fff}.meta{font-size:18px}.hard{margin-top:20px}.hard ul{padding-left:0;list-style:none}.hard li{margin:6px 0}.hard button{text-align:left;width:100%}details{margin-top:24px;border:1px solid #435270;border-radius:9px;padding:10px;background:#151b28}summary{cursor:pointer;font-weight:700}canvas{width:100%;height:260px;background:#0d111a;margin-top:12px}.why{white-space:pre-wrap;background:#0d111a;padding:12px;border-radius:7px;font-family:ui-monospace,monospace;font-size:12px}.legend{display:flex;gap:14px;font-size:13px}.sw{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:4px}.export{margin-left:auto}.notice{color:#b8c5dd;font-size:13px}
</style>
<h1>PAD FUNCTION V1 — Human Sanity Check</h1><p class="sub">PROVISIONAL / UNVALIDATED · feedback sólo para escucha humana; nunca cambia el detector.</p>
<label>Track <select id="track"></select></label><audio id="audio" controls preload="metadata"></audio>
<div class="legend"><span><i class="sw pad"></i>PAD CANDIDATE</span><span><i class="sw uncertain"></i>UNCERTAIN</span><span><i class="sw not"></i>NOT PAD</span></div>
<div id="timeline" class="timeline" aria-label="Estados temporales PAD V1"></div><div class="axis"><span id="rangeStart"></span><span id="rangeEnd"></span></div><div class="timeline-time">Tiempo actual: <span id="currentTime">0:00.0</span></div>
<div class="nav"><button id="prev">◀ anterior</button><button id="next">▶ siguiente</button><strong id="segmentInfo">Seleccioná un bloque verde o amarillo</strong><button class="export" id="export">Export JSON</button></div>
<div class="answer"><div class="question">¿Escuchás una capa armónica sostenida de fondo que acompaña sin ser la melodía protagonista?</div><div id="answerButtons"><button data-answer="SI">SÍ</button><button data-answer="NO">NO</button><button data-answer="NO_ESTOY_SEGURO">NO ESTOY SEGURO</button></div><p class="notice" id="saved">Las respuestas se guardan sólo en este navegador.</p></div>
<section class="hard"><h2>Casos difíciles</h2><p class="notice">Son accesos de escucha; no son ground truth.</p><ul id="hardCases"></ul></section>
<details><summary>Technical diagnostics</summary><p class="notice">Curvas originales preservadas para inspección técnica. Kick/HH son sólo contexto, no veto.</p><canvas id="diagnostics" width="1000" height="260"></canvas><div id="why" class="why"></div></details>
<script>
const D=__DATA__, $=q=>document.querySelector(q), storageKey='pad_function_v1_human_sanity_check';
const sel=$('#track'), audio=$('#audio'), timeline=$('#timeline'), info=$('#segmentInfo'), currentTime=$('#currentTime'); let selected=null, animationFrame=null;
D.tracks.forEach((t,i)=>sel.add(new Option(t.track,i)));
function current(){return D.tracks[+sel.value]}
function segments(t){let out=[], s=t.state, a=t.signals.beat_start_seconds, b=t.signals.beat_end_seconds, start=0;for(let i=1;i<=s.length;i++)if(i===s.length||s[i]!==s[start]){let evidence=t.signals.pad_evidence_v1.slice(start,i);out.push({startIndex:start,endIndex:i-1,start:a[start],end:b[i-1],state:s[start],evidence:evidence.reduce((x,y)=>x+y,0)/evidence.length});start=i}return out}
function eligible(t){return segments(t).filter(x=>x.state==='PAD_CANDIDATE'||x.state==='UNCERTAIN')}
function key(t,x){return `${D.version}|${t.track}|${x.start.toFixed(6)}|${x.end.toFixed(6)}|${x.state}`}
function responses(){try{return JSON.parse(localStorage.getItem(storageKey)||'{}')}catch(_){return {}}}
function persist(t,x,answer){let r=responses();r[key(t,x)]={version:D.version,track:t.track,start_seconds:x.start,end_seconds:x.end,state:x.state,pad_evidence:x.evidence,answer,saved_at:new Date().toISOString(),scope:'HUMAN_SANITY_CHECK_NOT_GROUND_TRUTH'};localStorage.setItem(storageKey,JSON.stringify(r));renderAnswer()}
function timelineBounds(){let t=current(), a=t.signals.beat_start_seconds;return {start:a[0],end:t.signals.beat_end_seconds.at(-1)}}
function formatTime(seconds){let m=Math.floor(seconds/60),s=seconds-m*60;return `${m}:${s.toFixed(1).padStart(4,'0')}`}
function updatePlayhead(){let b=timelineBounds(), masterTime=b.start+Math.max(0,audio.currentTime||0), pct=Math.max(0,Math.min(1,(masterTime-b.start)/(b.end-b.start))), marker=$('#playhead');if(marker)marker.style.left=`${pct*100}%`;currentTime.textContent=formatTime(masterTime)}
function stopAnimation(){if(animationFrame!==null){cancelAnimationFrame(animationFrame);animationFrame=null}}
function animatePlayhead(){updatePlayhead();if(!audio.paused&&!audio.ended)animationFrame=requestAnimationFrame(animatePlayhead);else animationFrame=null}
function startAnimation(){stopAnimation();animationFrame=requestAnimationFrame(animatePlayhead)}
function selectSegment(x,play=true){let t=current();selected=x;audio.currentTime=Math.max(0,x.start-t.signals.beat_start_seconds[0]);updatePlayhead();if(play)audio.play().catch(()=>{});renderSelection();drawDiagnostics()}
function renderTimeline(){let t=current(), all=segments(t), first=t.signals.beat_start_seconds[0], last=t.signals.beat_end_seconds.at(-1);timeline.innerHTML='';$('#rangeStart').textContent=first.toFixed(3)+' s';$('#rangeEnd').textContent=last.toFixed(3)+' s';all.forEach(x=>{let b=document.createElement('button'),dur=x.end-x.start;b.className='segment '+(x.state==='PAD_CANDIDATE'?'pad':x.state==='UNCERTAIN'?'uncertain':'not')+(x.state==='NOT_PAD'?'':' clickable');b.style.flexGrow=dur;b.title=`${x.start.toFixed(3)}–${x.end.toFixed(3)} s · ${x.state} · PAD evidence ${x.evidence.toFixed(3)}`;if(x.state!=='NOT_PAD')b.onclick=()=>selectSegment(x);timeline.append(b)});if(!selected||selected.start<first||selected.end>last)selected=eligible(t)[0]||segments(t)[0];renderSelection()}
function renderSelection(){let t=current(), e=eligible(t), n=e.findIndex(x=>x.start===selected.start&&x.end===selected.end&&x.state===selected.state);info.textContent=(n>=0?`Segmento ${n+1} / ${e.length}`:'Caso difícil')+` · ${selected.start.toFixed(3)}–${selected.end.toFixed(3)} s · ${selected.state} · PAD evidence ${selected.evidence.toFixed(3)}`;renderAnswer()}
function renderAnswer(){let t=current(), r=responses()[key(t,selected)]?.answer;document.querySelectorAll('#answerButtons button').forEach(b=>b.classList.toggle('selected',b.dataset.answer===r));$('#saved').textContent=r?`Respuesta guardada localmente: ${r.replaceAll('_',' ')}`:'Las respuestas se guardan sólo en este navegador.'}
function idx(t,x){return t.signals.beat_start_seconds.findIndex((a,i)=>x>=a&&x<t.signals.beat_end_seconds[i])}
function why(t,i){let s=t.signals;return `PAD evidence: ${s.pad_evidence_v1[i].toFixed(3)}\nState: ${t.state[i]}\nSupport: ${s.support[i].toFixed(3)} · contradiction: ${s.contradiction_smoothed[i].toFixed(3)}\nSustain: ${s.harmonic_sustain_100ms[i].toFixed(3)} · harmonic ratio: ${s.harmonic_to_mixture_ratio[i].toFixed(3)} · chroma: ${s.chroma_persistence_500ms[i].toFixed(3)}\nPredominant-melody evidence: ${s.melody_probability[i].toFixed(3)} · vocal: ${s.vocal_probability[i].toFixed(3)}\nFX rising evidence: ${s.rising_transition[i].toFixed(3)} (flux slope ${s.spectral_flux_theil_slope_per_second[i].toFixed(3)}, log-RMS slope ${s.log_rms_theil_slope_per_second[i].toFixed(3)})\nKick/HH context only: ${s.kick_onset_strength[i].toFixed(3)} / ${s.hh_onset_strength[i].toFixed(3)}`}
function drawDiagnostics(){let t=current(), c=$('#diagnostics'),g=c.getContext('2d'),w=c.width,h=c.height;g.clearRect(0,0,w,h);g.fillStyle='#b8c5dd';g.fillText('PAD evidence blanco · sustain cyan · harmonic ratio azul · chroma violeta · melody naranja · vocal rosa · FX rojo · kick/HH gris (contexto)',10,15);let lines=[['pad_evidence_v1','#fff'],['harmonic_sustain_100ms','#66d8e8'],['harmonic_to_mixture_ratio','#6b8cff'],['chroma_persistence_500ms','#c889ff'],['melody_probability','#ffb35c'],['vocal_probability','#ff79b0'],['rising_transition','#ff6262']];for(let [k,col] of lines){let v=t.signals[k];g.strokeStyle=col;g.beginPath();v.forEach((x,i)=>{let X=20+(w-40)*i/(v.length-1),Y=28+(h-45)*(1-x);i?g.lineTo(X,Y):g.moveTo(X,Y)});g.stroke()}let i=idx(t,selected.start);$('#why').textContent=why(t,i)}
function renderHard(){let t=current(),ul=$('#hardCases');ul.innerHTML='';D.hard_cases.filter(x=>x[0]===t.track).forEach(x=>{let li=document.createElement('li'),b=document.createElement('button'),i=idx(t,x[1]);b.textContent=`${x[1].toFixed(3)}–${x[2].toFixed(3)} s · ${x[3]}`;b.onclick=()=>selectSegment({start:x[1],end:x[2],state:t.state[i],evidence:t.signals.pad_evidence_v1[i]},true);li.append(b);ul.append(li)})}
$('#prev').onclick=()=>{let e=eligible(current()),i=e.findIndex(x=>x.start===selected.start&&x.end===selected.end);selectSegment(e[(i-1+e.length)%e.length])};$('#next').onclick=()=>{let e=eligible(current()),i=e.findIndex(x=>x.start===selected.start&&x.end===selected.end);selectSegment(e[(i+1)%e.length])};document.querySelectorAll('#answerButtons button').forEach(b=>b.onclick=()=>persist(current(),selected,b.dataset.answer));$('#export').onclick=()=>{let o={version:D.version,scope:'HUMAN_SANITY_CHECK_NOT_GROUND_TRUTH',responses:Object.values(responses())};let u=URL.createObjectURL(new Blob([JSON.stringify(o,null,2)],{type:'application/json'})),a=document.createElement('a');a.href=u;a.download='pad_v1_human_sanity_check.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),0)};function refresh(){let t=current();audio.src=t.audio;selected=null;renderTimeline();renderHard();drawDiagnostics()}sel.onchange=refresh;refresh();
/* Playhead UI only: mapping audio-local time back to the detector's real master-time bounds. */
(()=>{const timeLabel=$('#currentTime');let frame=null;
function bounds(){let t=current();return {start:t.signals.beat_start_seconds[0],end:t.signals.beat_end_seconds.at(-1)}}
function textTime(x){let m=Math.floor(x/60),s=x-m*60;return `${m}:${s.toFixed(1).padStart(4,'0')}`}
function sync(){let b=bounds(),master=b.start+Math.max(0,audio.currentTime||0),pct=Math.max(0,Math.min(1,(master-b.start)/(b.end-b.start))),marker=$('#playhead');if(!marker){marker=document.createElement('i');marker.id='playhead';marker.className='playhead';timeline.append(marker)}marker.style.left=`${pct*100}%`;timeLabel.textContent=textTime(master)}
function stop(){if(frame!==null){cancelAnimationFrame(frame);frame=null}}
function tick(){sync();if(!audio.paused&&!audio.ended)frame=requestAnimationFrame(tick);else frame=null}
function start(){stop();frame=requestAnimationFrame(tick)}
audio.addEventListener('play',start);audio.addEventListener('pause',()=>{stop();sync()});audio.addEventListener('ended',()=>{stop();sync()});audio.addEventListener('seeking',sync);audio.addEventListener('seeked',sync);audio.addEventListener('timeupdate',sync);audio.addEventListener('loadedmetadata',sync);
timeline.addEventListener('click',event=>{if(event.target.closest('.segment.clickable'))return;let rect=timeline.getBoundingClientRect(),ratio=Math.max(0,Math.min(1,(event.clientX-rect.left)/rect.width)),b=bounds();audio.currentTime=(b.start+ratio*(b.end-b.start))-b.start;sync()});
sel.addEventListener('change',()=>{stop();audio.currentTime=0;requestAnimationFrame(sync)});document.addEventListener('click',event=>{if(event.target.closest('#prev,#next,#hardCases'))requestAnimationFrame(sync)});sync();
})();
</script></html>"""
    return html.replace("__DATA__", payload)


def write_summary(track: str, values: dict[str, np.ndarray], writer: csv.DictWriter) -> None:
    keys = (
        "beat_index", "beat_start_seconds", "beat_end_seconds", "pad_evidence_v1", "state",
        "support", "contradiction_smoothed", "sustain", "harmonic_energy", "harmonic_ratio",
        "chroma_persistence", "predominant_melody", "vocal", "rising_transition",
        "harmonic_sustain_100ms", "harmonic_energy_dbfs", "harmonic_to_mixture_ratio",
        "chroma_persistence_500ms", "melody_probability", "vocal_probability",
        "spectral_flux_theil_slope_per_second", "log_rms_theil_slope_per_second",
        "kick_onset_strength", "hh_onset_strength",
    )
    for i in range(len(values["beat_index"])):
        row = {"track": track}
        for key in keys:
            value = values[key][i]
            row[key] = str(value) if key == "state" else f"{float(value):.9f}"
        writer.writerow(row)


def babyslakh_regression() -> list[dict]:
    """Apply frozen V1 to historical summaries only; no audio/models are run."""
    source = ROOT / "output" / "pad_external_holdout_babyslakh" / "summary.csv"
    rows = list(csv.DictReader(source.open(encoding="utf-8")))
    out = []
    for row in rows:
        data = {key: np.asarray([float(row[key])]) for key in (
            "harmonic_sustain_100ms", "harmonic_energy_dbfs", "harmonic_to_mixture_ratio",
            "chroma_persistence_500ms", "melody_probability", "vocal_probability",
            "spectral_flux_theil_slope_per_second", "log_rms_theil_slope_per_second",
        )}
        c = contributions(data)
        evidence = float(c["raw_evidence"][0]); contradiction = float(c["contradiction"][0])
        state = states(np.asarray([evidence]), np.asarray([contradiction]))[0]
        out.append({"id": row["id"], "proxy": row["proxy"], "pad_evidence_v1": f"{evidence:.9f}",
                    "contradiction": f"{contradiction:.9f}", "state": state,
                    "note": "Historical MIDI-program proxy; DOES_NOT_GENERALIZE; not used to modify V1"})
    with (OUT / "babyslakh_regression.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=out[0].keys()); writer.writeheader(); writer.writerows(out)
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    spec = {
        "version": VERSION,
        "status": "PROVISIONAL_UNVALIDATED_DEVELOPMENT_DIAGNOSTIC",
        "features_positive": ["harmonic_sustain_100ms", "harmonic_energy_dbfs", "harmonic_to_mixture_ratio", "chroma_persistence_500ms"],
        "features_negative": ["melody_probability (predominant melody evidence = 1-P(no_melody), not prominence)", "vocal_probability", "spectral_flux_theil_slope_per_second", "log_rms_theil_slope_per_second"],
        "context_only_not_rule_inputs": ["kick_onset_strength", "hh_onset_strength"],
        "transformations": "Bound each raw signal through the fixed affine scales below; positive support is the four-term mean; contradiction is the three-term mean; raw evidence = support*(1-contradiction).",
        "scales": {"sustain": "clip((x-0.55)/0.30)", "harmonic_energy_dbfs": "clip((x+35)/25)", "harmonic_ratio": "clip((x-0.75)/0.15)", "chroma": "clip((x-0.85)/0.13)", "melody": "clip((x-0.10)/0.50)", "vocal": "clip((x-0.05)/0.55)", "flux_rise": "clip(flux_slope/1.0)", "log_rms_rise": "clip(log_rms_slope/0.02)", "transition": "min(flux_rise, log_rms_rise)"},
        "smoothing": "Median filter size 3 beat cells, mode=nearest; no parameter selection/tuning.",
        "states": {"PAD_CANDIDATE": "smoothed evidence >= 0.65 AND smoothed contradiction <= 0.35", "NOT_PAD": "smoothed evidence <= 0.35 OR smoothed contradiction >= 0.65", "UNCERTAIN": "all remaining cells, including conflict/midrange"},
        "groove_veto": False,
        "limitations": ["No external functional PAD ground truth exists in this workflow.", "V2 concluded NEED_MORE_EVIDENCE; transition FX separation was partial.", "BabySlakh program proxies historically DOES_NOT_GENERALIZE and are regression documentation only.", "Evidence is not active-layer presence, source separation, validated detection, or production output."],
    }
    (OUT / "rule_spec.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    records, audit_tracks = [], []
    fields = ("track", "beat_index", "beat_start_seconds", "beat_end_seconds", "pad_evidence_v1", "state", "support", "contradiction_smoothed", "sustain", "harmonic_energy", "harmonic_ratio", "chroma_persistence", "predominant_melody", "vocal", "rising_transition", "harmonic_sustain_100ms", "harmonic_energy_dbfs", "harmonic_to_mixture_ratio", "chroma_persistence_500ms", "melody_probability", "vocal_probability", "spectral_flux_theil_slope_per_second", "log_rms_theil_slope_per_second", "kick_onset_strength", "hh_onset_strength")
    with (OUT / "summary.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader()
        for track in TRACKS:
            values, payload = build_track(track)
            write_summary(track, values, writer)
            records.append((track, values)); audit_tracks.append(payload)
    regression = babyslakh_regression()
    (OUT / "audit.html").write_text(make_audit(audit_tracks), encoding="utf-8")
    counts = {track: {state: int(np.count_nonzero(values["state"] == state)) for state in ("PAD_CANDIDATE", "UNCERTAIN", "NOT_PAD")} for track, values in records}
    report = f"""# PAD FUNCTION V1 — PROVISIONAL / UNVALIDATED

## Scope

Diagnostic temporal evidence over the three frozen Unified Layer Map masters.
It is not production, ground truth, a validated/reliable detector, source
separation, or active-layer presence. No model, dataset, classifier, training,
feature search, or post-hoc adjustment was used.

## Frozen rule

Positive support is the mean of bounded harmonic sustain, harmonic energy,
harmonic/mixture ratio and chroma persistence. Contradiction is the mean of
predominant-melody evidence, vocal evidence and a conservative concurrent
flux/log-RMS rising-transition indication; evidence is `support*(1-contradiction)`.
Three-beat median smoothing precedes the documented three-state decision.

Kick and hi-hat onset strength are visual/audit context only: **groove is never
a veto** and does not enter support, contradiction or state.

## Rule details

See `rule_spec.json` for scales, state logic, smoothing and limitations. The two
trajectory fields reuse the existing transition-POC formulas with a fixed 8 s
centered support on the prepared masters. `melody_probability` is only
`1-P(no_melody)`, evidence of predominant melody; it is never described as a
prominence score.

## Audited masters and hard cases

- Masters: Deadly Valentine, Neurotransmitter, A Little While / Lane8.
- Hard navigation cases: Deadly impact/reverberant transition and impact peak;
  Neuro PAD-with-groove and riser; Lane8 foreground-melody contrast, PAD
  candidate, and reverse build.
- State-cell counts: `{json.dumps(counts, ensure_ascii=False)}`.

## BabySlakh historical regression

V1 was frozen before this step. It consumes the prior six-row summary only and
does not rerun audio inference. The historical conclusion remains
**DOES_NOT_GENERALIZE**: these are MIDI-program (`Synth Pad`/`Synth Lead`)
proxies, not human functional PAD labels. Output: `babyslakh_regression.csv`.

## Limitations

The existing development selection is partially circular; difficult harmonic
transitions can overlap PAD support; and no clean external audio functional-GT
holdout exists. `UNCERTAIN` is intentional rather than a failed binary decision.
Human audit is required before interpreting any candidate state perceptually.
"""
    (OUT / "report.md").write_text(report, encoding="utf-8")
    print(json.dumps({"version": VERSION, "tracks": len(TRACKS), "state_counts": counts, "babyslakh_rows": len(regression)}))


if __name__ == "__main__":
    main()
