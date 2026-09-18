"""RHYTHM_LOADED POC V1: one fixed HPSS-percussive onset-activity signal.

This is deliberately a signal-validation artifact: it has no threshold,
normalization-to-state, classifier, source separation, or product integration.
"""
from __future__ import annotations

import html
import json
import os
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

from build_harmonic_multitrack_validation import TRACKS


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "rhythm_loaded_poc_v1"
N_FFT = 2048
HOP = 512
DISPLAY_POINTS = 2600


def rel(source: Path, target: Path) -> str:
    return Path(os.path.relpath(target, source)).as_posix()


def reduced(values: np.ndarray, count: int = DISPLAY_POINTS) -> list[float]:
    edges = np.linspace(0, len(values), count + 1, dtype=int)
    return [float(values[edges[i]:edges[i + 1]].mean()) if edges[i] < edges[i + 1] else 0.0 for i in range(count)]


def finite_range(values: np.ndarray) -> dict[str, float]:
    return {"min": float(np.min(values)), "median": float(np.median(values)), "max": float(np.max(values))}


def make_audit(track: dict, data: dict, folder: Path) -> None:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    title = html.escape(track["name"])
    page = f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>{title} — Rhythm Loaded POC</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#10131a;color:#eef3fa;font:14px system-ui,sans-serif}}main{{max-width:1500px;margin:auto;padding:24px}}h1{{font-size:21px;margin:0 0 6px}}p{{color:#b3c0d0;max-width:920px}}button{{padding:8px 12px;border:1px solid #52647f;border-radius:5px;background:#27334a;color:white;cursor:pointer}}button.active{{background:#0d7490}}#time{{margin-left:10px;font-variant-numeric:tabular-nums}}audio{{display:block;width:min(760px,100%);margin-top:10px}}#scroll{{overflow-x:auto;border:1px solid #2c3b50;background:#151c28;margin-top:16px}}#timeline{{position:relative;height:470px;min-width:100%;cursor:crosshair}}canvas{{position:absolute;left:0;width:100%;pointer-events:none}}#wave{{top:42px;height:104px}}#onset{{top:184px;height:105px}}#quad{{top:329px;height:96px}}.label{{position:absolute;left:8px;z-index:5;background:#10131ad9;padding:3px 6px;font-weight:700;font-size:12px}}#lw{{top:46px}}#lo{{top:188px;color:#f6b957}}#lq{{top:333px;color:#61d7c6}}.q{{position:absolute;top:0;bottom:0;border-left:1px solid #64748b88;z-index:2;pointer-events:none}}.q b{{position:absolute;top:5px;left:4px;font-size:11px;color:#d4dfec;white-space:nowrap}}#playhead{{position:absolute;z-index:10;top:0;bottom:0;width:2px;background:#fff;box-shadow:0 0 5px #fff;pointer-events:none}}.question{{margin-top:16px;padding:13px 15px;background:#192330;border-left:3px solid #61d7c6;font-size:16px}}small{{color:#9fb0c4}}
</style><body><main><h1>{title}</h1><p>Single-signal diagnostic. It shows HPSS percussive onset activity: transient novelty in the isolated percussive component, not instruments, loudness, an ON/OFF state, or a product claim.</p>
<div><button class="active" data-src="master_relative_path">MASTER</button> <button data-src="percussive_relative_path">PERCUSSIVE SOLO</button> <button id="minus">ZOOM −</button> <button id="plus">ZOOM +</button> <button id="reset">RESET</button><span id="time">0:00.0</span></div><audio id="audio" controls preload="metadata"></audio>
<div id="scroll"><div id="timeline"><canvas id="wave"></canvas><canvas id="onset"></canvas><canvas id="quad"></canvas><div id="lw" class="label">WAVEFORM</div><div id="lo" class="label">HPSS PERCUSSIVE ONSET ACTIVITY — continuous</div><div id="lq" class="label">RHYTHM_ACTIVITY — mean onset activity per 32-beat quadrature</div><div id="playhead"></div></div></div>
<div class="question">Para cada track: “Cuando la curva está más alta, ¿escucho más actividad/groove percusivo?” No hace falta reconocer instrumentos ni contar golpes.</div>
<script>
const D={payload},a=document.querySelector('#audio'),scroll=document.querySelector('#scroll'),tl=document.querySelector('#timeline'),ph=document.querySelector('#playhead'),time=document.querySelector('#time');let zoom=1,raf=0;a.src=D.master_relative_path;
const fmt=t=>Math.floor(t/60)+':'+(t%60).toFixed(1).padStart(4,'0');
function draw(id,vals,color,fill){{const c=document.querySelector('#'+id),r=c.getBoundingClientRect(),d=devicePixelRatio||1,w=Math.max(1,Math.round(r.width*d)),h=Math.max(1,Math.round(r.height*d)),x=c.getContext('2d');c.width=w;c.height=h;const hi=Math.max(...vals,1e-12);x.clearRect(0,0,w,h);x.beginPath();vals.forEach((v,i)=>{{const X=i/(vals.length-1)*w,Y=h-5-v/hi*(h-10);i?x.lineTo(X,Y):x.moveTo(X,Y)}});if(fill){{x.lineTo(w,h);x.lineTo(0,h);x.closePath();x.fillStyle=color+'44';x.fill();x.beginPath();vals.forEach((v,i)=>{{const X=i/(vals.length-1)*w,Y=h-5-v/hi*(h-10);i?x.lineTo(X,Y):x.moveTo(X,Y)}})}}x.strokeStyle=color;x.lineWidth=1.4*d;x.stroke()}}
function bars(){{const c=document.querySelector('#quad'),r=c.getBoundingClientRect(),d=devicePixelRatio||1,w=Math.max(1,Math.round(r.width*d)),h=Math.max(1,Math.round(r.height*d)),x=c.getContext('2d');c.width=w;c.height=h;const hi=Math.max(...D.quadratures.map(q=>q.rhythm_activity_mean),1e-12);x.clearRect(0,0,w,h);D.quadratures.forEach(q=>{{const left=q.start_seconds/D.duration_seconds*w,right=q.end_seconds/D.duration_seconds*w;const bh=q.rhythm_activity_mean/hi*(h-10);x.fillStyle='#61d7c688';x.fillRect(left+1,h-bh,right-left-2,bh);x.strokeStyle='#61d7c6';x.strokeRect(left+1,h-bh,right-left-2,bh)}})}}
function update(){{const t=Math.max(0,Math.min(D.duration_seconds,a.currentTime||0));ph.style.left=(t/D.duration_seconds*100)+'%';time.textContent=fmt(t);if(!a.paused)raf=requestAnimationFrame(update)}}
function render(){{tl.style.width=Math.max(scroll.clientWidth,Math.round(scroll.clientWidth*zoom))+'px';tl.querySelectorAll('.q').forEach(e=>e.remove());D.quadratures.forEach(q=>{{const e=document.createElement('div');e.className='q';e.style.left=(q.start_seconds/D.duration_seconds*100)+'%';e.innerHTML='<b>Q'+String(q.quadrature).padStart(2,'0')+'</b>';tl.append(e)}});draw('wave',D.waveform,'#9aa9bd',true);draw('onset',D.onset_activity,'#f6b957',true);bars();update()}}
function swap(src,button){{const t=a.currentTime,playing=!a.paused;a.src=src;a.addEventListener('loadedmetadata',()=>{{a.currentTime=t;if(playing)a.play();update()}},{{once:true}});a.load();document.querySelectorAll('[data-src]').forEach(b=>b.classList.remove('active'));button.classList.add('active')}}
document.querySelectorAll('[data-src]').forEach(b=>b.onclick=()=>swap(D[b.dataset.src],b));a.onplay=()=>{{cancelAnimationFrame(raf);update()}};a.onpause=a.onseeked=()=>{{cancelAnimationFrame(raf);update()}};tl.onclick=e=>{{if(e.target.tagName==='BUTTON')return;const r=tl.getBoundingClientRect();a.currentTime=Math.max(0,Math.min(D.duration_seconds,(e.clientX-r.left)/r.width*D.duration_seconds));update()}};
scroll.addEventListener('wheel',e=>{{if(e.shiftKey){{scroll.scrollLeft+=e.deltaY;e.preventDefault();return}}e.preventDefault();const anchor=(scroll.scrollLeft+e.clientX-scroll.getBoundingClientRect().left)/tl.clientWidth;zoom=Math.max(1,Math.min(8,zoom*(e.deltaY<0?1.22:1/1.22)));render();scroll.scrollLeft=anchor*tl.clientWidth-(e.clientX-scroll.getBoundingClientRect().left)}},{{passive:false}});document.querySelector('#plus').onclick=()=>{{zoom=Math.min(8,zoom*2);render()}};document.querySelector('#minus').onclick=()=>{{zoom=Math.max(1,zoom/2);render()}};document.querySelector('#reset').onclick=()=>{{zoom=1;render();scroll.scrollLeft=0}};new ResizeObserver(render).observe(scroll);render();
</script></main></body></html>'''
    (folder / "audit.html").write_text(page, encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    summary = []
    for track in TRACKS:
        folder = OUT / track["id"]
        folder.mkdir(exist_ok=True)
        lattice = json.loads(track["lattice"].read_text(encoding="utf-8"))
        beats = np.asarray(lattice["timing"][track["timing_key"]] if "timing" in lattice else lattice[track["timing_key"]], dtype=float)
        starts = beats[np.arange(0, len(beats) - 31, 32)]
        end_times = np.r_[starts[1:], min(len_audio := librosa.get_duration(path=str(track["audio"])), float(beats[-1]))]
        # The final incomplete block is omitted; same valid 32-beat starts as harmonic validation.
        valid = end_times > starts
        starts, end_times = starts[valid], end_times[valid]

        master, sr = librosa.load(track["audio"], sr=None, mono=True)
        stft = librosa.stft(master, n_fft=N_FFT, hop_length=HOP)
        _, percussive_spec = librosa.decompose.hpss(stft)
        percussive = librosa.istft(percussive_spec, hop_length=HOP, length=len(master)).astype(np.float32)
        solo = folder / "PERCUSSIVE_SOLO.wav"
        sf.write(solo, percussive, sr, subtype="PCM_16")
        onset = librosa.onset.onset_strength(y=percussive, sr=sr, hop_length=HOP, n_fft=N_FFT).astype(float)
        onset_times = librosa.frames_to_time(np.arange(len(onset)), sr=sr, hop_length=HOP)
        quadratures = []
        for n, (begin, end) in enumerate(zip(starts, end_times), 1):
            mask = (onset_times >= begin) & ((onset_times < end) if n < len(starts) else (onset_times <= end))
            values = onset[mask]
            quadratures.append({"quadrature": n, "start_seconds": float(begin), "end_seconds": float(end), "rhythm_activity_mean": float(values.mean()) if len(values) else 0.0, "frame_count": int(len(values))})
        data = {
            "track": track["name"],
            "duration_seconds": float(len(master) / sr),
            "master_relative_path": rel(folder, track["audio"]),
            "percussive_relative_path": "PERCUSSIVE_SOLO.wav",
            "grid_source": str(track["lattice"].relative_to(ROOT)).replace("\\", "/"),
            "signal": {"pipeline": "MASTER -> librosa HPSS default percussive component -> librosa onset_strength", "metric": "mean framewise percussive onset strength inside each existing 32-beat quadrature", "parameters": {"n_fft": N_FFT, "hop_length": HOP, "hpss": "librosa defaults", "onset": "librosa.onset.onset_strength defaults except n_fft/hop_length"}},
            "waveform": reduced(np.abs(master)), "onset_activity": reduced(onset), "quadratures": quadratures,
            "raw": {"onset_times_seconds": onset_times.tolist(), "percussive_onset_strength": onset.tolist()},
        }
        (folder / "evidence.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        np.savez_compressed(folder / "evidence.npz", onset_times_seconds=onset_times, percussive_onset_strength=onset, quadrature_starts_seconds=starts, quadrature_ends_seconds=end_times, quadrature_rhythm_activity_mean=np.asarray([q["rhythm_activity_mean"] for q in quadratures]))
        make_audit(track, data, folder)
        values = np.asarray([q["rhythm_activity_mean"] for q in quadratures])
        summary.append({"id": track["id"], "track": track["name"], "audit": f"{track['id']}/audit.html", "quadratures": len(quadratures), "range": finite_range(values)})
        print(f"{track['id']}: {len(quadratures)} quadratures", flush=True)

    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    links = "".join(f"<li><a href='{row['audit']}'>{html.escape(row['track'])}</a> — {row['quadratures']} quadratures.</li>" for row in summary)
    index = f'''<!doctype html><meta charset="utf-8"><title>Rhythm Loaded POC V1</title><style>body{{font:16px system-ui;margin:36px;max-width:920px;background:#10131a;color:#eef3fa}}a{{color:#61d7c6}}li{{margin:16px 0;color:#c3d0df}}</style><h1>RHYTHM_LOADED POC V1</h1><p>Single fixed diagnostic signal: mean HPSS-percussive onset activity per existing 32-beat quadrature. No threshold, ON/OFF state, source separation, instrument labeling, or product decision.</p><p>Question: “Cuando la curva está más alta, ¿escucho más actividad/groove percusivo?”</p><ul>{links}</ul>'''
    (OUT / "index.html").write_text(index, encoding="utf-8")
    report = "# RHYTHM_LOADED POC V1\n\nFixed reusable components: `librosa.stft(n_fft=2048, hop_length=512)` -> `librosa.decompose.hpss` defaults -> percussive component -> `librosa.onset.onset_strength` with matching FFT/hop. One metric only: mean framewise percussive onset strength within pre-existing 32-beat quadratures. It describes transient/onset activity in the HPSS percussive component; it is not an instrument detector, loudness measurement, rhythm state, or calibrated product bit.\n\n| Track | Quadratures | Min | Median | Max |\n|---|---:|---:|---:|---:|\n" + "\n".join(f"| {r['track']} | {r['quadratures']} | {r['range']['min']:.6f} | {r['range']['median']:.6f} | {r['range']['max']:.6f} |" for r in summary) + "\n\nHuman sanity question: **Cuando la curva está más alta, ¿escucho más actividad/groove percusivo?** No asks for instrument identification, counting, or technical syncopation labels.\n"
    (OUT / "report.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
