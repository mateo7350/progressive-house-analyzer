"""Diagnostic-only local harmonic audit of the frozen melody pair stimuli.

This does not select, regenerate, or score pairs for product use. It preserves
the original WAVs and describes simultaneous local harmonic agreement using
HPSS harmonic CQT chroma synchronized to the existing 32-beat windows.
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


ROOT = Path(__file__).resolve().parents[2]
PAIR_ROOT = ROOT / "output" / "melody_pair_gt"
OUT = PAIR_ROOT / "local_harmony_diagnostic"
HOP = 512
PITCH_CLASSES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def beat_sync_harmonic_chroma(path: Path) -> tuple[np.ndarray, np.ndarray, dict]:
    stereo, sr = sf.read(path, dtype="float32", always_2d=True)
    mono = np.mean(stereo, axis=1)
    harmonic = librosa.effects.harmonic(mono, margin=1.0)
    chroma = librosa.feature.chroma_cqt(y=harmonic, sr=sr, hop_length=HOP)
    frame_edges = np.linspace(0, chroma.shape[1], 33).round().astype(int)
    synced = np.zeros((12, 32), dtype=np.float64)
    for beat in range(32):
        start, end = frame_edges[beat], max(frame_edges[beat] + 1, frame_edges[beat + 1])
        synced[:, beat] = np.mean(chroma[:, start:end], axis=1)
    norm = np.linalg.norm(synced, axis=0, keepdims=True)
    normalized = synced / np.maximum(norm, 1e-12)
    frame_norm = chroma / np.maximum(np.linalg.norm(chroma, axis=0, keepdims=True), 1e-12)
    return normalized, frame_norm, {
        "path": path.relative_to(ROOT).as_posix(),
        "sha256": sha256(path),
        "sample_rate": sr,
        "duration_seconds": len(stereo) / sr,
    }


def diagnose(row: dict[str, str]) -> dict:
    pair_id = row["pair_id"]
    a, a_frames, a_file = beat_sync_harmonic_chroma(PAIR_ROOT / row["clip_a"])
    b, b_frames, b_file = beat_sync_harmonic_chroma(PAIR_ROOT / row["clip_b"])
    cosine = np.sum(a * b, axis=0)
    tonnetz_a = librosa.feature.tonnetz(chroma=a)
    tonnetz_b = librosa.feature.tonnetz(chroma=b)
    tonal_distance = np.linalg.norm(tonnetz_a - tonnetz_b, axis=0)
    dominant_a = np.argmax(a, axis=0)
    dominant_b = np.argmax(b, axis=0)
    dominant_match = dominant_a == dominant_b

    delta_a = np.diff(a, axis=1)
    delta_a /= np.maximum(np.linalg.norm(delta_a, axis=0, keepdims=True), 1e-12)
    transpose_trajectory = []
    for semitones in range(-6, 7):
        shifted = np.roll(b, semitones, axis=0)
        shifted_cosine = np.sum(a * shifted, axis=0)
        shifted_tonnetz = librosa.feature.tonnetz(chroma=shifted)
        delta_b = np.diff(shifted, axis=1)
        delta_b /= np.maximum(np.linalg.norm(delta_b, axis=0, keepdims=True), 1e-12)
        transition_cosine = np.sum(delta_a * delta_b, axis=0)
        transpose_trajectory.append({
            "additional_semitones_on_processed_b": semitones,
            "median_same_beat_chroma_cosine": float(np.median(shifted_cosine)),
            "p10_same_beat_chroma_cosine": float(np.percentile(shifted_cosine, 10)),
            "mean_tonnetz_distance": float(np.mean(np.linalg.norm(tonnetz_a - shifted_tonnetz, axis=0))),
            "median_chroma_transition_cosine": float(np.median(transition_cosine)),
        })
    by_median = sorted(transpose_trajectory, key=lambda item: item["median_same_beat_chroma_cosine"], reverse=True)
    zero_shift_rank = next(index + 1 for index, item in enumerate(by_median) if item["additional_semitones_on_processed_b"] == 0)

    np.savez_compressed(
        OUT / f"{pair_id}_local_harmony_raw.npz",
        harmonic_cqt_chroma_a_frames=a_frames.astype(np.float32),
        harmonic_cqt_chroma_b_frames=b_frames.astype(np.float32),
        harmonic_cqt_chroma_a_beats=a.astype(np.float32),
        harmonic_cqt_chroma_b_beats=b.astype(np.float32),
        same_beat_chroma_cosine=cosine.astype(np.float32),
        same_beat_tonnetz_distance=tonal_distance.astype(np.float32),
        transpose_additional_semitones=np.arange(-6, 7, dtype=np.int8),
        transpose_median_chroma_cosine=np.asarray([item["median_same_beat_chroma_cosine"] for item in transpose_trajectory], dtype=np.float32),
        transpose_p10_chroma_cosine=np.asarray([item["p10_same_beat_chroma_cosine"] for item in transpose_trajectory], dtype=np.float32),
        transpose_mean_tonnetz_distance=np.asarray([item["mean_tonnetz_distance"] for item in transpose_trajectory], dtype=np.float32),
        transpose_median_transition_cosine=np.asarray([item["median_chroma_transition_cosine"] for item in transpose_trajectory], dtype=np.float32),
    )

    figure, axes = plt.subplots(5, 1, figsize=(12, 9), constrained_layout=True)
    axes[0].imshow(a, aspect="auto", origin="lower", cmap="magma", vmin=0, vmax=1)
    axes[0].set_yticks(range(12), PITCH_CLASSES)
    axes[0].set_title(f"{pair_id} — A: harmonic CQT chroma (beat-synchronous)")
    axes[1].imshow(b, aspect="auto", origin="lower", cmap="magma", vmin=0, vmax=1)
    axes[1].set_yticks(range(12), PITCH_CLASSES)
    axes[1].set_title("B: harmonic CQT chroma after frozen pitch/tempo processing")
    axes[2].plot(np.arange(32) + 0.5, cosine, color="#3f78bf", marker=".")
    axes[2].set_ylim(0, 1.02)
    axes[2].set_ylabel("cosine")
    axes[2].set_title("Same-beat chroma cosine (descriptive; not a compatibility score)")
    axes[3].plot(np.arange(32) + 0.5, tonal_distance, color="#b44747", marker=".")
    axes[3].set_ylabel("distance")
    axes[3].set_xlabel("Beat within frozen 32-beat pair")
    axes[3].set_title("Same-beat Tonnetz distance (descriptive)")
    shifts = [item["additional_semitones_on_processed_b"] for item in transpose_trajectory]
    axes[4].plot(shifts, [item["median_same_beat_chroma_cosine"] for item in transpose_trajectory], marker="o", label="median beat chroma")
    axes[4].plot(shifts, [item["p10_same_beat_chroma_cosine"] for item in transpose_trajectory], marker=".", label="P10 beat chroma")
    axes[4].axvline(0, color="black", alpha=0.4, linestyle="--", label="frozen audio shift")
    axes[4].set_xlabel("Additional representational transposition of processed B (semitones)")
    axes[4].set_ylabel("cosine")
    axes[4].set_title("Fixed -6…+6 trajectory audit; no audio generated and no shift selected")
    axes[4].legend(loc="lower right", fontsize=8)
    for axis in axes[:4]:
        axis.set_xlim(0, 32)
        axis.set_xticks(np.arange(0, 33, 4))
        axis.grid(axis="x", alpha=0.18)
    plot_path = OUT / f"{pair_id}_local_harmony.png"
    figure.savefig(plot_path, dpi=140)
    plt.close(figure)

    return {
        "pair_id": pair_id,
        "track_a": row["track_a"],
        "track_b": row["track_b"],
        "global_key_a": row["key_a"],
        "camelot_a": row["camelot_a"],
        "global_key_b_original": row["key_b_original"],
        "camelot_b_original": row["camelot_b_original"],
        "pitch_shift_b_semitones": float(row["pitch_shift_b_semitones"]),
        "declared_global_relation": row["key_relation_after_transform"],
        "selection_harmonic_basis": "global store key/Camelot only; no local harmonic representation",
        "mean_same_beat_chroma_cosine": float(np.mean(cosine)),
        "median_same_beat_chroma_cosine": float(np.median(cosine)),
        "p10_same_beat_chroma_cosine": float(np.percentile(cosine, 10)),
        "mean_same_beat_tonnetz_distance": float(np.mean(tonal_distance)),
        "dominant_pitch_class_match_fraction": float(np.mean(dominant_match)),
        "median_chroma_transition_cosine_at_frozen_shift": transpose_trajectory[6]["median_chroma_transition_cosine"],
        "best_additional_shift_by_median_chroma_only": by_median[0]["additional_semitones_on_processed_b"],
        "frozen_shift_rank_among_13_by_median_chroma": zero_shift_rank,
        "transpose_trajectory_diagnostic": transpose_trajectory,
        "lowest_agreement_beats_zero_based": np.argsort(cosine)[:5].tolist(),
        "plot": plot_path.relative_to(ROOT).as_posix(),
        "clip_a": a_file,
        "clip_b": b_file,
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader((PAIR_ROOT / "pairs.csv").open(encoding="utf-8")))
    results = [diagnose(row) for row in rows]
    ranked = sorted(results, key=lambda item: item["median_same_beat_chroma_cosine"])
    payload = {
        "status": "DIAGNOSTIC_ONLY_NOT_MELODIC_COMPATIBILITY_GT",
        "principle": "GLOBAL KEY COMPATIBILITY != LOCAL HARMONIC COMPATIBILITY",
        "pair_count": len(results),
        "source_audio_regenerated": False,
        "method": {
            "input": "frozen A/B pair WAVs (MIX not analyzed)",
            "representation": "mono -> librosa HPSS harmonic -> CQT chroma -> mean per each of 32 equal beat intervals -> L2 normalization",
            "descriptors": [
                "same-beat chroma cosine",
                "same-beat Tonnetz Euclidean distance",
                "dominant pitch-class exact-match fraction",
                "beat-to-beat chroma transition cosine",
                "fixed -6..+6 representational transpose trajectories",
            ],
            "warning": "Descriptors are diagnostic views, not a definitive harmonic compatibility score or chord estimator. The transpose audit reports every shift and does not choose or render audio.",
        },
        "lowest_to_highest_local_chroma_agreement": [item["pair_id"] for item in ranked],
        "pairs": results,
    }
    (OUT / "summary.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    fields = [
        "pair_id", "global_key_a", "camelot_a", "global_key_b_original",
        "camelot_b_original", "pitch_shift_b_semitones", "declared_global_relation",
        "median_same_beat_chroma_cosine", "mean_same_beat_chroma_cosine",
        "p10_same_beat_chroma_cosine", "mean_same_beat_tonnetz_distance",
        "dominant_pitch_class_match_fraction", "plot",
        "median_chroma_transition_cosine_at_frozen_shift",
        "best_additional_shift_by_median_chroma_only",
        "frozen_shift_rank_among_13_by_median_chroma",
    ]
    with (OUT / "summary.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows({key: item[key] for key in fields} for item in results)
    files = [
        {"path": path.relative_to(ROOT).as_posix(), "sha256": sha256(path), "size": path.stat().st_size}
        for path in sorted(OUT.iterdir())
        if path.is_file() and path.name != "manifest.json"
    ]
    manifest = {
        "status": "LOCAL_HARMONIC_PREFLIGHT_BASELINE_B",
        "dataset": "DEVELOPMENT_CONTAMINATED_10_HUMAN_FAILED_PAIRS",
        "new_pairs_created": 0,
        "audio_files_created_or_modified": 0,
        "generator": {
            "path": Path(__file__).relative_to(ROOT).as_posix(),
            "sha256": sha256(Path(__file__)),
        },
        "files": files,
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({
        "pairs": len(results),
        "lowest_to_highest_local_chroma_agreement": payload["lowest_to_highest_local_chroma_agreement"],
        "output": str(OUT),
    }, indent=2))


if __name__ == "__main__":
    main()
