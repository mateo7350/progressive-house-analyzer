"""Final fixed-feature ablation for the global ★1–★5 target.

Reuses the exact dataset, fold assignments, ranking procedure and train-only
ordinal calibration from global_rating_model_v1. No audio/DSP/Rekordbox work.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from run_global_rating_model_v1 import (
    C, EXPLICIT_FEATURES, FEATURES_PATH, MERT_MANIFEST, OUT, ROOT,
    build_pair_vectors, evaluate, fit_ordinal_thresholds, global_star,
    pairwise, read_csv, score_to_stars, write_csv, write_json,
)


def main() -> None:
    source = read_csv(FEATURES_PATH)
    fold_rows = {str(row["ContentID"]): int(row["fold"]) for row in read_csv(OUT / "02_cv_assignments.csv")}
    manifest = {str(row["ContentID"]): row for row in read_csv(MERT_MANIFEST)}
    rows = []
    for row in source:
        content_id = str(row["ContentID"])
        embedding = np.load(manifest[content_id]["cache_embedding"], allow_pickle=False)
        rows.append({
            "ContentID": content_id, "artist": row["artist"], "title": row["title"],
            "fold": fold_rows[content_id], "legacy_global_level": int(row["ordinal_level"]),
            "global_star": global_star(int(row["ordinal_level"])),
            **{feature: float(row[feature]) for feature in EXPLICIT_FEATURES},
            "mert": embedding.astype(float),
        })
    if len(rows) != 210 or len({row["ContentID"] for row in rows}) != 210:
        raise RuntimeError("expected exactly 210 unique tracks")
    y_level = np.array([row["legacy_global_level"] for row in rows], dtype=int)
    y_star = np.array([row["global_star"] for row in rows], dtype=int)
    feature_matrices = {
        "dj_tagger_only": np.array([[row["effective_energy"]] for row in rows]),
        "essentia_only": np.array([[row["arousal"], row["danceability"], row["engagement"]] for row in rows]),
        "mert_only": np.stack([row["mert"] for row in rows]),
        "dj_tagger_plus_essentia": np.array([[row[name] for name in EXPLICIT_FEATURES] for row in rows]),
    }
    model_features = {
        "dj_tagger_only": ["effective_energy"],
        "essentia_only": ["arousal", "danceability", "engagement"],
        "mert_only": ["MERT-v1-95M cached 768-D embedding"],
        "dj_tagger_plus_essentia": list(EXPLICIT_FEATURES),
    }
    all_results, oof_by_model = {}, {}
    for name, matrix in feature_matrices.items():
        scores = np.empty(len(rows), dtype=float); predictions = np.empty(len(rows), dtype=int)
        fold_thresholds = {}
        for fold in range(1, 6):
            test = np.array([index for index, row in enumerate(rows) if row["fold"] == fold])
            train = np.array([index for index, row in enumerate(rows) if row["fold"] != fold])
            scaler = StandardScaler().fit(matrix[train])
            train_x, test_x = scaler.transform(matrix[train]), scaler.transform(matrix[test])
            # The DJ Tagger-only baseline remains its upstream continuous
            # effective_energy score; the other configurations learn the
            # preregistered pairwise ordinal ranker.
            if name == "dj_tagger_only":
                train_scores, test_scores = train_x.ravel(), test_x.ravel()
            else:
                pair_x, pair_y = build_pair_vectors(train_x, y_level[train])
                ranker = LogisticRegression(C=C, penalty="l2", fit_intercept=False, solver="lbfgs", max_iter=10000, random_state=20260915)
                ranker.fit(pair_x, pair_y)
                train_scores, test_scores = train_x @ ranker.coef_[0], test_x @ ranker.coef_[0]
            thresholds = fit_ordinal_thresholds(train_scores, y_star[train])
            scores[test] = test_scores; predictions[test] = score_to_stars(test_scores, thresholds)
            fold_thresholds[str(fold)] = thresholds.tolist()
        scored_rows = [{**row, "score": float(scores[index]), "predicted_star": int(predictions[index])} for index, row in enumerate(rows)]
        metrics = evaluate(y_star, predictions)
        all_results[name] = {"features": model_features[name], "metrics": metrics, "pairwise": pairwise(scored_rows, "score"), "fold_thresholds": fold_thresholds}
        oof_by_model[name] = scored_rows
        fields = ["ContentID", "artist", "title", "fold", "legacy_global_level", "global_star", "score", "predicted_star"]
        write_csv(OUT / f"final_ablation_{name}_oof.csv", [{field: row[field] for field in fields} for row in scored_rows], fields)
    table = []
    for name, result in all_results.items():
        metric = result["metrics"]
        table.append({
            "model": name, "exact_percent": metric["exact_percent"], "within_1_percent": metric["within_1_percent"],
            "within_2_percent": metric["within_2_percent"], "mae": metric["mae"], "rmse": metric["rmse"],
            "quadratic_weighted_kappa": metric["quadratic_weighted_kappa"], "spearman_rho": metric["spearman_rho"],
            "errors_3_or_more_percent": metric["errors_3_or_more_percent"], "pairwise_concordance": result["pairwise"]["overall"]["concordance"],
        })
    write_csv(OUT / "final_ablation_summary.csv", table, list(table[0]))
    write_json(OUT / "final_ablation_metrics.json", {"same_folds": "02_cv_assignments.csv", "same_train_only_ordinal_calibration": True, "models": all_results})
    print(json.dumps(table, indent=2))


if __name__ == "__main__":
    main()
