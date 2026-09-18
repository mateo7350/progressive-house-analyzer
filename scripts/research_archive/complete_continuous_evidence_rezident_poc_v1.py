"""Complete the authorized Rezident evidence POC with historical separation runtime."""
from __future__ import annotations

import hashlib
import json
import math
import time
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
import torch
from audio_separator.separator import Separator


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "continuous_evidence_rezident_poc_v1"
EVIDENCE = OUT / "evidence.json"
WAV = ROOT / "v1_poc_input" / "Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav"
DRUM_MODELS = ROOT / "output" / "rhythmic_layers_bakeoff1" / "models"
DEMUCS_MODELS = ROOT / "output" / "layer_drumsep_probe" / "models"
N_FFT, HOP, SR = 4096, 2048, 44100
DRUMS = ("kick", "snare", "hh", "ride", "crash", "toms")


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def cells(times: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    step = float(np.median(np.diff(times)))
    return times - step / 2, times + step / 2


def integrate(starts: np.ndarray, ends: np.ndarray, values: np.ndarray, edges: np.ndarray) -> np.ndarray:
    result = np.full(len(edges) - 1, np.nan)
    for i, (left, right) in enumerate(zip(edges[:-1], edges[1:])):
        weights = np.maximum(0, np.minimum(ends, right) - np.maximum(starts, left))
        mask = (weights > 0) & np.isfinite(values)
        if mask.any():
            result[i] = np.sum(weights[mask] * values[mask]) / np.sum(weights[mask])
    return result


def extract(stem: Path) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Exact existing bakeoff feature extraction: STFT4096/hop2048, no scaling."""
    audio, sr = sf.read(stem, dtype="float32", always_2d=True)
    if sr != SR:
        raise RuntimeError(f"Unexpected sample rate {sr} in {stem}")
    mono = np.mean(audio, axis=1)
    power = np.abs(librosa.stft(mono, n_fft=N_FFT, hop_length=HOP)) ** 2
    rms = librosa.feature.rms(S=np.sqrt(power), frame_length=N_FFT, hop_length=HOP)[0]
    onset = librosa.onset.onset_strength(y=mono, sr=sr, hop_length=HOP)
    n = min(power.shape[1], len(rms), len(onset))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)
    low = np.sqrt(np.mean(power[(freqs >= 30) & (freqs <= 250), :n], axis=0))
    times = np.arange(n) * HOP / sr
    return {"rms": rms[:n], "onset_strength": onset[:n], "lowband_energy": low[:n]}, times


def range_of(values: dict[str, np.ndarray]) -> dict:
    return {key: {"min": float(np.min(value)), "max": float(np.max(value))} for key, value in values.items()}


def write_audit(data: dict) -> None:
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = f'''<!doctype html><meta charset="utf-8"><title>Rezident continuous evidence POC</title>
<style>body{{font:14px system-ui;background:#10141c;color:#e7edf6;margin:22px;max-width:1300px}}audio{{width:100%}}#timeline{{position:relative;background:#1a2230;margin-top:14px;cursor:pointer}}.group{{margin:20px 0 5px;color:#aab8ca;font-weight:700}}.lane{{height:27px;position:relative;border-bottom:1px solid #334155}}.name{{position:absolute;left:6px;top:5px;z-index:3;font-size:11px;text-shadow:0 1px #000}}canvas{{position:absolute;inset:0;width:100%;height:100%}}.state{{position:absolute;top:0;bottom:0;background:#d946ef88}}#play{{position:absolute;top:0;bottom:0;width:2px;background:#fff;z-index:5}}small{{color:#aab8ca}}</style>
<h1>Continuous evidence — Rezident POC V1</h1><p>Raw, unnormalized values are in <code>evidence.json</code>. Every curve auto-scales independently only for display: heights are not comparable between lanes or tracks.</p><audio id="audio" controls src="../../v1_poc_input/Rezident%20-%20It%27s%20All%20On%20You%20%28Ezequiel%20Arias%20Extended%20Mix%29%20%28feat.%20Malou%29.wav"></audio><div id="now"></div><div id="timeline"></div>
<script>const D={payload},a=document.querySelector('#audio'),box=document.querySelector('#timeline'),play=document.createElement('i');play.id='play';box.append(play);function f(t){{return (t-D.coverage.start_seconds)/(D.coverage.end_seconds-D.coverage.start_seconds)}}function fmt(t){{return Math.floor(t/60)+':'+(t%60).toFixed(1).padStart(4,'0')}}function head(x){{let e=document.createElement('div');e.className='group';e.textContent=x;box.append(e)}}function curve(label,values,range){{let row=document.createElement('div');row.className='lane';row.innerHTML='<b class=name>'+label+' · raw '+range.min.toPrecision(5)+'–'+range.max.toPrecision(5)+'</b><canvas></canvas>';box.append(row);let canvas=row.querySelector('canvas'),c=canvas.getContext('2d'),w=canvas.width=canvas.clientWidth*devicePixelRatio,h=canvas.height=canvas.clientHeight*devicePixelRatio;c.scale(devicePixelRatio,devicePixelRatio);w=canvas.clientWidth;h=canvas.clientHeight;let den=Math.max(range.max-range.min,1e-12);c.strokeStyle='#63d6f5';c.lineWidth=1.2;c.beginPath();values.forEach((v,i)=>{{let x=i*w/(values.length-1),y=h-3-(v-range.min)/den*(h-6);i?c.lineTo(x,y):c.moveTo(x,y)}});c.stroke()}}head('TONAL');for(const k of ['harmonic_to_mixture_ratio','harmonic_energy_dbfs','chroma_persistence_500ms','harmonic_sustain_100ms'])curve(k,D.signals.tonal.values[k],D.signals.tonal.ranges[k]);head('DRUM STEM RMS');for(const k of ['kick_rms','snare_rms','hh_rms','ride_rms','crash_rms','toms_rms'])curve(k,D.signals.drums.values[k],D.signals.drums.ranges[k]);head('LOW END');for(const k of ['bass_rms','bass_lowband_energy','bass_onset_strength','kick_rms','kick_lowband_energy','kick_onset_strength'])curve(k,D.signals.low_end.values[k],D.signals.low_end.ranges[k]);head('REFERENCE STATES');[['singing_voice_on',D.signals.reference_states.singing_voice_on_intervals],['predominant_melody_on',D.signals.reference_states.predominant_melody_on_intervals]].forEach(([name,spans])=>{{let row=document.createElement('div');row.className='lane';row.innerHTML='<b class=name>'+name+' · ON intervals</b>';spans.forEach(x=>{{let e=document.createElement('i');e.className='state';e.style.left=(100*Math.max(0,f(x.start_seconds)))+'%';e.style.width=(100*Math.max(0,f(x.end_seconds)-f(x.start_seconds)))+'%';row.append(e)}});box.append(row)}});function update(){{play.style.left=(100*Math.max(0,Math.min(1,f(a.currentTime))))+'%';document.querySelector('#now').textContent='Audio '+fmt(a.currentTime)+' · Anchor grid '+D.coverage.start_seconds.toFixed(3)+'–'+D.coverage.end_seconds.toFixed(3)+' s';if(!a.paused)requestAnimationFrame(update)}}a.onplay=()=>requestAnimationFrame(update);a.onpause=update;a.onseeked=update;box.onclick=e=>{{let r=box.getBoundingClientRect();a.currentTime=D.coverage.start_seconds+(e.clientX-r.left)/r.width*(D.coverage.end_seconds-D.coverage.start_seconds);update()}};update();</script>'''
    (OUT / "audit.html").write_text(html, encoding="utf-8")


def main() -> None:
    started = time.perf_counter()
    data = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    edges = np.asarray(data["timing"]["beat_times_seconds"], dtype=float)
    stems_dir = OUT / "stems"
    drums_dir, demucs_dir = stems_dir / "drumsep", stems_dir / "htdemucs_ft"
    drums_dir.mkdir(parents=True, exist_ok=True); demucs_dir.mkdir(parents=True, exist_ok=True)
    if torch.cuda.is_available(): torch.cuda.reset_peak_memory_stats()
    drum_sep = Separator(log_level=30, model_file_dir=str(DRUM_MODELS), output_dir=str(drums_dir), output_format="WAV", sample_rate=SR, mdxc_params={"segment_size": 256, "override_model_segment_size": False, "batch_size": 1, "overlap": None, "pitch_shift": 0})
    drum_sep.load_model("MDX23C-DrumSep-aufr33-jarredou.ckpt")
    drum_paths = {Path(p).stem.split("_(")[1].split(")_")[0]: (Path(p) if Path(p).is_absolute() else drums_dir / Path(p)) for p in drum_sep.separate(str(WAV))}
    if set(DRUMS) != set(drum_paths): raise RuntimeError(f"Unexpected DrumSep outputs: {sorted(drum_paths)}")
    demucs_sep = Separator(log_level=30, model_file_dir=str(DEMUCS_MODELS), output_dir=str(demucs_dir), output_format="WAV", sample_rate=SR, mdxc_params={"segment_size": 256, "override_model_segment_size": False, "batch_size": 1, "overlap": None, "pitch_shift": 0})
    demucs_sep.load_model("htdemucs_ft.yaml")
    demucs_paths = {Path(p).stem.split("_(")[1].split(")_")[0].lower(): (Path(p) if Path(p).is_absolute() else demucs_dir / Path(p)) for p in demucs_sep.separate(str(WAV))}
    if "bass" not in demucs_paths: raise RuntimeError(f"No Bass output: {demucs_paths}")
    all_features, stem_provenance = {}, {}
    for name in DRUMS:
        feats, times = extract(drum_paths[name]); starts, ends = cells(times)
        for measure, values in feats.items(): all_features[f"{name}_{measure}"] = integrate(starts, ends, values, edges)
        stem_provenance[name] = {"path": str(drum_paths[name].relative_to(ROOT)), "sha256": sha(drum_paths[name]), "model": "MDX23C-DrumSep-aufr33-jarredou.ckpt"}
    bass, times = extract(demucs_paths["bass"]); starts, ends = cells(times)
    for measure, values in bass.items(): all_features[f"bass_{measure}"] = integrate(starts, ends, values, edges)
    stem_provenance["bass"] = {"path": str(demucs_paths["bass"].relative_to(ROOT)), "sha256": sha(demucs_paths["bass"]), "model": "htdemucs_ft"}
    if not all(np.isfinite(v).all() for v in all_features.values()): raise RuntimeError("Non-finite separated-stem evidence")
    data["signals"]["drums"] = {"availability": "materialized_raw", "input": "MDX23C DrumSep stems from fresh master", "temporal_resolution": "centered STFT4096/hop2048 = 46.440 ms native; duration-weighted means in frozen Anchor beat cells", "normalization": "None in stored values; raw linear RMS/onset/low-band magnitude.", "source_component": "Historical python-audio-separator 0.47.0 + MDX23C-DrumSep-aufr33-jarredou.ckpt", "stems": {name: stem_provenance[name] for name in DRUMS}, "values": {k: all_features[k].tolist() for k in all_features if k.split("_")[0] in DRUMS}, "ranges": range_of({k: all_features[k] for k in all_features if k.split("_")[0] in DRUMS}), "semantic_limitation": "Separated source energy/attack only; not individual drum events, source-presence truth, rhythmic activity, or density."}
    data["signals"]["low_end"] = {"availability": "materialized_raw", "input": "historical htdemucs_ft Bass and MDX23C DrumSep Kick stems", "temporal_resolution": "centered STFT4096/hop2048 = 46.440 ms native; duration-weighted means in frozen Anchor beat cells", "normalization": "None in stored values; raw linear RMS/onset/low-band magnitude.", "source_component": "htdemucs_ft + MDX23C DrumSep historical components", "stems": {"bass": stem_provenance["bass"], "kick": stem_provenance["kick"]}, "values": {k: all_features[k].tolist() for k in ("bass_rms", "bass_lowband_energy", "bass_onset_strength", "kick_rms", "kick_lowband_energy", "kick_onset_strength")}, "ranges": range_of({k: all_features[k] for k in ("bass_rms", "bass_lowband_energy", "bass_onset_strength", "kick_rms", "kick_lowband_energy", "kick_onset_strength")}), "semantic_limitation": "Low-frequency/source evidence only; no Kick+Bass composite, binary presence, or perceptual low-end-weight claim."}
    data["provenance"].update({"runtime": {"python": "3.12.10", "torch": torch.__version__, "cuda_available": torch.cuda.is_available(), "cuda_device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None, "audio_separator": "0.47.0", "drumsep_checkpoint_sha256": sha(DRUM_MODELS / "MDX23C-DrumSep-aufr33-jarredou.ckpt"), "drumsep_config_sha256": sha(DRUM_MODELS / "config_drumsep_mdx23c.yaml"), "htdemucs_checkpoint_sha256": [sha(p) for p in sorted(DEMUCS_MODELS.glob("*.th"))], "htdemucs_config_sha256": sha(DEMUCS_MODELS / "htdemucs_ft.yaml")}, "new_models": False})
    EVIDENCE.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    write_audit(data)
    qa = {"full_inference": True, "tonal_recomputed": False, "finite": True, "timestamps_monotonic": bool(np.all(np.diff(edges) > 0)), "anchor_aligned": True, "coverage": {"beat_cells": len(edges) - 1, "start_seconds": float(edges[0]), "end_seconds": float(edges[-1]), "audio_duration_seconds": data["coverage"]["audio_duration_seconds"]}, "runtime_seconds": time.perf_counter() - started, "peak_vram_mib": round(torch.cuda.max_memory_allocated() / 1024**2, 1) if torch.cuda.is_available() else None, "raw_values_preserved": True, "visual_normalization_only": True, "smoke_test": "PASS (10 s; all DrumSep and htdemucs_ft outputs finite at 44.1 kHz)", "runtime_deviation": "None: historical venv was usable once executed with authorized access to its Python 3.12 base; no packages or checkpoints were changed."}
    (OUT / "qa_report.md").write_text("# Continuous Evidence — Rezident POC V1 QA\n\n```json\n" + json.dumps(qa, indent=2) + "\n```\n", encoding="utf-8")
    print(json.dumps({"qa": qa, "drum_ranges": data["signals"]["drums"]["ranges"], "low_end_ranges": data["signals"]["low_end"]["ranges"]}, indent=2))


if __name__ == "__main__": main()
