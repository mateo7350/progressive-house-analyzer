"""RHYTHM_LOADED POC V2: event density from V1's frozen percussive onset curves."""
from __future__ import annotations

import html
import inspect
import json
import os
from pathlib import Path

import librosa
import numpy as np


ROOT = Path(__file__).resolve().parents[2]
V1 = ROOT / "output" / "rhythm_loaded_poc_v1"
OUT = ROOT / "output" / "rhythm_loaded_poc_v2"
TRACK_IDS = ("rezident", "lane8", "mos", "yashar", "dixieland")


def rel(folder: Path, target: Path) -> str:
    return Path(os.path.relpath(target, folder)).as_posix()


def make_audit(data: dict, folder: Path) -> None:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    page = f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>{html.escape(data['track'])} — Rhythm Loaded V2</title>
<style>*{{box-sizing:border-box}}body{{margin:0;background:#10131a;color:#eef3fa;font:14px system-ui,sans-serif}}main{{max-width:1500px;margin:auto;padding:24px}}h1{{font-size:21px;margin:0 0 6px}}p{{color:#b3c0d0;max-width:940px}}button{{padding:8px 12px;border:1px solid #52647f;border-radius:5px;background:#27334a;color:white;cursor:pointer}}button.active{{background:#0d7490}}audio{{display:block;width:min(760px,100%);margin-top:10px}}#time{{margin-left:10px;font-variant-numeric:tabular-nums}}#scroll{{overflow-x:auto;border:1px solid #2c3b50;background:#151c28;margin-top:16px}}#tl{{position:relative;height:470px;min-width:100%;cursor:crosshair}}canvas{{position:absolute;left:0;width:100%;pointer-events:none}}#wave{{top:40px;height:105px}}#events{{top:180px;height:98px}}#activity{{top:320px;height:103px}}.label{{position:absolute;left:8px;z-index:5;background:#10131ad9;padding:3px 6px;font-size:12px;font-weight:700}}#lw{{top:44px}}#le{{top:184px;color:#f6b957}}#la{{top:324px;color:#61d7c6}}.q{{position:absolute;top:0;bottom:0;border-left:1px solid #64748b88;z-index:2;pointer-events:none}}.q b{{position:absolute;top:5px;left:4px;font-size:11px;color:#d4dfec;white-space:nowrap}}#play{{position:absolute;z-index:10;top:0;bottom:0;width:2px;background:#fff;box-shadow:0 0 5px #fff;pointer-events:none}}.question{{margin-top:16px;padding:13px 15px;background:#192330;border-left:3px solid #61d7c6;font-size:16px}}</style>
<body><main><h1>{html.escape(data['track'])}</h1><p>Single fixed event-density diagnostic. It counts discrete onset detections in the existing HPSS percussive component. No threshold, ON/OFF state, instrument labeling, source separation, or product claim.</p><div><button class="active" data-src="master_relative_path">MASTER</button> <button data-src="percussive_relative_path">PERCUSSIVE SOLO</button> <button id="minus">ZOOM −</button> <button id="plus">ZOOM +</button> <button id="reset">RESET</button><span id="time">0:00.0</span></div><audio id="audio" controls preload="metadata"></audio>
<div id="scroll"><div id="tl"><canvas id="wave"></canvas><canvas id="events"></canvas><canvas id="activity"></canvas><div class="label" id="lw">WAVEFORM</div><div class="label" id="le">ONSET EVENTS — discrete marks</div><div class="label" id="la">RHYTHM_ACTIVITY — event count / number of beats in quadrature</div><div id="play"></div></div></div><div class="question">“¿En cuál cuadratura escuchás más golpes/actividad percusiva distinta, más allá del kick?” No hace falta reconocer instrumentos ni evaluar qué pega más fuerte.</div>
<script>const D={payload},a=document.querySelector('#audio'),s=document.querySelector('#scroll'),tl=document.querySelector('#tl'),ph=document.querySelector('#play'),te=document.querySelector('#time');let z=1,raf=0;a.src=D.master_relative_path;const fmt=t=>Math.floor(t/60)+':'+(t%60).toFixed(1).padStart(4,'0');function drawWave(){{let c=document.querySelector('#wave'),r=c.getBoundingClientRect(),d=devicePixelRatio||1,w=Math.max(1,Math.round(r.width*d)),h=Math.max(1,Math.round(r.height*d)),x=c.getContext('2d');c.width=w;c.height=h;let hi=Math.max(...D.waveform,1e-12);x.beginPath();D.waveform.forEach((v,i)=>{{let X=i/(D.waveform.length-1)*w,Y=h-5-v/hi*(h-10);i?x.lineTo(X,Y):x.moveTo(X,Y)}});x.lineTo(w,h);x.lineTo(0,h);x.closePath();x.fillStyle='#9aa9bd44';x.fill();x.strokeStyle='#9aa9bd';x.stroke()}}function drawEvents(){{let c=document.querySelector('#events'),r=c.getBoundingClientRect(),d=devicePixelRatio||1,w=Math.max(1,Math.round(r.width*d)),h=Math.max(1,Math.round(r.height*d)),x=c.getContext('2d');c.width=w;c.height=h;x.strokeStyle='#f6b957';x.lineWidth=Math.max(1,d);D.event_times_seconds.forEach(t=>{{let X=t/D.duration_seconds*w;x.beginPath();x.moveTo(X,h-5);x.lineTo(X,16);x.stroke()}})}}function drawBars(){{let c=document.querySelector('#activity'),r=c.getBoundingClientRect(),d=devicePixelRatio||1,w=Math.max(1,Math.round(r.width*d)),h=Math.max(1,Math.round(r.height*d)),x=c.getContext('2d');c.width=w;c.height=h;let hi=Math.max(...D.quadratures.map(q=>q.rhythm_activity),1e-12);D.quadratures.forEach(q=>{{let L=q.start_seconds/D.duration_seconds*w,R=q.end_seconds/D.duration_seconds*w,bh=q.rhythm_activity/hi*(h-11);x.fillStyle='#61d7c688';x.fillRect(L+1,h-bh,R-L-2,bh);x.strokeStyle='#61d7c6';x.strokeRect(L+1,h-bh,R-L-2,bh)}})}}function update(){{let t=Math.max(0,Math.min(D.duration_seconds,a.currentTime||0));ph.style.left=(t/D.duration_seconds*100)+'%';te.textContent=fmt(t);if(!a.paused)raf=requestAnimationFrame(update)}}function render(){{tl.style.width=Math.max(s.clientWidth,Math.round(s.clientWidth*z))+'px';tl.querySelectorAll('.q').forEach(e=>e.remove());D.quadratures.forEach(q=>{{let e=document.createElement('div');e.className='q';e.style.left=q.start_seconds/D.duration_seconds*100+'%';e.innerHTML='<b title="'+q.event_count+' events / '+q.n_beats+' beats = '+q.rhythm_activity.toFixed(3)+'">Q'+String(q.quadrature).padStart(2,'0')+'</b>';tl.append(e)}});drawWave();drawEvents();drawBars();update()}}function swap(src,b){{let t=a.currentTime,p=!a.paused;a.src=src;a.addEventListener('loadedmetadata',()=>{{a.currentTime=t;if(p)a.play();update()}},{{once:true}});a.load();document.querySelectorAll('[data-src]').forEach(x=>x.classList.remove('active'));b.classList.add('active')}}document.querySelectorAll('[data-src]').forEach(b=>b.onclick=()=>swap(D[b.dataset.src],b));a.onplay=()=>{{cancelAnimationFrame(raf);update()}};a.onpause=a.onseeked=()=>{{cancelAnimationFrame(raf);update()}};tl.onclick=e=>{{let r=tl.getBoundingClientRect();a.currentTime=Math.max(0,Math.min(D.duration_seconds,(e.clientX-r.left)/r.width*D.duration_seconds));update()}};s.addEventListener('wheel',e=>{{if(e.shiftKey){{s.scrollLeft+=e.deltaY;e.preventDefault();return}}e.preventDefault();let anchor=(s.scrollLeft+e.clientX-s.getBoundingClientRect().left)/tl.clientWidth;z=Math.max(1,Math.min(8,z*(e.deltaY<0?1.22:1/1.22)));render();s.scrollLeft=anchor*tl.clientWidth-(e.clientX-s.getBoundingClientRect().left)}},{{passive:false}});document.querySelector('#plus').onclick=()=>{{z=Math.min(8,z*2);render()}};document.querySelector('#minus').onclick=()=>{{z=Math.max(1,z/2);render()}};document.querySelector('#reset').onclick=()=>{{z=1;render();s.scrollLeft=0}};new ResizeObserver(render).observe(s);render();</script></main></body></html>'''
    (folder / "audit.html").write_text(page, encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    signature = inspect.signature(librosa.onset.onset_detect)
    defaults = {name: str(param.default) for name, param in signature.parameters.items() if param.default is not inspect.Parameter.empty}
    # Values inserted internally by librosa.onset.onset_detect when **kwargs is empty.
    # Because this POC intentionally calls the function with defaults, its default
    # sr=22050 and hop_length=512 determine these frame counts.
    onset_detect_internal_defaults = {
        "pre_max_frames": int(0.03 * 22050 // 512),
        "post_max_frames": int(0.00 * 22050 // 512 + 1),
        "pre_avg_frames": int(0.10 * 22050 // 512),
        "post_avg_frames": int(0.10 * 22050 // 512 + 1),
        "wait_frames": int(0.03 * 22050 // 512),
        "delta": 0.07,
    }
    summary = []
    for tid in TRACK_IDS:
        src = V1 / tid / "evidence.json"
        v1 = json.loads(src.read_text(encoding="utf-8"))
        onset = np.asarray(v1["raw"]["percussive_onset_strength"], dtype=float)
        onset_times = np.asarray(v1["raw"]["onset_times_seconds"], dtype=float)
        # Exact requested operation: defaults applied to the V1 onset envelope.
        frames = np.asarray(librosa.onset.onset_detect(onset_envelope=onset), dtype=int)
        frames = frames[(frames >= 0) & (frames < len(onset_times))]
        event_times = onset_times[frames]
        quadratures = []
        for q in v1["quadratures"]:
            begin, end = float(q["start_seconds"]), float(q["end_seconds"])
            count = int(np.sum((event_times >= begin) & (event_times < end)))
            n_beats = 32
            quadratures.append({"quadrature": q["quadrature"], "start_seconds": begin, "end_seconds": end, "event_count": count, "n_beats": n_beats, "rhythm_activity": count / n_beats})
        folder = OUT / tid
        folder.mkdir(exist_ok=True)
        # The original V1 evidence already records the absolute source relative to its folder.
        master_path = (V1 / tid / v1["master_relative_path"]).resolve()
        solo_path = V1 / tid / "PERCUSSIVE_SOLO.wav"
        data = {"track": v1["track"], "duration_seconds": v1["duration_seconds"], "master_relative_path": rel(folder, master_path), "percussive_relative_path": rel(folder, solo_path), "source_v1_evidence": str(src.relative_to(ROOT)).replace("\\", "/"), "signal": {"pipeline": "MASTER -> existing V1 HPSS percussive -> existing V1 onset_strength -> librosa.onset.onset_detect defaults", "metric": "count(discrete onset events inside quadrature) / 32 beats", "onset_detect_parameters": defaults, "onset_detect_internal_default_peak_pick": onset_detect_internal_defaults}, "waveform": v1["waveform"], "event_times_seconds": event_times.tolist(), "quadratures": quadratures}
        (folder / "evidence.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        make_audit(data, folder)
        summary.append({"id": tid, "track": data["track"], "audit": f"{tid}/audit.html", "event_count": int(len(event_times)), "quadratures": len(quadratures), "activity_min": min(q["rhythm_activity"] for q in quadratures), "activity_median": float(np.median([q["rhythm_activity"] for q in quadratures])), "activity_max": max(q["rhythm_activity"] for q in quadratures)})
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    index = "<!doctype html><meta charset='utf-8'><title>Rhythm Loaded POC V2</title><style>body{font:16px system-ui;margin:36px;max-width:920px;background:#10131a;color:#eef3fa}a{color:#61d7c6}li{margin:16px 0}</style><h1>RHYTHM_LOADED POC V2</h1><p>One fixed metric: HPSS-percussive onset-event count / 32 beats. No threshold, ON/OFF, instrument labels, or product decision.</p><p>Question: ¿En cuál cuadratura escuchás más golpes/actividad percusiva distinta, más allá del kick?</p><ul>" + "".join(f"<li><a href='{r['audit']}'>{html.escape(r['track'])}</a> — {r['quadratures']} quadratures.</li>" for r in summary) + "</ul>"
    (OUT / "index.html").write_text(index, encoding="utf-8")
    report = "# RHYTHM_LOADED — final simple DSP POC V2\n\nReuses the five V1 onset envelopes and percussive solos unchanged. The only new operation is `librosa.onset.onset_detect(onset_envelope=existing_onset)` with library defaults; events are counted per existing 32-beat quadrature and divided by 32. No audio, HPSS, onset envelope, beat lattice, anchor, feature, threshold, tuning, model, or source separation was recalculated.\n\n| Track | Quadratures | Events | Activity min / median / max |\n|---|---:|---:|---:|\n" + "\n".join(f"| {r['track']} | {r['quadratures']} | {r['event_count']} | {r['activity_min']:.3f} / {r['activity_median']:.3f} / {r['activity_max']:.3f} |" for r in summary) + "\n\nHuman question: **¿En cuál cuadratura escuchás más golpes/actividad percusiva distinta, más allá del kick?**\n"
    (OUT / "report.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
