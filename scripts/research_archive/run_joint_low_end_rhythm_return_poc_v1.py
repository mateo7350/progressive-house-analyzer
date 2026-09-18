"""Frozen JOINT_LOW_END_RHYTHM_RETURN diagnostic; no product-side effects."""
from __future__ import annotations

import csv
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "output/peak_appropriateness_poc_v1"
SEQUENCES = BASE / "quadrature_sequences.json"
PAIR_SOURCE = ROOT / "output/track_energy_poc_v1/playlist_rating_validation_20260913/pairwise_candidates.json"
RESPONSES = ROOT / "output/track_energy_poc_v1/playlist_rating_validation_20260913/human_validation/responses .json"
OUT = BASE / "joint_low_end_rhythm_return"
EPSILON = 1e-12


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


def normalize_within_track(values: list[float]) -> tuple[list[float], bool]:
    low, high = min(values), max(values)
    span = high - low
    # Frozen before labels: a constant source has no within-track contrast.
    if span == 0.0:
        return [0.0] * len(values), True
    return [(value - low) / span for value in values], False


def build_track(track: dict) -> dict:
    low = [float(value) for value in track["sequences"]["LOW_END_WITHDRAWAL_RETURN"]]
    rhythm = [float(value) for value in track["sequences"]["TEMPORAL_DENSITY_TRAJECTORY"]]
    if len(low) != len(rhythm) or len(low) < 3:
        raise RuntimeError(f"insufficient/mismatched complete quadratures: {track['title']}")
    norm_low, low_constant = normalize_within_track(low)
    norm_rhythm, rhythm_constant = normalize_within_track(rhythm)
    events = []
    for index in range(1, len(low) - 1):
        terms = [norm_low[index - 1] - norm_low[index], norm_low[index + 1] - norm_low[index],
                 norm_rhythm[index - 1] - norm_rhythm[index], norm_rhythm[index + 1] - norm_rhythm[index]]
        events.append({"index": index, "score": max(0.0, min(terms))})
    first_max = max(range(len(events)), key=lambda item: events[item]["score"])
    selected = events[first_max]
    index = selected["index"]
    q_star = index + 1
    count = len(low)
    position = (q_star - 2) / (count - 3) if count > 3 else 0.0
    return {
        "content_id": str(track["content_id"]), "artist": track["artist"], "title": track["title"], "folder_path": track["folder_path"],
        "quadrature_count": count, "low_range_zero": low_constant, "rhythm_range_zero": rhythm_constant,
        "low_normalized": norm_low, "rhythm_normalized": norm_rhythm, "score": selected["score"],
        "q_star": q_star, "normalized_q_star_position": position, "positive_event": selected["score"] > 0.0,
        "event": {"low_q_minus_1": norm_low[index - 1], "low_q": norm_low[index], "low_q_plus_1": norm_low[index + 1],
                  "rhythm_q_minus_1": norm_rhythm[index - 1], "rhythm_q": norm_rhythm[index], "rhythm_q_plus_1": norm_rhythm[index + 1]},
    }


def metric(rows: list[dict]) -> dict:
    directional = [row for row in rows if row["outcome"] in {"MATCH", "MISMATCH"}]
    matches = sum(row["outcome"] == "MATCH" for row in directional)
    return {"pairs": len(rows), "directional_pairs": len(directional), "matches": matches,
            "mismatches": len(directional) - matches, "human_similar": sum(row["outcome"] == "SIMILAR" for row in rows),
            "feature_ties": sum(row["outcome"] == "FEATURE_TIE" for row in rows),
            "directional_accuracy": matches / len(directional) if directional else None}


def main() -> None:
    if OUT.exists():
        raise RuntimeError(f"refusing to overwrite: {OUT}")
    tracks = {content_id: build_track(track) for content_id, track in read_json(SEQUENCES).items()}
    if len(tracks) != 30:
        raise RuntimeError("expected 30 tracks")
    # Definitions and zero-range handling are complete before this point.
    source = {f"{row['candidate']}__{row['phase']}__{row['pair']}": row for row in read_json(PAIR_SOURCE)}
    responses = {row["pair_id"]: row for row in read_json(RESPONSES)["responses"]}
    if len(source) != 18 or len(responses) != 18 or set(source) != set(responses):
        raise RuntimeError("expected 18 matching source pairs and responses")
    results = []
    for pair_id, pair in sorted(source.items()):
        response = responses[pair_id]
        a_id, b_id = str(pair["track_A"]["content_id"]), str(pair["track_B"]["content_id"])
        a, b = tracks[a_id], tracks[b_id]
        if response["answer"] == "SIMILAR":
            outcome = "SIMILAR"
        elif abs(a["score"] - b["score"]) <= EPSILON:
            outcome = "FEATURE_TIE"
        else:
            predicted = a_id if a["score"] > b["score"] else b_id
            outcome = "MATCH" if str(response.get("selected_track_identity")) == predicted else "MISMATCH"
        predicted = "TIE" if abs(a["score"] - b["score"]) <= EPSILON else (a_id if a["score"] > b["score"] else b_id)
        results.append({"source_pair_id": pair_id, "source_candidate": pair["candidate"], "phase": pair["phase"],
                        "track_A_content_id": a_id, "track_A": f"{a['artist']} — {a['title']}", "track_A_score": a["score"],
                        "track_B_content_id": b_id, "track_B": f"{b['artist']} — {b['title']}", "track_B_score": b["score"],
                        "absolute_difference": abs(a["score"] - b["score"]), "human_response": response["answer"],
                        "human_selected_track_content_id": response.get("selected_track_identity") or "",
                        "predicted_higher_track_content_id": predicted, "outcome": outcome})
    groups = defaultdict(list)
    for row in results:
        groups[tuple(sorted((row["track_A_content_id"], row["track_B_content_id"])))].append(row)
    unique = []
    for identities, rows in sorted(groups.items()):
        outcomes = {row["outcome"] for row in rows}
        if len(outcomes) != 1:
            raise RuntimeError(f"inconsistent repeated pair outcome: {identities}")
        unique.append(rows[0])
    if len(unique) != 16 or sum(len(rows) > 1 for rows in groups.values()) != 2:
        raise RuntimeError("expected two repeated pairs and 16 unique pairs")

    scores = np.asarray([track["score"] for track in tracks.values()], dtype=float)
    positions = {"0_25": 0, "25_50": 0, "50_75": 0, "75_100": 0}
    for track in tracks.values():
        p = track["normalized_q_star_position"]
        if p <= .25: positions["0_25"] += 1
        elif p <= .50: positions["25_50"] += 1
        elif p <= .75: positions["50_75"] += 1
        else: positions["75_100"] += 1
    sorted_scores = sorted(float(score) for score in scores)
    exact_duplicates = sum(abs(right - left) <= np.finfo(float).eps for left, right in zip(sorted_scores, sorted_scores[1:]))
    config = {"schema_version": "joint_low_end_rhythm_return_poc_v1", "selection_before_labels": True,
              "inputs": {"low_end": "cached low_frequency_ratio_q", "rhythm": "cached frozen rhythm_activity_q"},
              "normalization": "x=(s-min(s))/(max(s)-min(s)); exactly zero range => all x=0, yielding no positive joint event",
              "event": "max(0,min(xL[q-1]-xL[q],xL[q+1]-xL[q],xD[q-1]-xD[q],xD[q+1]-xD[q])) for interior q",
              "summary": "max event score; first maximum supplies q_star", "position": "(q_star-2)/(Q-3), q_star is 1-based interior quadrature",
              "no_product_score": True, "no_rekordbox_access": True}
    summary = {"schema_version": config["schema_version"], "raw_18_presentations": metric(results), "unique_pairs": metric(unique),
               "distribution": {"min": float(np.min(scores)), "p25": float(np.percentile(scores, 25)), "median": float(np.median(scores)),
                                "p75": float(np.percentile(scores, 75)), "max": float(np.max(scores)), "zero_scores": int(np.sum(scores == 0.0)),
                                "exact_duplicate_adjacent_scores": exact_duplicates},
               "event_position": positions, "zero_range_cases": {"low_end": sum(track["low_range_zero"] for track in tracks.values()),
                                                                       "rhythm": sum(track["rhythm_range_zero"] for track in tracks.values())},
               "technical_issues": []}
    OUT.mkdir(parents=True)
    track_rows = [{"content_id": track["content_id"], "artist": track["artist"], "title": track["title"], "folder_path": track["folder_path"],
                   "final_score": track["score"], "q_star": track["q_star"], "total_quadratures": track["quadrature_count"],
                   "normalized_q_star_position": track["normalized_q_star_position"], "low_range_zero": track["low_range_zero"],
                   "rhythm_range_zero": track["rhythm_range_zero"]} for track in tracks.values()]
    event_rows = [{"content_id": track["content_id"], "artist": track["artist"], "title": track["title"], "q_star": track["q_star"],
                   "total_quadratures": track["quadrature_count"], "normalized_q_star_position": track["normalized_q_star_position"],
                   "low_normalized_q_minus_1": track["event"]["low_q_minus_1"], "low_normalized_q": track["event"]["low_q"],
                   "low_normalized_q_plus_1": track["event"]["low_q_plus_1"], "rhythm_normalized_q_minus_1": track["event"]["rhythm_q_minus_1"],
                   "rhythm_normalized_q": track["event"]["rhythm_q"], "rhythm_normalized_q_plus_1": track["event"]["rhythm_q_plus_1"],
                   "final_score": track["score"], "positive_event": track["positive_event"]} for track in tracks.values()]
    write_json(OUT / "config.json", config)
    write_csv(OUT / "track_values.csv", track_rows)
    write_csv(OUT / "event_audit.csv", event_rows)
    write_csv(OUT / "pair_results.csv", results)
    write_json(OUT / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False,
                     default=lambda value: value.item() if isinstance(value, np.generic) else str(value)))


if __name__ == "__main__":
    main()
