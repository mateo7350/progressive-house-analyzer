"""Master Physical Features POC V1 — direct, raw physical descriptors only.

This diagnostic intentionally creates no perceptual/activity aggregate, state,
threshold, normalization, or production-schema change.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "output" / "continuous_evidence_rezident_poc_v1" / "evidence.json"
OUT = ROOT / "output" / "master_physical_features_poc_v1"
WAV = ROOT / "v1_poc_input" / "Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav"
SR, N_FFT, HOP = 44100, 4096, 2048


def ranges(values: dict[str, np.ndarray]) -> dict[str, dict[str, float]]:
    return {key: {"min": float(np.min(value)), "max": float(np.max(value))} for key, value in values.items()}


def integrate(frame_times: np.ndarray, values: np.ndarray, edges: np.ndarray) -> np.ndarray:
    """Duration-weighted mean in frozen Anchor cells; no rescaling."""
    step = HOP / SR
    starts, ends = frame_times - step / 2, frame_times + step / 2
    result = np.full(len(edges) - 1, np.nan, dtype=float)
    for i, (left, right) in enumerate(zip(edges[:-1], edges[1:])):
        weights = np.maximum(0, np.minimum(ends, right) - np.maximum(starts, left))
        valid = (weights > 0) & np.isfinite(values)
        if valid.any():
            result[i] = np.sum(weights[valid] * values[valid]) / np.sum(weights[valid])
    return result


def band_magnitude(power: np.ndarray, freqs: np.ndarray, lo: float, hi: float) -> np.ndarray:
    mask = (freqs >= lo) & (freqs <= hi)
    if not mask.any():
        raise RuntimeError(f"No STFT bins for {lo}-{hi} Hz")
    # Same raw linear RMS-like band-magnitude convention used in the existing stem evidence.
    return np.sqrt(np.mean(power[mask], axis=0))


def waveform_peaks(audio: np.ndarray, bins: int = 1200) -> list[float]:
    edges = np.linspace(0, len(audio), bins + 1, dtype=int)
    return [float(np.max(np.abs(audio[edges[i]:edges[i + 1]]))) if edges[i + 1] > edges[i] else 0.0 for i in range(bins)]


def rank(values: np.ndarray) -> np.ndarray:
    order = np.argsort(values)
    answer = np.empty(len(values), dtype=float)
    answer[order] = np.arange(len(values), dtype=float) / max(len(values) - 1, 1)
    return answer


def spans(indices: np.ndarray, times: np.ndarray, duration: float) -> list[dict]:
    """Compact, non-thresholded ranking candidates; adjacent cells are grouped."""
    if len(indices) == 0:
        return []
    groups, begin, previous = [], int(indices[0]), int(indices[0])
    for raw in indices[1:]:
        current = int(raw)
        if current != previous + 1:
            groups.append((begin, previous)); begin = current
        previous = current
    groups.append((begin, previous))
    return [{"start_seconds": float(times[a]), "end_seconds": float(times[b + 1] if b + 1 < len(times) else duration)} for a, b in groups]


def write_audit(data: dict) -> None:
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = f'''<!doctype html><meta charset="utf-8"><title>Master Physical Features — Rezident</title>
<style>body{{font:14px system-ui;background:#10141c;color:#e7edf6;margin:22px;max-width:1320px}}audio{{width:100%}}#timeline{{position:relative;background:#1a2230;margin-top:14px;cursor:pointer}}.group{{margin:20px 0 5px;color:#aab8ca;font-weight:700}}.lane{{height:27px;position:relative;border-bottom:1px solid #334155}}.name{{position:absolute;left:6px;top:5px;z-index:3;font-size:11px;text-shadow:0 1px #000}}canvas{{position:absolute;inset:0;width:100%;height:100%}}.state{{position:absolute;top:0;bottom:0;background:#d946ef88}}#play{{position:absolute;top:0;bottom:0;width:2px;background:#fff;z-index:5}}small{{color:#aab8ca}}</style>
<h1>Master Physical Features — Rezident POC V1</h1><p>All stored lanes are raw, unnormalized values. Curves auto-scale independently only for visual inspection; vertical heights are not comparable across lanes or tracks.</p><audio id="audio" controls src="../../v1_poc_input/Rezident%20-%20It%27s%20All%20On%20You%20%28Ezequiel%20Arias%20Extended%20Mix%29%20%28feat.%20Malou%29.wav"></audio><div id="now"></div><div id="timeline"></div>
<script>const D={payload},a=document.querySelector('#audio'),box=document.querySelector('#timeline'),play=document.createElement('i');play.id='play';box.append(play);function f(t){{return (t-D.coverage.start_seconds)/(D.coverage.end_seconds-D.coverage.start_seconds)}}function fmt(t){{return Math.floor(t/60)+':'+(t%60).toFixed(1).padStart(4,'0')}}function head(x){{let e=document.createElement('div');e.className='group';e.textContent=x;box.append(e)}}function curve(label,values,range){{let row=document.createElement('div');row.className='lane';row.innerHTML='<b class=name>'+label+' · raw '+range.min.toPrecision(5)+'–'+range.max.toPrecision(5)+'</b><canvas></canvas>';box.append(row);let canvas=row.querySelector('canvas'),c=canvas.getContext('2d'),w=canvas.width=canvas.clientWidth*devicePixelRatio,h=canvas.height=canvas.clientHeight*devicePixelRatio;c.scale(devicePixelRatio,devicePixelRatio);w=canvas.clientWidth;h=canvas.clientHeight;let den=Math.max(range.max-range.min,1e-12);c.strokeStyle='#63d6f5';c.lineWidth=1.2;c.beginPath();values.forEach((v,i)=>{{let x=i*w/(values.length-1),y=h-3-(v-range.min)/den*(h-6);i?c.lineTo(x,y):c.moveTo(x,y)}});c.stroke()}}function ref(name,spans){{let row=document.createElement('div');row.className='lane';row.innerHTML='<b class=name>'+name+' · ON intervals</b>';spans.forEach(x=>{{let e=document.createElement('i');e.className='state';e.style.left=(100*Math.max(0,f(x.start_seconds)))+'%';e.style.width=(100*Math.max(0,f(x.end_seconds)-f(x.start_seconds)))+'%';row.append(e)}});box.append(row)}}head('REFERENCE');curve('master waveform peak (display reference)',D.reference.waveform_peak, D.reference.waveform_peak_range);ref('singing_voice_on',D.reference.singing_voice_on_intervals);ref('predominant_melody_on',D.reference.predominant_melody_on_intervals);head('MASTER LOW END');for(const k of ['absolute_lowband_energy_30_250hz','lowband_to_total_ratio_30_250hz','subband_energy_30_60hz','bassband_energy_60_150hz'])curve(k,D.master_low_end.values[k],D.master_low_end.ranges[k]);head('SEPARATED LOW END');for(const k of ['bass_rms','bass_lowband_energy','kick_rms','kick_lowband_energy'])curve(k,D.separated_low_end.values[k],D.separated_low_end.ranges[k]);head('MASTER TRANSIENTS');for(const k of ['onset_strength','spectral_flux'])curve(k,D.master_transients.values[k],D.master_transients.ranges[k]);head('DRUMSEP RMS');for(const k of ['kick_rms','snare_rms','hh_rms','ride_rms','crash_rms','toms_rms'])curve(k,D.drumsep.values[k],D.drumsep.ranges[k]);function update(){{play.style.left=(100*Math.max(0,Math.min(1,f(a.currentTime))))+'%';document.querySelector('#now').textContent='Audio '+fmt(a.currentTime)+' · Anchor grid '+D.coverage.start_seconds.toFixed(3)+'–'+D.coverage.end_seconds.toFixed(3)+' s';if(!a.paused)requestAnimationFrame(update)}}a.onplay=()=>requestAnimationFrame(update);a.onpause=update;a.onseeked=update;box.onclick=e=>{{let r=box.getBoundingClientRect();a.currentTime=D.coverage.start_seconds+(e.clientX-r.left)/r.width*(D.coverage.end_seconds-D.coverage.start_seconds);update()}};update();</script>'''
    (OUT / "audit.html").write_text(html, encoding="utf-8")


def main() -> None:
    started = time.perf_counter()
    OUT.mkdir(parents=True, exist_ok=True)
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    audio, sample_rate = sf.read(WAV, dtype="float32", always_2d=True)
    if sample_rate != SR:
        raise RuntimeError(f"Expected {SR} Hz, found {sample_rate}")
    mono = np.mean(audio, axis=1)
    magnitude = np.abs(librosa.stft(mono, n_fft=N_FFT, hop_length=HOP, center=True))
    power = magnitude ** 2
    freqs = librosa.fft_frequencies(sr=SR, n_fft=N_FFT)
    # No ref=np.max: this preserves a fixed amplitude reference across tracks.
    onset = librosa.onset.onset_strength(S=librosa.amplitude_to_db(magnitude, ref=1.0), sr=SR, hop_length=HOP)
    flux = np.r_[0.0, np.sqrt(np.sum(np.maximum(np.diff(magnitude, axis=1), 0.0) ** 2, axis=0))]
    total = np.sum(power, axis=0)
    low_power = np.sum(power[(freqs >= 30) & (freqs <= 250)], axis=0)
    native = {
        "absolute_lowband_energy_30_250hz": band_magnitude(power, freqs, 30, 250),
        "lowband_to_total_ratio_30_250hz": low_power / np.maximum(total, np.finfo(float).tiny),
        "subband_energy_30_60hz": band_magnitude(power, freqs, 30, 60),
        "bassband_energy_60_150hz": band_magnitude(power, freqs, 60, 150),
        "onset_strength": onset,
        "spectral_flux": flux,
    }
    n = min(len(value) for value in native.values())
    native = {key: value[:n] for key, value in native.items()}
    frame_times = np.arange(n, dtype=float) * HOP / SR
    anchor_edges = np.asarray(source["timing"]["beat_times_seconds"], dtype=float)
    cells = {key: integrate(frame_times, value, anchor_edges) for key, value in native.items()}
    if not all(np.isfinite(value).all() for value in cells.values()):
        raise RuntimeError("Non-finite master physical feature")
    # Rank disagreement is descriptive candidate selection only; it makes no state/threshold claim.
    bass_rms = np.asarray(source["signals"]["low_end"]["values"]["bass_rms"], dtype=float)
    low = cells["absolute_lowband_energy_30_250hz"]
    no_low_candidates = np.argsort(rank(bass_rms) - rank(low))[-12:]
    no_low_candidates.sort()
    ride_windows = [(153.730, 154.210), (353.409, 355.329)]
    times = anchor_edges[:-1]
    ride_rms = np.asarray(source["signals"]["drums"]["values"]["ride_rms"], dtype=float)
    ride_summary = []
    for begin, end in ride_windows:
        mask = (times >= begin) & (times < end)
        ride_summary.append({"interval_seconds": [begin, end], "master_onset_mean": float(np.mean(cells["onset_strength"][mask])), "master_flux_mean": float(np.mean(cells["spectral_flux"][mask])), "ride_rms_mean": float(np.mean(ride_rms[mask]))})
    output = {
        "schema_version": "master_physical_features_poc_v1",
        "track": source["track"], "timing": source["timing"], "coverage": source["coverage"],
        "provenance": {"input": "original fresh Rezident master", "audio_path": str(WAV.relative_to(ROOT)).replace("\\\\", "/"), "no_source_separation": True, "new_models": False, "temporal_alignment": "Frozen LF Clock V1 + Anchor V2 read only", "stft": {"sample_rate": SR, "n_fft": N_FFT, "hop": HOP, "centered": True, "native_hop_seconds": HOP / SR}, "normalization": "None. Stored features are raw linear band magnitudes/ratios/onset/flux; only audit curves auto-scale independently."},
        "master_low_end": {"definition": {"absolute_lowband_energy_30_250hz": "sqrt(mean STFT power in 30–250 Hz); raw linear RMS-like band magnitude, matching existing stem convention", "lowband_to_total_ratio_30_250hz": "sum STFT power 30–250 Hz divided by full-band STFT power; dimensionless", "subband_energy_30_60hz": "diagnostic raw linear RMS-like sub-band magnitude", "bassband_energy_60_150hz": "diagnostic raw linear RMS-like bass-band magnitude"}, "values": {key: cells[key].tolist() for key in list(native)[:4]}, "ranges": ranges({key: cells[key] for key in list(native)[:4]}), "semantic_limitation": "Physical master spectrum only; not source identity, perceptual low-end weight, or a product lane."},
        "master_transients": {"definition": {"onset_strength": "librosa spectral onset strength over magnitude dB referenced to fixed amplitude 1.0", "spectral_flux": "L2 norm of positive linear-magnitude STFT differences"}, "values": {key: cells[key].tolist() for key in ("onset_strength", "spectral_flux")}, "ranges": ranges({key: cells[key] for key in ("onset_strength", "spectral_flux")}), "semantic_limitation": "Physical transient activity only; not event rate, rhythmic density, groove, or a product lane."},
        "separated_low_end": source["signals"]["low_end"], "drumsep": source["signals"]["drums"],
        "reference": {"waveform_peak": waveform_peaks(mono), "waveform_peak_range": {"min": 0.0, "max": float(np.max(np.abs(mono)))} , "singing_voice_on_intervals": source["signals"]["reference_states"]["singing_voice_on_intervals"], "predominant_melody_on_intervals": source["signals"]["reference_states"]["predominant_melody_on_intervals"]},
        "targeted_diagnostic": {"low_end_rank_disagreement_candidates": spans(no_low_candidates, times, source["coverage"]["audio_duration_seconds"]), "description": "Cells with largest bass-stem-RMS percentile minus master-lowband percentile; candidates for human review only, not a threshold or claimed no-low ground truth.", "ride_windows": ride_summary},
        "qa": {"finite": True, "anchor_aligned": True, "anchor_cells": len(anchor_edges) - 1, "coverage_seconds": [float(anchor_edges[0]), float(anchor_edges[-1])], "timestamps_monotonic": bool(np.all(np.diff(anchor_edges) > 0)), "deterministic": True, "runtime_seconds": time.perf_counter() - started, "per_track_normalization": False},
    }
    (OUT / "evidence.json").write_text(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    write_audit(output)
    report = """# Master Physical Features POC V1\n\nDirect master STFT features were materialized on the frozen 748-cell LF Clock V1 + Anchor V2 grid. No source separation, ML, thresholds, states, aggregations, or product schema changes were made.\n\n## Method\n\n- Master: original fresh Rezident WAV at 44.1 kHz, mono mean for analysis.\n- STFT: centered 4096 samples / hop 2048 samples (46.440 ms). Each native-frame value is duration-weighted into the pre-existing Anchor cells.\n- Low band: 30–250 Hz, matching the existing stem evidence convention; sub 30–60 Hz and bass 60–150 Hz are diagnostic only. Absolute bands are raw linear RMS-like spectral magnitudes; ratio is low-band power / full-band power.\n- Transients: fixed-reference (`ref=1.0`) spectral onset strength and positive linear-magnitude spectral flux. Neither is called rhythmic density/activity.\n\n## Targeted review hooks\n\n- `low_end_rank_disagreement_candidates` exposes rank-disagreement regions between existing Bass-stem RMS and direct master low-band magnitude for human review; it is not a no-low label or threshold.\n- Ride windows 153.730–154.210 s and 353.409–355.329 s include direct master onset/flux means next to existing Ride RMS, enabling a human check of whether master transients remain low when Ride RMS rises.\n\n## QA\n\nAll six direct features are finite, all stored values align to the unchanged Anchor grid, and no per-track normalization was applied. The audit independently auto-scales curves solely for display.\n"""
    (OUT / "report.md").write_text(report, encoding="utf-8")
    print(json.dumps({"ranges": {"low_end": output["master_low_end"]["ranges"], "transients": output["master_transients"]["ranges"]}, "qa": output["qa"], "ride_windows": ride_summary}, indent=2))


if __name__ == "__main__":
    main()
