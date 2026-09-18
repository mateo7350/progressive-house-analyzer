"""Freeze the final HARMONIC relative-to-track-peak calibration.

Uses only the frozen DEV evidence and the human A/B export.  It deliberately
does not open or alter HOLDOUT, audio, feature extraction, or model outputs.
"""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "harmonic_global_threshold_poc_v1"
RESPONSES = OUT / "harmonic_dev_ab_responses.json"
METADATA = OUT / "metadata.json"
RESULT = OUT / "harmonic_final_calibration.json"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def metric_row(labels: list[int], predictions: list[int], delta: int) -> dict:
    tp = sum(y == 1 and p == 1 for y, p in zip(labels, predictions))
    fp = sum(y == 0 and p == 1 for y, p in zip(labels, predictions))
    tn = sum(y == 0 and p == 0 for y, p in zip(labels, predictions))
    fn = sum(y == 1 and p == 0 for y, p in zip(labels, predictions))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    specificity = tn / (tn + fp) if tn + fp else 0.0
    return {
        "delta_db": delta,
        "accuracy": (tp + tn) / len(labels),
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "balanced_accuracy": (recall + specificity) / 2,
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
    }


def main() -> None:
    responses = read_json(RESPONSES)
    metadata = read_json(METADATA)
    dev = metadata["dev_samples"]

    if len(responses) != 12 or len(dev) != 12:
        raise SystemExit("INVALID_LABEL_EXPORT: expected exactly 12 frozen DEV responses/samples")

    by_order = {item["selection_order"]: item for item in dev}
    seen = set()
    labels_by_order: dict[int, int] = {}
    validation_errors = []
    for response in responses:
        order = response.get("selection_order")
        answer = str(response.get("human_answer", "")).strip().lower()
        sample = by_order.get(order)
        if order in seen or sample is None:
            validation_errors.append(f"invalid or duplicate selection_order {order!r}")
            continue
        seen.add(order)
        if answer not in {"yes", "no"}:
            validation_errors.append(f"sample {order}: invalid answer {answer!r}")
        if response.get("quadrature") != sample["quadrature"]:
            validation_errors.append(f"sample {order}: quadrature differs from frozen manifest")
        if abs(float(response.get("start_seconds", 0)) - sample["start_seconds"]) > 1e-6:
            validation_errors.append(f"sample {order}: start time differs from frozen manifest")
        if abs(float(response.get("end_seconds", 0)) - sample["end_seconds"]) > 1e-6:
            validation_errors.append(f"sample {order}: end time differs from frozen manifest")
        labels_by_order[order] = 1 if answer == "yes" else 0
    if seen != set(by_order):
        validation_errors.append("response selection orders do not cover all frozen DEV samples")
    if labels_by_order.get(1) != 0:
        validation_errors.append("sample 1 must be NO")
    yes_count = sum(labels_by_order.values())
    no_count = len(labels_by_order) - yes_count
    if yes_count < 6 or no_count < 1:
        validation_errors.append("labels do not reflect sample 1 NO and remaining mostly YES")
    if validation_errors:
        raise SystemExit("INVALID_LABEL_EXPORT: " + "; ".join(validation_errors))

    peaks = {}
    for track_id in {sample["track_id"] for sample in dev}:
        evidence = read_json(OUT / "tracks" / track_id / "evidence.json")
        peaks[track_id] = max(float(q["E_q_db"]) for q in evidence["quadratures"])

    ordered = []
    for sample in dev:
        e_db = float(sample["E_q_db"])
        peak_db = peaks[sample["track_id"]]
        relative_db = e_db - peak_db
        ordered.append({
            "sample": sample["selection_order"],
            "track_id": sample["track_id"],
            "track": sample["track"],
            "quadrature": sample["quadrature"],
            "E_q_db": e_db,
            "peak_db": peak_db,
            "relative_db": relative_db,
            "human_label": "YES" if labels_by_order[sample["selection_order"]] else "NO",
        })

    labels = [1 if row["human_label"] == "YES" else 0 for row in ordered]
    sweep = []
    for delta in range(0, -21, -1):
        predictions = [int(row["relative_db"] >= delta) for row in ordered]
        sweep.append(metric_row(labels, predictions, delta))

    # Largest F1, then largest balanced accuracy, then delta closest to 0.
    best = max(sweep, key=lambda row: (row["f1"], row["balanced_accuracy"], row["delta_db"]))
    for row in ordered:
        row["final_prediction"] = "ON" if row["relative_db"] >= best["delta_db"] else "OFF"
    ordered.sort(key=lambda row: (row["relative_db"], row["sample"]))

    result = {
        "status": "CLOSED_CALIBRATED",
        "ground_truth": {
            "file": str(RESPONSES.relative_to(ROOT)).replace("\\", "/"),
            "definition": "Human A/B perceptual contribution labels; not the deprecated SOLO-audibility labels.",
            "total": len(labels), "yes": yes_count, "no": no_count,
            "sample_1_label": "NO", "consistency_check": "PASS",
        },
        "frozen_signal": "E_q_db = 20*log10(median(framewise RMS of HPSS harmonic component high-pass filtered at >=150 Hz within quadrature))",
        "final_rule": {
            "peak_db": "max(E_track_db) over all quadratures of the same track",
            "relative_db_q": "E_q_db - peak_db",
            "harmonic_on": "relative_db_q >= delta_db",
            "delta_db": best["delta_db"],
            "all_on_possible": True,
            "all_off_possible": True,
        },
        "sweep": {"range_db": [0, -20], "step_db": -1, "selection": "max F1; then max balanced accuracy; then delta closest to 0 dB", "results": sweep, "best": best},
        "ordered_dev": ordered,
        "holdout": "untouched",
    }
    RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"result": str(RESULT), "best": best, "ordered": ordered}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
