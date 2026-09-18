"""Leakage-safe global ★1–★5 rating evaluation using cached upstream features.

This is a single, preregistered evaluation. It does not read/write Rekordbox,
derive new audio features, or tune the model configuration after seeing OOF data.
"""
from __future__ import annotations

import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from scipy.stats import spearmanr
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import cohen_kappa_score
from sklearn.model_selection import StratifiedKFold
from sklearn.preprocessing import StandardScaler


ROOT = Path(__file__).resolve().parents[2]
FEATURES_PATH = ROOT / "output" / "peak_appropriateness_explicit_features_v1" / "01_features.csv"
MERT_MANIFEST = ROOT / "output" / "peak_rating_reopen_model_v1" / "02_embeddings_manifest.csv"
OUT = ROOT / "output" / "global_rating_model_v1"
SEED = 20260915
FOLDS = 5
C = 1.0
EXPLICIT_FEATURES = ("effective_energy", "arousal", "danceability", "engagement")


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader(); writer.writerows(rows)


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def global_star(level: int) -> int:
    return (level - 1) // 3 + 1


def build_pair_vectors(x: np.ndarray, levels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    pairs, target = [], []
    for left in range(len(levels)):
        for right in range(left + 1, len(levels)):
            if levels[left] == levels[right]:
                continue
            delta = x[left] - x[right]
            higher_left = int(levels[left] > levels[right])
            pairs.extend((delta, -delta))
            target.extend((higher_left, 1 - higher_left))
    return np.asarray(pairs, dtype=float), np.asarray(target, dtype=int)


def fit_ordinal_thresholds(scores: np.ndarray, stars: np.ndarray) -> np.ndarray:
    """Train-only proportional-odds calibration and four monotonic cutpoints.

    P(Y <= k | score) = sigmoid(theta_k - beta*score), k=1..4.
    exp-increments make theta strictly monotonic.  The 0.5 cumulative
    boundaries theta_k / beta give the required deterministic score thresholds.
    """
    centered = (scores - scores.mean()) / (scores.std() if scores.std() else 1.0)

    def unpack(params: np.ndarray) -> tuple[float, np.ndarray]:
        beta = math.exp(params[0])
        theta = np.empty(4)
        theta[0] = params[1]
        theta[1:] = theta[0] + np.cumsum(np.exp(params[2:]))
        return beta, theta

    def objective(params: np.ndarray) -> float:
        beta, theta = unpack(params)
        cumulative = expit(theta[None, :] - beta * centered[:, None])
        probabilities = np.empty((len(stars), 5))
        probabilities[:, 0] = cumulative[:, 0]
        probabilities[:, 1:4] = cumulative[:, 1:] - cumulative[:, :-1]
        probabilities[:, 4] = 1.0 - cumulative[:, 3]
        p = np.clip(probabilities[np.arange(len(stars)), stars - 1], 1e-12, 1.0)
        return float(-np.log(p).sum())

    # Fixed deterministic initialization. This is likelihood fitting, not a
    # performance-tuned search.
    result = minimize(objective, np.array([0.0, -1.5, 0.7, 0.7, 0.7,]), method="L-BFGS-B")
    if not result.success:
        raise RuntimeError(f"ordinal_calibration_failed: {result.message}")
    beta, theta = unpack(result.x)
    thresholds_centered = theta / beta
    return thresholds_centered * (scores.std() if scores.std() else 1.0) + scores.mean()


def score_to_stars(scores: np.ndarray, thresholds: np.ndarray) -> np.ndarray:
    return np.searchsorted(thresholds, scores, side="right") + 1


def evaluate(y: np.ndarray, pred: np.ndarray) -> dict:
    errors = np.abs(y - pred)
    signed = pred - y
    rho, p = spearmanr(y, pred)
    matrix = [[int(np.sum((y == human) & (pred == expected))) for expected in range(1, 6)] for human in range(1, 6)]
    return {
        "n": int(len(y)),
        "exact_percent": 100 * float(np.mean(errors == 0)),
        "within_1_percent": 100 * float(np.mean(errors <= 1)),
        "within_2_percent": 100 * float(np.mean(errors <= 2)),
        "mae": float(np.mean(errors)),
        "rmse": float(np.sqrt(np.mean(errors ** 2))),
        "quadratic_weighted_kappa": float(cohen_kappa_score(y, pred, labels=[1,2,3,4,5], weights="quadratic")),
        "spearman_rho": float(rho), "spearman_p_value": float(p),
        "mean_signed_error_predicted_minus_human": float(np.mean(signed)),
        "errors_3_or_more_count": int(np.sum(errors >= 3)),
        "errors_3_or_more_percent": 100 * float(np.mean(errors >= 3)),
        "error_distribution": {str(value): {"count": int(np.sum(errors == value)), "percent": 100 * float(np.mean(errors == value))} for value in range(5)},
        "confusion_rows_human_columns_predicted": matrix,
    }


def pairwise(rows: list[dict], score_key: str) -> dict:
    buckets = {"overall": [], "gap_1": [], "gap_2": [], "gap_3": [], "gap_4": []}
    for left_pos, left in enumerate(rows):
        for right in rows[left_pos + 1:]:
            # Fold-safe continuous scores are comparable only within the same
            # held-out fold, where one train-fitted ranker produced both.
            if left["fold"] != right["fold"] or left["global_star"] == right["global_star"]:
                continue
            gap = abs(left["global_star"] - right["global_star"])
            outcome = 0.5 if left[score_key] == right[score_key] else float((left[score_key] > right[score_key]) == (left["global_star"] > right["global_star"]))
            buckets["overall"].append(outcome); buckets[f"gap_{gap}"].append(outcome)
    return {name: {"pairs": len(values), "concordance": float(np.mean(values)) if values else None} for name, values in buckets.items()}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    source = read_csv(FEATURES_PATH)
    manifest = {str(row["ContentID"]): row for row in read_csv(MERT_MANIFEST)}
    rows = []
    for row in source:
        content_id = str(row["ContentID"])
        if content_id not in manifest:
            raise RuntimeError(f"missing_mert_manifest_for_{content_id}")
        level = int(row["ordinal_level"])
        vector = np.load(manifest[content_id]["cache_embedding"], allow_pickle=False)
        if vector.shape != (768,) or not np.isfinite(vector).all():
            raise RuntimeError(f"invalid_mert_embedding_{content_id}")
        rows.append({
            "ContentID": content_id, "artist": row["artist"], "title": row["title"],
            "legacy_global_level": level, "global_star": global_star(level),
            **{name: float(row[name]) for name in EXPLICIT_FEATURES}, "mert": vector.astype(float),
        })
    if len(rows) != 210 or len({row["ContentID"] for row in rows}) != 210:
        raise RuntimeError(f"expected 210 unique tracks, got {len(rows)}")

    y_level = np.array([row["legacy_global_level"] for row in rows], dtype=int)
    y_star = np.array([row["global_star"] for row in rows], dtype=int)
    x_a = np.array([[row[name] for name in EXPLICIT_FEATURES] for row in rows], dtype=float)
    x_b = np.column_stack((x_a, np.stack([row["mert"] for row in rows])))
    x_energy = x_a[:, :1]
    splitter = StratifiedKFold(n_splits=FOLDS, shuffle=True, random_state=SEED)
    folds = np.empty(len(rows), dtype=int)
    scores_a, scores_b, scores_energy = (np.empty(len(rows), dtype=float) for _ in range(3))
    predictions_a, predictions_b, predictions_energy, predictions_majority = (np.empty(len(rows), dtype=int) for _ in range(4))
    fold_rows = []

    for fold, (train, test) in enumerate(splitter.split(x_a, y_star), start=1):
        folds[test] = fold
        train_star = y_star[train]
        majority = Counter(train_star).most_common(1)[0][0]
        settings = [("model_a", x_a, scores_a, predictions_a), ("model_b", x_b, scores_b, predictions_b)]
        thresholds_for_fold = {}
        for name, x, scores, predictions in settings:
            scaler = StandardScaler().fit(x[train])
            train_x = scaler.transform(x[train]); test_x = scaler.transform(x[test])
            pair_x, pair_y = build_pair_vectors(train_x, y_level[train])
            ranker = LogisticRegression(C=C, penalty="l2", fit_intercept=False, solver="lbfgs", max_iter=10000, random_state=SEED)
            ranker.fit(pair_x, pair_y)
            train_scores = train_x @ ranker.coef_[0]
            test_scores = test_x @ ranker.coef_[0]
            thresholds = fit_ordinal_thresholds(train_scores, train_star)
            scores[test] = test_scores; predictions[test] = score_to_stars(test_scores, thresholds)
            thresholds_for_fold[name] = thresholds.tolist()
        scaler = StandardScaler().fit(x_energy[train])
        train_scores = scaler.transform(x_energy[train]).ravel(); test_scores = scaler.transform(x_energy[test]).ravel()
        thresholds = fit_ordinal_thresholds(train_scores, train_star)
        scores_energy[test] = test_scores; predictions_energy[test] = score_to_stars(test_scores, thresholds)
        predictions_majority[test] = majority
        fold_rows.append({"fold": fold, "train_tracks": len(train), "test_tracks": len(test), "ordinal_thresholds": {**thresholds_for_fold, "effective_energy": thresholds.tolist()}, "majority_star": int(majority)})

    for idx, row in enumerate(rows):
        row["fold"] = int(folds[idx]); row["model_a_score"] = float(scores_a[idx]); row["model_a_predicted_star"] = int(predictions_a[idx]); row["model_b_score"] = float(scores_b[idx]); row["model_b_predicted_star"] = int(predictions_b[idx]); row["effective_energy_score"] = float(scores_energy[idx]); row["effective_energy_predicted_star"] = int(predictions_energy[idx]); row["majority_predicted_star"] = int(predictions_majority[idx])

    fields = ["ContentID", "artist", "title", "fold", "legacy_global_level", "global_star", *EXPLICIT_FEATURES]
    write_csv(OUT / "01_dataset.csv", [{key: row[key] for key in fields if key != "fold"} for row in rows], [key for key in fields if key != "fold"])
    write_csv(OUT / "02_cv_assignments.csv", [{"ContentID": row["ContentID"], "fold": row["fold"], "global_star": row["global_star"], "legacy_global_level": row["legacy_global_level"]} for row in rows], ["ContentID", "fold", "global_star", "legacy_global_level"])
    base_fields = ["ContentID", "artist", "title", "fold", "legacy_global_level", "global_star"]
    write_csv(OUT / "03_model_a_oof.csv", [{**{key: row[key] for key in base_fields}, "score": row["model_a_score"], "predicted_star": row["model_a_predicted_star"]} for row in rows], base_fields + ["score", "predicted_star"])
    write_csv(OUT / "04_model_b_oof.csv", [{**{key: row[key] for key in base_fields}, "score": row["model_b_score"], "predicted_star": row["model_b_predicted_star"]} for row in rows], base_fields + ["score", "predicted_star"])
    write_csv(OUT / "05_effective_energy_baseline_oof.csv", [{**{key: row[key] for key in base_fields}, "score": row["effective_energy_score"], "predicted_star": row["effective_energy_predicted_star"], "majority_predicted_star": row["majority_predicted_star"]} for row in rows], base_fields + ["score", "predicted_star", "majority_predicted_star"])

    result = {
        "configuration": {"folds": FOLDS, "seed": SEED, "pairwise_ranker": "LogisticRegression L2 C=1.0, no intercept", "ordinal_calibration": "train-only proportional-odds cumulative logistic thresholds"},
        "target": {"legacy_global_level_to_global_star": {"1-3": 1, "4-6": 2, "7-9": 3, "10-12": 4, "13-15": 5}, "star_distribution": {str(k): int(v) for k, v in sorted(Counter(y_star).items())}},
        "effective_energy_baseline": evaluate(y_star, predictions_energy),
        "majority_baseline": evaluate(y_star, predictions_majority),
        "model_a_explicit": evaluate(y_star, predictions_a),
        "model_b_explicit_plus_mert": evaluate(y_star, predictions_b),
        "fold_calibration": fold_rows,
    }
    write_json(OUT / "06_star_metrics.json", result)
    distribution_rows = []
    for name, prediction in [("effective_energy_baseline", predictions_energy), ("model_a_explicit", predictions_a), ("model_b_explicit_plus_mert", predictions_b)]:
        errors = np.abs(y_star - prediction)
        for value in range(5): distribution_rows.append({"model": name, "absolute_error": value, "count": int(np.sum(errors == value)), "percent": 100 * float(np.mean(errors == value))})
    write_csv(OUT / "07_error_distribution.csv", distribution_rows, ["model", "absolute_error", "count", "percent"])
    matrices = {name: evaluate(y_star, prediction)["confusion_rows_human_columns_predicted"] for name, prediction in [("effective_energy_baseline", predictions_energy), ("majority_baseline", predictions_majority), ("model_a_explicit", predictions_a), ("model_b_explicit_plus_mert", predictions_b)]}
    write_json(OUT / "08_confusion_matrices.json", {"rows": "human global star 1..5", "columns": "predicted global star 1..5", "matrices": matrices})
    pair_metrics = {"model_a_explicit": pairwise(rows, "model_a_score"), "model_b_explicit_plus_mert": pairwise(rows, "model_b_score"), "effective_energy_baseline": pairwise(rows, "effective_energy_score")}
    write_json(OUT / "09_pairwise_metrics.json", pair_metrics)
    diagnostic = []
    for left_pos, left in enumerate(rows):
        for right in rows[left_pos + 1:]:
            if left["fold"] != right["fold"] or left["global_star"] == right["global_star"]:
                continue
            energy_delta = left["effective_energy"] - right["effective_energy"]
            human_delta = left["global_star"] - right["global_star"]
            if energy_delta and np.sign(energy_delta) != np.sign(human_delta):
                diagnostic.append((left, right))
    def diagnostic_accuracy(score_key: str) -> float | None:
        values = [0.5 if a[score_key] == b[score_key] else float((a[score_key] > b[score_key]) == (a["global_star"] > b["global_star"])) for a,b in diagnostic]
        return float(np.mean(values)) if values else None
    diagnostic_result = {"oof_pairs": len(diagnostic), "model_a_explicit_accuracy": diagnostic_accuracy("model_a_score"), "model_b_explicit_plus_mert_accuracy": diagnostic_accuracy("model_b_score")}
    write_json(OUT / "10_diagnostic_disagreement.json", diagnostic_result)
    best = "model_a_explicit" if result["model_a_explicit"]["mae"] <= result["model_b_explicit_plus_mert"]["mae"] else "model_b_explicit_plus_mert"
    best_metrics = result[best]
    baseline = result["effective_energy_baseline"]
    strong = best_metrics["within_1_percent"] >= 85 and best_metrics["mae"] <= .75 and best_metrics["quadratic_weighted_kappa"] >= .65 and best_metrics["errors_3_or_more_percent"] <= 2 and best_metrics["mae"] < baseline["mae"] and best_metrics["quadratic_weighted_kappa"] > baseline["quadratic_weighted_kappa"]
    useful = best_metrics["within_1_percent"] >= 75 and best_metrics["mae"] <= 1 and best_metrics["quadratic_weighted_kappa"] >= .5
    summary = {"best_model": best, "verdict": "A. STRONG / AUTOMATION CANDIDATE" if strong else "B. USEFUL ASSISTANT" if useful else "C. FAIL", "best_model_metrics": best_metrics, "effective_energy_baseline": baseline, "pairwise": pair_metrics, "diagnostic_intensity_disagreement": diagnostic_result, "no_rekordbox_access": True, "no_new_features": True}
    write_json(OUT / "11_model_summary.json", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
