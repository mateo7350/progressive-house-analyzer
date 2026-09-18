"""Frozen three-candidate diagnostic against existing Peak Appropriateness pairs.

This is deliberately a research-only script.  It neither produces a score nor
touches product artifacts, Rekordbox, or any frozen detector configuration.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "output/rhythmic_energy_batch_v1/playlist_rating_validation_manifest.json"
LOW_CACHE = ROOT / "output/track_energy_poc_v1/cache"
RHYTHM_CACHE = ROOT / "output/rhythmic_energy_batch_v1/cache"
PAIR_SOURCE = ROOT / "output/track_energy_poc_v1/playlist_rating_validation_20260913/pairwise_candidates.json"
RESPONSES = ROOT / "output/track_energy_poc_v1/playlist_rating_validation_20260913/human_validation/responses .json"
OUT = ROOT / "output/peak_appropriateness_poc_v1"

N_FFT = 2048
HOP_LENGTH = 512
EPSILON = 1e-12
CANDIDATES = (
    "TIMBRAL_TRAJECTORY",
    "LOW_END_WITHDRAWAL_RETURN",
    "TEMPORAL_DENSITY_TRAJECTORY",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise RuntimeError(f"refusing to write empty CSV: {path.name}")
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def max_two_consecutive_increase(values: list[float]) -> float:
    if len(values) < 3:
        raise ValueError("requires at least three complete quadratures")
    return max(0.0, max(min(values[q + 1] - values[q], values[q + 2] - values[q + 1])
                        for q in range(len(values) - 2)))


def max_withdrawal_return(values: list[float]) -> float:
    if len(values) < 3:
        raise ValueError("requires at least three complete quadratures")
    return max(0.0, max(((values[q - 1] + values[q + 1]) / 2.0) - values[q]
                        for q in range(1, len(values) - 1)))


def aggregate_flatness(audio: np.ndarray, sample_rate: int, quadratures: list[dict]) -> list[float]:
    import librosa

    flatness = librosa.feature.spectral_flatness(
        y=audio, n_fft=N_FFT, hop_length=HOP_LENGTH, center=True, power=2.0
    )[0].astype(float)
    frame_times = librosa.frames_to_time(np.arange(len(flatness)), sr=sample_rate, hop_length=HOP_LENGTH)
    values = []
    for q in quadratures:
        selected = (frame_times >= float(q["start_seconds"])) & (frame_times < float(q["end_seconds"]))
        if not np.any(selected):
            raise ValueError(f"no flatness frames in quadrature {q['quadrature']}")
        value = float(np.median(flatness[selected]))
        if not math.isfinite(value):
            raise ValueError(f"non-finite flatness in quadrature {q['quadrature']}")
        values.append(value)
    return values


def load_track(entry: dict) -> dict:
    import librosa

    audio_path = Path(entry["folder_path"])
    if not audio_path.exists():
        raise FileNotFoundError(audio_path)
    audio_sha = sha256_file(audio_path)
    low_files = list((LOW_CACHE / audio_sha).glob("*.json"))
    rhythm_files = list((RHYTHM_CACHE / audio_sha).glob("*.json"))
    if len(low_files) != 1 or len(rhythm_files) != 1:
        raise RuntimeError(f"cache compatibility failure for {audio_path.name}: low={len(low_files)} rhythm={len(rhythm_files)}")
    low_cached = read_json(low_files[0])
    rhythm_cached = read_json(rhythm_files[0])
    if low_cached.get("analysis_status") != "SUCCESS" or rhythm_cached.get("analysis_status") != "SUCCESS":
        raise RuntimeError(f"invalid cache status for {audio_path.name}")
    low_q = low_cached["quadratures"]
    rhythm_q = rhythm_cached["quadratures"]
    if len(low_q) != len(rhythm_q) or len(low_q) < 3:
        raise RuntimeError(f"quadrature cache mismatch for {audio_path.name}")
    for left, right in zip(low_q, rhythm_q):
        if int(left["quadrature"]) != int(right["quadrature"]):
            raise RuntimeError(f"quadrature index mismatch for {audio_path.name}")
        if abs(float(left["start_seconds"]) - float(right["start_seconds"])) > 1e-6:
            raise RuntimeError(f"quadrature timing mismatch for {audio_path.name}")
    audio, sr = librosa.load(audio_path, sr=None, mono=True)
    flatness = aggregate_flatness(audio, sr, low_q)
    low = [float(q["low_frequency_ratio"]) for q in low_q]
    density = [float(q["rhythm_activity"]) for q in rhythm_q]
    values = {
        "TIMBRAL_TRAJECTORY": max_two_consecutive_increase(flatness),
        "LOW_END_WITHDRAWAL_RETURN": max_withdrawal_return(low),
        "TEMPORAL_DENSITY_TRAJECTORY": max_two_consecutive_increase(density),
    }
    if not all(math.isfinite(value) for value in values.values()):
        raise RuntimeError(f"non-finite track candidate for {audio_path.name}")
    return {
        "content_id": str(entry["content_id"]), "artist": entry.get("artist", ""), "title": entry["title"],
        "folder_path": entry["folder_path"], "audio_sha256": audio_sha, "quadrature_count": len(low_q),
        "candidate_values": values,
        "sequences": {
            "TIMBRAL_TRAJECTORY": flatness,
            "LOW_END_WITHDRAWAL_RETURN": low,
            "TEMPORAL_DENSITY_TRAJECTORY": density,
        },
        "quadratures": [{"quadrature": int(q["quadrature"]), "start_seconds": float(q["start_seconds"]),
                           "end_seconds": float(q["end_seconds"])} for q in low_q],
    }


def metrics(rows: list[dict]) -> dict:
    matches = sum(row["outcome"] == "MATCH" for row in rows)
    mismatches = sum(row["outcome"] == "MISMATCH" for row in rows)
    similar = sum(row["outcome"] == "SIMILAR" for row in rows)
    ties = sum(row["outcome"] == "TIE" for row in rows)
    return {"pairs": len(rows), "matches": matches, "mismatches": mismatches, "similar": similar,
            "ties": ties, "directional_accuracy": (matches / (matches + mismatches)) if matches + mismatches else None}


def main() -> None:
    if OUT.exists():
        raise RuntimeError(f"output already exists; refusing to overwrite: {OUT}")
    manifest = read_json(MANIFEST)
    entries = manifest["entries"]
    if len(entries) != 30 or any(not entry.get("path_exists") for entry in entries):
        raise RuntimeError("expected 30 usable manifest entries")
    tracks = [load_track(entry) for entry in entries]
    by_id = {track["content_id"]: track for track in tracks}
    if len(by_id) != 30:
        raise RuntimeError("duplicate ContentID in playlist manifest")

    pair_source = read_json(PAIR_SOURCE)
    responses = read_json(RESPONSES)["responses"]
    source_by_id = {f"{row['candidate']}__{row['phase']}__{row['pair']}": row for row in pair_source}
    response_by_id = {row["pair_id"]: row for row in responses}
    if len(pair_source) != 18 or len(responses) != 18 or len(source_by_id) != 18 or len(response_by_id) != 18:
        raise RuntimeError("expected exactly 18 unique pair sources and responses")
    if set(source_by_id) != set(response_by_id):
        raise RuntimeError("pair source/response IDs differ")

    pair_rows = []
    for source_pair_id, source in sorted(source_by_id.items()):
        response = response_by_id[source_pair_id]
        a_id, b_id = str(source["track_A"]["content_id"]), str(source["track_B"]["content_id"])
        if a_id not in by_id or b_id not in by_id:
            raise RuntimeError(f"pair track absent from manifest: {source_pair_id}")
        answer, selected = response["answer"], response.get("selected_track_identity")
        if answer not in {"A", "B", "SIMILAR"}:
            raise RuntimeError(f"invalid human answer: {source_pair_id}")
        for candidate in CANDIDATES:
            va, vb = by_id[a_id]["candidate_values"][candidate], by_id[b_id]["candidate_values"][candidate]
            if answer == "SIMILAR":
                outcome, higher = "SIMILAR", None
            elif abs(va - vb) <= EPSILON:
                outcome, higher = "TIE", None
            else:
                higher = a_id if va > vb else b_id
                outcome = "MATCH" if str(selected) == higher else "MISMATCH"
            pair_rows.append({
                "candidate": candidate, "source_pair_id": source_pair_id, "source_candidate": source["candidate"],
                "phase": source["phase"], "track_A_content_id": a_id, "track_A": f"{by_id[a_id]['artist']} — {by_id[a_id]['title']}",
                "track_B_content_id": b_id, "track_B": f"{by_id[b_id]['artist']} — {by_id[b_id]['title']}",
                "value_A": va, "value_B": vb, "absolute_difference": abs(va - vb),
                "human_answer": answer, "human_selected_track_content_id": selected or "",
                "predicted_higher_track_content_id": higher or "", "outcome": outcome,
            })

    result_rows = []
    for candidate in CANDIDATES:
        raw = [row for row in pair_rows if row["candidate"] == candidate]
        groups = defaultdict(list)
        for row in raw:
            groups[tuple(sorted((row["track_A_content_id"], row["track_B_content_id"])))].append(row)
        unique = []
        for key, rows in sorted(groups.items()):
            outcomes = {row["outcome"] for row in rows}
            if len(outcomes) != 1:
                raise RuntimeError(f"inconsistent repeated human outcome for {candidate}: {key}")
            unique.append(rows[0])
        result_rows.extend([
            {"candidate": candidate, "treatment": "raw_presentations", **metrics(raw)},
            {"candidate": candidate, "treatment": "unique_unordered_pairs", **metrics(unique)},
        ])

    OUT.mkdir(parents=True)
    config = {
        "schema_version": "peak_appropriateness_poc_v1", "purpose": "independent diagnostic candidates for existing Peak Appropriateness responses",
        "labels_accessed_after_definitions_frozen": True, "no_product_score": True, "no_rekordbox_access": True,
        "sources": {"manifest": str(MANIFEST), "low_cache_root": str(LOW_CACHE), "rhythm_cache_root": str(RHYTHM_CACHE),
                    "pairwise_candidates": str(PAIR_SOURCE), "responses": str(RESPONSES)},
        "frozen_definitions": {
            "TIMBRAL_TRAJECTORY": {"series": "median librosa spectral_flatness(full master) over native frames per frozen quadrature",
                                    "summary": "max_q positive(min(f[q+1]-f[q], f[q+2]-f[q+1]))", "n_fft": N_FFT, "hop_length": HOP_LENGTH, "power": 2.0},
            "LOW_END_WITHDRAWAL_RETURN": {"series": "cached low_frequency_ratio per frozen quadrature",
                                             "summary": "max_q positive(((l[q-1]+l[q+1])/2)-l[q])"},
            "TEMPORAL_DENSITY_TRAJECTORY": {"series": "cached frozen rhythm_activity per frozen quadrature",
                                             "summary": "max_q positive(min(d[q+1]-d[q], d[q+2]-d[q+1]))"},
        },
        "duplicate_treatment": "raw: 18 presentations; unique: collapse repeated unordered track pairs after verifying same human outcome",
    }
    track_rows = []
    for track in tracks:
        for candidate in CANDIDATES:
            track_rows.append({"candidate": candidate, "content_id": track["content_id"], "artist": track["artist"], "title": track["title"],
                               "folder_path": track["folder_path"], "audio_sha256": track["audio_sha256"],
                               "quadrature_count": track["quadrature_count"], "track_value": track["candidate_values"][candidate]})
    sequence_payload = {track["content_id"]: {key: track[key] for key in ("content_id", "artist", "title", "folder_path", "quadratures", "sequences", "candidate_values")} for track in tracks}
    repeated_pairs = []
    base_groups = defaultdict(list)
    for source in source_by_id.values():
        base_groups[tuple(sorted((str(source["track_A"]["content_id"]), str(source["track_B"]["content_id"]))))].append(source)
    for ids, sources in sorted(base_groups.items()):
        if len(sources) > 1:
            repeated_pairs.append({"track_pair_content_ids": list(ids), "presentation_count": len(sources),
                                   "source_pair_ids": sorted(f"{s['candidate']}__{s['phase']}__{s['pair']}" for s in sources)})
    summary = {"schema_version": config["schema_version"], "tracks": len(tracks), "pair_presentations": 18,
               "unique_unordered_pairs": len(base_groups), "repeated_pairs": repeated_pairs,
               "candidate_results": result_rows, "technical_issues": []}
    write_json(OUT / "config.json", config)
    write_csv(OUT / "track_candidate_values.csv", track_rows)
    write_json(OUT / "quadrature_sequences.json", sequence_payload)
    write_csv(OUT / "pair_results.csv", pair_rows)
    write_csv(OUT / "candidate_results.csv", result_rows)
    write_json(OUT / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
