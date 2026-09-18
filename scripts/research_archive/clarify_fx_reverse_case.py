"""Clarify the frozen Lane 8 reverse/build-up audit case without new inference."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import soundfile as sf


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/fx_poc1"
RAW = OUT / "raw/reverse_build_candidate.npz"
AUDIO = OUT / "audio/reverse_build_candidate.wav"
SOURCE_START = 176.0
PRE_SECONDS = 5.0
POST_SECONDS = 3.0


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def local_maxima(values: np.ndarray) -> np.ndarray:
    return np.flatnonzero((values[1:-1] > values[:-2]) & (values[1:-1] >= values[2:])) + 1


def downsample(values: np.ndarray, count: int = 700) -> list[float]:
    edges = np.linspace(0, len(values), min(count, len(values)) + 1).astype(int)
    return [float(np.mean(values[edges[i] : edges[i + 1]])) for i in range(len(edges) - 1)]


with np.load(RAW) as data:
    curves = {key: data[key].astype(np.float64) for key in data.files}

times = curves.pop("times")
onset = curves["onset_strength"]
arrival_index = int(np.argmax(onset))
arrival_relative = float(times[arrival_index])
arrival_source = SOURCE_START + arrival_relative
clip_start_relative = max(0.0, arrival_relative - PRE_SECONDS)
clip_end_relative = min(float(times[-1]), arrival_relative + POST_SECONDS)
clip_start_source = SOURCE_START + clip_start_relative
clip_end_source = SOURCE_START + clip_end_relative

peaks = local_maxima(onset)
ranked = peaks[np.argsort(onset[peaks])[::-1]]
top_events = [
    {
        "rank": rank + 1,
        "relative_time": float(times[index]),
        "source_time": SOURCE_START + float(times[index]),
        "onset_strength": float(onset[index]),
        "pre_rise_db_per_s_2s": float(curves["pre_transient_rise_db_per_s_2s"][index]),
        "post_decay_db_per_s_2s": float(curves["post_transient_decay_db_per_s_2s"][index]),
        "centroid_slope_hz_per_s_2s": float(curves["centroid_slope_hz_per_s_2s"][index]),
        "hf_ratio_slope_per_s_2s": float(curves["hf_ratio_slope_per_s_2s"][index]),
    }
    for rank, index in enumerate(ranked[:10])
]

audio, sample_rate = sf.read(AUDIO, always_2d=True)
start_sample = max(0, round(clip_start_relative * sample_rate))
end_sample = min(len(audio), round(clip_end_relative * sample_rate))
short_audio = OUT / "audio/reverse_build_candidate_short.wav"
sf.write(short_audio, audio[start_sample:end_sample], sample_rate, subtype="PCM_16")

analysis_interval_relative = [
    max(0.0, arrival_relative - 2.0),
    min(float(times[-1]), arrival_relative + 2.6),
]
analysis_interval_source = [SOURCE_START + value for value in analysis_interval_relative]

result = {
    "status": "AMBIGUOUS_NOT_SUITABLE_FOR_CONFIRMED_REVERSE_HUMAN_AUDIT",
    "global_fx_poc1_classification_unchanged": "B — LOCALIZE EVENTS BUT CANNOT DISTINGUISH SEMANTICS",
    "source_track": "lane_8__jyll___stay_still__a_little_while.mp3",
    "source_fragment": [176.0, 208.0],
    "exact_relevant_interval_seconds": analysis_interval_source,
    "short_clip_interval_seconds": [clip_start_source, clip_end_source],
    "arrival_point_seconds": arrival_source,
    "arrival_point_relative_seconds": arrival_relative,
    "event_structure": "one dominant onset embedded in a longer rise-then-fall spectral/envelope trajectory; several weaker local onset events also exist",
    "responsible_frozen_features": {
        "onset_strength_at_arrival": float(onset[arrival_index]),
        "pre_transient_rise_db_per_s_2s_at_arrival": float(curves["pre_transient_rise_db_per_s_2s"][arrival_index]),
        "post_transient_decay_db_per_s_2s_at_arrival": float(curves["post_transient_decay_db_per_s_2s"][arrival_index]),
        "centroid_rise_peak": {
            "source_time": SOURCE_START + float(times[int(np.argmax(curves["centroid_slope_hz_per_s_2s"]))]),
            "hz_per_s": float(np.max(curves["centroid_slope_hz_per_s_2s"])),
        },
        "centroid_fall_peak": {
            "source_time": SOURCE_START + float(times[int(np.argmin(curves["centroid_slope_hz_per_s_2s"]))]),
            "hz_per_s": float(np.min(curves["centroid_slope_hz_per_s_2s"])),
        },
        "interpretation": "These physical curves identify directionality around an onset, but cannot establish that the audible object is a reverse FX rather than arrangement, melody, percussion, or another build-up component.",
    },
    "top_local_onset_events": top_events,
    "human_audit": {
        "riser_uplifter": "PASS",
        "impact": "PASS",
        "downlifter_sweep": "PASS",
        "reverse_build_up": "UNRESOLVED → AMBIGUOUS / NOT SUITABLE FOR CONFIRMED REVERSE AUDIT",
        "negative_groove_control": "PASS",
    },
    "new_inference": False,
    "features_changed": False,
    "tuning": False,
}
(OUT / "reverse_clarification.json").write_text(
    json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
)

mask = (times >= clip_start_relative) & (times <= clip_end_relative)
clip_times = times[mask] - clip_start_relative
selected = {
    "Onset strength": curves["onset_strength"][mask],
    "Pre-rise RMS dB/s (2 s)": curves["pre_transient_rise_db_per_s_2s"][mask],
    "Post-decay RMS dB/s (2 s)": curves["post_transient_decay_db_per_s_2s"][mask],
    "Centroid slope Hz/s (2 s)": curves["centroid_slope_hz_per_s_2s"][mask],
    "HF-ratio slope /s (2 s)": curves["hf_ratio_slope_per_s_2s"][mask],
}
display = []
for name, values in selected.items():
    lo, hi = np.percentile(values[np.isfinite(values)], [2.0, 98.0])
    if hi <= lo:
        hi = lo + 1.0
    display.append(
        {
            "name": name,
            "values": downsample(np.clip((values - lo) / (hi - lo), 0.0, 1.0)),
            "raw_min": float(np.min(values)),
            "raw_max": float(np.max(values)),
        }
    )

payload = {
    "audio": "audio/reverse_build_candidate_short.wav",
    "duration": clip_end_relative - clip_start_relative,
    "arrival": arrival_relative - clip_start_relative,
    "source_start": clip_start_source,
    "source_end": clip_end_source,
    "curves": display,
}
html = r'''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>FX reverse clarification</title><style>body{margin:0;background:#0f1117;color:#edf0f6;font:14px system-ui}main{max-width:1000px;margin:auto;padding:24px}.card{background:#191c25;border:1px solid #343947;border-radius:10px;padding:18px}audio,canvas{width:100%}canvas{height:90px;background:#090b10;display:block;cursor:crosshair;margin:5px 0 13px}.label{color:#cbd3e3}.note{color:#abb4c5}.arrival{color:#ffbe62}</style></head><body><main><div class=card><h1>Lane 8 — reverse/build-up clarification</h1><p class=note>Clip corto de evidencia congelada. Punto propuesto: <span class=arrival id=point></span>. La categoría audible permanece AMBIGUOUS; las curvas no prueban semántica reverse.</p><audio controls preload=metadata></audio><div id=plots></div></div></main><script>const D=__DATA__,a=document.querySelector('audio'),P=document.querySelector('#plots');a.src=D.audio;point.textContent=(D.source_start+D.arrival).toFixed(3)+' s del master';function draw(c,v,p){let q=devicePixelRatio||1,w=c.clientWidth,h=c.clientHeight;c.width=w*q;c.height=h*q;let x=c.getContext('2d');x.scale(q,q);x.strokeStyle='#6fd0ff';x.beginPath();v.forEach((y,i)=>{let X=i/Math.max(1,v.length-1)*w,Y=h-(y*h*.88+h*.06);i?x.lineTo(X,Y):x.moveTo(X,Y)});x.stroke();x.strokeStyle='#ffbe62';x.beginPath();x.moveTo(p*w,0);x.lineTo(p*w,h);x.stroke();x.strokeStyle='#fff';x.globalAlpha=.7;x.beginPath();let play=a.duration?a.currentTime/a.duration:0;x.moveTo(play*w,0);x.lineTo(play*w,h);x.stroke();x.globalAlpha=1}let all=[];D.curves.forEach(z=>{let l=document.createElement('div');l.className='label';l.textContent=z.name+` · raw ${z.raw_min.toFixed(3)} … ${z.raw_max.toFixed(3)}`;let c=document.createElement('canvas');P.append(l,c);all.push([c,z.values])});let paint=()=>all.forEach(z=>draw(z[0],z[1],D.arrival/D.duration));all.forEach(z=>z[0].onclick=e=>{let r=z[0].getBoundingClientRect();a.currentTime=(e.clientX-r.left)/r.width*(a.duration||D.duration);paint()});a.ontimeupdate=paint;a.onloadedmetadata=paint;addEventListener('resize',paint);paint()</script></body></html>'''.replace("__DATA__", json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
(OUT / "reverse_audit.html").write_text(html, encoding="utf-8")

files = [OUT / "reverse_clarification.json", OUT / "reverse_audit.html", short_audio]
manifest = {
    "status": "FX_POC1_REVERSE_CLARIFICATION_FROZEN",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "source_fx_freeze_manifest_sha256": sha256(OUT / "freeze_manifest.json"),
    "script_sha256": sha256(Path(__file__)),
    "files": [
        {
            "path": str(path.relative_to(ROOT)).replace("\\", "/"),
            "size": path.stat().st_size,
            "sha256": sha256(path),
        }
        for path in files
    ],
}
(OUT / "reverse_clarification_manifest.json").write_text(
    json.dumps(manifest, indent=2), encoding="utf-8"
)
print(json.dumps(result, indent=2, ensure_ascii=True))
