"""Minimal Basic Pitch register-activity audit; no product states or thresholds."""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from basic_pitch import ICASSP_2022_MODEL_PATH
from basic_pitch.constants import ANNOTATIONS_FPS, FREQ_BINS_NOTES
from basic_pitch.inference import Model, run_inference

ROOT = Path(__file__).resolve().parents[2]
AUDIO = ROOT / "v1_poc_input" / "Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav"
ANALYSIS = ROOT / "output" / "perceptual_layer_model_v1" / "track_analysis.json"
OUT = ROOT / "output" / "basic_pitch_harmonic_poc_v1"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def block_reduce(x: np.ndarray, n: int) -> np.ndarray:
    edges = np.linspace(0, len(x), n + 1, dtype=int)
    return np.array([float(np.mean(x[edges[i] : edges[i + 1]])) if edges[i] < edges[i + 1] else 0.0 for i in range(n)])


def main() -> None:
    if not AUDIO.is_file() or not ANALYSIS.is_file():
        raise FileNotFoundError("Frozen Rezident WAV or product timing artifact is missing")
    OUT.mkdir(parents=True, exist_ok=True)
    timing = json.loads(ANALYSIS.read_text(encoding="utf-8"))["timing"]
    beats = np.asarray(timing["beat_times_seconds"], dtype=float)
    quad_starts = beats[np.arange(0, len(beats) - 31, 32)]
    duration = float(sf.info(AUDIO).duration)

    start = time.perf_counter()
    model = Model(ICASSP_2022_MODEL_PATH)
    model_output = run_inference(AUDIO, model)
    elapsed = time.perf_counter() - start
    if "note" not in model_output:
        raise KeyError(f"Expected Basic Pitch `note` activation, got {list(model_output)}")
    note = np.asarray(model_output["note"], dtype=np.float32)
    # Basic Pitch note output is time x 88 pitch bins (A0=27.5 Hz through C8).
    times = np.arange(note.shape[0], dtype=np.float64) / ANNOTATIONS_FPS
    split_midi = 48  # C3, 130.81 Hz: a single diagnostic register split, not product policy.
    midi = np.arange(21, 21 + note.shape[1])
    low_mask = midi < split_midi
    low = note[:, low_mask].mean(axis=1)
    mid_high = note[:, ~low_mask].mean(axis=1)

    # Preserve every official raw output tensor, plus the direct register diagnostics.
    raw_save = {f"model_{key}": np.asarray(value) for key, value in model_output.items()}
    raw_save.update({
        "frame_times_seconds": times,
        "note_pitch_hz": np.asarray(FREQ_BINS_NOTES, dtype=np.float32),
        "note_midi": midi,
        "low_activation": low,
        "mid_high_activation": mid_high,
    })
    np.savez_compressed(OUT / "basic_pitch_model_output_raw.npz", **raw_save)

    summaries = []
    for i, start_s in enumerate(quad_starts):
        end_s = float(quad_starts[i + 1]) if i + 1 < len(quad_starts) else float(beats[(i * 32) + 31])
        mask = (times >= start_s) & (times < end_s)
        summaries.append({
            "quadrature": i + 1,
            "start_seconds": float(start_s), "end_seconds": end_s,
            "low_mean_note_activation": float(np.mean(low[mask])),
            "low_median_note_activation": float(np.median(low[mask])),
            "low_p90_note_activation": float(np.percentile(low[mask], 90)),
            "mid_high_mean_note_activation": float(np.mean(mid_high[mask])),
            "mid_high_median_note_activation": float(np.median(mid_high[mask])),
            "mid_high_p90_note_activation": float(np.percentile(mid_high[mask], 90)),
        })

    audio, sr = sf.read(AUDIO, always_2d=True)
    waveform = block_reduce(np.mean(np.abs(audio), axis=1), 3000)
    overview_n = 3000
    audit_data = {
        "audio_relative_path": "../../v1_poc_input/Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav",
        "duration_seconds": duration,
        "waveform_abs_mean": waveform.tolist(),
        "low_overview": block_reduce(low, overview_n).tolist(),
        "mid_high_overview": block_reduce(mid_high, overview_n).tolist(),
        "quadrature_starts_seconds": quad_starts.tolist(),
        "quadrature_summaries": summaries,
        "register_split": {"midi": split_midi, "name": "C3", "hz": float(440 * 2 ** ((split_midi - 69) / 12)), "low": "A0–B2", "mid_high": "C3–C8", "diagnostic_only": True},
        "frame_rate_hz": ANNOTATIONS_FPS,
    }
    (OUT / "audit_data.json").write_text(json.dumps(audit_data, indent=2), encoding="utf-8")

    meta = {
        "input_audio": str(AUDIO), "input_sha256": sha256(AUDIO),
        "timing_artifact": str(ANALYSIS), "timing_axis": timing.get("axis"),
        "beat_count": len(beats), "quadrature_count": len(quad_starts),
        "basic_pitch_model": str(ICASSP_2022_MODEL_PATH), "model_sha256": sha256(Path(ICASSP_2022_MODEL_PATH)),
        "runtime": "ONNXRuntime CPUExecutionProvider", "elapsed_seconds": elapsed,
        "frame_rate_hz": ANNOTATIONS_FPS, "note_shape": list(note.shape),
        "diagnostic_register_split": audit_data["register_split"],
    }
    (OUT / "provenance.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
