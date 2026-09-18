"""Validate legacy Track Energy and loudness-normalized Track Energy V3."""

from __future__ import annotations

import argparse
import csv
import gc
import sys
from pathlib import Path

import numpy as np
from scipy.stats import kendalltau, spearmanr


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.research_archive.diagnose_loudness_matching import HUMAN_ORDER, load_multichannel, mono_mix  # noqa: E402
from src.features import (  # noqa: E402
    DEFAULT_HOP_LENGTH,
    build_multidimensional_features,
    compute_track_energy_analysis,
    compute_track_energy_v3,
    detect_bpm,
)


COMPONENT_NAMES = (
    "absolute_intensity",
    "tempo_context",
    "transient_activity",
    "relative_spectral_flux",
    "spectral_entropy",
    "bass_ratio",
    "absolute_percussive_level",
    "pulse_clarity",
    "rhythmic_regularity",
)
PRACTICAL_TIE_THRESHOLD = 0.001


def write_csv(path, rows, fieldnames):
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio-dir", type=Path, default=Path("audio/validation"))
    parser.add_argument("--output-dir", type=Path, default=Path("output/validation"))
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    paths = sorted((p for p in args.audio_dir.iterdir() if p.suffix.lower() in {".wav", ".aif", ".aiff", ".flac", ".mp3"}), key=lambda p: p.name.casefold())
    if {path.name for path in paths} != set(HUMAN_ORDER):
        raise ValueError("Validation files do not match human ground truth")

    rows = []
    for index, path in enumerate(paths, 1):
        print(f"[{index}/{len(paths)}] {path.name}", flush=True)
        multichannel, sample_rate = load_multichannel(path)
        mono = mono_mix(multichannel)
        legacy_bpm = detect_bpm(mono, sample_rate)
        legacy_features = build_multidimensional_features(mono, sample_rate, hop_length=DEFAULT_HOP_LENGTH, bpm=legacy_bpm)
        legacy = compute_track_energy_analysis(mono, sample_rate, bpm=legacy_bpm, hop_length=DEFAULT_HOP_LENGTH, features=legacy_features)
        v3 = compute_track_energy_v3(multichannel, sample_rate, hop_length=DEFAULT_HOP_LENGTH)
        metadata = v3["loudness_metadata"]
        row = {
            "filename": path.name,
            "original_lufs": metadata["original_lufs"],
            "loudness_gain_db": metadata["gain_db"],
            "effective_target_lufs": metadata["effective_target_lufs"],
            "clipping_prevented": metadata["clipping_prevented"],
            "legacy_bpm": legacy_bpm,
            "v3_bpm": v3["bpm"],
            "track_energy_score": legacy["track_energy_score"],
            "track_energy_v3": v3["track_energy_v3"],
        }
        for component in COMPONENT_NAMES:
            output_name = "mean_spectral_entropy" if component == "spectral_entropy" else component
            row[f"legacy_{output_name}"] = legacy["components"][component]
            row[f"v3_{output_name}"] = v3["track_energy_v3_components"][component]
            row[f"change_{output_name}"] = row[f"v3_{output_name}"] - row[f"legacy_{output_name}"]
        rows.append(row)
        del multichannel, mono, legacy_features, legacy, v3
        gc.collect()

    legacy_order = sorted(rows, key=lambda row: row["track_energy_score"], reverse=True)
    v3_order = sorted(rows, key=lambda row: row["track_energy_v3"], reverse=True)
    human_rank = {name: index + 1 for index, name in enumerate(HUMAN_ORDER)}
    legacy_rank = {row["filename"]: index + 1 for index, row in enumerate(legacy_order)}
    v3_rank = {row["filename"]: index + 1 for index, row in enumerate(v3_order)}
    human_values = np.arange(1, len(HUMAN_ORDER) + 1, dtype=float)
    legacy_values = np.asarray([legacy_rank[name] for name in HUMAN_ORDER], dtype=float)
    v3_values = np.asarray([v3_rank[name] for name in HUMAN_ORDER], dtype=float)
    metrics = {
        "legacy_spearman": float(spearmanr(human_values, legacy_values).statistic),
        "v3_spearman": float(spearmanr(human_values, v3_values).statistic),
        "legacy_kendall": float(kendalltau(human_values, legacy_values).statistic),
        "v3_kendall": float(kendalltau(human_values, v3_values).statistic),
        "legacy_total_rank_error": int(np.sum(np.abs(human_values - legacy_values))),
        "v3_total_rank_error": int(np.sum(np.abs(human_values - v3_values))),
    }

    ranking_rows = []
    for index, row in enumerate(v3_order):
        previous_score = v3_order[index - 1]["track_energy_v3"] if index > 0 else None
        next_score = v3_order[index + 1]["track_energy_v3"] if index + 1 < len(v3_order) else None
        gap_previous = previous_score - row["track_energy_v3"] if previous_score is not None else None
        gap_next = row["track_energy_v3"] - next_score if next_score is not None else None
        nearest_gap = min(value for value in (gap_previous, gap_next) if value is not None)
        ranking_rows.append({
            "rank": index + 1,
            "filename": row["filename"],
            "track_energy_v3": row["track_energy_v3"],
            "track_energy_score": row["track_energy_score"],
            "score_gap_to_previous": gap_previous,
            "score_gap_to_next": gap_next,
            "nearest_separation": nearest_gap,
            "separation_interpretation": "practical tie / diferencia no material" if nearest_gap < PRACTICAL_TIE_THRESHOLD else "separated",
            "human_rank": human_rank[row["filename"]],
            "absolute_rank_error": abs(index + 1 - human_rank[row["filename"]]),
            **metrics,
        })

    write_csv(args.output_dir / "track_energy_v3_validation.csv", rows, list(rows[0].keys()))
    write_csv(args.output_dir / "track_energy_v3_ranking.csv", ranking_rows, list(ranking_rows[0].keys()))
    disastro = next(row for row in rows if "Disastro" in row["filename"])
    yield_track = next(row for row in rows if "Yield" in row["filename"])
    print(f"Disastro - Yield V3 = {disastro['track_energy_v3'] - yield_track['track_energy_v3']:+.9f}", flush=True)
    print(metrics, flush=True)


if __name__ == "__main__":
    main()
