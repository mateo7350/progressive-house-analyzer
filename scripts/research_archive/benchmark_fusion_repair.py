"""Post-freeze PQTZ benchmark for conservative fusion lattice repair."""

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
        "predicted_downbeats": len(predicted),
        "rekordbox_downbeats": len(truth),
        "precision_percent": precision * 100,
        "recall_percent": recall * 100,
        "f1_percent": 2 * precision * recall / (precision + recall) * 100 if precision + recall else 0.0,
    }


def phrase_summary(grid, rb_rows):
    ours = [row for row in grid if row["beat_in_bar"] == 1][::8]
    theirs = [row for row in rb_rows if row["beat_in_bar"] == 1][::8]
    rows = []
    for index in range(max(len(ours), len(theirs))):
        our_time = ours[index]["beat_time"] if index < len(ours) else None
        rb_time = theirs[index]["timestamp"] if index < len(theirs) else None
        difference = (our_time - rb_time) * 1000 if our_time is not None and rb_time is not None else None
        rows.append({"phrase_index": index, "fusion_repair_start": our_time, "rekordbox_start": rb_time, "difference_ms": difference, "correct_within_250ms": difference is not None and abs(difference) <= 250})
    signed = np.asarray([row["difference_ms"] for row in rows if row["difference_ms"] is not None])
    absolute = np.abs(signed)
    return rows, {
        "fusion_repair_count": len(ours),
        "rekordbox_count": len(theirs),
        "compared": len(absolute),
        "correct_within_250ms": int(np.sum(absolute <= 250)),
        "mean_absolute_error_ms": float(np.mean(absolute)),
        "median_absolute_error_ms": float(np.median(absolute)),
        "p95_absolute_error_ms": float(np.percentile(absolute, 95)),
        "maximum_absolute_error_ms": float(np.max(absolute)),
        "phase_change_count": int(np.sum(np.abs(np.diff(signed)) > 250)),
        "missing_phrases": max(0, len(theirs) - len(ours)),
        "extra_phrases": max(0, len(ours) - len(theirs)),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output/fusion_repair_validation")
    parser.add_argument("--pqtz", type=Path, default=ROOT / "reference/rekordbox/ANLZ0000.DAT")
    args = parser.parse_args()
    metadata = json.loads((args.output_dir / "inference_metadata.json").read_text(encoding="utf-8"))
    if not metadata.get("blind_repair") or metadata.get("reference_data_read"):
        raise RuntimeError("repair outputs were not frozen blind")

    frozen = read_csv(args.output_dir / "repaired_global_phase_grid.csv")
    grid = [
        {"beat_index": index, "beat_time": float(row["timestamp"]), "beat_in_bar": int(row["beat_position"]), "source": row["source"]}
        for index, row in enumerate(frozen)
    ]
    rb_rows = load_pqtz(args.pqtz)
    matches, unmatched_ours, unmatched_rb = match_beat_grids(grid, rb_rows)
    write_csv(args.output_dir / "fusion_repair_vs_rekordbox.csv", matches, list(matches[0]))
    match_by_our = {row["our_beat_index"]: row for row in matches}
    inserted_indices = [row["beat_index"] for row in grid if row["source"] == "inserted_beatthis"]
    inserted_audit = []
    for index in inserted_indices:
        match = match_by_our.get(index)
        inserted_audit.append(
            {
                "beat_index": index,
                "timestamp": grid[index]["beat_time"],
                "matched_pqtz": match is not None,
                "rekordbox_timestamp": match["rekordbox_timestamp"] if match else None,
                "absolute_difference_ms": match["absolute_difference_ms"] if match else None,
            }
        )
    write_csv(args.output_dir / "inserted_beat_audit.csv", inserted_audit, ["beat_index", "timestamp", "matched_pqtz", "rekordbox_timestamp", "absolute_difference_ms"])

    beat_metrics = summarize_matches(matches)
    phrases, phrases_summary = phrase_summary(grid, rb_rows)
    write_csv(args.output_dir / "phrase_boundary_comparison.csv", phrases, list(phrases[0]))
    internal_missing = [rb_rows[index]["timestamp"] for index in unmatched_rb if rb_rows[index]["timestamp"] <= grid[-1]["beat_time"]]
    outro_missing = [rb_rows[index]["timestamp"] for index in unmatched_rb if rb_rows[index]["timestamp"] > grid[-1]["beat_time"]]
    downbeats = downbeat_scores(matches, grid, rb_rows)
    phase_offsets = [int((row["rekordbox_beat_in_bar"] - row["our_beat_in_bar"]) % 4) for row in matches]
    beat_phase_changes = int(np.sum(np.diff(phase_offsets) != 0))

    summary = {
        "blind_outputs_frozen_before_reference_read": True,
        "repair": {
            "geometric_holes_detected": metadata["geometric_holes_detected"],
            "candidates": metadata["repair_candidates"],
            "inserted": len(inserted_indices),
            "inserted_timestamps": metadata["inserted_timestamps"],
            "insertions_matching_pqtz": sum(row["matched_pqtz"] for row in inserted_audit),
            "false_insertions": sum(not row["matched_pqtz"] for row in inserted_audit),
            "missed_internal_repair_opportunities": len(internal_missing),
            "missed_internal_timestamps": internal_missing,
            "outro_missing_not_extrapolated": len(outro_missing),
        },
        "winning_offset": metadata["winning_offset"],
        "phase_scores": metadata["phase_scores"],
        "beats": {"fusion_repair": len(grid), "rekordbox": len(rb_rows), "matches": len(matches), "missing": len(unmatched_rb), "extra": len(unmatched_ours)},
        "timing": beat_metrics,
        "beat_position_accuracy_percent": beat_metrics["beat_in_bar_accuracy_percent"],
        "downbeats": downbeats,
        "beat_level_phase_changes": beat_phase_changes,
        "phrases": phrases_summary,
        "zone_230_250": {
            "geometric_candidates": sum(230 <= float(row["expected_timestamp"]) < 250 for row in read_csv(args.output_dir / "repair_candidates.csv")),
            "insertions": sum(230 <= grid[index]["beat_time"] < 250 for index in inserted_indices),
            "missed_pqtz_beats": [timestamp for timestamp in internal_missing if 230 <= timestamp < 250],
        },
        "outro": {"last_lattice_beat": grid[-1]["beat_time"], "missing_after_last_beat": len(outro_missing), "extrapolated": False},
        "decision": "C - the conservative integer-gap repair does not resolve the phase",
    }
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    diagnostic = f"""# Conservative fusion repair benchmark

All repair candidates, the repaired lattice, and its global phase were frozen
before PQTZ was read. No HMM, Viterbi, dynamic phase, or outro extrapolation was used.

| Metric | madmom-infer | Fusion global | Fusion + repair |
|---|---:|---:|---:|
| Beats | 785 | 785 | {len(grid)} |
| Missing | 35 | 35 | {len(unmatched_rb)} |
| Extra | 0 | 0 | {len(unmatched_ours)} |
| MAE | 4.38 ms | 4.38 ms | {beat_metrics['mean_absolute_error_ms']:.2f} ms |
| Beat-position accuracy | 36.56% | 62.93% | {beat_metrics['beat_in_bar_accuracy_percent']:.2f}% |
| Downbeat F1 | 35.91% | 61.69% | {downbeats['f1_percent']:.2f}% |
| Phrase-start MAE | 1325.44 ms | 351.44 ms | {phrases_summary['mean_absolute_error_ms']:.2f} ms |
| Phase changes | 1 | 1 | {phrases_summary['phase_change_count']} |
| Correct quadratures +/-250 ms | 0/25 | 16/25 | {phrases_summary['correct_within_250ms']}/{phrases_summary['compared']} |

Decision: **{summary['decision']}**.
"""
    (args.output_dir / "diagnostic.md").write_text(diagnostic, encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
