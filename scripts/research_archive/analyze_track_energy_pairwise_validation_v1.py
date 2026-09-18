"""Read-only analysis of completed blinded Track Energy pairwise responses."""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "output" / "track_energy_poc_v1" / "playlist_rating_validation_20260913"
PAIRS = BASE / "pairwise_candidates.json"
RESPONSES = BASE / "human_validation" / "responses .json"
OUT = BASE / "human_validation" / "analysis_v1"


def name(track: dict) -> str:
    return f"{track.get('artist') or ''} — {track.get('title') or ''}".strip(" —")


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader(); writer.writerows(rows)


def metrics(rows: list[dict]) -> dict:
    matches = sum(row["outcome"] == "MATCH" for row in rows)
    mismatches = sum(row["outcome"] == "MISMATCH" for row in rows)
    similar = sum(row["outcome"] == "SIMILAR" for row in rows)
    directional = matches + mismatches
    return {"pairs": len(rows), "matches": matches, "mismatches": mismatches, "similar": similar,
            "directional_accuracy": matches / directional if directional else None}


def main() -> None:
    pair_rows = json.loads(PAIRS.read_text(encoding="utf-8"))
    response_rows = json.loads(RESPONSES.read_text(encoding="utf-8"))["responses"]
    by_id = {f"{row['candidate']}__{row['phase']}__{row['pair']}": row for row in pair_rows}
    if len(by_id) != 18 or len(response_rows) != 18 or len({row['pair_id'] for row in response_rows}) != 18:
        raise RuntimeError("expected exactly 18 unique source pairs and responses")
    results = []
    for response in response_rows:
        source = by_id.get(response["pair_id"])
        if source is None: raise RuntimeError(f"unknown response pair_id {response['pair_id']}")
        a, b = source["track_A"], source["track_B"]
        va, vb = float(source["value_A"]), float(source["value_B"])
        higher = a if va > vb else b
        answer = response["answer"]
        selected = response.get("selected_track_identity")
        outcome = "SIMILAR" if answer == "SIMILAR" else "MATCH" if selected == higher["content_id"] else "MISMATCH"
        difference = abs(va-vb)
        relative = difference / max(abs(va), abs(vb)) if max(abs(va), abs(vb)) else None
        results.append({"pair_id": response["pair_id"], "candidate": source["candidate"], "phase": source["phase"],
                        "track_A": name(a), "track_B": name(b), "track_A_content_id": a["content_id"], "track_B_content_id": b["content_id"],
                        "value_A": va, "value_B": vb, "predicted_higher": name(higher), "predicted_higher_content_id": higher["content_id"],
                        "human_choice": answer, "human_selected_track": next((name(track) for track in (a,b) if track["content_id"] == selected), None),
                        "outcome": outcome, "absolute_difference": difference, "relative_difference": relative})
    results.sort(key=lambda row: (row["candidate"], row["phase"], row["pair_id"]))
    candidate_results = []
    summary = {"schema_version": "track_energy_pairwise_analysis_v1", "source_pairs": str(PAIRS), "source_responses": str(RESPONSES), "candidates": {}, "similar_analysis": {}}
    for candidate in ("transient_impact", "low_frequency_ratio", "spectral_flux"):
        rows = [row for row in results if row["candidate"] == candidate]
        parts = {phase: metrics([row for row in rows if row["phase"] == phase]) for phase in ("discovery", "validation")}
        parts["combined_diagnostic"] = metrics(rows)
        summary["candidates"][candidate] = parts
        for phase, value in parts.items(): candidate_results.append({"candidate": candidate, "split": phase, **value})
        similar = [row["absolute_difference"] for row in rows if row["outcome"] == "SIMILAR"]
        directional = [row["absolute_difference"] for row in rows if row["outcome"] != "SIMILAR"]
        summary["similar_analysis"][candidate] = {"similar_count": len(similar), "similar_absolute_differences": similar,
            "similar_median_difference": sorted(similar)[len(similar)//2] if similar else None,
            "directional_absolute_differences": directional,
            "directional_median_difference": sorted(directional)[len(directional)//2] if directional else None}
    groups = defaultdict(list)
    for row in results: groups[tuple(sorted((row["track_A_content_id"], row["track_B_content_id"])))].append(row)
    repeated = []
    for ids, rows in groups.items():
        if len(rows) > 1:
            choices = [row["human_selected_track"] if row["human_choice"] != "SIMILAR" else "SIMILAR" for row in rows]
            repeated.append({"track_pair_content_ids": "|".join(ids), "tracks": " / ".join((rows[0]["track_A"], rows[0]["track_B"])),
                             "appearances": len(rows), "human_choices": " | ".join(choices),
                             "consistent": len(set(choices)) == 1, "candidate_phase_pairs": " | ".join(row["pair_id"] for row in rows)})
    summary["repeated_pairs"] = {"count": len(repeated), "consistent": sum(row["consistent"] for row in repeated),
                                 "inconsistent": sum(not row["consistent"] for row in repeated), "details": repeated}
    OUT.mkdir(parents=True, exist_ok=True)
    write_csv(OUT / "pair_results.csv", list(results[0]), results)
    write_csv(OUT / "candidate_results.csv", list(candidate_results[0]), candidate_results)
    write_csv(OUT / "repeated_pair_consistency.csv", ["track_pair_content_ids", "tracks", "appearances", "human_choices", "consistent", "candidate_phase_pairs"], repeated)
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__": main()
