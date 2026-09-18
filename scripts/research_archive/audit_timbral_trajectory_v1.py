"""Read-only descriptive audit of the frozen TIMBRAL_TRAJECTORY candidate."""
from __future__ import annotations

import csv
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "output/peak_appropriateness_poc_v1"
OUT = BASE / "audit_timbral_trajectory"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2,
                               default=lambda value: value.item() if isinstance(value, np.generic) else str(value)) + "\n",
                    encoding="utf-8")


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def spearman(left: list[float], right: list[float]) -> float | None:
    if len(left) < 2 or np.std(left) == 0 or np.std(right) == 0:
        return None
    return float(np.corrcoef(rank(left), rank(right))[0, 1])


def rank(values: list[float]) -> np.ndarray:
    array = np.asarray(values, dtype=float)
    order = np.argsort(array, kind="mergesort")
    ranks = np.empty(len(array), dtype=float)
    start = 0
    while start < len(order):
        end = start + 1
        while end < len(order) and array[order[end]] == array[order[start]]:
            end += 1
        ranks[order[start:end]] = ((start + 1) + end) / 2.0
        start = end
    return ranks


def group_stats(rows: list[dict]) -> dict:
    values = [float(row["absolute_difference"]) for row in rows]
    return {"count": len(values), "median_absolute_difference": float(np.median(values)) if values else None,
            "min_absolute_difference": float(min(values)) if values else None,
            "max_absolute_difference": float(max(values)) if values else None}


def main() -> None:
    if OUT.exists():
        raise RuntimeError(f"refusing to overwrite existing audit: {OUT}")
    track_values = list(csv.DictReader((BASE / "track_candidate_values.csv").open(encoding="utf-8")))
    pair_rows = list(csv.DictReader((BASE / "pair_results.csv").open(encoding="utf-8")))
    sequences = read_json(BASE / "quadrature_sequences.json")
    timbral = {row["content_id"]: float(row["track_value"]) for row in track_values if row["candidate"] == "TIMBRAL_TRAJECTORY"}
    density = {row["content_id"]: float(row["track_value"]) for row in track_values if row["candidate"] == "TEMPORAL_DENSITY_TRAJECTORY"}
    if len(timbral) != 30 or set(timbral) != set(density):
        raise RuntimeError("expected complete 30-track frozen candidate values")

    raw_timbral_pairs = [row for row in pair_rows if row["candidate"] == "TIMBRAL_TRAJECTORY"]
    grouped = defaultdict(list)
    for row in raw_timbral_pairs:
        grouped[tuple(sorted((row["track_A_content_id"], row["track_B_content_id"])))].append(row)
    unique_pairs = []
    repeated = []
    for ids, rows in sorted(grouped.items()):
        outcomes = {row["outcome"] for row in rows}
        if len(outcomes) != 1:
            raise RuntimeError(f"inconsistent repeated outcome for {ids}")
        chosen = dict(rows[0])
        chosen["presentation_count"] = len(rows)
        unique_pairs.append(chosen)
        if len(rows) > 1:
            repeated.append(chosen)
    if len(unique_pairs) != 16 or len(repeated) != 2:
        raise RuntimeError("expected 16 unique pairs with exactly two repeated pairs")

    margin_rows = []
    for row in unique_pairs:
        margin_rows.append({
            "track_1_content_id": row["track_A_content_id"], "track_1": row["track_A"], "track_1_value": float(row["value_A"]),
            "track_2_content_id": row["track_B_content_id"], "track_2": row["track_B"], "track_2_value": float(row["value_B"]),
            "absolute_difference": float(row["absolute_difference"]), "human_response": row["human_answer"],
            "outcome": row["outcome"], "presentation_count": row["presentation_count"],
            "source_pair_ids": " | ".join(sorted(r["source_pair_id"] for r in grouped[tuple(sorted((row["track_A_content_id"], row["track_B_content_id"]))) ])),
        })
    margin_rows.sort(key=lambda row: (row["outcome"], row["track_1"], row["track_2"]))

    peak_rows = []
    early = middle = late = 0
    for content_id, track in sorted(sequences.items(), key=lambda item: (item[1]["artist"], item[1]["title"])):
        f = [float(value) for value in track["sequences"]["TIMBRAL_TRAJECTORY"]]
        scores = [max(0.0, min(f[index + 1] - f[index], f[index + 2] - f[index + 1])) for index in range(len(f) - 2)]
        peak_index = int(np.argmax(scores))  # first max by NumPy definition
        q_star = peak_index + 1
        quadrature_count = len(f)
        if q_star <= math.ceil(0.10 * quadrature_count):
            zone = "early_10pct"; early += 1
        elif q_star > math.floor(0.90 * quadrature_count):
            zone = "late_10pct"; late += 1
        else:
            zone = "middle_80pct"; middle += 1
        increment_1 = f[peak_index + 1] - f[peak_index]
        increment_2 = f[peak_index + 2] - f[peak_index + 1]
        recomputed = scores[peak_index]
        if abs(recomputed - timbral[content_id]) > 1e-12:
            raise RuntimeError(f"frozen score mismatch for {content_id}")
        peak_rows.append({"content_id": content_id, "artist": track["artist"], "title": track["title"], "quadrature_count": quadrature_count,
                          "q_star": q_star, "f_q_star": f[peak_index], "f_q_star_plus_1": f[peak_index + 1],
                          "f_q_star_plus_2": f[peak_index + 2], "increment_1": increment_1, "increment_2": increment_2,
                          "timbral_trajectory": timbral[content_id], "two_positive_increments": increment_1 > 0 and increment_2 > 0,
                          "edge_zone": zone})

    values = np.asarray(list(timbral.values()), dtype=float)
    p25, median, p75 = (float(np.percentile(values, pct)) for pct in (25, 50, 75))
    iqr = p75 - p25
    lower, upper = p25 - 1.5 * iqr, p75 + 1.5 * iqr
    sorted_values = sorted(float(value) for value in values)
    exact_duplicate_values = sum(abs(right - left) <= np.finfo(float).eps for left, right in zip(sorted_values, sorted_values[1:]))

    # Existing frozen percussive-density descriptor: mean frozen rhythm_activity (RHYTHMIC_ENERGY_RAW).
    rhythmic_root = ROOT / "output/rhythmic_energy_batch_v1/playlist_rating_validation_resume/ranked_tracks.csv"
    rhythmic_rows = list(csv.DictReader(rhythmic_root.open(encoding="utf-8")))
    raw_field = next((field for field in rhythmic_rows[0] if field in {"rhythmic_energy_raw", "raw"}), None)
    if raw_field is None:
        raise RuntimeError("frozen RHYTHMIC_ENERGY_RAW field unavailable")
    percussive_density = {str(row["content_id"]): float(row[raw_field]) for row in rhythmic_rows}
    if set(percussive_density) != set(timbral):
        raise RuntimeError("percussive-density track set mismatch")

    margin_stats = {outcome: group_stats([row for row in margin_rows if row["outcome"] == outcome])
                    for outcome in ("MATCH", "MISMATCH", "SIMILAR")}
    correlations = {
        "n_tracks": 30,
        "TIMBRAL_TRAJECTORY_vs_TEMPORAL_DENSITY_TRAJECTORY_spearman_rho": spearman(
            [timbral[key] for key in sorted(timbral)], [density[key] for key in sorted(timbral)]),
        "TIMBRAL_TRAJECTORY_vs_PERCUSSIVE_DENSITY_spearman_rho": spearman(
            [timbral[key] for key in sorted(timbral)], [percussive_density[key] for key in sorted(timbral)]),
        "percussive_density_provenance": "existing frozen RHYTHMIC_ENERGY_RAW = mean cached rhythm_activity per track",
    }
    distribution = {"n_tracks": 30, "min": float(np.min(values)), "p25": p25, "median": median, "p75": p75,
                    "max": float(np.max(values)), "zeros": int(np.sum(values == 0.0)),
                    "exact_duplicate_adjacent_values": exact_duplicate_values,
                    "tukey_1_5_iqr_outlier_count": int(np.sum((values < lower) | (values > upper))),
                    "tukey_lower_fence": lower, "tukey_upper_fence": upper}
    repeated_summary = []
    for row in repeated:
        value_a, value_b = float(row["value_A"]), float(row["value_B"])
        if abs(value_a - value_b) <= np.finfo(float).eps:
            predicted = "TIE"
        elif value_a > value_b:
            predicted = row["track_A"]
        else:
            predicted = row["track_B"]
        repeated_summary.append({"tracks": f"{row['track_A']} / {row['track_B']}", "prediction": predicted,
                                 "human_response": row["human_answer"], "outcome": row["outcome"],
                                 "presentation_count": row["presentation_count"]})
    summary = {"schema_version": "peak_appropriateness_timbral_trajectory_audit_v1", "source": str(BASE),
               "pair_margin_groups": margin_stats, "pair_count_unique": len(margin_rows), "correlations": correlations,
               "max_event_location": {"early_10pct": early, "middle_80pct": middle, "late_10pct": late},
               "distribution": distribution, "repeated_pairs": repeated_summary,
               "technical_issues": [], "candidate_modified": False, "labels_modified": False}
    OUT.mkdir(parents=True)
    write_csv(OUT / "pair_margin_audit.csv", margin_rows)
    write_csv(OUT / "track_peak_event_audit.csv", peak_rows)
    write_json(OUT / "descriptor_correlations.json", correlations)
    write_json(OUT / "distribution_summary.json", distribution)
    write_json(OUT / "audit_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False,
                     default=lambda value: value.item() if isinstance(value, np.generic) else str(value)))


if __name__ == "__main__":
    main()
