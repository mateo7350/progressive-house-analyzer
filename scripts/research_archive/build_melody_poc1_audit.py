"""Build the minimal, read-only Melody POC 1 listening audit."""

from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/melody_poc1"


CASES = [
    {
        "id": "lead",
        "title": "A — melodic foreground candidate",
        "source": "Maze 28 - Quantum Touch.mp3",
        "source_start": 143.081673,
        "audio": "audio/lead_clear.wav",
        "raw": "raw/melodic_segnet_lead_clear.npz",
    },
    {
        "id": "no_lead",
        "title": "B — groove / no clear foreground candidate",
        "source": "Will DeKeizer - Dixieland.mp3",
        "source_start": 16.257540,
        "audio": "audio/no_clear_lead.wav",
        "raw": "raw/melodic_segnet_no_clear_lead.npz",
    },
]


def downsample(values: np.ndarray, points: int = 1200) -> list[float]:
    values = np.asarray(values, dtype=float)
    edges = np.linspace(0, len(values), min(points, len(values)) + 1).astype(int)
    return [float(np.mean(values[edges[i]:edges[i + 1]])) for i in range(len(edges) - 1)]


def waveform(path: Path, points: int = 1200) -> list[float]:
    with wave.open(str(path), "rb") as handle:
        frames = handle.readframes(handle.getnframes())
        channels = handle.getnchannels()
        width = handle.getsampwidth()
    dtype = np.int16 if width == 2 else np.int32
    signal = np.frombuffer(frames, dtype=dtype).reshape(-1, channels).mean(axis=1)
    edges = np.linspace(0, len(signal), min(points, len(signal)) + 1).astype(int)
    peak = np.array([np.max(np.abs(signal[edges[i]:edges[i + 1]])) for i in range(len(edges) - 1)])
    return (peak / (np.max(peak) + 1e-12)).astype(float).tolist()


payload = []
for case in CASES:
    raw = np.load(OUT / case["raw"])
    existence = raw["melody_existence"]
    payload.append({
        **case,
        "duration": float(raw["times"][-1]),
        "waveform": waveform(OUT / case["audio"]),
        "melody_existence": downsample(existence),
        "mean": float(np.mean(existence)),
        "median": float(np.median(existence)),
        "p90": float(np.quantile(existence, 0.90)),
    })

html = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Melody POC 1 — listening audit</title>
<style>
body{margin:0;background:#101118;color:#ececf4;font:14px system-ui,sans-serif}main{max-width:1100px;margin:auto;padding:24px}
h1{font-size:22px}.note{color:#aaaec1}.case{background:#191b25;border:1px solid #303342;border-radius:10px;padding:18px;margin:20px 0}
audio{width:100%;margin:8px 0 14px}canvas{display:block;width:100%;height:120px;background:#0c0d12;border-radius:5px;cursor:pointer;margin:6px 0}
.curve{height:150px}.stats{color:#c9b8ff}.time{font-variant-numeric:tabular-nums;color:#c8cad7}
</style></head><body><main><h1>Melody POC 1 — human listening audit</h1>
<p class="note">Read-only development evidence. Purple = Melodic SegNet P(melody exists). Pitch presence is not automatically LEAD.</p>
<div id="root"></div></main><script>
const cases=__PAYLOAD__;
const fmt=s=>`${Math.floor(s/60)}:${(s%60).toFixed(1).padStart(4,'0')}`;
function draw(canvas, values, color, play=0){const d=devicePixelRatio||1,w=canvas.clientWidth,h=canvas.clientHeight;canvas.width=w*d;canvas.height=h*d;const c=canvas.getContext('2d');c.scale(d,d);c.clearRect(0,0,w,h);c.strokeStyle=color;c.lineWidth=1.5;c.beginPath();values.forEach((v,i)=>{const x=i/(values.length-1)*w,y=h-(v*h*.92+h*.04);i?c.lineTo(x,y):c.moveTo(x,y)});c.stroke();c.strokeStyle='#fff';c.globalAlpha=.8;c.beginPath();c.moveTo(play*w,0);c.lineTo(play*w,h);c.stroke();c.globalAlpha=1}
for(const x of cases){const el=document.createElement('section');el.className='case';el.innerHTML=`<h2>${x.title}</h2><div>${x.source} · source ${fmt(x.source_start)} → ${fmt(x.source_start+x.duration)}</div><audio controls preload="metadata" src="${x.audio}"></audio><div>Waveform</div><canvas class="wave"></canvas><div>Melody existence probability</div><canvas class="curve"></canvas><div class="stats">mean ${x.mean.toFixed(4)} · median ${x.median.toFixed(4)} · p90 ${x.p90.toFixed(4)}</div><div class="time">0:00.0</div>`;document.querySelector('#root').appendChild(el);const a=el.querySelector('audio'),w=el.querySelector('.wave'),c=el.querySelector('.curve'),t=el.querySelector('.time');const repaint=()=>{const p=a.duration?a.currentTime/a.duration:0;draw(w,x.waveform,'#62b8ff',p);draw(c,x.melody_existence,'#b56cff',p);t.textContent=`${fmt(a.currentTime)} / ${fmt(a.duration||x.duration)}`};[w,c].forEach(cv=>{cv.onclick=e=>{const r=cv.getBoundingClientRect();a.currentTime=((e.clientX-r.left)/r.width)*(a.duration||x.duration);repaint()}});a.ontimeupdate=repaint;a.onloadedmetadata=repaint;addEventListener('resize',repaint);repaint()}
</script></body></html>'''.replace("__PAYLOAD__", json.dumps(payload, separators=(",", ":")))
(OUT / "melody_audit.html").write_text(html, encoding="utf-8")
print(OUT / "melody_audit.html")
