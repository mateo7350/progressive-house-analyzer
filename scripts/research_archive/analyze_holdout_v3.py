"""Freeze blind Track Energy V3 predictions for unseen holdout audio."""

from __future__ import annotations

import argparse
import csv
import gc
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.research_archive.diagnose_loudness_matching import load_multichannel  # noqa: E402
from scripts.research_archive.validate_track_energy_v3 import PRACTICAL_TIE_THRESHOLD  # noqa: E402
from src.features import DEFAULT_HOP_LENGTH, compute_track_energy_v3  # noqa: E402


SUPPORTED_EXTENSIONS = {".wav", ".wave", ".aif", ".aiff", ".flac", ".mp3"}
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


def write_csv(path, rows, fieldnames):
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio-dir", type=Path, default=Path("audio/holdout"))
    parser.add_argument("--output-dir", type=Path, default=Path("output/holdout"))
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    paths = sorted(
        (path for path in args.audio_dir.iterdir() if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS),
        key=lambda path: path.name.casefold(),
    )
    if len(paths) != 5:
        raise ValueError(f"Blind holdout requires exactly 5 compatible tracks; found {len(paths)}")

    rows = []
    for index, path in enumerate(paths, 1):
        print(f"[{index}/{len(paths)}] {path.name}", flush=True)
        multichannel, sample_rate = load_multichannel(path)
        analysis = compute_track_energy_v3(multichannel, sample_rate, hop_length=DEFAULT_HOP_LENGTH)
        metadata = analysis["loudness_metadata"]
        row = {
            "filename": path.name,
            "duration_seconds": len(multichannel) / sample_rate,
            "bpm": analysis["bpm"],
            "original_lufs": metadata["original_lufs"],
            "loudness_gain_db": metadata["gain_db"],
            "effective_target_lufs": metadata["effective_target_lufs"],
            "clipping_prevented": metadata["clipping_prevented"],
            "track_energy_v3": analysis["track_energy_v3"],
        }
        for component in COMPONENT_NAMES:
            output_name = "mean_spectral_entropy" if component == "spectral_entropy" else component
            row[output_name] = analysis["track_energy_v3_components"][component]
            row[f"contribution_{output_name}"] = analysis["weighted_contributions"][component]
        rows.append(row)
        del multichannel, analysis
        gc.collect()

    ranking = sorted(rows, key=lambda row: row["track_energy_v3"], reverse=True)
    ranking_rows = []
    for index, row in enumerate(ranking):
        previous_score = ranking[index - 1]["track_energy_v3"] if index > 0 else None
        next_score = ranking[index + 1]["track_energy_v3"] if index + 1 < len(ranking) else None
        gap_previous = previous_score - row["track_energy_v3"] if previous_score is not None else None
        gap_next = row["track_energy_v3"] - next_score if next_score is not None else None
        adjacent_gaps = [gap for gap in (gap_previous, gap_next) if gap is not None]
        practical_tie_with = []
        if gap_previous is not None and gap_previous < PRACTICAL_TIE_THRESHOLD:
            practical_tie_with.append(ranking[index - 1]["filename"])
        if gap_next is not None and gap_next < PRACTICAL_TIE_THRESHOLD:
            practical_tie_with.append(ranking[index + 1]["filename"])
        ranking_rows.append({
            "rank": index + 1,
            "filename": row["filename"],
            "track_energy_v3": row["track_energy_v3"],
            "score_gap_to_previous": gap_previous,
            "score_gap_to_next": gap_next,
            "nearest_separation": min(adjacent_gaps),
            "practical_tie": bool(practical_tie_with),
            "practical_tie_with": " | ".join(practical_tie_with),
        })

    write_csv(args.output_dir / "track_energy_v3_results.csv", rows, list(rows[0].keys()))
    write_csv(args.output_dir / "track_energy_v3_ranking.csv", ranking_rows, list(ranking_rows[0].keys()))
    print(f"Frozen score range: {ranking[0]['track_energy_v3'] - ranking[-1]['track_energy_v3']:.9f}", flush=True)


if __name__ == "__main__":
    main()
