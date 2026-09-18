"""Read-only Top-3 salience audit over existing Basic Pitch raw output."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "output" / "basic_pitch_harmonic_poc_v1"
OUT = ROOT / "output" / "basic_pitch_top3_validation_v1"


def reduce_mean(values: np.ndarray, n: int = 3000) -> np.ndarray:
    edges = np.linspace(0, len(values), n + 1, dtype=int)
    return np.asarray([values[edges[i] : edges[i + 1]].mean() if edges[i] < edges[i + 1] else 0 for i in range(n)])


def cv(values: np.ndarray) -> float:
    return float(np.std(values) / np.mean(values))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    raw = np.load(SOURCE / "basic_pitch_model_output_raw.npz")
    old = json.loads((SOURCE / "audit_data.json").read_text(encoding="utf-8"))
    note = raw["model_note"]
    midi = raw["note_midi"]
    times = raw["frame_times_seconds"]
    high = note[:, midi >= 48]
    top3 = np.partition(high, -3, axis=1)[:, -3:].mean(axis=1)
    old_mean = raw["mid_high_activation"]
    low = raw["low_activation"]
    summaries = []
    starts = old["quadrature_starts_seconds"]
    beats = json.loads((ROOT / "output" / "perceptual_layer_model_v1" / "track_analysis.json").read_text(encoding="utf-8"))["timing"]["beat_times_seconds"]
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else beats[(i * 32) + 31]
        mask = (times >= start) & (times < end)
        summaries.append({"quadrature": i + 1, "start_seconds": start, "end_seconds": end,
                          "top3_mean": float(np.mean(top3[mask])),
                          "previous_mean": float(np.mean(old_mean[mask]))})
    previous = np.asarray([q["previous_mean"] for q in summaries])
    current = np.asarray([q["top3_mean"] for q in summaries])
    data = {
        "audio_relative_path": old["audio_relative_path"], "duration_seconds": old["duration_seconds"],
        "waveform_abs_mean": old["waveform_abs_mean"], "low_overview": reduce_mean(low).tolist(),
        "previous_mean_overview": reduce_mean(old_mean).tolist(), "top3_overview": reduce_mean(top3).tolist(),
        "quadrature_starts_seconds": starts, "quadrature_summaries": summaries,
        "operation": "For each frame, mean of the three highest model_output['note'] activations over C3–C8.",
        "diagnostic_split": "C3 / MIDI 48 / 130.813 Hz; unchanged and non-product.",
        "variation": {"previous_mid_high_mean_cv": cv(previous), "top3_cv": cv(current),
                      "top3_min": float(current.min()), "top3_median": float(np.median(current)), "top3_max": float(current.max())},
    }
    (OUT / "audit_data.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    emb = json.dumps(data, separators=(",", ":"))
    html = f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>Basic Pitch Top-3 salience audit</title>
<style>*{{box-sizing:border-box}}body{{margin:0;background:#10131a;color:#ecf1f8;font:14px system-ui,sans-serif}}main{{max-width:1500px;margin:auto;padding:24px}}h1{{margin:0;font-size:21px}}p{{color:#a9b5c5}}button{{padding:7px 12px;color:#fff;background:#273248;border:1px solid #51617a;border-radius:5px}}#time{{margin-left:10px;font-variant-numeric:tabular-nums}}#scroll{{overflow-x:auto;border:1px solid #2e394b;background:#171d28;margin-top:16px}}#tl{{position:relative;height:575px;min-width:100%;cursor:crosshair}}canvas{{position:absolute;left:0;width:100%;pointer-events:none}}#wave{{top:36px;height:92px}}#low{{top:170px;height:92px}}#mean{{top:304px;height:92px}}#top3{{top:438px;height:92px}}.label{{position:absolute;left:8px;z-index:4;background:#10131ade;padding:3px 5px;font-size:12px;font-weight:bold}}#a{{top:40px}}#b{{top:174px;color:#f8bd67}}#c{{top:308px;color:#9eaebf}}#d{{top:442px;color:#75d0ed}}.q{{position:absolute;top:0;bottom:0;border-left:1px solid #78869b99;z-index:2;pointer-events:none}}.q b{{position:absolute;top:5px;left:4px;font-size:11px;white-space:nowrap;color:#cad4e2}}#ph{{position:absolute;top:0;bottom:0;width:2px;background:#fff;z-index:10;pointer-events:none}}#stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:8px;margin-top:14px}}.s{{background:#1a2230;border:1px solid #334055;border-radius:5px;padding:9px;font-variant-numeric:tabular-nums}}</style><body><main><h1>Basic Pitch — MID/HIGH Top-3 salience</h1><p>Read-only sanity check. No threshold, MIDI, onset, contour, classifier, or product decision. Compare the new blue lane against the former gray mean.</p><audio id="audio" controls preload="metadata" src="{data['audio_relative_path']}"></audio> <button id="reset">RESET ZOOM</button><span id="time">0:00.0</span><div id="scroll"><div id="tl"><canvas id="wave"></canvas><canvas id="low"></canvas><canvas id="mean"></canvas><canvas id="top3"></canvas><div class="label" id="a">WAVEFORM</div><div class="label" id="b">LOW — existing reference</div><div class="label" id="c">MID/HIGH MEAN — previous</div><div class="label" id="d">MID/HIGH TOP-3 SALIENCE — new</div><div id="ph"></div></div></div><div id="stats"></div></main><script>const D={emb},a=document.querySelector('#audio'),s=document.querySelector('#scroll'),tl=document.querySelector('#tl'),ph=document.querySelector('#ph'),te=document.querySelector('#time');let z=1;const fm=t=>Math.floor(t/60)+':'+(t%60).toFixed(1).padStart(4,'0');function cw(){{return Math.max(s.clientWidth,Math.round(s.clientWidth*z))}}function draw(id,v,col){{let c=document.querySelector('#'+id),r=c.getBoundingClientRect(),d=devicePixelRatio||1,w=Math.round(r.width*d),h=Math.round(r.height*d),x=c.getContext('2d'),m=Math.max(...v,1e-12);c.width=w;c.height=h;x.beginPath();v.forEach((q,i)=>{{let X=i/(v.length-1)*w,Y=h-4-q/m*(h-8);i?x.lineTo(X,Y):x.moveTo(X,Y)}});x.lineTo(w,h);x.lineTo(0,h);x.closePath();x.fillStyle=col+'44';x.fill();x.beginPath();v.forEach((q,i)=>{{let X=i/(v.length-1)*w,Y=h-4-q/m*(h-8);i?x.lineTo(X,Y):x.moveTo(X,Y)}});x.strokeStyle=col;x.lineWidth=1.5*d;x.stroke()}}function upd(){{ph.style.left=(Math.min(a.currentTime||0,D.duration_seconds)/D.duration_seconds*100)+'%';te.textContent=fm(a.currentTime||0)}}function render(){{tl.style.width=cw()+'px';document.querySelectorAll('.q').forEach(x=>x.remove());D.quadrature_starts_seconds.forEach((t,i)=>{{let e=document.createElement('div');e.className='q';e.style.left=t/D.duration_seconds*100+'%';e.innerHTML='<b>Q'+String(i+1).padStart(2,'0')+'</b>';tl.append(e)}});draw('wave',D.waveform_abs_mean,'#9da9b9');draw('low',D.low_overview,'#f8bd67');draw('mean',D.previous_mean_overview,'#9eaebf');draw('top3',D.top3_overview,'#75d0ed');upd()}}a.onloadedmetadata=a.ontimeupdate=a.onseeked=upd;tl.onclick=e=>{{let r=tl.getBoundingClientRect();a.currentTime=Math.max(0,Math.min(D.duration_seconds,(e.clientX-r.left)/r.width*D.duration_seconds));upd()}};s.addEventListener('wheel',e=>{{if(e.shiftKey){{s.scrollLeft+=e.deltaY;e.preventDefault();return}}e.preventDefault();let p=(s.scrollLeft+e.clientX-s.getBoundingClientRect().left)/tl.clientWidth;z=Math.max(1,Math.min(8,z*(e.deltaY<0?1.22:1/1.22)));render();s.scrollLeft=p*tl.clientWidth-(e.clientX-s.getBoundingClientRect().left)}},{{passive:false}});document.querySelector('#reset').onclick=()=>{{z=1;render();s.scrollLeft=0}};D.quadrature_summaries.forEach(q=>{{let e=document.createElement('div');e.className='s';e.innerHTML='<b>Q'+String(q.quadrature).padStart(2,'0')+'</b><br>Top-3 '+q.top3_mean.toFixed(4)+'<br><small>Previous '+q.previous_mean.toFixed(4)+'</small>';e.onclick=()=>{{a.currentTime=q.start_seconds;upd()}};document.querySelector('#stats').append(e)}});new ResizeObserver(render).observe(s);render();</script></body></html>'''
    (OUT / "audit.html").write_text(html, encoding="utf-8")
    report = f"""# Basic Pitch Top-3 Salience Sanity Check V1

## Reuse

- Source: `{SOURCE / 'basic_pitch_model_output_raw.npz'}`.
- Basic Pitch was not run again. The frozen waveform, beat lattice, 23 quadratures, and C3 diagnostic split were reused unchanged.

## Operation

For every 86-fps frame, over the C3–C8 columns of `model_output['note']`, retain the three largest activations and calculate their arithmetic mean. It is raw salience visualization only: no threshold, MIDI/note event, onset, contour, classifier, or product state.

## Variation across 23 quadratures

- Previous MID/HIGH mean CV: {data['variation']['previous_mid_high_mean_cv']:.6f}
- Top-3 mean CV: {data['variation']['top3_cv']:.6f}
- Top-3 quadrature means: min {data['variation']['top3_min']:.6f}; median {data['variation']['top3_median']:.6f}; max {data['variation']['top3_max']:.6f}.

CV only quantifies variation; it is not a semantic-performance metric. The human sanity check decides whether the new curve perceptibly follows entries/exits of non-bass tonal content.
"""
    (OUT / "report.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
