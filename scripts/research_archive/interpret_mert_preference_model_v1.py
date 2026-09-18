"""Audit-only algebraic interpretation of the frozen MERT preference model.

This refits the already specified final classifier on the 13 historical
directional labels.  It never writes model state, changes PCA/MERT, or uses
the six prospective labels for fitting.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr
from sklearn.linear_model import LogisticRegression


ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "output" / "peak_appropriateness_mert_poc_v1"
ACTIVE = ROOT / "output" / "peak_appropriateness_active_labels_v1"
OUT = BASE / "model_interpretation_v1"
FEATURES = ROOT / "output" / "track_energy_poc_v1" / "playlist_rating_validation_20260913" / "track_features.csv"
TRACK_VALUES = ROOT / "output" / "peak_appropriateness_poc_v1" / "track_candidate_values.csv"


def read_csv(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows, fields=None):
    if fields is None:
        fields = list(rows[0]) if rows else []
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def display(row):
    artist, title = row.get("artist", ""), row.get("title", "")
    return f"{artist} — {title}".strip(" —")


def parse_bool(value: str) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    config = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
    coords = read_csv(BASE / "track_pca_coordinates.csv")
    by_id = {row["content_id"]: row for row in coords}
    z = {key: np.asarray([float(row[f"zPC{k}"]) for k in (1, 2, 3)]) for key, row in by_id.items()}

    historic = read_csv(BASE / "unique_pair_labels.csv")
    train = [row for row in historic if row["relation"] == "DIRECTIONAL"]
    if len(train) != 13:
        raise RuntimeError(f"Expected exactly 13 historical directional labels, got {len(train)}")
    X, y = [], []
    for row in train:
        delta = z[row["track_i_content_id"]] - z[row["track_j_content_id"]]
        target = int(row["target_i_preferred"])
        X.extend((delta, -delta))
        y.extend((target, 1 - target))
    clf = LogisticRegression(
        penalty="l2", C=0.1, fit_intercept=False, solver="lbfgs", max_iter=1000, random_state=0
    ).fit(np.asarray(X), y)
    weights = clf.coef_[0]
    absolute = np.abs(weights)
    total_absolute = float(absolute.sum())
    ranked = sorted(range(3), key=lambda index: (-absolute[index], index))
    coefficient_rows = []
    for index in range(3):
        coefficient_rows.append({
            "component": f"PC{index + 1}", "coefficient": float(weights[index]),
            "sign": "positive" if weights[index] > 0 else "negative" if weights[index] < 0 else "zero",
            "absolute_magnitude": float(absolute[index]),
            "relative_absolute_magnitude": float(absolute[index] / total_absolute) if total_absolute else 0.0,
            "absolute_importance_rank": ranked.index(index) + 1,
        })
    (OUT / "model_coefficients.json").write_text(json.dumps({
        "schema_version": "peak_appropriateness_mert_model_interpretation_v1",
        "model_refit": "same frozen final estimator; refit only on 13 historical directional labels",
        "new_active_labels_used_in_training": False,
        "pca_coordinates_reused": str(BASE / "track_pca_coordinates.csv"),
        "pca_changed": False,
        "mert_changed": False,
        "logistic_regression": config["logistic_regression"],
        "coefficients": coefficient_rows,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    score_rows = []
    for content_id, row in by_id.items():
        score_rows.append({
            "content_id": content_id, "artist": row["artist"], "title": row["title"], "folder_path": row["folder_path"],
            "PC1": float(row["PC1"]), "PC2": float(row["PC2"]), "PC3": float(row["PC3"]),
            "zPC1": float(row["zPC1"]), "zPC2": float(row["zPC2"]), "zPC3": float(row["zPC3"]),
            "linear_peak_score": float(np.dot(weights, z[content_id])),
        })
    score_rows.sort(key=lambda row: (-row["linear_peak_score"], row["content_id"]))
    for rank, row in enumerate(score_rows, 1):
        row["rank_descending"] = rank
    write_csv(OUT / "track_scores.csv", score_rows)

    # Canonical A/B comes exclusively from the frozen active manifest.  Those
    # answers are joined here only as an out-of-sample evaluation column.
    manifest = json.loads((ACTIVE / "session_manifest.json").read_text(encoding="utf-8"))
    responses = json.loads((ACTIVE / "peak_active_labels_v1_responses.json").read_text(encoding="utf-8"))["responses"]
    answer_by_pair = {row["pair_id"]: row for row in responses}
    contribution_rows = []
    for pair in manifest["pairs"]:
        pair_id = pair["pair_id"]
        a, b = pair["original_track_1"]["content_id"], pair["original_track_2"]["content_id"]
        human = answer_by_pair[pair_id]["selected_track_identity"]
        delta = z[a] - z[b]
        contributions = weights * delta
        total = float(contributions.sum())
        predicted = a if total >= 0 else b
        dominant_index = int(np.argmax(np.abs(contributions)))
        contribution_rows.append({
            "pair_id": pair_id, "track_A_content_id": a, "track_A": display(by_id[a]),
            "track_B_content_id": b, "track_B": display(by_id[b]),
            "human_preferred_content_id": human, "human_preferred_track": display(by_id[human]),
            "contribution_PC1": float(contributions[0]), "contribution_PC2": float(contributions[1]),
            "contribution_PC3": float(contributions[2]), "total_decision_value_A_minus_B": total,
            "predicted_preferred_content_id": predicted, "predicted_preferred_track": display(by_id[predicted]),
            "absolute_decision_margin": abs(total), "correct": predicted == human,
            "dominant_absolute_contribution": f"PC{dominant_index + 1}",
            "dominant_contribution_value": float(contributions[dominant_index]),
            "new_label_used_for_training": False,
        })
    write_csv(OUT / "prospective_component_contributions.csv", contribution_rows)

    extreme_rows = []
    for component in (1, 2, 3):
        ordered = sorted(coords, key=lambda row: float(row[f"zPC{component}"]))
        for direction, subset in (("lowest", ordered[:5]), ("highest", list(reversed(ordered[-5:])))):
            for rank, row in enumerate(subset, 1):
                extreme_rows.append({"component": f"PC{component}", "direction": direction, "rank": rank,
                    "content_id": row["content_id"], "artist": row["artist"], "title": row["title"],
                    "standardized_coordinate": float(row[f"zPC{component}"])})
    write_csv(OUT / "pc_extreme_tracks.csv", extreme_rows)

    # Only pre-existing, track-level materialized values are correlated.  No
    # audio, descriptor or per-track aggregation is recomputed here.
    descriptor_sources = []
    feature_rows = read_csv(FEATURES)
    feature_by_id = {row["ContentID"]: row for row in feature_rows}
    for column, descriptor in (("PERCUSSIVE_DENSITY", "percussive_density"),
                               ("TRANSIENT_IMPACT_P80", "transient_impact_p80"),
                               ("LOW_FREQUENCY_RATIO_P80", "low_frequency_ratio_p80"),
                               ("SPECTRAL_FLUX_P80", "spectral_flux_p80")):
        descriptor_sources.append((descriptor, str(FEATURES), {key: float(row[column]) for key, row in feature_by_id.items()}))
    candidate_rows = read_csv(TRACK_VALUES)
    timbral = {row["content_id"]: float(row["track_value"]) for row in candidate_rows if row["candidate"] == "TIMBRAL_TRAJECTORY"}
    descriptor_sources.append(("timbral_trajectory", str(TRACK_VALUES), timbral))
    correlation_rows = []
    for descriptor, source, values in descriptor_sources:
        shared = sorted(set(by_id) & set(values))
        for component in (1, 2, 3):
            rho, pvalue = spearmanr([z[key][component - 1] for key in shared], [values[key] for key in shared])
            correlation_rows.append({"descriptor": descriptor, "source": source, "component": f"PC{component}",
                "n": len(shared), "spearman_rho": float(rho), "spearman_pvalue_diagnostic_only": float(pvalue)})
    write_csv(OUT / "pc_descriptor_correlations.csv", correlation_rows)

    failures = [row for row in contribution_rows if not row["correct"]]
    summary = {
        "schema_version": "peak_appropriateness_mert_model_interpretation_v1",
        "training": {"historical_directional_pairs": 13, "new_active_labels_used_in_training": False},
        "weights": {row["component"]: row["coefficient"] for row in coefficient_rows},
        "dominant_component_by_absolute_weight": f"PC{ranked[0] + 1}",
        "track_count": len(score_rows), "prospective_pair_count": len(contribution_rows),
        "prospective_failures": [{key: row[key] for key in ("pair_id", "track_A", "track_B", "human_preferred_track", "predicted_preferred_track", "dominant_absolute_contribution", "dominant_contribution_value", "absolute_decision_margin")} for row in failures],
        "descriptor_correlations_are_diagnostic_only": True,
        "technical_issues": [],
    }
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
