"""Independent BeatNet/PQTZ benchmark; deliberately not used by production."""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import platform
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.rekordbox_readers.inspect_rekordbox_anlz import parse_file  # noqa: E402
from src.beatgrid_validation import match_beat_grids, parse_pqtz_section, summarize_matches  # noqa: E402


def write_csv(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def environment_report():
    compatible_runtime = sys.version_info[:2] == (3, 9)
    beatnet_available = importlib.util.find_spec("BeatNet") is not None
    return {
        "status": "ready" if compatible_runtime and beatnet_available else "blocked",
        "python": platform.python_version(),
        "platform": platform.platform(),
        "beatnet_installed": beatnet_available,
        "recommended_python": "3.9",
        "reason": None if compatible_runtime and beatnet_available else (
            "BeatNet offline requires madmom 0.16.1; the project documents incompatibility "
            "with Python >=3.10 and NumPy >=1.24. Use an isolated Python 3.9 environment."
        ),
    }


def load_rekordbox_grid(reference_dir):
    data, tags = parse_file(reference_dir / "ANLZ0000.DAT")
    tag = next(item for item in tags if item.name == "PQTZ")
    return parse_pqtz_section(data[tag.offset:tag.offset + tag.size])


def phrase_comparison(beatnet_rows, rekordbox_rows):
    beatnet_downbeats = [row for row in beatnet_rows if row["beat_in_bar"] == 1]
    rekordbox_downbeats = [row for row in rekordbox_rows if row["beat_in_bar"] == 1]
    beatnet_phrases = beatnet_downbeats[::8]
    rekordbox_phrases = rekordbox_downbeats[::8]
    return [{
        "phrase_index": index,
        "beatnet_start": float(beatnet["beat_time"]),
        "rekordbox_start": float(rekordbox["timestamp"]),
        "difference_ms": (float(beatnet["beat_time"]) - float(rekordbox["timestamp"])) * 1000.0,
    } for index, (beatnet, rekordbox) in enumerate(zip(beatnet_phrases, rekordbox_phrases))]


def run_benchmark(audio_path, reference_dir, output_dir, model):
    from BeatNet.BeatNet import BeatNet

    estimator = BeatNet(model, mode="offline", inference_model="DBN", plot=[], thread=False, device="cpu")
    raw = np.asarray(estimator.process(str(audio_path)), dtype=float)
    if raw.ndim != 2 or raw.shape[1] != 2:
        raise ValueError(f"unexpected BeatNet output shape {raw.shape}; expected (num_beats, 2)")
    beatnet_rows = [{
        "beat_index": index,
        "beat_time": float(timestamp),
        "beat_in_bar": int(round(position)),
        "is_downbeat": int(round(position)) == 1,
    } for index, (timestamp, position) in enumerate(raw)]
    if any(row["beat_in_bar"] < 1 for row in beatnet_rows):
        raise ValueError("BeatNet returned an invalid beat position")

    rekordbox_rows = load_rekordbox_grid(reference_dir)
    matches, unmatched_beatnet, unmatched_rekordbox = match_beat_grids(beatnet_rows, rekordbox_rows)
    metrics = summarize_matches(matches)
    metrics.update({
        "beatnet_beats": len(beatnet_rows),
        "beatnet_downbeats": sum(row["is_downbeat"] for row in beatnet_rows),
        "rekordbox_beats": len(rekordbox_rows),
        "extra_beatnet_beats": len(unmatched_beatnet),
        "missing_beatnet_beats": len(unmatched_rekordbox),
    })
    phrases = phrase_comparison(beatnet_rows, rekordbox_rows)
    phrase_errors = np.abs([row["difference_ms"] for row in phrases])
    metrics["phrase_boundaries"] = {
        "count": len(phrases),
        "mean_absolute_error_ms": float(np.mean(phrase_errors)),
        "median_absolute_error_ms": float(np.median(phrase_errors)),
        "maximum_absolute_error_ms": float(np.max(phrase_errors)),
    }
    metrics["first_downbeat_seconds"] = next(row["beat_time"] for row in beatnet_rows if row["is_downbeat"])
    metrics["model"] = model
    metrics["mode"] = "offline"
    metrics["inference_model"] = "DBN"

    write_csv(output_dir / "beatnet_beat_grid.csv", beatnet_rows, list(beatnet_rows[0]))
    write_csv(output_dir / "beatnet_vs_rekordbox.csv", matches, list(matches[0]))
    write_csv(output_dir / "phrase_boundary_comparison.csv", phrases, list(phrases[0]))
    return metrics


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", type=Path, default=ROOT / "audio/test.wav")
    parser.add_argument("--reference-dir", type=Path, default=ROOT / "reference/rekordbox")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output/beatnet_validation")
    parser.add_argument("--model", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--check-environment", action="store_true")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    environment = environment_report()
    summary = {"environment": environment}
    if not args.check_environment:
        if environment["status"] != "ready":
            raise RuntimeError(environment["reason"])
        summary["benchmark"] = run_benchmark(args.audio, args.reference_dir, args.output_dir, args.model)
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    diagnostic = """# BeatNet validation diagnostic

This is an independent prototype. It is not imported by the production analyzer.

The current environment check is recorded in `summary.json`. No beat-grid CSV is
created unless BeatNet actually runs successfully; blocked runs never fabricate
predictions or benchmark values.
"""
    (args.output_dir / "diagnostic.md").write_text(diagnostic, encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
