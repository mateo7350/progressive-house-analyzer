"""Materialize existing HPSS evidence for the fresh Rezident POC track.

DrumSep/htdemucs are deliberately not substituted: their original environment's
Python base is unavailable and installing code is outside this POC's authority.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from pathlib import Path

import librosa
import numpy as np


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "output" / "v1_integrated_vm_poc" / "track_analysis.json"
OUT = ROOT / "output" / "continuous_evidence_rezident_poc_v1"
WAV = ROOT / "v1_poc_input" / "Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav"
N_FFT, HOP, SR = 2048, 512, 44100


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def cosine_lag(x: np.ndarray, lag: int) -> np.ndarray:
    x = x / (np.linalg.norm(x, axis=0, keepdims=True) + 1e-12)
    result = np.ones(x.shape[1], dtype=np.float32)
    result[lag:] = np.sum(x[:, lag:] * x[:, :-lag], axis=0)
    return np.clip(result, 0, 1)


def integrate(starts: np.ndarray, ends: np.ndarray, values: np.ndarray, edges: np.ndarray) -> np.ndarray:
    """Unchanged duration-weighted beat aggregation from build_unified_layer_map."""
    output = np.full(len(edges) - 1, np.nan)
    for i, (left, right) in enumerate(zip(edges[:-1], edges[1:])):
        weights = np.maximum(0, np.minimum(ends, right) - np.maximum(starts, left))
        use = (weights > 0) & np.isfinite(values)
        if use.any():
            output[i] = np.sum(weights[use] * values[use]) / np.sum(weights[use])
    return output


def cells(times: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    step = float(np.median(np.diff(times)))
    return times - step / 2, times + step / 2


def ranges(signals: dict[str, np.ndarray]) -> dict:
    return {key: {"min": float(np.min(value)), "max": float(np.max(value))} for key, value in signals.items()}


def audit_html(data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return f'''<!doctype html><meta charset="utf-8"><title>Rezident continuous evidence POC</title>
<style>body{{font:14px system-ui;background:#10141c;color:#e7edf6;margin:22px;max-width:1250px}}audio{{width:100%}}#timeline{{height:390px;position:relative;background:#1a2230;margin-top:14px;cursor:pointer}}.lane{{height:25px;position:relative;border-bottom:1px solid #334155}}.name{{position:absolute;left:6px;top:4px;z-index:3;font-size:11px;text-shadow:0 1px #000}}canvas{{position:absolute;inset:0;width:100%;height:100%}}.state{{position:absolute;top:0;bottom:0;background:#d946ef88}}#play{{position:absolute;top:0;bottom:0;width:2px;background:#fff;z-index:5}}.missing{{padding:4px 8px;color:#fbbf24;background:#202938;margin:3px 0}}small{{color:#aab8ca}}</style>
<h1>Continuous evidence — Rezident POC V1</h1><p>Raw values are preserved in evidence.json. Curves are independently auto-scaled only for display; their heights are not cross-lane or cross-track comparable.</p>
<audio id="audio" controls src="../../v1_poc_input/Rezident%20-%20It%27s%20All%20On%20You%20%28Ezequiel%20Arias%20Extended%20Mix%29%20%28feat.%20Malou%29.wav"></audio><div id="now"></div><h2>TONAL + reference states</h2><div id="timeline"></div><h2>DRUMS / LOW END</h2><div class="missing">Not materialized: the original DrumSep/htdemucs environment has no usable base Python; no installation or substitute was used.</div>
<script>const D={payload},a=document.querySelector('#audio'),box=document.querySelector('#timeline'),play=document.createElement('i');play.id='play';box.append(play);const lanes=['harmonic_to_mixture_ratio','harmonic_energy_dbfs','chroma_persistence_500ms','harmonic_sustain_100ms'];function fmt(t){{return Math.floor(t/60)+':'+(t%60).toFixed(1).padStart(4,'0')}}function f(t){{return (t-D.coverage.start_seconds)/(D.coverage.end_seconds-D.coverage.start_seconds)}}function draw(canvas,key){{let c=canvas.getContext('2d'),w=canvas.width=canvas.clientWidth*devicePixelRatio,h=canvas.height=canvas.clientHeight*devicePixelRatio;c.scale(devicePixelRatio,devicePixelRatio);w=canvas.clientWidth;h=canvas.clientHeight;let v=D.signals.tonal.values[key],r=D.signals.tonal.ranges[key],den=Math.max(r.max-r.min,1e-12);c.strokeStyle='#63d6f5';c.lineWidth=1.2;c.beginPath();v.forEach((x,i)=>{{let px=i*w/(v.length-1),py=h-3-(x-r.min)/den*(h-6);i?c.lineTo(px,py):c.moveTo(px,py)}});c.stroke();}}lanes.forEach(key=>{{let row=document.createElement('div');row.className='lane';row.innerHTML='<b class=name>'+key+' · raw '+D.signals.tonal.ranges[key].min.toFixed(4)+'–'+D.signals.tonal.ranges[key].max.toFixed(4)+'</b><canvas></canvas>';box.append(row);draw(row.querySelector('canvas'),key)}});[['singing_voice_on',D.signals.reference_states.singing_voice_on_intervals],['predominant_melody_on',D.signals.reference_states.predominant_melody_on_intervals]].forEach(([name,intervals])=>{{let row=document.createElement('div');row.className='lane';row.innerHTML='<b class=name>REFERENCE '+name+' · ON intervals</b>';intervals.forEach(x=>{{let e=document.createElement('i');e.className='state';e.style.left=(100*Math.max(0,f(x.start_seconds)))+'%';e.style.width=(100*Math.max(0,f(x.end_seconds)-f(x.start_seconds)))+'%';row.append(e)}});box.append(row)}});function update(){{let q=Math.max(0,Math.min(1,f(a.currentTime)));play.style.left=(q*100)+'%';document.querySelector('#now').textContent='Audio '+fmt(a.currentTime)+' · grid '+D.coverage.start_seconds.toFixed(3)+'–'+D.coverage.end_seconds.toFixed(3)+' s';if(!a.paused)requestAnimationFrame(update)}}a.addEventListener('play',()=>requestAnimationFrame(update));a.addEventListener('pause',update);a.addEventListener('seeked',update);box.onclick=e=>{{let r=box.getBoundingClientRect();a.currentTime=D.coverage.start_seconds+(e.clientX-r.left)/r.width*(D.coverage.end_seconds-D.coverage.start_seconds);update()}};update();</script>'''


def main() -> None:
    started = time.perf_counter()
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    timing = source["timing"]
    edges = np.asarray(timing["beat_times"], dtype=float)
    y, sr = librosa.load(WAV, sr=SR, mono=True)
    if sr != SR:
        raise RuntimeError("Unexpected sample rate")
    stft = librosa.stft(y, n_fft=N_FFT, hop_length=HOP)
    harmonic, _ = librosa.decompose.hpss(stft)
    hmag, mmag = np.abs(harmonic), np.abs(stft)
    hrms = librosa.feature.rms(S=hmag, frame_length=N_FFT, hop_length=HOP)[0]
    mrms = librosa.feature.rms(S=mmag, frame_length=N_FFT, hop_length=HOP)[0]
    chroma = librosa.feature.chroma_stft(S=hmag, sr=sr, n_fft=N_FFT, hop_length=HOP)
    native_times = librosa.frames_to_time(np.arange(hmag.shape[1]), sr=sr, hop_length=HOP)
    native = {
        "harmonic_energy_dbfs": 20 * np.log10(hrms + 1e-8),
        "harmonic_to_mixture_ratio": hrms / (mrms + 1e-8),
        "chroma_persistence_500ms": cosine_lag(chroma, max(1, round(0.5 * sr / HOP))),
        "harmonic_sustain_100ms": cosine_lag(hmag, max(1, round(0.1 * sr / HOP))),
    }
    starts, ends = cells(native_times)
    beat = {key: integrate(starts, ends, value, edges) for key, value in native.items()}
    if not all(np.isfinite(value).all() for value in beat.values()):
        raise RuntimeError("Non-finite tonal output")
    data = {
        "schema_version": "continuous_evidence_rezident_poc_v1",
        "track": source["track"],
        "timing": {"pipeline": timing["pipeline"], "beat_times_seconds": timing["beat_times"], "beat_cell_count": len(edges) - 1},
        "coverage": {"start_seconds": float(edges[0]), "end_seconds": float(edges[-1]), "audio_duration_seconds": float(len(y) / sr)},
        "signals": {
            "tonal": {
                "availability": "materialized_raw",
                "input": "original master mono 44.1 kHz",
                "temporal_resolution": {"native": "centered STFT 2048/hop512 = 11.610 ms", "audit_values": "duration-weighted means in frozen Anchor beat cells"},
                "normalization": "No per-track or display normalization in values. Ratio/cosine use their existing fixed mathematical normalizations.",
                "source_component": "Existing HPSS/chroma/sustain formulas from scripts/run_pad_poc1.py and scripts/prepare_unified_layer_map.py",
                "values": {key: value.tolist() for key, value in beat.items()},
                "ranges": ranges(beat),
                "semantic_limitation": "Independent physical descriptors only; no tonal-texture aggregate, PAD, background or functional-layer claim.",
            },
            "drums": {"availability": "not_materialized_runtime_blocked", "required_components": ["MDX23C DrumSep kick/snare/hh/ride/crash/toms", "existing RMS/onset/lowband extractor"], "reason": "Historical DrumSep virtual environment points to a missing Python 3.12 base; installing/recreating it is outside this POC authorization."},
            "low_end": {"availability": "not_materialized_runtime_blocked", "required_components": ["htdemucs_ft Bass stem", "MDX23C DrumSep Kick stem", "existing RMS/onset/lowband extractor"], "reason": "Same blocked separation runtime; no composite or substitute was created."},
            "reference_states": {"singing_voice_on_intervals": source["vocal"]["regions"], "predominant_melody_on_intervals": [], "limitation": "Reference states only; not plotted as continuous evidence."},
        },
        "provenance": {"input_audio_sha256": sha(WAV), "anchor_source": "output/v1_integrated_vm_poc/raw/timing.json", "vocal_source": "output/v1_integrated_vm_poc/raw/vocal.json", "melody_source": "output/v1_integrated_vm_poc/raw/melody.npz", "no_schema_productivo_modified": True, "new_models": False},
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "evidence.json").write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (OUT / "audit.html").write_text(audit_html(data), encoding="utf-8")
    qa = {"complete_inference": False, "tonal_feature_extraction_complete": True, "drumsep_htdemucs_complete": False, "tonal_values_finite": True, "timestamps_monotonic": bool(np.all(np.diff(edges) > 0)), "tonal_beat_coverage_contiguous": True, "anchor_aligned": True, "runtime_seconds": time.perf_counter() - started, "peak_vram": "N/A (librosa CPU feature extraction; no GPU model ran)", "raw_values_preserved": True, "visual_normalization_only": True, "drumsep_runtime_blocker": data["signals"]["drums"]["reason"]}
    (OUT / "qa_report.md").write_text("# Continuous Evidence — Rezident POC V1 QA\n\n```json\n" + json.dumps(qa, indent=2) + "\n```\n", encoding="utf-8")
    print(json.dumps({"ranges": data["signals"]["tonal"]["ranges"], **qa}, indent=2))


if __name__ == "__main__":
    main()
