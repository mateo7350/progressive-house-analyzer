"""Read-only diagnostic of existing OOF global-star predictions."""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

import numpy as np

from run_global_rating_model_v1 import OUT, evaluate, pairwise, read_csv, write_csv, write_json


MODELS = {
    "dj_tagger_only": "final_ablation_dj_tagger_only_oof.csv",
    "essentia_only": "final_ablation_essentia_only_oof.csv",
    "mert_only": "final_ablation_mert_only_oof.csv",
    "dj_tagger_plus_essentia": "final_ablation_dj_tagger_plus_essentia_oof.csv",
}


def distribution(values: list[int]) -> dict:
    n = len(values)
    return {str(star): {"count": values.count(star), "percent": 100 * values.count(star) / n} for star in range(1, 6)}


def main() -> None:
    all_results, per_star_rows = {}, []
    true_reference = None
    for name, filename in MODELS.items():
        source = read_csv(OUT / filename)
        rows = [{**row, "fold": int(row["fold"]), "global_star": int(row["global_star"]), "predicted_star": int(row["predicted_star"]), "score": float(row["score"])} for row in source]
        y_true = np.array([row["global_star"] for row in rows]); y_pred = np.array([row["predicted_star"] for row in rows])
        if true_reference is None:
            true_reference = y_true.tolist()
        elif true_reference != y_true.tolist():
            raise RuntimeError("OOF files do not share the same target order")
        per_star = {}
        for star in range(1, 6):
            subset = y_true == star
            actual, prediction = y_true[subset], y_pred[subset]
            item = {
                "true_star": star, "count": int(subset.sum()), "exact_accuracy_percent": 100 * float(np.mean(prediction == actual)),
                "mean_predicted_star": float(np.mean(prediction)), "mae": float(np.mean(np.abs(prediction - actual))),
                "within_1_percent": 100 * float(np.mean(np.abs(prediction - actual) <= 1)),
            }
            per_star[str(star)] = item
            per_star_rows.append({"model": name, **item})
        pred = y_pred.tolist()
        all_results[name] = {
            "predicted_distribution": distribution(pred),
            "per_star_performance": per_star,
            "central_collapse": {
                "predicted_star_3_percent": 100 * float(np.mean(y_pred == 3)),
                "predicted_stars_2_to_4_percent": 100 * float(np.mean(np.isin(y_pred, [2,3,4]))),
                "predicted_extremes_1_or_5_percent": 100 * float(np.mean(np.isin(y_pred, [1,5]))),
            },
            "discrete_metrics": evaluate(y_true, y_pred),
            "continuous_pairwise_oof_within_fold": pairwise(rows, "score"),
        }
    payload = {"true_distribution": distribution(true_reference), "models": all_results, "central_collapse_definition": "central collapse means strong concentration in stars 2–4 with substantially fewer extremes than the human target"}
    write_json(OUT / "final_ablation_prediction_diagnosis.json", payload)
    write_csv(OUT / "final_ablation_per_star_performance.csv", per_star_rows, ["model", "true_star", "count", "exact_accuracy_percent", "mean_predicted_star", "mae", "within_1_percent"])
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
