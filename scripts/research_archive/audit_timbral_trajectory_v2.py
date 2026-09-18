"""Read-only late-event/outlier audit for frozen TIMBRAL_TRAJECTORY."""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "output/peak_appropriateness_poc_v1"
V1 = BASE / "audit_timbral_trajectory"
OUT = BASE / "audit_timbral_trajectory_v2"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def directional_accuracy(rows: list[dict]) -> dict:
    directional = [row for row in rows if row["outcome"] in {"MATCH", "MISMATCH"}]
    matches = sum(row["outcome"] == "MATCH" for row in directional)
    return {"pairs": len(rows), "directional_pairs": len(directional), "matches": matches,
            "mismatches": len(directional) - matches,
            "similar": sum(row["outcome"] == "SIMILAR" for row in rows),
            "directional_accuracy": (matches / len(directional)) if directional else None}


def context(track: dict, q_star: int) -> dict:
    index = q_star - 1
    f = [float(x) for x in track["sequences"]["TIMBRAL_TRAJECTORY"]]
    low = [float(x) for x in track["sequences"]["LOW_END_WITHDRAWAL_RETURN"]]
    rhythm = [float(x) for x in track["sequences"]["TEMPORAL_DENSITY_TRAJECTORY"]]
    return {"flatness_q": f[index], "flatness_q1": f[index + 1], "flatness_q2": f[index + 2],
            "low_frequency_ratio_q": low[index], "low_frequency_ratio_q1": low[index + 1], "low_frequency_ratio_q2": low[index + 2],
            "rhythm_activity_q": rhythm[index], "rhythm_activity_q1": rhythm[index + 1], "rhythm_activity_q2": rhythm[index + 2],
            "low_end_change_q_to_q2": low[index + 2] - low[index],
            "rhythm_change_q_to_q2": rhythm[index + 2] - rhythm[index]}


def medians(rows: list[dict]) -> dict:
    return {"n": len(rows),
            "median_low_end_change": float(np.median([row["low_end_change_q_to_q2"] for row in rows])) if rows else None,
            "median_rhythm_change": float(np.median([row["rhythm_change_q_to_q2"] for row in rows])) if rows else None}


def main() -> None:
    if OUT.exists():
        raise RuntimeError(f"refusing to overwrite existing audit: {OUT}")
    sequences = read_json(BASE / "quadrature_sequences.json")
    v1_distribution = read_json(V1 / "distribution_summary.json")
    pair_rows = list(csv.DictReader((V1 / "pair_margin_audit.csv").open(encoding="utf-8")))
    peak_rows_v1 = {row["content_id"]: row for row in csv.DictReader((V1 / "track_peak_event_audit.csv").open(encoding="utf-8"))}
    if len(sequences) != 30 or len(pair_rows) != 16 or len(peak_rows_v1) != 30:
        raise RuntimeError("expected complete V1 audit inputs")
    upper_fence = float(v1_distribution["tukey_upper_fence"])

    contexts = []
    for content_id, track in sequences.items():
        previous = peak_rows_v1[content_id]
        q_star, q_count = int(previous["q_star"]), int(previous["quadrature_count"])
        normalized_position = q_star / (q_count - 2)
        following = q_count - (q_star + 2)
        row = {"content_id": content_id, "artist": track["artist"], "title": track["title"],
               "quadrature_count": q_count, "q_star": q_star, "normalized_position": normalized_position,
               "complete_quadratures_after_window": following,
               "timbral_trajectory": float(track["candidate_values"]["TIMBRAL_TRAJECTORY"]),
               "is_late_90pct": normalized_position >= 0.90,
               "is_tukey_outlier": float(track["candidate_values"]["TIMBRAL_TRAJECTORY"]) > upper_fence}
        row.update(context(track, q_star))
        contexts.append(row)
    if sum(row["is_tukey_outlier"] for row in contexts) != 4:
        raise RuntimeError("V1 outlier count changed unexpectedly")

    bins = {"0_25": 0, "25_50": 0, "50_75": 0, "75_90": 0, "90_100": 0}
    for row in contexts:
        position = row["normalized_position"]
        if position <= 0.25: bins["0_25"] += 1
        elif position <= 0.50: bins["25_50"] += 1
        elif position <= 0.75: bins["50_75"] += 1
        elif position < 0.90: bins["75_90"] += 1
        else: bins["90_100"] += 1
    ending = {f"windows_ending_last_{count}q": sum(row["complete_quadratures_after_window"] < count for row in contexts)
              for count in (1, 2, 3)}
    all_context = medians(contexts)
    late_context = medians([row for row in contexts if row["is_late_90pct"]])
    nonlate_context = medians([row for row in contexts if not row["is_late_90pct"]])

    context_by_id = {row["content_id"]: row for row in contexts}
    sensitivity = {
        "original_unique": directional_accuracy(pair_rows),
        "nonlate_pairs": directional_accuracy([row for row in pair_rows if not context_by_id[row["track_1_content_id"]]["is_late_90pct"] and not context_by_id[row["track_2_content_id"]]["is_late_90pct"]]),
        "late_involved_pairs": directional_accuracy([row for row in pair_rows if context_by_id[row["track_1_content_id"]]["is_late_90pct"] or context_by_id[row["track_2_content_id"]]["is_late_90pct"]]),
        "nonoutlier_pairs": directional_accuracy([row for row in pair_rows if not context_by_id[row["track_1_content_id"]]["is_tukey_outlier"] and not context_by_id[row["track_2_content_id"]]["is_tukey_outlier"]]),
    }

    outliers = [row for row in contexts if row["is_tukey_outlier"]]
    by_title = {track["title"]: row for row in contexts for track in [sequences[row["content_id"]]]}
    apricots = next(row for row in contexts if row["title"] == "Apricots (Baunder remix) EDIT")
    planet = next(row for row in contexts if row["title"] == "Planet (Extended Mix) [Siona Records]")
    late_summary = {"n_tracks": len(contexts), "normalized_position_bins": bins, **ending,
                    "median_context_changes": {"all": all_context, "late_90_100": late_context, "nonlate": nonlate_context}}
    apricots_planet = {"Apricots": apricots, "Planet": planet}
    summary = {"schema_version": "peak_appropriateness_timbral_trajectory_v2", "candidate_modified": False,
               "labels_modified": False, "position": late_summary, "outlier_count": len(outliers),
               "late_outlier_count": sum(row["is_late_90pct"] for row in outliers), "sensitivity": sensitivity,
               "technical_issues": []}
    OUT.mkdir(parents=True)
    write_csv(OUT / "max_event_context.csv", contexts)
    write_json(OUT / "late_event_summary.json", late_summary)
    write_csv(OUT / "outlier_audit.csv", outliers)
    write_json(OUT / "sensitivity_by_event_position.json", sensitivity)
    write_json(OUT / "apricots_planet_audit.json", apricots_planet)
    write_json(OUT / "audit_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
