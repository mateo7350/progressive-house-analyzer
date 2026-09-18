"""Evaluate the pre-registered explicit-feature Peak Appropriateness experiment.

No feature is tuned or engineered here. The only learned model is the stated
L2 pairwise logistic ranker over four upstream scores, evaluated with folds
that keep every derived pair entirely inside either train or test.
"""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold
from sklearn.preprocessing import StandardScaler


ROOT = Path(__file__).resolve().parents[2]
BENCHMARK = ROOT / "output" / "external_energy_benchmark_v1" / "dj_tagger_per_track_outputs.csv"
OUT = ROOT / "output" / "peak_appropriateness_explicit_features_v1"
ENGAGEMENT_RAW = OUT / "engagement_raw_results.jsonl"

FEATURES = ("effective_energy", "arousal", "danceability", "engagement")
FOLD_SEED = 20260915
BOOTSTRAP_SEED = 20260915
BOOTSTRAP_SAMPLES = 5000
GAP_BUCKETS = (("gap_1", 1, 1), ("gap_2_3", 2, 3), ("gap_4_6", 4, 6), ("gap_7_plus", 7, 99))
FUNCTION_ORDER = {"Warm": 0, "Groove": 1, "Peak": 2}


def write_csv(path: Path, rows: Iterable[dict[str, Any]], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def bootstrap_ci(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"samples": 0, "point": None, "ci_95": [None, None], "bootstrap_samples": BOOTSTRAP_SAMPLES}
    data = np.asarray(values, dtype=float)
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    # Pair outcomes are reported descriptively; this resamples their observed
    # concordance values without changing a model or selecting parameters.
    means = np.empty(BOOTSTRAP_SAMPLES, dtype=float)
    for index in range(BOOTSTRAP_SAMPLES):
        means[index] = float(rng.choice(data, size=len(data), replace=True).mean())
    return {
        "samples": int(len(data)),
        "point": float(data.mean()),
        "ci_95": [float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))],
        "bootstrap_samples": BOOTSTRAP_SAMPLES,
    }


def pair_value(score_a: float, score_b: float, label_a: int, label_b: int) -> float:
    if score_a == score_b:
        return 0.5
    return float((score_a > score_b) == (label_a > label_b))


def metrics_for_pairs(rows: list[dict[str, Any]], score_key: str) -> dict[str, Any]:
    groups: dict[str, list[float]] = {"global": []}
    groups.update({name: [] for name, _, _ in GAP_BUCKETS})
    groups.update({"Warm_vs_Groove": [], "Groove_vs_Peak": [], "Warm_vs_Peak": []})
    for left_index, left in enumerate(rows):
        for right in rows[left_index + 1:]:
            if left["ordinal_level"] == right["ordinal_level"]:
                continue
            value = pair_value(float(left[score_key]), float(right[score_key]), left["ordinal_level"], right["ordinal_level"])
            groups["global"].append(value)
            gap = abs(left["ordinal_level"] - right["ordinal_level"])
            for name, low, high in GAP_BUCKETS:
                if low <= gap <= high:
                    groups[name].append(value)
                    break
            left_function, right_function = left["function_tag"], right["function_tag"]
            if left_function != right_function:
                names = tuple(sorted((left_function, right_function), key=FUNCTION_ORDER.get))
                category_key = {
                    ("Warm", "Groove"): "Warm_vs_Groove",
                    ("Groove", "Peak"): "Groove_vs_Peak",
                    ("Warm", "Peak"): "Warm_vs_Peak",
                }[names]
                groups[category_key].append(value)
    return {name: bootstrap_ci(values) for name, values in groups.items()}


def load_engagement() -> dict[str, float]:
    outputs: dict[str, float] = {}
    for line in ENGAGEMENT_RAW.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row.get("status") == "OK" and row.get("engagement") is not None:
            outputs[str(row["ContentID"])] = float(row["engagement"])
    return outputs


def fold_pair_rows(rows: list[dict[str, Any]], score_key: str) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    by_fold: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_fold[int(row["fold"])].append(row)
    for fold, subset in sorted(by_fold.items()):
        for left_index, left in enumerate(subset):
            for right in subset[left_index + 1:]:
                if left["ordinal_level"] == right["ordinal_level"]:
                    continue
                results.append({
                    "fold": fold,
                    "ContentID_A": left["ContentID"], "ContentID_B": right["ContentID"],
                    "ordinal_A": left["ordinal_level"], "ordinal_B": right["ordinal_level"],
                    "function_A": left["function_tag"], "function_B": right["function_tag"],
                    "score_A": float(left[score_key]), "score_B": float(right[score_key]),
                    "gap": abs(left["ordinal_level"] - right["ordinal_level"]),
                    "value": pair_value(float(left[score_key]), float(right[score_key]), left["ordinal_level"], right["ordinal_level"]),
                })
    return results


def metrics_from_pair_rows(pairs: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[str, list[float]] = {"global": []}
    groups.update({name: [] for name, _, _ in GAP_BUCKETS})
    groups.update({"Warm_vs_Groove": [], "Groove_vs_Peak": [], "Warm_vs_Peak": []})
    for pair in pairs:
        value = pair["value"]
        groups["global"].append(value)
        for name, low, high in GAP_BUCKETS:
            if low <= pair["gap"] <= high:
                groups[name].append(value)
                break
        if pair["function_A"] != pair["function_B"]:
            names = tuple(sorted((pair["function_A"], pair["function_B"]), key=FUNCTION_ORDER.get))
            groups[{("Warm", "Groove"): "Warm_vs_Groove", ("Groove", "Peak"): "Groove_vs_Peak", ("Warm", "Peak"): "Warm_vs_Peak"}[names]].append(value)
    return {name: bootstrap_ci(values) for name, values in groups.items()}


def main() -> None:
    if not ENGAGEMENT_RAW.exists():
        raise RuntimeError("engagement results are absent")
    OUT.mkdir(parents=True, exist_ok=True)
    engagement = load_engagement()
    with BENCHMARK.open("r", encoding="utf-8", newline="") as fh:
        raw = [row for row in csv.DictReader(fh) if row.get("status") == "OK"]
    rows: list[dict[str, Any]] = []
    for source in raw:
        content_id = source["ContentID"]
        if content_id not in engagement:
            continue
        rows.append({
            "ContentID": content_id,
            "artist": source["artist"], "title": source["title"],
            "function_tag": source["function_tag"], "rating_stars": int(source["rating_stars"]),
            "ordinal_level": int(source["ordinal_level"]),
            "effective_energy": float(source["effective_energy"]),
            "arousal": float(source["arousal"]), "danceability": float(source["danceability"]),
            "engagement": engagement[content_id],
        })
    if len(rows) != 210:
        raise RuntimeError(f"expected 210 complete feature rows, found {len(rows)}")
    if Counter(row["function_tag"] for row in rows) != Counter({"Warm": 40, "Groove": 131, "Peak": 39}):
        raise RuntimeError("unexpected function distribution")

    write_csv(OUT / "01_features.csv", rows, list(rows[0]))
    single = {feature: metrics_for_pairs(rows, feature) for feature in FEATURES}
    (OUT / "02_single_feature_metrics.json").write_text(json.dumps(single, indent=2) + "\n", encoding="utf-8")

    # The diagnostic condition is fully defined by existing energy and human
    # order. It does not select or alter the feature/model configuration.
    diagnostic_pairs: list[dict[str, Any]] = []
    for left_index, left in enumerate(rows):
        for right in rows[left_index + 1:]:
            energy_delta = left["effective_energy"] - right["effective_energy"]
            human_delta = left["ordinal_level"] - right["ordinal_level"]
            if energy_delta == 0 or human_delta == 0 or np.sign(energy_delta) == np.sign(human_delta):
                continue
            diagnostic_pairs.append({
                "ContentID_A": left["ContentID"], "artist_A": left["artist"], "title_A": left["title"],
                "function_A": left["function_tag"], "ordinal_A": left["ordinal_level"], "effective_energy_A": left["effective_energy"],
                "ContentID_B": right["ContentID"], "artist_B": right["artist"], "title_B": right["title"],
                "function_B": right["function_tag"], "ordinal_B": right["ordinal_level"], "effective_energy_B": right["effective_energy"],
                "human_gap": abs(human_delta), "energy_delta": energy_delta,
                "function_pair": "__".join(sorted((left["function_tag"], right["function_tag"]), key=FUNCTION_ORDER.get)),
            })
    diagnostic_fields = list(diagnostic_pairs[0]) if diagnostic_pairs else ["ContentID_A", "ContentID_B"]
    write_csv(OUT / "03_diagnostic_intensity_disagreement_pairs.csv", diagnostic_pairs, diagnostic_fields)

    labels = np.array([row["function_tag"] for row in rows])
    matrix = np.array([[row[feature] for feature in FEATURES] for row in rows], dtype=float)
    splitter = StratifiedKFold(n_splits=5, shuffle=True, random_state=FOLD_SEED)
    folds = np.empty(len(rows), dtype=int)
    oof_scores = np.empty(len(rows), dtype=float)
    coefficients: list[list[float]] = []
    for fold, (train_index, test_index) in enumerate(splitter.split(matrix, labels), start=1):
        folds[test_index] = fold
        scaler = StandardScaler().fit(matrix[train_index])
        x_train = scaler.transform(matrix[train_index])
        y_train = np.array([rows[index]["ordinal_level"] for index in train_index])
        pair_x, pair_y = [], []
        for offset, left_index in enumerate(range(len(train_index))):
            for right_index in range(left_index + 1, len(train_index)):
                label_delta = y_train[left_index] - y_train[right_index]
                if label_delta == 0:
                    continue
                delta = x_train[left_index] - x_train[right_index]
                pair_x.extend((delta, -delta))
                pair_y.extend((int(label_delta > 0), int(label_delta < 0)))
        ranker = LogisticRegression(C=1.0, penalty="l2", fit_intercept=False, solver="lbfgs", max_iter=10000, random_state=FOLD_SEED)
        ranker.fit(np.asarray(pair_x), np.asarray(pair_y))
        coefficients.append(ranker.coef_[0].tolist())
        oof_scores[test_index] = scaler.transform(matrix[test_index]) @ ranker.coef_[0]

    for index, row in enumerate(rows):
        row["fold"] = int(folds[index])
        row["oof_rank_score"] = float(oof_scores[index])
    write_csv(OUT / "04_cv_assignments.csv", [{"ContentID": row["ContentID"], "fold": row["fold"], "function_tag": row["function_tag"], "ordinal_level": row["ordinal_level"]} for row in rows], ["ContentID", "fold", "function_tag", "ordinal_level"])
    write_csv(OUT / "05_oof_predictions.csv", rows, list(rows[0]))

    ranker_pairs = fold_pair_rows(rows, "oof_rank_score")
    energy_oof_pairs = fold_pair_rows(rows, "effective_energy")
    multivariate_metrics = metrics_from_pair_rows(ranker_pairs)
    effective_energy_oof_metrics = metrics_from_pair_rows(energy_oof_pairs)
    (OUT / "06_pairwise_metrics.json").write_text(json.dumps({
        "multivariate_ranker": multivariate_metrics,
        "effective_energy_same_oof_pairs": effective_energy_oof_metrics,
        "model": {"type": "LogisticRegression", "penalty": "l2", "C": 1.0, "fit_intercept": False, "scaler": "StandardScaler", "folds": 5, "seed": FOLD_SEED, "features": list(FEATURES), "fold_coefficients": coefficients},
    }, indent=2) + "\n", encoding="utf-8")

    pair_lookup = {tuple(sorted((pair["ContentID_A"], pair["ContentID_B"]))): pair for pair in ranker_pairs}
    diag_evaluable = []
    for pair in diagnostic_pairs:
        found = pair_lookup.get(tuple(sorted((pair["ContentID_A"], pair["ContentID_B"]))))
        if found is not None:
            diag_evaluable.append(found["value"])
    diagnostic_summary = {
        "all_disagreement_pairs": len(diagnostic_pairs),
        "oof_evaluable_pairs": len(diag_evaluable),
        "ranker_oof_accuracy": bootstrap_ci(diag_evaluable),
        "effective_energy_accuracy_by_construction": 0.0,
        "human_gap_distribution": dict(sorted(Counter(pair["human_gap"] for pair in diagnostic_pairs).items())),
        "function_pair_distribution": dict(sorted(Counter(pair["function_pair"] for pair in diagnostic_pairs).items())),
    }
    (OUT / "07_diagnostic_metrics.json").write_text(json.dumps(diagnostic_summary, indent=2) + "\n", encoding="utf-8")

    global_oof = multivariate_metrics["global"]
    effective_oof = effective_energy_oof_metrics["global"]
    diagnostic_accuracy = diagnostic_summary["ranker_oof_accuracy"]["point"]
    if global_oof["point"] >= 0.65 and global_oof["point"] - effective_oof["point"] >= 0.04 and diagnostic_accuracy >= 0.60:
        verdict = "PROMISING"
    elif global_oof["point"] >= 0.60 or (global_oof["point"] > effective_oof["point"] and diagnostic_accuracy > 0.50):
        verdict = "WEAK / AUXILIARY"
    else:
        verdict = "FAIL"
    summary = {
        "dataset": {"tracks": len(rows), "functions": dict(Counter(row["function_tag"] for row in rows)), "ordinal_levels": "Warm 1-5 < Groove 1-5 < Peak 1-5"},
        "feature_availability": {feature: len(rows) for feature in FEATURES},
        "single_feature_metrics": single,
        "multivariate": multivariate_metrics,
        "effective_energy_same_oof_pairs": effective_energy_oof_metrics,
        "diagnostic_intensity_disagreement": diagnostic_summary,
        "comparison": {"mert_pairwise_oof_from_prior_experiment": 0.543, "effective_energy_same_oof_global": effective_oof["point"], "multivariate_global_oof": global_oof["point"]},
        "pre_registered_verdict": verdict,
        "provenance": {
            "effective_energy": "existing DJ Tagger upstream effective_energy(arc_level, sub_bass, drop_db)",
            "arousal": "existing DJ Tagger official Essentia emomusic-msd-musicnn-2 output, normalized upstream to 0-1",
            "danceability": "existing DJ Tagger official Essentia danceability-discogs-effnet-1 output",
            "engagement": "official Essentia engagement_regression-discogs-effnet-1 output mean over EffNet frames",
        },
    }
    (OUT / "08_experiment_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"tracks": len(rows), "global_oof": global_oof["point"], "verdict": verdict, "diagnostic_pairs": len(diag_evaluable)}))


if __name__ == "__main__":
    main()
