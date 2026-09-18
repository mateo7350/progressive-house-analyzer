"""Batch-audit the current fixed Track Energy Score on validation audio.

This script deliberately reuses the project's audio loader, feature builder and
Track Energy implementation. It does not infer expected energy from filenames and
does not fit or alter any model parameters.
"""

from __future__ import annotations

import argparse
import csv
import gc
import json
import sys
import time
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.audio_loader import load_audio  # noqa: E402
from src.features import (  # noqa: E402
    DEFAULT_HOP_LENGTH,
    TRACK_ENERGY_WEIGHTS,
    build_multidimensional_features,
    calculate_duration,
    compute_track_energy_analysis,
    detect_bpm,
)


SUPPORTED_EXTENSIONS = {".wav", ".wave", ".aif", ".aiff", ".flac", ".mp3"}
COMPONENT_FIELDS = (
    "absolute_intensity",
    "tempo_context",
    "transient_activity",
    "relative_spectral_flux",
    "mean_spectral_entropy",
    "bass_ratio",
    "absolute_percussive_level",
    "pulse_clarity",
    "rhythmic_regularity",
)
MODEL_COMPONENT_KEYS = {
    "absolute_intensity": "absolute_intensity",
    "tempo_context": "tempo_context",
    "transient_activity": "transient_activity",
    "relative_spectral_flux": "relative_spectral_flux",
    "mean_spectral_entropy": "spectral_entropy",
    "bass_ratio": "bass_ratio",
    "absolute_percussive_level": "absolute_percussive_level",
    "pulse_clarity": "pulse_clarity",
    "rhythmic_regularity": "rhythmic_regularity",
}
REFERENCE_FIELDS = (
    "rms_percentile_75",
    "rms_dbfs_reference_value",
    "percussive_percentile_75",
    "percussive_dbfs_reference_value",
    "mean_total_stft_magnitude",
    "mean_spectral_flux",
    "mean_bass_energy",
)
TIMING_FIELDS = ("load_seconds", "bpm_seconds", "features_seconds", "score_seconds", "total_seconds")


def find_audio_files(directory: Path):
    return sorted(
        (path for path in directory.iterdir() if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS),
        key=lambda path: path.name.casefold(),
    )


def analyze_track(path: Path):
    started = time.perf_counter()
    step = started
    audio, sample_rate = load_audio(str(path))
    loaded = time.perf_counter()
    bpm = detect_bpm(audio, sample_rate)
    bpm_done = time.perf_counter()
    features = build_multidimensional_features(
        audio,
        sample_rate,
        hop_length=DEFAULT_HOP_LENGTH,
        bpm=bpm,
    )
    features_done = time.perf_counter()
    energy = compute_track_energy_analysis(
        audio,
        sample_rate,
        bpm=bpm,
        hop_length=DEFAULT_HOP_LENGTH,
        features=features,
    )
    finished = time.perf_counter()

    row = {
        "filename": path.name,
        "duration_seconds": calculate_duration(audio, sample_rate),
        "bpm": bpm,
        "track_energy_score": energy["track_energy_score"],
    }
    for output_name, model_name in MODEL_COMPONENT_KEYS.items():
        row[output_name] = energy["components"][model_name]
        row[f"contribution_{output_name}"] = energy["weighted_contributions"][model_name]
    row.update(energy["references"])
    row.update({
        "load_seconds": loaded - step,
        "bpm_seconds": bpm_done - loaded,
        "features_seconds": features_done - bpm_done,
        "score_seconds": finished - features_done,
        "total_seconds": finished - started,
    })
    del features, energy, audio
    gc.collect()
    return row


def write_csv(path: Path, rows, fieldnames):
    with path.open("w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def safe_correlation(component_values, score_values):
    component_values = np.asarray(component_values, dtype=float)
    score_values = np.asarray(score_values, dtype=float)
    if len(component_values) < 2 or np.std(component_values) <= 1e-12 or np.std(score_values) <= 1e-12:
        return None
    return float(np.corrcoef(component_values, score_values)[0, 1])


def build_summary(rows, batch_seconds):
    score_values = np.asarray([row["track_energy_score"] for row in rows], dtype=float)
    small_range_threshold = 0.05
    boundary_threshold = 0.05
    almost_all_fraction = 0.80
    almost_all_count = int(np.ceil(len(rows) * almost_all_fraction))
    component_statistics = {}
    small_range_components = []
    near_boundary_components = []
    saturated_components = []

    for component in COMPONENT_FIELDS:
        values = np.asarray([row[component] for row in rows], dtype=float)
        value_range = float(np.ptp(values))
        near_zero_count = int(np.sum(values <= boundary_threshold))
        near_one_count = int(np.sum(values >= 1.0 - boundary_threshold))
        exact_zero_count = int(np.sum(values <= 1e-12))
        exact_one_count = int(np.sum(values >= 1.0 - 1e-12))
        statistics = {
            "min": float(np.min(values)),
            "max": float(np.max(values)),
            "mean": float(np.mean(values)),
            "range": value_range,
            "near_zero_count": near_zero_count,
            "near_one_count": near_one_count,
            "exact_zero_count": exact_zero_count,
            "exact_one_count": exact_one_count,
            "correlation_with_track_energy_score": safe_correlation(values, score_values),
        }
        component_statistics[component] = statistics
        if value_range <= small_range_threshold:
            small_range_components.append(component)
        if near_zero_count >= almost_all_count or near_one_count >= almost_all_count:
            near_boundary_components.append(component)
        if exact_zero_count >= almost_all_count or exact_one_count >= almost_all_count:
            saturated_components.append(component)

    anomalies = []
    numeric_fields = ("duration_seconds", "bpm", "track_energy_score", *COMPONENT_FIELDS, *REFERENCE_FIELDS)
    for row in rows:
        invalid = [field for field in numeric_fields if not np.isfinite(float(row[field]))]
        if invalid:
            anomalies.append({"filename": row["filename"], "non_finite_fields": invalid})

    return {
        "track_count": len(rows),
        "model": {
            "name": "current fixed Track Energy Score",
            "weights": TRACK_ENERGY_WEIGHTS,
            "weights_changed": False,
        },
        "diagnostic_thresholds": {
            "small_component_range": small_range_threshold,
            "near_boundary_distance": boundary_threshold,
            "almost_all_fraction": almost_all_fraction,
            "note": "Five tracks are descriptive evidence only; correlations are not statistically stable.",
        },
        "track_energy_score": {
            "min": float(np.min(score_values)),
            "max": float(np.max(score_values)),
            "mean": float(np.mean(score_values)),
            "range": float(np.ptp(score_values)),
        },
        "components": component_statistics,
        "components_by_descending_range": sorted(
            COMPONENT_FIELDS,
            key=lambda name: component_statistics[name]["range"],
            reverse=True,
        ),
        "components_with_small_range": small_range_components,
        "components_near_zero_or_one_in_almost_all_tracks": near_boundary_components,
        "components_exactly_saturated_in_almost_all_tracks": saturated_components,
        "technical_anomalies": anomalies,
        "processing_times": {
            "batch_total_seconds": batch_seconds,
            "per_track": {
                row["filename"]: {field: row[field] for field in TIMING_FIELDS}
                for row in rows
            },
        },
    }


def plot_components(rows, path: Path):
    matrix = np.asarray([[row[component] for component in COMPONENT_FIELDS] for row in rows], dtype=float)
    labels = [row["filename"] for row in rows]
    display_components = [name.replace("mean_", "").replace("_", " ") for name in COMPONENT_FIELDS]
    figure, axis = plt.subplots(figsize=(15, 6.5))
    image = axis.imshow(matrix, aspect="auto", vmin=0, vmax=1, cmap="viridis")
    axis.set_xticks(np.arange(len(COMPONENT_FIELDS)), labels=display_components, rotation=32, ha="right")
    axis.set_yticks(np.arange(len(labels)), labels=labels)
    for row_index in range(matrix.shape[0]):
        for column_index in range(matrix.shape[1]):
            value = matrix[row_index, column_index]
            axis.text(column_index, row_index, f"{value:.3f}", ha="center", va="center",
                      color="white" if value < 0.72 else "black", fontsize=8)
    axis.set_title("Current Track Energy Score components — validation tracks")
    figure.colorbar(image, ax=axis, label="Component value (fixed 0–1 scale)", fraction=0.025, pad=0.02)
    figure.tight_layout()
    figure.savefig(path, dpi=160)
    plt.close(figure)


def plot_scores(ranked_rows, path: Path):
    filenames = [row["filename"] for row in ranked_rows]
    scores = [row["track_energy_score"] for row in ranked_rows]
    figure, axis = plt.subplots(figsize=(12, 5.5))
    bars = axis.barh(filenames, scores, color="#447ac4")
    axis.invert_yaxis()
    axis.set_xlim(0, 1)
    axis.set_xlabel("Track Energy Score (fixed 0–1 scale)")
    axis.set_title("Current Track Energy Score ranking")
    axis.grid(axis="x", alpha=0.2)
    for bar, score in zip(bars, scores):
        axis.text(min(score + 0.012, 0.97), bar.get_y() + bar.get_height() / 2, f"{score:.4f}", va="center")
    figure.tight_layout()
    figure.savefig(path, dpi=160)
    plt.close(figure)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio-dir", type=Path, default=Path("audio/validation"))
    parser.add_argument("--output-dir", type=Path, default=Path("output/validation"))
    args = parser.parse_args()
    if not args.audio_dir.is_dir():
        raise FileNotFoundError(f"Validation audio directory not found: {args.audio_dir}")
    audio_files = find_audio_files(args.audio_dir)
    if not audio_files:
        raise FileNotFoundError(f"No compatible audio files found in: {args.audio_dir}")
    args.output_dir.mkdir(parents=True, exist_ok=True)

    batch_started = time.perf_counter()
    rows = []
    for index, audio_path in enumerate(audio_files, start=1):
        print(f"[{index}/{len(audio_files)}] Analyzing {audio_path.name}", flush=True)
        row = analyze_track(audio_path)
        rows.append(row)
        print(f"  score={row['track_energy_score']:.6f} bpm={row['bpm']:.3f} time={row['total_seconds']:.1f}s", flush=True)
    batch_seconds = time.perf_counter() - batch_started

    contribution_fields = tuple(f"contribution_{name}" for name in COMPONENT_FIELDS)
    validation_fields = (
        "filename", "duration_seconds", "bpm", "track_energy_score",
        *COMPONENT_FIELDS, *contribution_fields, *REFERENCE_FIELDS, *TIMING_FIELDS,
    )
    write_csv(args.output_dir / "track_energy_validation.csv", rows, validation_fields)

    ranked_rows = sorted(rows, key=lambda row: row["track_energy_score"], reverse=True)
    ranking_rows = [{"rank": rank, **row} for rank, row in enumerate(ranked_rows, start=1)]
    ranking_fields = (
        "rank", "filename", "track_energy_score", "bpm",
        *COMPONENT_FIELDS, *contribution_fields,
    )
    write_csv(args.output_dir / "track_energy_ranking.csv", ranking_rows, ranking_fields)

    summary = build_summary(rows, batch_seconds)
    (args.output_dir / "track_energy_validation_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    plot_components(rows, args.output_dir / "track_energy_components.png")
    plot_scores(ranked_rows, args.output_dir / "track_energy_scores.png")
    print(f"Wrote validation artifacts to {args.output_dir}")


if __name__ == "__main__":
    main()
