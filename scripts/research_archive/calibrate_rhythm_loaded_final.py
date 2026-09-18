"""Final global threshold calibration for the frozen RHYTHM_LOADED V2 signal."""
from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "rhythm_loaded_poc_v2" / "binary"
MANIFEST = OUT / "calibration_manifest.json"
RESPONSES = OUT / "rhythm_binary_calibration_responses.json"
RESULT = OUT / "rhythm_loaded_final_calibration.json"


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def metrics(labels: list[int], predictions: list[int], threshold: float) -> dict:
    tn = sum(y == 0 and p == 0 for y, p in zip(labels, predictions))
    fp = sum(y == 0 and p == 1 for y, p in zip(labels, predictions))
    fn = sum(y == 1 and p == 0 for y, p in zip(labels, predictions))
    tp = sum(y == 1 and p == 1 for y, p in zip(labels, predictions))
    accuracy = (tn + tp) / len(labels)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    specificity = tn / (tn + fp) if tn + fp else 0.0
    return {"threshold": threshold, "accuracy": accuracy, "precision": precision, "recall": recall, "f1": f1, "balanced_accuracy": (recall + specificity) / 2, "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp}}


def main() -> None:
    manifest = read(MANIFEST)
    responses = read(RESPONSES)
    samples = manifest["samples"]
    if len(samples) != 8 or len(responses) != 8:
        raise SystemExit("INVALID_LABEL_EXPORT: expected exactly 8 original samples and 8 responses")
    originals = {s["sample"]: s for s in samples}
    seen, rows, errors = set(), [], []
    for answer in responses:
        sample_id = answer.get("sample")
        source = originals.get(sample_id)
        label = str(answer.get("human_answer", "")).strip().lower()
        if sample_id in seen or source is None:
            errors.append(f"unknown or duplicate sample {sample_id!r}")
            continue
        seen.add(sample_id)
        if label not in {"simple", "loaded"}:
            errors.append(f"sample {sample_id}: invalid label {label!r}")
        if answer.get("track") != source["track"]:
            errors.append(f"sample {sample_id}: track differs from original sample")
        if answer.get("quadrature") != source["quadrature"]:
            errors.append(f"sample {sample_id}: quadrature differs from original sample")
        if abs(float(answer.get("rhythm_activity", float("nan"))) - float(source["events_per_beat"])) > 1e-12:
            errors.append(f"sample {sample_id}: rhythm_activity differs from original sample")
        rows.append({"sample": sample_id, "track": source["track"], "track_id": source["track_id"], "quadrature": source["quadrature"], "rhythm_activity": float(source["events_per_beat"]), "human_label": label.upper()})
    if seen != set(originals):
        errors.append("response sample IDs do not cover all eight originals")
    if errors:
        raise SystemExit("INVALID_LABEL_EXPORT: " + "; ".join(errors))

    rows.sort(key=lambda r: (r["rhythm_activity"], r["sample"]))
    simple_values = [r["rhythm_activity"] for r in rows if r["human_label"] == "SIMPLE"]
    loaded_values = [r["rhythm_activity"] for r in rows if r["human_label"] == "LOADED"]
    if not simple_values or not loaded_values:
        raise SystemExit("FAILED_BINARY_SEPARATION: both SIMPLE and LOADED labels are required")
    monotonic = max(simple_values) < min(loaded_values)
    if not monotonic:
        raise SystemExit("FAILED_BINARY_SEPARATION: labels overlap under any monotonic >= threshold")

    # Each candidate is an observed separation point. With >=, this tests every
    # distinct label configuration available on the eight values, without a grid.
    candidates = sorted({r["rhythm_activity"] for r in rows})
    labels = [1 if r["human_label"] == "LOADED" else 0 for r in rows]
    sweep = []
    for threshold in candidates:
        predictions = [int(r["rhythm_activity"] >= threshold) for r in rows]
        sweep.append(metrics(labels, predictions, threshold))
    # Highest F1, then balanced accuracy, then highest threshold (conservative).
    best = max(sweep, key=lambda item: (item["f1"], item["balanced_accuracy"], item["threshold"]))
    for row in rows:
        row["final_prediction"] = "LOADED" if row["rhythm_activity"] >= best["threshold"] else "SIMPLE"
    result = {
        "status": "RHYTHM_LOADED_CLOSED_CALIBRATED",
        "ground_truth": {"file": str(RESPONSES.relative_to(ROOT)).replace("\\", "/"), "total": 8, "simple": len(simple_values), "loaded": len(loaded_values), "consistency_check": "PASS"},
        "frozen_signal": "RHYTHM_ACTIVITY_q = count(onset_detect events in existing 32-beat quadrature) / 32",
        "threshold_selection": {"candidates": candidates, "candidate_origin": "unique observed RHYTHM_ACTIVITY values from the eight frozen calibration samples", "selection": "max F1; then max balanced accuracy; then highest threshold", "best": best},
        "final_rule": {"formula": "RHYTHM_LOADED_q = 1 if RHYTHM_ACTIVITY_q >= threshold else 0", "threshold": best["threshold"]},
        "ordered_samples": rows,
    }
    RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"best": best, "ordered_samples": rows, "result": str(RESULT)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
