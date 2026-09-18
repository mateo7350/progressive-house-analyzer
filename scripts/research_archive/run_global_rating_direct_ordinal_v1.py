"""Direct weighted ordinal-logistic test for the frozen five-star target.

This deliberately differs only in formulation from the previous ranker:
global_star is the training target and inverse-frequency train weights address
class imbalance. No audio, embeddings, labels, thresholds, or Rekordbox data
are changed.
"""
from __future__ import annotations

import csv
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from sklearn.model_selection import StratifiedKFold
from sklearn.preprocessing import StandardScaler

from run_global_rating_model_v1 import FEATURES_PATH, ROOT, evaluate, pairwise, read_csv, write_csv, write_json


OUT = ROOT / "output" / "global_rating_direct_ordinal_v1"
SEED = 20260915
FOLDS = 5
FEATURES_A = ("effective_energy", "arousal", "danceability", "engagement")


def fit_weighted_ordinal_logistic(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Fit one proportional-odds model with train-only inverse class weights."""
    counts = Counter(y.tolist())
    sample_weight = np.asarray([len(y) / (5 * counts[int(star)]) for star in y], dtype=float)
    p = x.shape[1]

    def unpack(params: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        beta = params[:p]
        theta = np.empty(4)
        theta[0] = params[p]
        theta[1:] = theta[0] + np.cumsum(np.exp(params[p + 1:]))
        return beta, theta

    def nll(params: np.ndarray) -> float:
        beta, theta = unpack(params)
        eta = x @ beta
        cumulative = expit(theta[None, :] - eta[:, None])
        probability = np.empty((len(y), 5))
        probability[:, 0] = cumulative[:, 0]
        probability[:, 1:4] = cumulative[:, 1:] - cumulative[:, :-1]
        probability[:, 4] = 1.0 - cumulative[:, 3]
        chosen = np.clip(probability[np.arange(len(y)), y - 1], 1e-12, 1.0)
        return float(-(sample_weight * np.log(chosen)).sum())

    # Fixed initialization and no hyperparameter search. Theta increments
    # enforce the four required monotonic class boundaries.
    initial = np.concatenate((np.zeros(p), np.array([-1.5, 0.7, 0.7, 0.7])))
    result = minimize(nll, initial, method="L-BFGS-B")
    if not result.success:
        raise RuntimeError(f"ordinal_fit_failed: {result.message}")
    return unpack(result.x)


def probabilities(x: np.ndarray, beta: np.ndarray, theta: np.ndarray) -> np.ndarray:
    cumulative = expit(theta[None, :] - (x @ beta)[:, None])
    result = np.empty((len(x), 5))
    result[:, 0] = cumulative[:, 0]
    result[:, 1:4] = cumulative[:, 1:] - cumulative[:, :-1]
    result[:, 4] = 1.0 - cumulative[:, 3]
    return result


def distribution(values: np.ndarray) -> dict:
    return {str(star): {"count": int(np.sum(values == star)), "percent": 100 * float(np.mean(values == star))} for star in range(1, 6)}


def per_star(y: np.ndarray, pred: np.ndarray) -> dict:
    values = {}
    for star in range(1, 6):
        mask = y == star
        values[str(star)] = {"count": int(mask.sum()), "recall": float(np.mean(pred[mask] == star)), "mean_predicted_star": float(np.mean(pred[mask])), "mae": float(np.mean(np.abs(pred[mask] - star)))}
    return values


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    source = read_csv(FEATURES_PATH)
    previous_folds = {str(row["ContentID"]): int(row["fold"]) for row in read_csv(ROOT / "output" / "global_rating_model_v1" / "02_cv_assignments.csv")}
    rows = []
    for item in source:
        star = (int(item["ordinal_level"]) - 1) // 3 + 1
        rows.append({"ContentID": str(item["ContentID"]), "artist": item["artist"], "title": item["title"], "fold": previous_folds[str(item["ContentID"])], "global_star": star, **{name: float(item[name]) for name in FEATURES_A}})
    if len(rows) != 210 or len({row["ContentID"] for row in rows}) != 210:
        raise RuntimeError("expected 210 unique tracks")
    y = np.asarray([row["global_star"] for row in rows], dtype=int)
    matrices = {"model_a_explicit": np.asarray([[row[name] for name in FEATURES_A] for row in rows], dtype=float), "model_b_effective_energy": np.asarray([[row["effective_energy"]] for row in rows], dtype=float)}
    outputs = {}
    for name, matrix in matrices.items():
        pred = np.empty(len(rows), dtype=int); score = np.empty(len(rows), dtype=float); probability = np.empty((len(rows), 5), dtype=float); folds_detail = {}
        for fold in range(1, FOLDS + 1):
            test = np.asarray([index for index,row in enumerate(rows) if row["fold"] == fold])
            train = np.asarray([index for index,row in enumerate(rows) if row["fold"] != fold])
            scaler = StandardScaler().fit(matrix[train])
            train_x, test_x = scaler.transform(matrix[train]), scaler.transform(matrix[test])
            beta, theta = fit_weighted_ordinal_logistic(train_x, y[train])
            test_probability = probabilities(test_x, beta, theta)
            probability[test] = test_probability
            pred[test] = np.argmax(test_probability, axis=1) + 1
            score[test] = test_x @ beta
            folds_detail[str(fold)] = {"train_class_counts": {str(k): int(v) for k,v in sorted(Counter(y[train].tolist()).items())}, "inverse_frequency_weights": {str(k): len(train)/(5*v) for k,v in sorted(Counter(y[train].tolist()).items())}, "theta": theta.tolist()}
        scored = [{**row, "score": float(score[index]), "predicted_star": int(pred[index]), **{f"probability_star_{star}": float(probability[index, star-1]) for star in range(1,6)}} for index,row in enumerate(rows)]
        metric = evaluate(y, pred)
        outputs[name] = {"features": list(FEATURES_A) if name == "model_a_explicit" else ["effective_energy"], "metrics": metric, "per_true_star": per_star(y, pred), "predicted_distribution": distribution(pred), "pairwise_oof_within_fold": pairwise(scored, "score"), "fold_details": folds_detail}
        fields = ["ContentID", "artist", "title", "fold", "global_star", "score", "predicted_star", *[f"probability_star_{star}" for star in range(1,6)]]
        write_csv(OUT / f"{name}_oof.csv", [{field: row[field] for field in fields} for row in scored], fields)
    result = {"configuration": {"target": "frozen global_star 1..5 only", "model": "weighted proportional-odds ordinal logistic regression", "class_imbalance": "inverse train-class frequency sample weights", "folds": "reused exact global_rating_model_v1 folds", "seed": SEED, "no_hyperparameter_search": True}, "true_distribution": distribution(y), "models": outputs}
    write_json(OUT / "metrics.json", result)
    table = []
    for name, item in outputs.items():
        m=item["metrics"]; table.append({"model":name, "qwk":m["quadratic_weighted_kappa"], "mae":m["mae"], "spearman":m["spearman_rho"], "exact_percent":m["exact_percent"], "within_1_percent":m["within_1_percent"], "within_2_percent":m["within_2_percent"], "rmse":m["rmse"], "errors_3_or_more_percent":m["errors_3_or_more_percent"], "star_1_recall":item["per_true_star"]["1"]["recall"], "star_5_recall":item["per_true_star"]["5"]["recall"]})
    write_csv(OUT / "summary.csv", table, list(table[0]))
    print(json.dumps({"summary":table,"models":outputs},indent=2))


if __name__ == "__main__":
    main()
