"""Benchmark three frozen audio-derived global beat clocks against PQTZ."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research_archive.benchmark_stable_lattice import benchmark, load_pqtz  # noqa: E402


TARGETS = ("broadband", "lowfreq", "combined")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output/audio_clock_validation")
    parser.add_argument("--pqtz", type=Path, default=ROOT / "reference/rekordbox/ANLZ0000.DAT")
    args = parser.parse_args()
    metadata = json.loads((args.output_dir / "inference_metadata.json").read_text(encoding="utf-8"))
    if not metadata.get("blind_construction") or metadata.get("reference_data_read"):
        raise RuntimeError("audio clocks were not frozen blind")
    rb_rows = load_pqtz(args.pqtz)
    results = {
        target: benchmark(target, args.output_dir / f"global_phase_grid_{target}.csv", rb_rows, args.output_dir)
        for target in TARGETS
    }
    best = min(TARGETS, key=lambda target: results[target]["timing"]["mean_absolute_error_ms"])
    best_result = results[best]
    if best_result["timing"]["mean_absolute_error_ms"] <= 20 and abs(best_result["ordinal_last_drift_ms"]) <= 50 and best_result["beat_position_accuracy_percent"] >= 95:
        decision = "A - audio-derived global clock practically resolves drift"
    elif best_result["timing"]["mean_absolute_error_ms"] < 137.74 and best_result["beat_position_accuracy_percent"] > 75.70:
        decision = "B - clear improvement, but relevant drift remains"
    else:
        decision = "C - no meaningful improvement over the previous fixed clock"
    summary = {
        "blind_variants_frozen_before_reference_read": True,
        "fixed_baseline": {
            "bpm": 122.896565,
            "beats": 820,
            "matches": 819,
            "missing": 1,
            "extra": 1,
            "mae_ms": 137.74,
            "median_ms": 157.11,
            "p95_ms": 235.05,
            "beat_position_percent": 75.70,
            "downbeat_f1_percent": 75.61,
            "phrase_mae_ms": 154.40,
            "quadratures": "20/26",
            "final_drift_ms": 326.44,
        },
        "estimates": metadata["estimates"],
        "variants": results,
        "best_post_benchmark": best,
        "best_note": "Diagnostic result on one reference track; not a production selection.",
        "decision": decision,
    }
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    rows = []
    formatters = [
        ("BPM", lambda t, r: f"{metadata['estimates'][t]['bpm']:.6f}"),
        ("Beats", lambda t, r: str(r["beats"])),
        ("Missing/extra", lambda t, r: f"{r['missing']}/{r['extra']}"),
        ("MAE", lambda t, r: f"{r['timing']['mean_absolute_error_ms']:.2f} ms"),
        ("Median", lambda t, r: f"{r['timing']['median_absolute_error_ms']:.2f} ms"),
        ("P95", lambda t, r: f"{r['timing']['p95_absolute_error_ms']:.2f} ms"),
        ("Beat-position", lambda t, r: f"{r['beat_position_accuracy_percent']:.2f}%"),
        ("Downbeat F1", lambda t, r: f"{r['downbeats']['f1_percent']:.2f}%"),
        ("Phrase MAE", lambda t, r: f"{r['phrases']['mean_absolute_error_ms']:.2f} ms"),
        ("Quadratures +/-250 ms", lambda t, r: f"{r['phrases']['correct_within_250ms']}/{r['phrases']['compared']}"),
        ("Final ordinal drift", lambda t, r: f"{r['ordinal_last_drift_ms']:.2f} ms"),
    ]
    fixed = ["122.896565", "820", "1/1", "137.74 ms", "157.11 ms", "235.05 ms", "75.70%", "75.61%", "154.40 ms", "20/26", "+326.44 ms"]
    for (label, formatter), fixed_value in zip(formatters, fixed):
        rows.append(f"| {label} | {fixed_value} | " + " | ".join(formatter(target, results[target]) for target in TARGETS) + " |")
    diagnostic = f"""# Audio-derived global beat clock benchmark

All three acoustic clocks and metric grids were frozen before PQTZ was read.

| Metric | Fixed previous | Broadband | Low-frequency | Combined |
|---|---:|---:|---:|---:|
{chr(10).join(rows)}

Best post-benchmark: **{best}**, diagnostic only on one reference track.

Decision: **{decision}**.
"""
    (args.output_dir / "diagnostic.md").write_text(diagnostic, encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
