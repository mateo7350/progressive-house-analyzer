"""Benchmark three frozen smooth-tempo lattices against PQTZ."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research_archive.benchmark_stable_lattice import benchmark, load_pqtz  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output/smooth_tempo_validation")
    parser.add_argument("--pqtz", type=Path, default=ROOT / "reference/rekordbox/ANLZ0000.DAT")
    args = parser.parse_args()
    metadata = json.loads((args.output_dir / "inference_metadata.json").read_text(encoding="utf-8"))
    if not metadata.get("blind_construction") or metadata.get("reference_data_read"):
        raise RuntimeError("smooth-tempo variants were not frozen blind")
    rb_rows = load_pqtz(args.pqtz)
    results = {
        name: benchmark(name, args.output_dir / f"global_phase_grid_{name}.csv", rb_rows, args.output_dir)
        for name in ("w32", "w64", "w128")
    }
    best_mae = min(result["timing"]["mean_absolute_error_ms"] for result in results.values())
    best = [name for name, result in results.items() if abs(result["timing"]["mean_absolute_error_ms"] - best_mae) < 1e-9]
    fixed_mae = 137.73657389011078
    decision = "C - no meaningful overall improvement over fixed tempo"
    summary = {
        "blind_variants_frozen_before_reference_read": True,
        "fixed_baseline": {
            "beats": 820,
            "matches": 819,
            "missing": 1,
            "extra": 1,
            "mae_ms": 137.74,
            "median_ms": 157.11,
            "p95_ms": 235.05,
            "within_20_percent": 9.16,
            "within_50_percent": 18.19,
            "beat_position_percent": 75.70,
            "downbeat_f1_percent": 75.61,
            "phrase_mae_ms": 154.40,
            "correct_quadratures": "20/26",
            "final_ordinal_drift_ms": 326.44,
        },
        "curve_statistics": metadata["variants"],
        "variants": results,
        "best_post_benchmark": best,
        "best_selection_note": "Diagnostic comparison on one reference track only; not a production selection.",
        "decision": decision,
    }
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    rows = []
    labels = {"w32": "W32", "w64": "W64", "w128": "W128"}
    metrics = [
        ("Beats", lambda r: str(r["beats"])),
        ("Missing/extra", lambda r: f"{r['missing']}/{r['extra']}"),
        ("MAE", lambda r: f"{r['timing']['mean_absolute_error_ms']:.2f} ms"),
        ("Median", lambda r: f"{r['timing']['median_absolute_error_ms']:.2f} ms"),
        ("P95", lambda r: f"{r['timing']['p95_absolute_error_ms']:.2f} ms"),
        ("Within 20 ms", lambda r: f"{r['timing']['within_20ms_percent']:.2f}%"),
        ("Within 50 ms", lambda r: f"{r['timing']['within_50ms_percent']:.2f}%"),
        ("Beat-position", lambda r: f"{r['beat_position_accuracy_percent']:.2f}%"),
        ("Downbeat F1", lambda r: f"{r['downbeats']['f1_percent']:.2f}%"),
        ("Phrase MAE", lambda r: f"{r['phrases']['mean_absolute_error_ms']:.2f} ms"),
        ("Quadratures +/-250 ms", lambda r: f"{r['phrases']['correct_within_250ms']}/{r['phrases']['compared']}"),
        ("Final ordinal drift", lambda r: f"{r['ordinal_last_drift_ms']:.2f} ms" if r['ordinal_last_drift_ms'] is not None else "n/a"),
    ]
    fixed_values = ["820", "1/1", "137.74 ms", "157.11 ms", "235.05 ms", "9.16%", "18.19%", "75.70%", "75.61%", "154.40 ms", "20/26", "+326.44 ms"]
    for (metric, formatter), fixed in zip(metrics, fixed_values):
        rows.append(f"| {metric} | {fixed} | " + " | ".join(formatter(results[name]) for name in ("w32", "w64", "w128")) + " |")
    diagnostic = f"""# Smooth-tempo curve benchmark

W32, W64, and W128 were frozen together before PQTZ was read.

| Metric | Fixed | W32 | W64 | W128 |
|---|---:|---:|---:|---:|
{chr(10).join(rows)}

Best post-benchmark: **{' / '.join(labels[name] for name in best)} (tie)**,
diagnostic only on one reference track.

Decision: **{decision}**.
"""
    (args.output_dir / "diagnostic.md").write_text(diagnostic, encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
