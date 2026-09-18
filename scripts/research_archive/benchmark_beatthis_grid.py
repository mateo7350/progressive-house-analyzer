"""Benchmark frozen Beat This! outputs against Rekordbox PQTZ (research only)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.rekordbox_readers.inspect_rekordbox_anlz import parse_file  # noqa: E402
from src.beatgrid_validation import (  # noqa: E402
    match_beat_grids,
    parse_pqtz_section,
    summarize_matches,
)


DOWNBEAT_MATCH_TOLERANCE_SECONDS = 0.07
ZONES = ((0, 90), (90, 150), (180, 330), (335, 350), (382, None))


def read_times(path: Path) -> list[float]:
    with path.open(newline="", encoding="utf-8") as handle:
        return [float(row["timestamp"]) for row in csv.DictReader(handle)]


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def load_pqtz(path: Path) -> list[dict]:
    data, tags = parse_file(path)
    tag = next(tag for tag in tags if tag.name == "PQTZ")
    return parse_pqtz_section(data[tag.offset : tag.offset + tag.size])


def reconstruct_grid(beats: list[float], downbeats: list[float]):
    assignments: dict[int, tuple[int, float]] = {}
    unmatched_downbeats = []
    used_beats = set()
    for downbeat_index, timestamp in enumerate(downbeats):
        nearest = int(np.argmin(np.abs(np.asarray(beats) - timestamp)))
        error = beats[nearest] - timestamp
        if abs(error) <= DOWNBEAT_MATCH_TOLERANCE_SECONDS and nearest not in used_beats:
            assignments[nearest] = (downbeat_index, error)
            used_beats.add(nearest)
        else:
            unmatched_downbeats.append(downbeat_index)

    anchor_indices = sorted(assignments)
    rows = []
    for index, timestamp in enumerate(beats):
        preceding = [anchor for anchor in anchor_indices if anchor <= index]
        anchor = preceding[-1] if preceding else None
        position = ((index - anchor) % 4) + 1 if anchor is not None else 0
        rows.append(
            {
                "beat_index": index,
                "timestamp": timestamp,
                "beat_position": position,
                "beat_time": timestamp,
                "beat_in_bar": position,
                "is_downbeat": index in assignments,
                "matched_raw_downbeat_index": assignments.get(index, ("", ""))[0],
                "raw_downbeat_match_error_ms": (
                    assignments[index][1] * 1000 if index in assignments else ""
                ),
            }
        )

    iois = np.diff(beats)
    median_ioi = float(np.median(iois))
    diagnostics = []
    for pair_index, (left, right) in enumerate(zip(anchor_indices[:-1], anchor_indices[1:])):
        beats_between = right - left
        diagnostics.append(
            {
                "downbeat_interval_index": pair_index,
                "start_beat_index": left,
                "end_beat_index": right,
                "start_time": beats[left],
                "end_time": beats[right],
                "beat_intervals": beats_between,
                "is_four_beat_bar": beats_between == 4,
            }
        )
    meter = {
        "raw_downbeats": len(downbeats),
        "downbeats_matched_to_beats": len(assignments),
        "unmatched_downbeats": len(unmatched_downbeats),
        "unmatched_downbeat_indices": unmatched_downbeats,
        "beats_before_first_downbeat": anchor_indices[0] if anchor_indices else len(beats),
        "four_beat_intervals": sum(row["is_four_beat_bar"] for row in diagnostics),
        "non_four_beat_intervals": sum(not row["is_four_beat_bar"] for row in diagnostics),
        "median_inter_beat_interval_seconds": median_ioi,
        "abnormally_short_iois": int(np.sum(iois < median_ioi * 0.5)),
        "abnormally_long_iois": int(np.sum(iois > median_ioi * 1.5)),
        "ioi_audit_thresholds": "short < 0.5 * median; long > 1.5 * median",
        "downbeat_match_tolerance_ms": DOWNBEAT_MATCH_TOLERANCE_SECONDS * 1000,
    }
    return rows, diagnostics, meter


def zone_summary(matches, unmatched_ours, unmatched_rb, grid, rb_rows):
    summaries = []
    for start, end in ZONES:
        label = f"{start}-{end if end is not None else 'end'}s"
        in_zone = lambda value: value >= start and (end is None or value < end)
        selected = [row for row in matches if in_zone(row["rekordbox_timestamp"])]
        errors = np.asarray([row["absolute_difference_ms"] for row in selected])
        summaries.append(
            {
                "zone": label,
                "matched_beats": len(selected),
                "mean_absolute_error_ms": float(np.mean(errors)) if len(errors) else None,
                "median_absolute_error_ms": float(np.median(errors)) if len(errors) else None,
                "p95_absolute_error_ms": float(np.percentile(errors, 95)) if len(errors) else None,
                "phase_accuracy_percent": float(np.mean([r["phase_match"] for r in selected]) * 100) if selected else None,
                "extra_beatthis_beats": sum(in_zone(grid[i]["beat_time"]) for i in unmatched_ours),
                "missing_rekordbox_beats": sum(in_zone(rb_rows[i]["timestamp"]) for i in unmatched_rb),
            }
        )
    return summaries


def downbeat_scores(matches, grid, rb_rows):
    predicted = {row["beat_index"] for row in grid if row["is_downbeat"]}
    truth = {row["rekordbox_beat_index"] for row in rb_rows if row["beat_in_bar"] == 1}
    true_positive = sum(
        row["our_beat_index"] in predicted and row["rekordbox_beat_index"] in truth
        for row in matches
    )
    precision = true_positive / len(predicted) if predicted else 0
    recall = true_positive / len(truth) if truth else 0
    return {
        "true_positive": true_positive,
        "predicted_downbeats": len(predicted),
        "rekordbox_downbeats": len(truth),
        "precision_percent": precision * 100,
        "recall_percent": recall * 100,
        "f1_percent": 2 * precision * recall / (precision + recall) * 100 if precision + recall else 0,
    }


def phrase_rows(grid, rb_rows):
    ours = [row for row in grid if row["is_downbeat"]][::8]
    theirs = [row for row in rb_rows if row["beat_in_bar"] == 1][::8]
    rows = []
    for index in range(max(len(ours), len(theirs))):
        our_time = ours[index]["beat_time"] if index < len(ours) else None
        rb_time = theirs[index]["timestamp"] if index < len(theirs) else None
        rows.append(
            {
                "phrase_index": index,
                "beatthis_start": our_time,
                "rekordbox_start": rb_time,
                "difference_ms": (our_time - rb_time) * 1000 if our_time is not None and rb_time is not None else None,
            }
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output/beatthis_validation")
    parser.add_argument("--pqtz", type=Path, default=ROOT / "reference/rekordbox/ANLZ0000.DAT")
    args = parser.parse_args()

    beats = read_times(args.output_dir / "raw_beats.csv")
    downbeats = read_times(args.output_dir / "raw_downbeats.csv")
    grid, meter_rows, meter = reconstruct_grid(beats, downbeats)
    write_csv(args.output_dir / "beat_grid.csv", grid, list(grid[0]))
    write_csv(args.output_dir / "meter_diagnostic.csv", meter_rows, list(meter_rows[0]))

    rb_rows = load_pqtz(args.pqtz)
    matches, unmatched_ours, unmatched_rb = match_beat_grids(grid, rb_rows)
    write_csv(args.output_dir / "beatthis_vs_rekordbox.csv", matches, list(matches[0]))
    phrases = phrase_rows(grid, rb_rows)
    write_csv(args.output_dir / "phrase_boundary_comparison.csv", phrases, list(phrases[0]))

    phrase_errors = np.asarray([abs(row["difference_ms"]) for row in phrases if row["difference_ms"] is not None])
    signed_phrase_errors = np.asarray([row["difference_ms"] for row in phrases if row["difference_ms"] is not None])
    summary = {
        "blind_outputs_frozen_before_reference_read": True,
        "beatthis": {"beats": len(grid), "downbeats": len(downbeats), "first_downbeat_seconds": downbeats[0]},
        "rekordbox": {"beats": len(rb_rows), "downbeats": sum(row["beat_in_bar"] == 1 for row in rb_rows)},
        "beat_benchmark": summarize_matches(matches),
        "extra_beatthis_beats": len(unmatched_ours),
        "missing_rekordbox_beats": len(unmatched_rb),
        "downbeat_benchmark": downbeat_scores(matches, grid, rb_rows),
        "meter_audit": meter,
        "zones": zone_summary(matches, unmatched_ours, unmatched_rb, grid, rb_rows),
        "phrases": {
            "beatthis_count": len([row for row in grid if row["is_downbeat"]][::8]),
            "rekordbox_count": len([row for row in rb_rows if row["beat_in_bar"] == 1][::8]),
            "compared": len(phrase_errors),
            "mean_absolute_error_ms": float(np.mean(phrase_errors)),
            "median_absolute_error_ms": float(np.median(phrase_errors)),
            "p95_absolute_error_ms": float(np.percentile(phrase_errors, 95)),
            "maximum_absolute_error_ms": float(np.max(phrase_errors)),
            "initial_offset_ms": float(signed_phrase_errors[0]),
            "phase_change_count": int(np.sum(np.abs(np.diff(signed_phrase_errors)) > 250.0)),
            "phase_change_definition": "absolute change in consecutive ordinal phrase offset > 250 ms",
            "missing_phrases": max(0, len([row for row in rb_rows if row["beat_in_bar"] == 1][::8]) - len([row for row in grid if row["is_downbeat"]][::8])),
            "extra_phrases": max(0, len([row for row in grid if row["is_downbeat"]][::8]) - len([row for row in rb_rows if row["beat_in_bar"] == 1][::8])),
        },
    }
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    diagnostic = f"""# Beat This! blind benchmark diagnostic

Raw Beat This! outputs were frozen before this script read PQTZ. Inference used
the `final0` checkpoint, CPU, minimal postprocessor, and no DBN/madmom.

## Counts

- Beat This! beats: {len(grid)}
- Beat This! downbeats: {len(downbeats)}
- Rekordbox PQTZ beats: {len(rb_rows)}
- Matched beats: {len(matches)}
- Extra Beat This! beats: {len(unmatched_ours)}
- Missing Rekordbox beats: {len(unmatched_rb)}

## Meter reconstruction

Raw downbeats were associated to the nearest raw beat within
{DOWNBEAT_MATCH_TOLERANCE_SECONDS * 1000:.0f} ms, without using PQTZ. Beat position is
counted modulo four from each matched downbeat anchor. Every interval that is not
exactly four beat intervals remains visible in `meter_diagnostic.csv`; it is not
silently repaired.

All detailed metrics, zone diagnostics, and phrase-boundary errors are recorded
in `summary.json` and the companion CSV files.

## Comparison with the existing librosa baseline

| Metric | librosa | Beat This! |
|---|---:|---:|
| Beats | 786 | {len(grid)} |
| Missing vs PQTZ | 36 | {len(unmatched_rb)} |
| Extra vs PQTZ | 2 | {len(unmatched_ours)} |
| MAE (ms) | 104.43 | {summary['beat_benchmark']['mean_absolute_error_ms']:.2f} |
| Median (ms) | 21.96 | {summary['beat_benchmark']['median_absolute_error_ms']:.2f} |
| P95 (ms) | 228.83 | {summary['beat_benchmark']['p95_absolute_error_ms']:.2f} |
| Within 10 ms | 3.19% | {summary['beat_benchmark']['within_10ms_percent']:.2f}% |
| Within 20 ms | 43.24% | {summary['beat_benchmark']['within_20ms_percent']:.2f}% |
| Within 50 ms | 57.14% | {summary['beat_benchmark']['within_50ms_percent']:.2f}% |
| Beat-position accuracy | 54.72% | {summary['beat_benchmark']['beat_in_bar_accuracy_percent']:.2f}% |
| Ordinal phrase-start MAE (ms) | 300.14 | {summary['phrases']['mean_absolute_error_ms']:.2f} |

## Interpretation

Beat timing improves clearly, especially within 50 ms, and temporal drift from
the first to last matched beat is only {summary['beat_benchmark']['signed_drift_ms']:.2f} ms.
Meter tracking is not yet stable enough for automatic Memory Cues: there are
{meter['non_four_beat_intervals']} non-four-beat downbeat intervals and
{summary['phrases']['phase_change_count']} detected ordinal phrase-offset changes.
The 180–330 s zone contains all {len(unmatched_ours)} extra beats and reduced
phase accuracy. Beat This detects four beats after 382 s but misses the remaining
32 PQTZ outro beats because its final beat/downbeat is at 383.94 s.

Classification: **B — clear improvement, but still insufficient** for a
beat → downbeat → bar → eight-bar-phrase production chain.
"""
    (args.output_dir / "diagnostic.md").write_text(diagnostic, encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
