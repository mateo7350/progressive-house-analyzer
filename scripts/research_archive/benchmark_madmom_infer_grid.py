"""Benchmark frozen madmom-infer outputs against Rekordbox PQTZ."""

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


ZONES = ((0, 90), (90, 150), (180, 330), (335, 350), (382, None))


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


def zone_summary(matches, unmatched_ours, unmatched_rb, grid, rb_rows) -> list[dict]:
    summaries = []
    for start, end in ZONES:
        inside = lambda value: value >= start and (end is None or value < end)
        selected = [row for row in matches if inside(row["rekordbox_timestamp"])]
        errors = np.asarray([row["absolute_difference_ms"] for row in selected])
        summaries.append(
            {
                "zone": f"{start}-{end if end is not None else 'end'}s",
                "matched_beats": len(selected),
                "mean_absolute_error_ms": float(np.mean(errors)) if len(errors) else None,
                "median_absolute_error_ms": float(np.median(errors)) if len(errors) else None,
                "p95_absolute_error_ms": float(np.percentile(errors, 95)) if len(errors) else None,
                "phase_accuracy_percent": float(np.mean([r["phase_match"] for r in selected]) * 100) if selected else None,
                "extra_madmom_infer_beats": sum(inside(grid[i]["beat_time"]) for i in unmatched_ours),
                "missing_rekordbox_beats": sum(inside(rb_rows[i]["timestamp"]) for i in unmatched_rb),
            }
        )
    return summaries


def phrase_comparison(grid, rb_rows) -> tuple[list[dict], dict]:
    ours = [row for row in grid if row["beat_in_bar"] == 1][::8]
    theirs = [row for row in rb_rows if row["beat_in_bar"] == 1][::8]
    rows = []
    for index in range(max(len(ours), len(theirs))):
        our_time = ours[index]["beat_time"] if index < len(ours) else None
        rb_time = theirs[index]["timestamp"] if index < len(theirs) else None
        rows.append(
            {
                "phrase_index": index,
                "madmom_infer_start": our_time,
                "rekordbox_start": rb_time,
                "difference_ms": (our_time - rb_time) * 1000 if our_time is not None and rb_time is not None else None,
            }
        )
    signed = np.asarray([row["difference_ms"] for row in rows if row["difference_ms"] is not None])
    absolute = np.abs(signed)
    summary = {
        "madmom_infer_count": len(ours),
        "rekordbox_count": len(theirs),
        "compared": len(absolute),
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
    return rows, summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output/madmom_infer_validation")
    parser.add_argument("--pqtz", type=Path, default=ROOT / "reference/rekordbox/ANLZ0000.DAT")
    args = parser.parse_args()

    metadata = json.loads((args.output_dir / "inference_metadata.json").read_text(encoding="utf-8"))
    if not metadata.get("blind_inference") or metadata.get("reference_data_read"):
        raise RuntimeError("blind output metadata does not prove reference separation")

    raw = read_csv(args.output_dir / "raw_grid.csv")
    grid = [
        {
            "beat_index": index,
            "beat_time": float(row["timestamp"]),
            "beat_in_bar": int(row["beat_position"]),
        }
        for index, row in enumerate(raw)
    ]
    rb_rows = load_pqtz(args.pqtz)
    matches, unmatched_ours, unmatched_rb = match_beat_grids(grid, rb_rows)
    write_csv(args.output_dir / "madmom_infer_vs_rekordbox.csv", matches, list(matches[0]))
    phrases, phrase_summary = phrase_comparison(grid, rb_rows)
    write_csv(args.output_dir / "phrase_boundary_comparison.csv", phrases, list(phrases[0]))

    beat_summary = summarize_matches(matches)
    summary = {
        "blind_outputs_frozen_before_reference_read": True,
        "madmom_infer": {"beats": len(grid), "downbeats": sum(row["beat_in_bar"] == 1 for row in grid)},
        "rekordbox": {"beats": len(rb_rows), "downbeats": sum(row["beat_in_bar"] == 1 for row in rb_rows)},
        "beat_benchmark": beat_summary,
        "extra_madmom_infer_beats": len(unmatched_ours),
        "missing_rekordbox_beats": len(unmatched_rb),
        "downbeat_benchmark": downbeat_scores(matches, grid, rb_rows),
        "meter_audit": metadata["meter_audit"],
        "zones": zone_summary(matches, unmatched_ours, unmatched_rb, grid, rb_rows),
        "phrases": phrase_summary,
        "decision": {
            "classification": "C - does not improve the metric grid sufficiently",
            "reference_diagnostic_tracker": "Useful for beat-timestamp diagnostics, not reliable as a downbeat/bar reference.",
            "productizable": False,
            "productization_reason": "Downbeat phase is insufficient and the required upstream weights are CC BY-NC-SA 4.0 (non-commercial).",
        },
    }
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    comparison = [
        ("Beats", "786", "796", str(len(grid))),
        ("Missing", "36", "34", str(len(unmatched_rb))),
        ("Extra", "2", "10", str(len(unmatched_ours))),
        ("MAE (ms)", "104.43", "37.33", f"{beat_summary['mean_absolute_error_ms']:.2f}"),
        ("Median (ms)", "21.96", "23.00", f"{beat_summary['median_absolute_error_ms']:.2f}"),
        ("P95 (ms)", "228.83", "223.75", f"{beat_summary['p95_absolute_error_ms']:.2f}"),
        ("Within 20 ms", "43.24%", "37.79%", f"{beat_summary['within_20ms_percent']:.2f}%"),
        ("Within 50 ms", "57.14%", "92.75%", f"{beat_summary['within_50ms_percent']:.2f}%"),
        ("Beat-position accuracy", "54.72%", "79.52%", f"{beat_summary['beat_in_bar_accuracy_percent']:.2f}%"),
        ("Downbeat F1", "n/a", "79.13%", f"{summary['downbeat_benchmark']['f1_percent']:.2f}%"),
        ("Phrase-start MAE (ms)", "300.14", "7304.54", f"{phrase_summary['mean_absolute_error_ms']:.2f}"),
        ("Phase changes", "n/a", "8", str(phrase_summary["phase_change_count"])),
    ]
    table = "\n".join(f"| {a} | {b} | {c} | {d} |" for a, b, c, d in comparison)
    diagnostic = f"""# madmom-infer blind benchmark diagnostic

The raw grid and internal meter audit were frozen before this benchmark read
Rekordbox PQTZ. The diagnostic-only model weights are CC BY-NC-SA 4.0.

| Metric | Librosa | Beat This! | madmom-infer |
|---|---:|---:|---:|
{table}

## Internal meter continuity

```json
{json.dumps(metadata['meter_audit'], indent=2)}
```

## Problem zones

```json
{json.dumps(summary['zones'], indent=2)}
```

## Quadratures

```json
{json.dumps(phrase_summary, indent=2)}
```

## Decision

**C — does not improve the metric grid sufficiently.** Beat timestamp accuracy
is excellent, but beat-position accuracy and downbeat F1 are materially worse
than Beat This!, so the downbeat → bar → quadrature chain is not trustworthy.
It is useful as a beat-timestamp diagnostic tracker, not as a downbeat/bar
reference. It is not productizable here; the required upstream weights are
CC BY-NC-SA 4.0 (non-commercial), independently of the technical result.
"""
    (args.output_dir / "diagnostic.md").write_text(diagnostic, encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
