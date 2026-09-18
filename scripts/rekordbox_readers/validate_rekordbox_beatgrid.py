"""Compare the existing phrase-analysis grid with copied Rekordbox PQTZ data."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.rekordbox_readers.inspect_rekordbox_anlz import parse_file  # noqa: E402
from src.beatgrid_validation import match_beat_grids, parse_pqtz_section, summarize_matches  # noqa: E402


def read_csv(path):
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def write_csv(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def section_bytes(data, tag):
    return data[tag.offset:tag.offset + tag.size]


def nearest_phrase_comparison(our_phrases, rb_beats):
    first_downbeat = next(i for i, row in enumerate(rb_beats) if row["beat_in_bar"] == 1)
    rb_starts = rb_beats[first_downbeat::32]
    rows = []
    for index, (our, rb) in enumerate(zip(our_phrases, rb_starts)):
        rows.append({
            "phrase_index": index,
            "our_start": float(our["start_time"]),
            "rekordbox_start": float(rb["timestamp"]),
            "difference_ms": (float(our["start_time"]) - float(rb["timestamp"])) * 1000.0,
        })
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference-dir", type=Path, default=ROOT / "reference/rekordbox")
    parser.add_argument("--our-grid", type=Path, default=ROOT / "output/phrase_analysis/beat_grid.csv")
    parser.add_argument("--our-phrases", type=Path, default=ROOT / "output/phrase_analysis/phrase_features.csv")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output/beatgrid_validation")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    dat, dat_tags = parse_file(args.reference_dir / "ANLZ0000.DAT")
    ext, ext_tags = parse_file(args.reference_dir / "ANLZ0000.EXT")
    pqtz = next(tag for tag in dat_tags if tag.name == "PQTZ")
    pqt2 = next(tag for tag in ext_tags if tag.name == "PQT2")
    rb_rows = parse_pqtz_section(section_bytes(dat, pqtz))
    pqt2_entry_count = (pqt2.size - pqt2.header_size) // 2

    our_rows = read_csv(args.our_grid)
    matches, unmatched_our, unmatched_rb = match_beat_grids(our_rows, rb_rows)
    metrics = summarize_matches(matches)
    metrics.update({
        "our_beat_count": len(our_rows),
        "rekordbox_beat_count": len(rb_rows),
        "unmatched_our_beats": len(unmatched_our),
        "unmatched_rekordbox_beats": len(unmatched_rb),
        "unmatched_our_timestamps": [float(our_rows[index]["beat_time"]) for index in unmatched_our],
        "unmatched_rekordbox_timestamps": [float(rb_rows[index]["timestamp"]) for index in unmatched_rb],
    })

    zone_rows = []
    for start in np.arange(0.0, max(float(row["timestamp"]) for row in rb_rows) + 30.0, 30.0):
        zone = [row for row in matches if start <= row["our_timestamp"] < start + 30.0]
        if not zone:
            continue
        zone_rows.append({
            "start": float(start),
            "end": float(start + 30.0),
            "matched": len(zone),
            "mean_absolute_error_ms": float(np.mean([row["absolute_difference_ms"] for row in zone])),
            "beat_in_bar_accuracy_percent": float(np.mean([row["phase_match"] for row in zone]) * 100),
        })

    all_phrases = read_csv(args.our_phrases)
    our_complete = [row for row in all_phrases if row.get("is_complete", "").lower() == "true"]
    phrase_rows = nearest_phrase_comparison(our_complete, rb_rows)
    phrase_errors = np.abs([row["difference_ms"] for row in phrase_rows])
    phrase_summary = {
        "compared_phrase_starts": len(phrase_rows),
        "mean_absolute_error_ms": float(np.mean(phrase_errors)),
        "median_absolute_error_ms": float(np.median(phrase_errors)),
        "maximum_absolute_error_ms": float(np.max(phrase_errors)),
    }

    write_csv(args.output_dir / "rekordbox_beat_grid.csv", rb_rows, list(rb_rows[0]))
    write_csv(args.output_dir / "beat_matching.csv", matches, list(matches[0]))
    write_csv(args.output_dir / "phrase_boundary_comparison.csv", phrase_rows, list(phrase_rows[0]))

    first_our_downbeat = next(row for row in our_rows if int(row["beat_in_bar"]) == 1)
    first_rb_downbeat = next(row for row in rb_rows if row["beat_in_bar"] == 1)
    matched_to_our_downbeat = min(matches, key=lambda row: abs(row["our_timestamp"] - float(first_our_downbeat["beat_time"])))
    phase_offset = (matched_to_our_downbeat["rekordbox_beat_in_bar"] - matched_to_our_downbeat["our_beat_in_bar"]) % 4
    matching_our_offset = next(
        int(row["our_beat_index"]) % 4 for row in matches if row["rekordbox_beat_in_bar"] == 1
    )
    summary = {
        "reference": {
            "authoritative_tag": "PQTZ",
            "reason": "PQTZ directly stores beat-in-bar, tempo x100, and millisecond timestamp per entry.",
            "pqtz_entries": len(rb_rows),
            "pqt2_entries": pqt2_entry_count,
            "pqt2_note": "PQT2 compact two-byte entry semantics are not sufficiently documented; used only to corroborate count.",
        },
        "first_rekordbox_downbeat_seconds": first_rb_downbeat["timestamp"],
        "first_our_downbeat_seconds": float(first_our_downbeat["beat_time"]),
        "our_selected_downbeat_matches_rekordbox": matched_to_our_downbeat["phase_match"],
        "rekordbox_beat_at_our_selected_downbeat": matched_to_our_downbeat["rekordbox_beat_in_bar"],
        "our_phase_offset_beats": phase_offset,
        "our_detected_index_modulo_4_matching_rekordbox_downbeats": matching_our_offset,
        "beat_grid": metrics,
        "thirty_second_zones": zone_rows,
        "phrase_boundaries": phrase_summary,
    }
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    representative = [row for row in matches if 60 <= row["our_timestamp"] <= 90]
    fig, ax = plt.subplots(figsize=(16, 3))
    for row in representative:
        ax.axvline(row["rekordbox_timestamp"], 0.52, 1, color="#ff6b5f", alpha=.8, linewidth=.8)
        ax.axvline(row["our_timestamp"], 0, .48, color="#55aaff", alpha=.8, linewidth=.8)
    ax.set_ylim(0, 1)
    ax.set_yticks([.24, .76], ["Our/librosa", "Rekordbox"])
    ax.set_xlabel("Time (seconds)")
    ax.set_title("Beat-grid comparison, representative 60–90 s interval")
    fig.tight_layout()
    fig.savefig(args.output_dir / "beatgrid_comparison.png", dpi=160)
    plt.close(fig)

    worst = sorted(matches, key=lambda row: row["absolute_difference_ms"], reverse=True)[:10]
    diagnostic = f"""# Rekordbox beat-grid validation

PQTZ is the authoritative reference because it explicitly stores beat-in-bar, BPM x100, and time in milliseconds. PQT2 has {pqt2_entry_count} compact entries, matching PQTZ's {len(rb_rows)}, but its two-byte payload is not interpreted here.

## Phase

- First Rekordbox beat 1: {first_rb_downbeat['timestamp']:.3f} s
- First pipeline beat 1: {float(first_our_downbeat['beat_time']):.6f} s
- At the pipeline-selected beat 1, Rekordbox says beat {matched_to_our_downbeat['rekordbox_beat_in_bar']}.
- Detected beat-index phase matching Rekordbox: {matching_our_offset} (pipeline selected 1).

## Timing

```json
{json.dumps(metrics, indent=2)}
```

## Phrase starts

```json
{json.dumps(phrase_summary, indent=2)}
```

## Ten largest matched timing errors

```json
{json.dumps(worst, indent=2)}
```
"""
    (args.output_dir / "diagnostic.md").write_text(diagnostic, encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
