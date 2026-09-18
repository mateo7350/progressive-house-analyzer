"""Single frozen CENS/HPCP-like diagnostic for contaminated Melody pairs.

No chord recognition, model, pair generation, product score, or automatic pass.
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import librosa
import matplotlib.pyplot as plt
import numpy as np
import soundfile as sf
from scipy.ndimage import convolve1d


ROOT = Path(__file__).resolve().parents[2]
PAIR_ROOT = ROOT / "output" / "melody_pair_gt"
BASELINE = PAIR_ROOT / "local_harmony_diagnostic" / "summary.json"
OUT = ROOT / "output" / "tonal_preflight_cens_poc"
RAW = OUT / "raw"
HOP = 512
BINS_PER_OCTAVE = 36
N_OCTAVES = 7
N_BINS = BINS_PER_OCTAVE * N_OCTAVES
FMIN = float(librosa.note_to_hz("C1"))
CENS_THRESHOLDS = (0.05, 0.10, 0.20, 0.40)
SMOOTH_FRAMES = 41
DIAGNOSTIC_DISAGREEMENT_COSINE = 0.60
PITCH_CLASSES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def longest_run(mask: np.ndarray) -> int:
    best = current = 0
    for value in mask:
        current = current + 1 if value else 0
        best = max(best, current)
    return best


def trajectory_from_audio(audio: np.ndarray, sr: int) -> dict:
    harmonic = librosa.effects.harmonic(audio, margin=1.0)
    tuning = float(librosa.estimate_tuning(y=harmonic, sr=sr, bins_per_octave=BINS_PER_OCTAVE))
    half = len(harmonic) // 2
    half_tuning = [
        float(librosa.estimate_tuning(y=part, sr=sr, bins_per_octave=BINS_PER_OCTAVE))
        for part in (harmonic[:half], harmonic[half:])
    ]
    cqt = np.abs(librosa.cqt(
        harmonic, sr=sr, hop_length=HOP, fmin=FMIN, n_bins=N_BINS,
        bins_per_octave=BINS_PER_OCTAVE, tuning=tuning,
    )).astype(np.float64) ** 2
    # CQT starts at C1. Fold 3 sub-bins per semitone over seven octaves.
    folded = cqt.reshape(N_OCTAVES, 12, 3, cqt.shape[1]).sum(axis=(0, 2))
    relative = folded / np.maximum(np.max(folded, axis=0, keepdims=True), 1e-12)
    compressed = np.log1p(10.0 * relative)
    l1 = compressed / np.maximum(np.sum(compressed, axis=0, keepdims=True), 1e-12)
    quantized = sum((l1 >= threshold).astype(np.float64) * 0.25 for threshold in CENS_THRESHOLDS)
    window = np.hanning(SMOOTH_FRAMES)
    window /= np.sum(window)
    smoothed = convolve1d(quantized, window, axis=1, mode="nearest")
    frames = smoothed / np.maximum(np.linalg.norm(smoothed, axis=0, keepdims=True), 1e-12)
    edges = np.linspace(0, frames.shape[1], 33).round().astype(int)
    beats = np.zeros((12, 32), dtype=np.float64)
    for beat in range(32):
        start, end = edges[beat], max(edges[beat] + 1, edges[beat + 1])
        beats[:, beat] = np.median(frames[:, start:end], axis=1)
    beats /= np.maximum(np.linalg.norm(beats, axis=0, keepdims=True), 1e-12)
    return {
        "frames": frames, "beats": beats, "tuning_bins": tuning,
        "tuning_cents": tuning * (1200.0 / BINS_PER_OCTAVE),
        "half_tuning_bins": half_tuning,
        "half_tuning_spread_cents": abs(half_tuning[1] - half_tuning[0]) * (1200.0 / BINS_PER_OCTAVE),
    }


def load_trajectory(path: Path, gain: float = 1.0) -> dict:
    stereo, sr = sf.read(path, dtype="float32", always_2d=True)
    mono = np.mean(stereo, axis=1) * gain
    result = trajectory_from_audio(mono, sr)
    result.update({"path": path.relative_to(ROOT).as_posix(), "sha256": sha256(path), "gain": gain})
    return result


def compare(a: np.ndarray, b: np.ndarray) -> dict:
    cosine = np.sum(a * b, axis=0)
    overlap = np.sum(np.minimum(a, b), axis=0) / np.maximum(np.sum(np.maximum(a, b), axis=0), 1e-12)
    tonnetz_a = librosa.feature.tonnetz(chroma=a)
    tonnetz_b = librosa.feature.tonnetz(chroma=b)
    tonnetz = np.linalg.norm(tonnetz_a - tonnetz_b, axis=0)
    disagreement = cosine < DIAGNOSTIC_DISAGREEMENT_COSINE
    return {
        "cosine": cosine, "overlap": overlap, "tonnetz_distance": tonnetz,
        "median_cosine": float(np.median(cosine)),
        "mean_cosine": float(np.mean(cosine)),
        "p10_cosine": float(np.percentile(cosine, 10)),
        "median_overlap": float(np.median(overlap)),
        "mean_tonnetz_distance": float(np.mean(tonnetz)),
        "disagreement_beats_below_0_60": int(np.sum(disagreement)),
        "longest_disagreement_run_beats": longest_run(disagreement),
    }


def serial_metrics(metrics: dict) -> dict:
    return {key: value for key, value in metrics.items() if not isinstance(value, np.ndarray)}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader((PAIR_ROOT / "pairs.csv").open(encoding="utf-8")))
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    baseline_by_id = {item["pair_id"]: item for item in baseline["pairs"]}
    cache = {}
    results = []
    for row in rows:
        pair_id = row["pair_id"]
        path_a, path_b = PAIR_ROOT / row["clip_a"], PAIR_ROOT / row["clip_b"]
        a = cache.setdefault(path_a.name, load_trajectory(path_a))
        b = cache.setdefault(path_b.name, load_trajectory(path_b))
        metrics = compare(a["beats"], b["beats"])
        shifts = []
        for shift in range(-6, 7):
            shifted_metrics = compare(a["beats"], np.roll(b["beats"], shift, axis=0))
            shifts.append({"additional_semitones_on_processed_b": shift, **serial_metrics(shifted_metrics)})
        base = baseline_by_id[pair_id]
        payload = {
            "pair_id": pair_id,
            "tuning_a_cents": a["tuning_cents"], "tuning_b_cents": b["tuning_cents"],
            "tuning_a_half_spread_cents": a["half_tuning_spread_cents"],
            "tuning_b_half_spread_cents": b["half_tuning_spread_cents"],
            "metrics": serial_metrics(metrics),
            "baseline": {
                "median_cosine": base["median_same_beat_chroma_cosine"],
                "p10_cosine": base["p10_same_beat_chroma_cosine"],
                "mean_tonnetz_distance": base["mean_same_beat_tonnetz_distance"],
            },
            "transpose_diagnostic": shifts,
        }
        results.append(payload)
        np.savez_compressed(
            RAW / f"{pair_id}.npz",
            frame_profile_a=a["frames"].astype(np.float32), frame_profile_b=b["frames"].astype(np.float32),
            beat_profile_a=a["beats"].astype(np.float32), beat_profile_b=b["beats"].astype(np.float32),
            cosine=metrics["cosine"].astype(np.float32), overlap=metrics["overlap"].astype(np.float32),
            tonnetz_distance=metrics["tonnetz_distance"].astype(np.float32),
        )
        fig, axes = plt.subplots(5, 1, figsize=(12, 9), constrained_layout=True)
        axes[0].imshow(a["beats"], aspect="auto", origin="lower", cmap="magma", vmin=0, vmax=1)
        axes[1].imshow(b["beats"], aspect="auto", origin="lower", cmap="magma", vmin=0, vmax=1)
        for axis, title in zip(axes[:2], ("A tuning-aware CENS/HPCP-like", "B tuning-aware CENS/HPCP-like")):
            axis.set_yticks(range(12), PITCH_CLASSES); axis.set_title(title)
        beats = np.arange(32) + 0.5
        axes[2].plot(beats, metrics["cosine"], marker=".", label="new")
        axes[2].axhline(DIAGNOSTIC_DISAGREEMENT_COSINE, color="red", linestyle="--", label="diagnostic only")
        axes[2].set_ylim(0, 1.02); axes[2].legend(); axes[2].set_title("Same-beat cosine")
        axes[3].plot(beats, metrics["overlap"], marker=".", color="#4c9"); axes[3].set_title("Pitch-class overlap (intersection/union)")
        axes[4].plot(range(-6, 7), [item["median_cosine"] for item in shifts], marker="o", label="median")
        axes[4].plot(range(-6, 7), [item["p10_cosine"] for item in shifts], marker=".", label="P10")
        axes[4].axvline(0, color="black", linestyle="--"); axes[4].legend(); axes[4].set_title("Representational shifts only; none selected")
        for axis in axes[2:]: axis.grid(alpha=0.2)
        fig.suptitle(f"{pair_id}: baseline median {base['median_same_beat_chroma_cosine']:.3f} → new {metrics['median_cosine']:.3f}")
        fig.savefig(OUT / f"{pair_id}.png", dpi=130); plt.close(fig)

    # Positive controls are computed without writing transformed audio.
    controls = []
    for pair_id in ("P02", "P05", "P10"):
        path = PAIR_ROOT / "clips" / f"{pair_id}_A.wav"
        original = cache[path.name]
        gained = load_trajectory(path, gain=0.5)
        controls.extend([
            {"control": f"SELF_{pair_id}_A", **serial_metrics(compare(original["beats"], original["beats"]))},
            {"control": f"GAIN_MINUS_6DB_{pair_id}_A", **serial_metrics(compare(original["beats"], gained["beats"]))},
        ])
    report = {
        "status": "DIAGNOSTIC_DEVELOPMENT_NOT_PRODUCT",
        "representation": {
            "dependencies": "librosa + NumPy + SciPy",
            "hpss_margin": 1.0, "hop_length": HOP, "bins_per_octave": BINS_PER_OCTAVE,
            "octaves": N_OCTAVES, "tuning": "librosa estimate_tuning on harmonic signal; applied to CQT basis",
            "folding": "7 octaves x 12 pitch classes x 3 sub-bins, energy-summed",
            "compression": "frame-relative power then log1p(10*x)",
            "normalization": "frame L1 before CENS quantization; frame and beat L2 after smoothing",
            "cens_thresholds": CENS_THRESHOLDS, "hann_smoothing_frames": SMOOTH_FRAMES,
            "beat_sync": "median within each of 32 equal frozen beat intervals",
            "diagnostic_disagreement": "cosine < 0.60; frozen before results; not productive",
        },
        "pairs": results, "positive_controls": controls,
        "new_pairs_created": 0, "audio_created_or_modified": 0,
    }
    (OUT / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    files = sorted(path for path in OUT.rglob("*") if path.is_file() and path.name != "manifest.json")
    manifest = {"generator": {"path": Path(__file__).relative_to(ROOT).as_posix(), "sha256": sha256(Path(__file__))},
                "files": [{"path": path.relative_to(ROOT).as_posix(), "sha256": sha256(path), "size": path.stat().st_size} for path in files]}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({"pairs": len(results), "controls": len(controls), "output": str(OUT)}, indent=2))


if __name__ == "__main__":
    main()
