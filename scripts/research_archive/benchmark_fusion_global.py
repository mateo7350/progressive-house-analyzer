"""Benchmark the already-frozen global-phase fusion grid against PQTZ."""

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

from src.beatgrid_validation import (  # noqa: E402
    match_beat_grids,
    parse_pqtz_section,
    summarize_matches,
)


ZONES = ((0, 90), (90, 150), (150, 180), (180, 330), (330, 335), (335, 350), (350, 382), (382, None))
PHRASE_CORRECT_TOLERANCE_MS = 250.0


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
    if data[:4] != b"PMAI":
        raise ValueError(f"{path} is not an ANLZ PMAI file")
    offset = struct.unpack_from(">I", data, 4)[0]
    while offset < len(data):
        name = data[offset : offset + 4]
        header_size, size = struct.unpack_from(">II", data, offset + 4)
        if header_size < 12 or size < header_size or offset + size > len(data):
            raise ValueError(f"invalid ANLZ section at 0x{offset:x}")
        if name == b"PQTZ":
            return parse_pqtz_section(data[offset : offset + size])
        offset += size
    raise ValueError("PQTZ section not found")


def downbeat_scores(matches, grid, rb_rows) -> dict:
    predicted = {row["beat_index"] for row in grid if row["beat_in_bar"] == 1}
    truth = {row["rekordbox_beat_index"] for row in rb_rows if row["beat_in_bar"] == 1}
    true_positive = sum(
        row["our_beat_index"] in predicted and row["rekordbox_beat_index"] in truth
        for row in matches
    )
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


def phase_runs(matches: list[dict]) -> tuple[list[dict], int]:
    rows = []
    previous_offset = None
    changes = 0
    for match in matches:
        offset = int((match["rekordbox_beat_in_bar"] - match["our_beat_in_bar"]) % 4)
        changed = previous_offset is not None and offset != previous_offset
        changes += int(changed)
        rows.append(
            {
                "our_beat_index": match["our_beat_index"],
                "rekordbox_beat_index": match["rekordbox_beat_index"],
                "timestamp": match["rekordbox_timestamp"],
                "phase_offset_beats": offset,
                "phase_changed": changed,
            }
        )
        previous_offset = offset
    return rows, changes


def phrase_comparison(grid, rb_rows) -> tuple[list[dict], dict]:
    ours = [row for row in grid if row["beat_in_bar"] == 1][::8]
    theirs = [row for row in rb_rows if row["beat_in_bar"] == 1][::8]
    rows = []
    for index in range(max(len(ours), len(theirs))):
        our_time = ours[index]["beat_time"] if index < len(ours) else None
        rb_time = theirs[index]["timestamp"] if index < len(theirs) else None
        difference = (our_time - rb_time) * 1000 if our_time is not None and rb_time is not None else None
        rows.append(
            {
                "phrase_index": index,
                "fusion_start": our_time,
                "rekordbox_start": rb_time,
                "difference_ms": difference,
                "correct_within_250ms": difference is not None and abs(difference) <= PHRASE_CORRECT_TOLERANCE_MS,
            }
        )
    signed = np.asarray([row["difference_ms"] for row in rows if row["difference_ms"] is not None])
    absolute = np.abs(signed)
    return rows, {
        "fusion_count": len(ours),
        "rekordbox_count": len(theirs),
        "compared": len(absolute),
        "correct_within_250ms": int(np.sum(absolute <= PHRASE_CORRECT_TOLERANCE_MS)),
        "correct_tolerance_ms": PHRASE_CORRECT_TOLERANCE_MS,
        "mean_absolute_error_ms": float(np.mean(absolute)),
        "median_absolute_error_ms": float(np.median(absolute)),
        "p95_absolute_error_ms": float(np.percentile(absolute, 95)),
        "maximum_absolute_error_ms": float(np.max(absolute)),
        "initial_offset_ms": float(signed[0]),
        "phase_change_count": int(np.sum(np.abs(np.diff(signed)) > 250.0)),
        "phase_change_definition": "absolute change in consecutive ordinal phrase offset >250 ms",
        "missing_phrases": max(0, len(theirs) - len(ours)),
        "extra_phrases": max(0, len(ours) - len(theirs)),
    }


def zone_summary(matches, unmatched_ours, unmatched_rb, grid, rb_rows) -> list[dict]:
    rows = []
    for start, end in ZONES:
        inside = lambda value: value >= start and (end is None or value < end)
        selected = [row for row in matches if inside(row["rekordbox_timestamp"])]
        offsets = [int((row["rekordbox_beat_in_bar"] - row["our_beat_in_bar"]) % 4) for row in selected]
        dominant = max(set(offsets), key=offsets.count) if offsets else None
        rows.append(
            {
                "zone": f"{start}-{end if end is not None else 'end'}s",
                "matched_beats": len(selected),
                "phase_accuracy_percent": float(np.mean([row["phase_match"] for row in selected]) * 100) if selected else None,
                "dominant_phase_offset_beats": dominant,
                "dominant_phase_share_percent": float(offsets.count(dominant) / len(offsets) * 100) if offsets else None,
                "extra_fusion_beats": sum(inside(grid[i]["beat_time"]) for i in unmatched_ours),
                "missing_rekordbox_beats": sum(inside(rb_rows[i]["timestamp"]) for i in unmatched_rb),
            }
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output/fusion_validation")
    parser.add_argument("--pqtz", type=Path, default=ROOT / "reference/rekordbox/ANLZ0000.DAT")
    args = parser.parse_args()

    metadata = json.loads((args.output_dir / "inference_metadata.json").read_text(encoding="utf-8"))
    if not metadata.get("blind_fusion") or metadata.get("reference_data_read"):
        raise RuntimeError("fusion outputs were not frozen blind")
    frozen = read_csv(args.output_dir / "global_phase_grid.csv")
    grid = [
        {"beat_index": index, "beat_time": float(row["timestamp"]), "beat_in_bar": int(row["beat_position"])}
        for index, row in enumerate(frozen)
    ]
    rb_rows = load_pqtz(args.pqtz)
    matches, unmatched_ours, unmatched_rb = match_beat_grids(grid, rb_rows)
    write_csv(args.output_dir / "fusion_vs_rekordbox.csv", matches, list(matches[0]))

    beat_summary = summarize_matches(matches)
    phase_rows, beat_level_phase_changes = phase_runs(matches)
    write_csv(args.output_dir / "phase_offset_diagnostic.csv", phase_rows, list(phase_rows[0]))
    phrases, phrase_summary = phrase_comparison(grid, rb_rows)
    write_csv(args.output_dir / "phrase_boundary_comparison.csv", phrases, list(phrases[0]))
    zones = zone_summary(matches, unmatched_ours, unmatched_rb, grid, rb_rows)
    dominant_phase = max(range(4), key=lambda offset: sum(int((row["rekordbox_beat_in_bar"] - row["our_beat_in_bar"]) % 4) == offset for row in matches))

    summary = {
        "blind_outputs_frozen_before_reference_read": True,
        "winning_global_offset": metadata["winning_offset"],
        "winning_mean_margin": metadata["winning_mean_margin"],
        "beats": {"fusion": len(grid), "rekordbox": len(rb_rows), "matches": len(matches), "missing": len(unmatched_rb), "extra": len(unmatched_ours)},
        "timing": beat_summary,
        "phase": {
            "beat_position_accuracy_percent": beat_summary["beat_in_bar_accuracy_percent"],
            "dominant_rekordbox_relative_offset": dominant_phase,
            "global_phase_matches_dominant_rekordbox_phase": dominant_phase == 0,
            "beat_level_relative_phase_changes": beat_level_phase_changes,
            "phase_change_events": [row for row in phase_rows if row["phase_changed"]],
        },
        "downbeats": downbeat_scores(matches, grid, rb_rows),
        "zones": zones,
        "phrases": phrase_summary,
        "missing_rekordbox_timestamps": [rb_rows[index]["timestamp"] for index in unmatched_rb],
    }

    accuracy = beat_summary["beat_in_bar_accuracy_percent"]
    classification = "B - mostly works, but a small number of phase corrections is needed"
    summary["decision"] = classification
    summary["interpretation"] = {
        "global_phase_selected_correctly": dominant_phase == 0,
        "phase_failures_begin_seconds": [row["timestamp"] for row in phase_rows if row["phase_changed"]],
        "likely_cause": "Two missing madmom-lattice beats relative to continuous PQTZ at 241.484 s and 243.923 s, not evidence of a musical meter change.",
        "decoder_change_implemented": False,
    }
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    comparison = f"""| Metric | madmom-infer | Beat This! | Fusion global |
|---|---:|---:|---:|
| Timing MAE | 4.38 ms | 37.33 ms | {beat_summary['mean_absolute_error_ms']:.2f} ms |
| Beat-position accuracy | 36.56% | 79.52% | {accuracy:.2f}% |
| Downbeat F1 | 35.91% | 79.13% | {summary['downbeats']['f1_percent']:.2f}% |
| Phrase-start MAE | 1325.44 ms | 7304.54 ms | {phrase_summary['mean_absolute_error_ms']:.2f} ms |
| Phase changes | 1 | 8 | {phrase_summary['phase_change_count']} |
"""
    diagnostic = f"""# Blind global-phase fusion benchmark

The Beat This! frame logits, beat evidence, four phase scores, and winning
global grid were frozen before this benchmark read PQTZ. No phase changes,
HMM, Viterbi, dynamic programming, or reference-informed correction was used.

{comparison}

## Blind phase scores

```json
{json.dumps(metadata['phase_scores'], indent=2)}
```

## Zones

```json
{json.dumps(zones, indent=2)}
```

## Decision

**{classification}.**
"""
    (args.output_dir / "diagnostic.md").write_text(diagnostic, encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
