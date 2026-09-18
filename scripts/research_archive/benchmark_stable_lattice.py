"""Post-freeze ablation benchmark for blind stable-tempo lattices."""

from __future__ import annotations

import argparse
import csv
import json
import struct
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.beatgrid_validation import match_beat_grids, parse_pqtz_section, summarize_matches  # noqa: E402


ZONES = ((0, 90), (90, 150), (180, 230), (230, 250), (250, 330), (335, 350), (382, None))


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def load_pqtz(path: Path) -> list[dict]:
    data = path.read_bytes()
    offset = struct.unpack_from(">I", data, 4)[0]
    while offset < len(data):
        header_size, size = struct.unpack_from(">II", data, offset + 4)
        if data[offset : offset + 4] == b"PQTZ":
            return parse_pqtz_section(data[offset : offset + size])
        if header_size < 12 or size < header_size:
            raise ValueError(f"invalid ANLZ section at 0x{offset:x}")
        offset += size
    raise ValueError("PQTZ section not found")


def downbeat_scores(matches, grid, rb_rows) -> dict:
    predicted = {row["beat_index"] for row in grid if row["beat_in_bar"] == 1}
    truth = {row["rekordbox_beat_index"] for row in rb_rows if row["beat_in_bar"] == 1}
    true_positive = sum(row["our_beat_index"] in predicted and row["rekordbox_beat_index"] in truth for row in matches)
    precision = true_positive / len(predicted) if predicted else 0.0
    recall = true_positive / len(truth) if truth else 0.0
    return {
        "true_positive": true_positive,
        "predicted": len(predicted),
        "reference": len(truth),
        "precision_percent": precision * 100,
        "recall_percent": recall * 100,
        "f1_percent": 2 * precision * recall / (precision + recall) * 100 if precision + recall else 0.0,
    }


def phrase_metrics(grid, rb_rows):
    ours = [row for row in grid if row["beat_in_bar"] == 1][::8]
    theirs = [row for row in rb_rows if row["beat_in_bar"] == 1][::8]
    rows = []
    for index in range(max(len(ours), len(theirs))):
        our_time = ours[index]["beat_time"] if index < len(ours) else None
        rb_time = theirs[index]["timestamp"] if index < len(theirs) else None
        difference = (our_time - rb_time) * 1000 if our_time is not None and rb_time is not None else None
        rows.append({"phrase_index": index, "our_start": our_time, "rekordbox_start": rb_time, "difference_ms": difference, "correct_within_250ms": difference is not None and abs(difference) <= 250})
    signed = np.asarray([row["difference_ms"] for row in rows if row["difference_ms"] is not None])
    absolute = np.abs(signed)
    return rows, {
        "ours": len(ours),
        "rekordbox": len(theirs),
        "compared": len(absolute),
        "correct_within_250ms": int(np.sum(absolute <= 250)),
        "mean_absolute_error_ms": float(np.mean(absolute)),
        "median_absolute_error_ms": float(np.median(absolute)),
        "p95_absolute_error_ms": float(np.percentile(absolute, 95)),
        "maximum_absolute_error_ms": float(np.max(absolute)),
        "phase_change_count": int(np.sum(np.abs(np.diff(signed)) > 250)),
        "missing": max(0, len(theirs) - len(ours)),
        "extra": max(0, len(ours) - len(theirs)),
    }


def zone_metrics(matches, unmatched_ours, unmatched_rb, grid, rb_rows):
    rows = []
    for start, end in ZONES:
        inside = lambda value: value >= start and (end is None or value < end)
        selected = [row for row in matches if inside(row["rekordbox_timestamp"])]
        errors = np.asarray([row["absolute_difference_ms"] for row in selected])
        rows.append(
            {
                "zone": f"{start}-{end if end is not None else 'end'}s",
                "matched": len(selected),
                "mae_ms": float(np.mean(errors)) if len(errors) else None,
                "p95_ms": float(np.percentile(errors, 95)) if len(errors) else None,
                "phase_accuracy_percent": float(np.mean([row["phase_match"] for row in selected]) * 100) if selected else None,
                "missing": sum(inside(rb_rows[index]["timestamp"]) for index in unmatched_rb),
                "extra": sum(inside(grid[index]["beat_time"]) for index in unmatched_ours),
            }
        )
    return rows


def benchmark(name, path, rb_rows, output_dir):
    frozen = read_csv(path)
    grid = [
        {"beat_index": index, "beat_time": float(row["timestamp"]), "beat_in_bar": int(row["beat_position"])}
        for index, row in enumerate(frozen)
    ]
    matches, unmatched_ours, unmatched_rb = match_beat_grids(grid, rb_rows)
    write_csv(output_dir / f"{name}_vs_rekordbox.csv", matches, list(matches[0]))
    timing = summarize_matches(matches)
    downbeats = downbeat_scores(matches, grid, rb_rows)
    phrases, phrase_summary = phrase_metrics(grid, rb_rows)
    write_csv(output_dir / f"{name}_phrase_boundary_comparison.csv", phrases, list(phrases[0]))
    phase_offsets = [int((row["rekordbox_beat_in_bar"] - row["our_beat_in_bar"]) % 4) for row in matches]
    phase_change_events = []
    for index in range(1, len(matches)):
        if phase_offsets[index] != phase_offsets[index - 1]:
            phase_change_events.append(
                {
                    "timestamp": matches[index]["rekordbox_timestamp"],
                    "previous_offset": phase_offsets[index - 1],
                    "new_offset": phase_offsets[index],
                }
            )
    return {
        "beats": len(grid),
        "matches": len(matches),
        "missing": len(unmatched_rb),
        "extra": len(unmatched_ours),
        "timing": timing,
        "beat_position_accuracy_percent": timing["beat_in_bar_accuracy_percent"],
        "downbeats": downbeats,
        "beat_level_phase_changes": int(np.sum(np.diff(phase_offsets) != 0)),
        "phase_change_events": phase_change_events,
        "phrases": phrase_summary,
        "zones": zone_metrics(matches, unmatched_ours, unmatched_rb, grid, rb_rows),
        "ordinal_last_drift_ms": float(
            (
                grid[min(len(grid), len(rb_rows)) - 1]["beat_time"]
                - rb_rows[min(len(grid), len(rb_rows)) - 1]["timestamp"]
            )
            * 1000
        ),
        "last_timestamp": grid[-1]["beat_time"],
        "unmatched_our_timestamps": [grid[index]["beat_time"] for index in unmatched_ours],
        "unmatched_rekordbox_timestamps": [rb_rows[index]["timestamp"] for index in unmatched_rb],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output/stable_lattice_validation")
    parser.add_argument("--pqtz", type=Path, default=ROOT / "reference/rekordbox/ANLZ0000.DAT")
    args = parser.parse_args()
    metadata = json.loads((args.output_dir / "inference_metadata.json").read_text(encoding="utf-8"))
    if not metadata.get("blind_construction") or metadata.get("reference_data_read"):
        raise RuntimeError("stable lattices were not frozen blind")
    rb_rows = load_pqtz(args.pqtz)
    ideal = benchmark("ideal_fixed", args.output_dir / "ideal_global_phase_grid.csv", rb_rows, args.output_dir)
    snapped = benchmark("fixed_snap", args.output_dir / "stable_global_phase_grid.csv", rb_rows, args.output_dir)

    decision = "B - continuity is solved, but timing drift still requires tempo modeling"
    summary = {
        "blind_variants_frozen_before_reference_read": True,
        "rekordbox_beats": len(rb_rows),
        "global_bpm": metadata["global_bpm"],
        "anchor_timestamp": metadata["anchor_timestamp"],
        "ideal_fixed_tempo": ideal,
        "fixed_tempo_snap": snapped,
        "snap_timing_improvement_mae_ms": ideal["timing"]["mean_absolute_error_ms"] - snapped["timing"]["mean_absolute_error_ms"],
        "decision": decision,
        "interpretation": {
            "fixed_lattice_restores_full_track_beat_count": len(rb_rows) == ideal["beats"] == snapped["beats"],
            "global_phase_offsets": {"ideal": metadata["ideal_phase"]["winning_offset"], "snapped": metadata["snapped_phase"]["winning_offset"]},
            "snap_does_not_remove_final_drift": ideal["ordinal_last_drift_ms"] == snapped["ordinal_last_drift_ms"],
            "no_additional_variant_implemented": True,
        },
    }
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    diagnostic = f"""# Stable-tempo lattice blind ablation

Both variants and their global 4/4 phases were frozen before PQTZ was read.

| Metric | madmom | Fusion global | Fixed | Fixed+snap |
|---|---:|---:|---:|---:|
| Beats | 785 | 785 | {ideal['beats']} | {snapped['beats']} |
| Missing | 35 | 35 | {ideal['missing']} | {snapped['missing']} |
| Extra | 0 | 0 | {ideal['extra']} | {snapped['extra']} |
| MAE | 4.38 ms | 4.38 ms | {ideal['timing']['mean_absolute_error_ms']:.2f} ms | {snapped['timing']['mean_absolute_error_ms']:.2f} ms |
| Median | 3.00 ms | 3.00 ms | {ideal['timing']['median_absolute_error_ms']:.2f} ms | {snapped['timing']['median_absolute_error_ms']:.2f} ms |
| P95 | 8.00 ms | 8.00 ms | {ideal['timing']['p95_absolute_error_ms']:.2f} ms | {snapped['timing']['p95_absolute_error_ms']:.2f} ms |
| Within 20 ms | 98.98% | 98.98% | {ideal['timing']['within_20ms_percent']:.2f}% | {snapped['timing']['within_20ms_percent']:.2f}% |
| Within 50 ms | 99.24% | 99.24% | {ideal['timing']['within_50ms_percent']:.2f}% | {snapped['timing']['within_50ms_percent']:.2f}% |
| Beat-position | 36.56% | 62.93% | {ideal['beat_position_accuracy_percent']:.2f}% | {snapped['beat_position_accuracy_percent']:.2f}% |
| Downbeat F1 | 35.91% | 61.69% | {ideal['downbeats']['f1_percent']:.2f}% | {snapped['downbeats']['f1_percent']:.2f}% |
| Phrase MAE | 1325.44 ms | 351.44 ms | {ideal['phrases']['mean_absolute_error_ms']:.2f} ms | {snapped['phrases']['mean_absolute_error_ms']:.2f} ms |
| Phase changes | 1 | 1 | {ideal['phrases']['phase_change_count']} | {snapped['phrases']['phase_change_count']} |
| Quadratures +/-250 ms | 0/25 | 16/25 | {ideal['phrases']['correct_within_250ms']}/{ideal['phrases']['compared']} | {snapped['phrases']['correct_within_250ms']}/{snapped['phrases']['compared']} |

Decision: **{decision}**.
"""
    (args.output_dir / "diagnostic.md").write_text(diagnostic, encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
