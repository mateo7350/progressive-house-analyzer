"""Post-freeze PQTZ benchmark for ANCHOR HOLDOUT3."""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.research_archive.benchmark_stable_lattice import load_pqtz

OUT = ROOT / "output/anchor_holdout3"
BLIND = OUT / "blind"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_manifest(manifest: dict) -> list[str]:
    bad = []
    for item in manifest["files"]:
        path = ROOT / item["path"]
        if not path.is_file() or sha256(path) != item["sha256"]:
            bad.append(item["path"])
    return bad


def read_beats(path: Path) -> np.ndarray:
    with path.open(newline="", encoding="utf-8") as handle:
        return np.array([float(row["timestamp"]) for row in csv.DictReader(handle)])


def errors(grid: np.ndarray, reference: list[dict], period: float) -> np.ndarray:
    reference_times = np.array([row["timestamp"] for row in reference])
    result = []
    for timestamp in grid:
        index = int(np.argmin(abs(reference_times - timestamp)))
        # A global anchor can legitimately be almost half a period away.  Use
        # the nearest reference beat across the complete circular phase range.
        if abs(reference_times[index] - timestamp) <= period * 0.5 + 1e-9:
            result.append((timestamp - reference_times[index]) * 1000)
    return np.asarray(result)


def percentile(values: list[float], quantile: int) -> float:
    return float(np.percentile(np.asarray(values), quantile))


def main() -> None:
    manifest_path = OUT / "freeze_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    bad_before = verify_manifest(manifest)
    if bad_before:
        raise RuntimeError(f"freeze broken before PQTZ access: {bad_before}")
    manifest_hash_before = sha256(manifest_path)
    availability = json.loads((OUT / "gt_availability_pre_inference.json").read_text(encoding="utf-8"))
    availability_by_track = {row["track"]: row for row in availability}
    blind = json.loads((BLIND / "summary.json").read_text(encoding="utf-8"))
    rows = []

    for prediction in blind["tracks"]:
        track = prediction["track"]
        identity = availability_by_track[track]
        gt_status = identity["gt_available"]
        row = {
            "track": track,
            "gt_status": gt_status,
            "frozen_mae_ms": None,
            "beatthis_mae_ms": None,
            "delta_mae_ms": None,
            "oracle_shift_ms": None,
            "beatthis_shift_ms": prediction["beatthis_predicted_shift_ms"],
            "beatthis_shift_error_ms": None,
            "outcome": "UNEVALUABLE" if gt_status == "NO" else "GT_AMBIGUOUS" if gt_status == "AMBIGUOUS" else None,
        }
        if gt_status == "YES":
            exact = [
                candidate
                for candidate in identity["candidates"]
                if candidate["audio_hash_matches"] and candidate["anlz_dat_exists"]
            ]
            if len(exact) != 1:
                row["gt_status"] = "AMBIGUOUS"
                row["outcome"] = "GT_AMBIGUOUS"
                rows.append(row)
                continue
            source = Path(exact[0]["song_path"])
            dat = Path(exact[0]["analyze_path"])
            if not source.is_file() or sha256(source) != prediction["audio_sha256"] or not dat.is_file():
                row["gt_status"] = "AMBIGUOUS"
                row["outcome"] = "GT_AMBIGUOUS"
                rows.append(row)
                continue
            reference = load_pqtz(dat)
            beats = read_beats(BLIND / Path(track).stem / "beats.csv")
            period = float(prediction["frozen_period_seconds"])
            baseline_errors = errors(beats, reference, period)
            oracle_shift = -float(np.median(baseline_errors))
            shift = float(prediction["beatthis_predicted_shift_ms"])
            corrected_errors = errors(beats + shift / 1000, reference, period)
            frozen_mae = float(np.mean(abs(baseline_errors)))
            corrected_mae = float(np.mean(abs(corrected_errors)))
            delta = corrected_mae - frozen_mae
            row.update(
                {
                    "frozen_mae_ms": frozen_mae,
                    "beatthis_mae_ms": corrected_mae,
                    "delta_mae_ms": delta,
                    "oracle_shift_ms": oracle_shift,
                    "beatthis_shift_error_ms": abs((shift - oracle_shift + period * 500) % (period * 1000) - period * 500),
                    "outcome": "IMPROVES" if delta < -1e-6 else "WORSENS" if delta > 1e-6 else "TIE",
                }
            )
        rows.append(row)

    evaluable = [row for row in rows if row["gt_status"] == "YES"]
    baseline_values = [row["frozen_mae_ms"] for row in evaluable]
    corrected_values = [row["beatthis_mae_ms"] for row in evaluable]
    deltas = [row["delta_mae_ms"] for row in evaluable]
    excellent = [row for row in evaluable if row["frozen_mae_ms"] < 10]
    improves = sum(row["outcome"] == "IMPROVES" for row in evaluable)
    worsens = sum(row["outcome"] == "WORSENS" for row in evaluable)
    ties = sum(row["outcome"] == "TIE" for row in evaluable)
    aggregate_improves = np.median(corrected_values) < np.median(baseline_values) and improves > worsens
    classification = "C" if not aggregate_improves else "B" if worsens else "A"
    aggregate = {
        "n_total": len(rows),
        "n_unique": len(set(prediction["audio_sha256"] for prediction in blind["tracks"])),
        "n_evaluable": len(evaluable),
        "n_gt_unavailable": sum(row["gt_status"] == "NO" for row in rows),
        "n_gt_ambiguous": sum(row["gt_status"] == "AMBIGUOUS" for row in rows),
        "baseline": {
            "median_mae_ms": float(np.median(baseline_values)),
            "p90_mae_ms": percentile(baseline_values, 90),
            "worst_mae_ms": float(np.max(baseline_values)),
        },
        "beatthis": {
            "median_mae_ms": float(np.median(corrected_values)),
            "p90_mae_ms": percentile(corrected_values, 90),
            "worst_mae_ms": float(np.max(corrected_values)),
        },
        "comparison": {
            "improves_n": improves,
            "worsens_n": worsens,
            "ties_n": ties,
            "median_delta_mae_ms": float(np.median(deltas)),
            "worst_degradation_ms": float(max(deltas)),
            "best_improvement_ms": float(min(deltas)),
        },
        "excellent_anchors_under_10ms": {
            "n": len(excellent),
            "preserved_under_10ms_n": sum(row["beatthis_mae_ms"] < 10 for row in excellent),
            "improved_n": sum(row["outcome"] == "IMPROVES" for row in excellent),
            "worsened_n": sum(row["outcome"] == "WORSENS" for row in excellent),
            "median_before_ms": float(np.median([row["frozen_mae_ms"] for row in excellent])) if excellent else None,
            "median_after_ms": float(np.median([row["beatthis_mae_ms"] for row in excellent])) if excellent else None,
            "results": excellent,
        },
    }
    result = {
        "status": "POST-FREEZE PQTZ EVALUATION",
        "freeze_verified_before_pqtz": True,
        "freeze_manifest_sha256_before_pqtz": manifest_hash_before,
        "tracks": rows,
        "aggregate": aggregate,
        "classification": classification,
        "classification_rule": "C if aggregate does not improve consistently; otherwise B if any evaluated track worsens; otherwise A",
    }
    (OUT / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")

    table = [
        "| Track | GT status | Frozen MAE | BeatThis MAE | Delta | Oracle shift | BeatThis shift | Outcome |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        fmt = lambda value: "—" if value is None else f"{value:.2f}"
        table.append(
            f"| {row['track']} | {row['gt_status']} | {fmt(row['frozen_mae_ms'])} | {fmt(row['beatthis_mae_ms'])} | {fmt(row['delta_mae_ms'])} | {fmt(row['oracle_shift_ms'])} | {fmt(row['beatthis_shift_ms'])} | {row['outcome']} |"
        )
    diagnostic = [
        "# ANCHOR HOLDOUT3 diagnostic",
        "",
        f"Conclusion: **{classification}**.",
        "",
        *table,
        "",
        "## Aggregate",
        "",
        "```json",
        json.dumps(aggregate, indent=2),
        "```",
        "",
    ]
    (OUT / "diagnostic.md").write_text("\n".join(diagnostic), encoding="utf-8")
    bad_after = verify_manifest(manifest)
    if bad_after:
        raise RuntimeError(f"freeze modified after benchmark: {bad_after}")
    result["freeze_verified_after_benchmark"] = True
    result["freeze_modified_after_benchmark"] = 0
    (OUT / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({"classification": classification, "aggregate": aggregate}, indent=2))


if __name__ == "__main__":
    main()
