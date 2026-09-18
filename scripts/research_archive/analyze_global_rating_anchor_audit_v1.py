"""Compute the preregistered ordinal audit for global-rating anchors.

Read-only with respect to the exported human answers.  Outputs are derived
metrics only, kept beside the completed audit.
"""

from __future__ import annotations

import csv
import json
import math
from collections import Counter
from pathlib import Path

from scipy.stats import spearmanr
from sklearn.metrics import cohen_kappa_score


ROOT = Path("output/global_rating_anchor_audit_v1")
RESPONSES_PATH = ROOT / "responses.json"
MANIFEST_PATH = ROOT / "selection_manifest.csv"
HIGH_UNCERTAINTY_CASES = {7, 8}


def pct(value: int, n: int) -> float:
    return 100.0 * value / n if n else 0.0


def metrics(rows: list[dict]) -> dict:
    expected = [int(row["expected_global_star"]) for row in rows]
    human = [int(row["human_new_global_star"]) for row in rows]
    errors = [abs(a - b) for a, b in zip(expected, human)]
    signed = [a - b for a, b in zip(expected, human)]
    n = len(rows)
    counts = {str(error): errors.count(error) for error in range(5)}
    rho, p_value = spearmanr(expected, human)
    return {
        "n": n,
        "exact_agreement_count": counts["0"],
        "exact_agreement_percent": pct(counts["0"], n),
        "within_1_count": sum(error <= 1 for error in errors),
        "within_1_percent": pct(sum(error <= 1 for error in errors), n),
        "within_2_count": sum(error <= 2 for error in errors),
        "within_2_percent": pct(sum(error <= 2 for error in errors), n),
        "mae": sum(errors) / n,
        "median_absolute_error": sorted(errors)[n // 2] if n % 2 else (sorted(errors)[n // 2 - 1] + sorted(errors)[n // 2]) / 2,
        "rmse": math.sqrt(sum(error * error for error in errors) / n),
        "quadratic_weighted_kappa": cohen_kappa_score(human, expected, labels=[1, 2, 3, 4, 5], weights="quadratic"),
        "spearman_rho": float(rho),
        "spearman_p_value": float(p_value),
        "mean_signed_error_expected_minus_human": sum(signed) / n,
        "error_distribution": {
            str(error): {"count": counts[str(error)], "percent": pct(counts[str(error)], n)}
            for error in range(5)
        },
        "error_direction": {
            "overestimated_by_1": sum(value == 1 for value in signed),
            "underestimated_by_1": sum(value == -1 for value in signed),
            "overestimated_by_2_or_more": sum(value >= 2 for value in signed),
            "underestimated_by_2_or_more": sum(value <= -2 for value in signed),
        },
        "confusion_matrix": {
            str(human_star): {
                str(expected_star): sum(
                    h == human_star and e == expected_star for h, e in zip(human, expected)
                )
                for expected_star in range(1, 6)
            }
            for human_star in range(1, 6)
        },
    }


def main() -> None:
    responses_document = json.loads(RESPONSES_PATH.read_text(encoding="utf-8"))
    responses = responses_document.get("responses", [])
    if len(responses) != 28:
        raise SystemExit(f"Expected exactly 28 responses, found {len(responses)}.")

    with MANIFEST_PATH.open(encoding="utf-8", newline="") as handle:
        manifest = list(csv.DictReader(handle))
    if len(manifest) != 28:
        raise SystemExit(f"Expected exactly 28 manifest rows, found {len(manifest)}.")

    by_track = {str(row["track_id"]): row for row in manifest}
    if len(by_track) != 28:
        raise SystemExit("Manifest has duplicate track IDs.")
    if len({str(row.get("track_id")) for row in responses}) != 28:
        raise SystemExit("Responses have duplicate or missing track IDs.")

    rows = []
    for response in responses:
        track_id = str(response.get("track_id", ""))
        source = by_track.get(track_id)
        if source is None:
            raise SystemExit(f"Response track_id not in manifest: {track_id}")
        expected = int(response.get("expected_global_star"))
        human = response.get("human_new_global_star")
        if expected != int(source["expected_global_star"]):
            raise SystemExit(f"Expected-star mismatch for {track_id}")
        if not isinstance(human, int) or human not in range(1, 6):
            raise SystemExit(f"Invalid human response for {track_id}: {human!r}")
        presentation_index = int(source["presentation_index"])
        row = {
            "presentation_index": presentation_index,
            "track_id": track_id,
            "artist": source["artist"],
            "title": source["title"],
            "legacy_function": source["legacy_function"],
            "legacy_rating": int(source["legacy_rating"]),
            "legacy_global_level": int(source["legacy_global_level"]),
            "expected_global_star": expected,
            "human_new_global_star": human,
            "absolute_error": abs(expected - human),
            "signed_error_expected_minus_human": expected - human,
            "timestamp": response.get("timestamp", ""),
        }
        rows.append(row)
    rows.sort(key=lambda row: row["presentation_index"])

    all_metrics = metrics(rows)
    high_confidence_rows = [row for row in rows if row["presentation_index"] not in HIGH_UNCERTAINTY_CASES]
    high_confidence_metrics = metrics(high_confidence_rows)
    deltas = {}
    for key in [
        "exact_agreement_percent", "within_1_percent", "within_2_percent", "mae",
        "median_absolute_error", "rmse", "quadratic_weighted_kappa", "spearman_rho",
        "mean_signed_error_expected_minus_human",
    ]:
        deltas[key] = high_confidence_metrics[key] - all_metrics[key]

    ordinal_metrics = {
        "input": {"responses": str(RESPONSES_PATH), "validated_complete_responses": len(rows)},
        "high_uncertainty_cases": sorted(HIGH_UNCERTAINTY_CASES),
        "all_tracks": all_metrics,
        "high_confidence_only": high_confidence_metrics,
    }
    sensitivity = {
        "all_tracks_n": len(rows),
        "high_confidence_only_n": len(high_confidence_rows),
        "excluded_presentation_indices": sorted(HIGH_UNCERTAINTY_CASES),
        "all_tracks": all_metrics,
        "high_confidence_only": high_confidence_metrics,
        "high_confidence_minus_all": deltas,
    }
    (ROOT / "audit_ordinal_metrics.json").write_text(json.dumps(ordinal_metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / "audit_sensitivity_analysis.json").write_text(json.dumps(sensitivity, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    with (ROOT / "audit_error_distribution.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["analysis_set", "n", "absolute_error", "count", "percent"])
        writer.writeheader()
        for name, result in [("all_tracks", all_metrics), ("high_confidence_only", high_confidence_metrics)]:
            for error in range(5):
                item = result["error_distribution"][str(error)]
                writer.writerow({"analysis_set": name, "n": result["n"], "absolute_error": error, **item})

    with (ROOT / "audit_confusion_matrix.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["analysis_set", "human_new_global_star", "expected_1", "expected_2", "expected_3", "expected_4", "expected_5"])
        writer.writeheader()
        for name, result in [("all_tracks", all_metrics), ("high_confidence_only", high_confidence_metrics)]:
            for human_star in range(1, 6):
                source = result["confusion_matrix"][str(human_star)]
                writer.writerow({
                    "analysis_set": name,
                    "human_new_global_star": human_star,
                    **{f"expected_{star}": source[str(star)] for star in range(1, 6)},
                })

    # A full result table provides the requested audit_results.csv without changing source answers.
    with (ROOT / "audit_results.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    print(json.dumps({"all_tracks": all_metrics, "high_confidence_only": high_confidence_metrics, "deltas": deltas}, indent=2))


if __name__ == "__main__":
    main()
