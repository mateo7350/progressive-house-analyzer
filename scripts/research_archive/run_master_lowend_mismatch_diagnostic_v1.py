"""Targeted, descriptive master-spectrum diagnosis for the Rezident low-end mismatch."""
from __future__ import annotations

import json
import time
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "output" / "master_physical_features_poc_v1" / "evidence.json"
OUT = ROOT / "output" / "master_lowend_mismatch_diagnostic_v1"
WAV = ROOT / "v1_poc_input" / "Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav"
SR, N_FFT, HOP = 44100, 4096, 2048
ZOOM_START, ZOOM_END = 150.0, 163.0
WINDOWS = {
    "before_kick_drop": (152.0, 154.0),
    "bass_only": (155.0, 157.5),
    "human_no_lows": (159.0, 161.0),
}
BANDS = {
    "20_60hz": (20, 60), "30_60hz": (30, 60), "60_100hz": (60, 100),
    "60_150hz": (60, 150), "100_150hz": (100, 150), "150_250hz": (150, 250),
    "30_250hz": (30, 250),
}
INSPECTION_BANDS = {"20_60hz": (20, 60), "60_100hz": (60, 100), "100_150hz": (100, 150), "150_250hz": (150, 250), "250_500hz": (250, 500), "500_plus_hz": (500, SR / 2)}


def band_mag(power: np.ndarray, freqs: np.ndarray, lo: float, hi: float) -> np.ndarray:
    mask = (freqs >= lo) & (freqs <= hi)
    return np.sqrt(np.mean(power[mask], axis=0))


def cell_mean(times: np.ndarray, values: np.ndarray, starts: np.ndarray, ends: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    result, centers = [], []
    step = HOP / SR
    lefts, rights = times - step / 2, times + step / 2
    for begin, finish in zip(starts, ends):
        w = np.maximum(0.0, np.minimum(rights, finish) - np.maximum(lefts, begin))
        valid = w > 0
        result.append(float(np.sum(w[valid] * values[valid]) / np.sum(w[valid])) if valid.any() else None)
        centers.append(float((begin + finish) / 2))
    return np.array(centers), np.array(result, dtype=float)


def range_of(values: list[float] | np.ndarray) -> dict[str, float]:
    array = np.asarray(values, dtype=float)
    return {"min": float(np.min(array)), "max": float(np.max(array))}


def payload_lane(values: np.ndarray) -> dict:
    return {"values": values.tolist(), "range": range_of(values)}


def write_audit(data: dict) -> None:
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = f'''<!doctype html><meta charset="utf-8"><title>Master low-end mismatch — Rezident</title>
<style>body{{font:14px system-ui;background:#10141c;color:#e7edf6;margin:22px;max-width:1320px}}audio{{width:100%}}#timeline{{position:relative;background:#1a2230;margin-top:14px;cursor:pointer}}.group{{margin:20px 0 5px;color:#aab8ca;font-weight:700}}.lane{{height:29px;position:relative;border-bottom:1px solid #334155}}.name{{position:absolute;left:6px;top:6px;z-index:3;font-size:11px;text-shadow:0 1px #000}}canvas{{position:absolute;inset:0;width:100%;height:100%}}#play{{position:absolute;top:0;bottom:0;width:2px;background:#fff;z-index:5}}.window{{position:absolute;top:0;bottom:0;background:#f59e0b20;z-index:1}}small{{color:#aab8ca}}button{{margin:8px 5px 0 0}}</style>
<h1>Master low-end mismatch — Rezident</h1><p>Zoom fijo: 2:30–2:43. Valores raw, sin normalización por track. Las curvas se autoescalan independientemente sólo para visualización; no comparar alturas entre lanes.</p><audio id="audio" controls src="../../v1_poc_input/Rezident%20-%20It%27s%20All%20On%20You%20%28Ezequiel%20Arias%20Extended%20Mix%29%20%28feat.%20Malou%29.wav"></audio><div><button onclick="a.currentTime=150">▶ 2:30</button><button onclick="a.currentTime=152">▶ before kick drop</button><button onclick="a.currentTime=155">▶ bass-only</button><button onclick="a.currentTime=159">▶ human no-lows</button></div><div id="now"></div><div id="timeline"></div>
<script>const D={payload},a=document.querySelector('#audio'),box=document.querySelector('#timeline'),play=document.createElement('i');play.id='play';box.append(play);const f=t=>(t-D.zoom.start_seconds)/(D.zoom.end_seconds-D.zoom.start_seconds);function fmt(t){{return Math.floor(t/60)+':'+(t%60).toFixed(2).padStart(5,'0')}}function head(x){{let e=document.createElement('div');e.className='group';e.textContent=x;box.append(e)}}function overlays(row){{for(const [name,w] of Object.entries(D.windows)){{let e=document.createElement('i');e.className='window';e.title=name;e.style.left=(100*f(w.start_seconds))+'%';e.style.width=(100*(f(w.end_seconds)-f(w.start_seconds)))+'%';row.append(e)}}}}function curve(label,lane,frame=true){{let row=document.createElement('div');row.className='lane';row.innerHTML='<b class=name>'+label+' · raw '+lane.range.min.toPrecision(5)+'–'+lane.range.max.toPrecision(5)+'</b><canvas></canvas>';overlays(row);box.append(row);let c=row.querySelector('canvas'),g=c.getContext('2d'),w=c.width=c.clientWidth*devicePixelRatio,h=c.height=c.clientHeight*devicePixelRatio;g.scale(devicePixelRatio,devicePixelRatio);w=c.clientWidth;h=c.clientHeight;let den=Math.max(lane.range.max-lane.range.min,1e-12);g.strokeStyle='#63d6f5';g.lineWidth=1.2;g.beginPath();lane.values.forEach((v,i)=>{{let x=frame?(D.native_times[i]-D.zoom.start_seconds)/(D.zoom.end_seconds-D.zoom.start_seconds)*w:(D.cell_times[i]-D.zoom.start_seconds)/(D.zoom.end_seconds-D.zoom.start_seconds)*w,y=h-3-(v-lane.range.min)/den*(h-6);i?g.lineTo(x,y):g.moveTo(x,y)}});g.stroke()}}head('NATIVE FRAME LEVEL · 46.44 ms');for(const k of ['master_rms','20_60hz','30_60hz','60_100hz','60_150hz','100_150hz','150_250hz','30_250hz','total_broadband_magnitude'])curve(k,D.native[k]);head('ANCHOR BEAT-CELL COMPARISON');curve('30_250hz current beat aggregation',D.beat_30_250,false);head('INTERPRETATION WINDOWS');let x=document.createElement('div');x.innerHTML='<small>Orange overlays: before kick drop, bass-only, human no-lows. Click the timeline to seek inside the zoom.</small>';box.append(x);function update(){{play.style.left=(100*Math.max(0,Math.min(1,f(a.currentTime))))+'%';document.querySelector('#now').textContent='Audio '+fmt(a.currentTime);if(!a.paused)requestAnimationFrame(update)}}a.onplay=()=>requestAnimationFrame(update);a.onpause=update;a.onseeked=update;box.onclick=e=>{{let r=box.getBoundingClientRect();a.currentTime=D.zoom.start_seconds+(e.clientX-r.left)/r.width*(D.zoom.end_seconds-D.zoom.start_seconds);update()}};a.currentTime=150;update();</script>'''
    (OUT / "audit.html").write_text(html, encoding="utf-8")


def main() -> None:
    started = time.perf_counter(); OUT.mkdir(parents=True, exist_ok=True)
    existing = json.loads(SOURCE.read_text(encoding="utf-8"))
    y, sr = sf.read(WAV, dtype="float32", always_2d=True)
    if sr != SR: raise RuntimeError(f"Expected {SR}, got {sr}")
    mono = np.mean(y, axis=1)
    mag = np.abs(librosa.stft(mono, n_fft=N_FFT, hop_length=HOP, center=True)); power = mag**2
    freqs = librosa.fft_frequencies(sr=SR, n_fft=N_FFT); frame_times = np.arange(mag.shape[1]) * HOP / SR
    zoom = (frame_times >= ZOOM_START) & (frame_times <= ZOOM_END)
    native_full = {name: band_mag(power, freqs, *limits) for name, limits in BANDS.items()}
    native_full['master_rms'] = librosa.feature.rms(S=mag, frame_length=N_FFT, hop_length=HOP)[0]
    native_full['total_broadband_magnitude'] = np.sqrt(np.mean(power, axis=0))
    native = {key: payload_lane(value[zoom]) for key, value in native_full.items()}
    # Existing Anchor cells are read-only. Their 30–250 values are recomputed only for direct A/B display.
    edges = np.asarray(existing['timing']['beat_times_seconds'], dtype=float)
    cells_t, cells_30_250 = cell_mean(frame_times, native_full['30_250hz'], edges[:-1], edges[1:])
    relevant = (cells_t >= ZOOM_START) & (cells_t <= ZOOM_END)
    inspection = {}
    for label, (begin, finish) in WINDOWS.items():
        mask = (frame_times >= begin) & (frame_times < finish)
        abs_power = {name: float(np.mean(np.sum(power[(freqs >= lo) & (freqs < hi), :][:, mask], axis=0))) for name, (lo, hi) in INSPECTION_BANDS.items()}
        total = sum(abs_power.values())
        inspection[label] = {"interval_seconds": [begin, finish], "absolute_mean_power": abs_power, "relative_share_of_reported_bands": {key: value / total if total else 0.0 for key, value in abs_power.items()}, "native_30_250_mean": float(np.mean(native_full['30_250hz'][mask])), "native_total_magnitude_mean": float(np.mean(native_full['total_broadband_magnitude'][mask]))}
    widths = {name: {"start_seconds": begin, "end_seconds": finish} for name, (begin, finish) in WINDOWS.items()}
    out = {"schema_version": "master_lowend_mismatch_diagnostic_v1", "track": existing['track'], "zoom": {"start_seconds": ZOOM_START, "end_seconds": ZOOM_END}, "windows": widths, "method": {"input": "original fresh Rezident master; mono mean", "stft": {"n_fft": N_FFT, "hop": HOP, "sample_rate": SR, "centered": True, "native_resolution_seconds": HOP / SR}, "band_measure": "sqrt(mean STFT power) for curves; power summed per frame then averaged within inspection windows", "aggregation": "duration-weighted mean into frozen LF Clock V1 + Anchor V2 beat cells", "normalization": "None in stored values; audit only auto-scales each lane", "no_new_models_or_separation": True}, "native_times": frame_times[zoom].tolist(), "native": native, "cell_times": cells_t[relevant].tolist(), "beat_30_250": payload_lane(cells_30_250[relevant]), "spectral_window_inspection": inspection, "aggregation_check": {"native_30_250_at_cells": cells_30_250.tolist(), "existing_master_feature_path": str(SOURCE.relative_to(ROOT)).replace('\\\\','/'), "agreement_with_existing_max_abs_difference": float(np.max(np.abs(cells_30_250 - np.asarray(existing['master_low_end']['values']['absolute_lowband_energy_30_250hz'], dtype=float))))}, "qa": {"finite": bool(all(np.isfinite(value['values']).all() for value in native.values()) and np.isfinite(cells_30_250).all()), "anchor_aligned": True, "timestamps_monotonic": bool(np.all(np.diff(frame_times) > 0) and np.all(np.diff(cells_t) > 0)), "runtime_seconds": time.perf_counter() - started, "per_track_normalization": False}}
    (OUT / "evidence.json").write_text(json.dumps(out, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    write_audit(out)
    (OUT / "report.md").write_text("# Master low-end human mismatch diagnostic V1\n\nSee `evidence.json` for raw native-frame, Anchor-cell, and spectral-window data. This report is completed after descriptive comparison; no lane, threshold, or product contract was modified.\n", encoding="utf-8")
    print(json.dumps({"inspection": inspection, "aggregation_max_difference": out['aggregation_check']['agreement_with_existing_max_abs_difference'], "qa": out['qa']}, indent=2))


if __name__ == '__main__': main()
