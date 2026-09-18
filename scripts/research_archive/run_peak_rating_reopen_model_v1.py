"""Leakage-safe MERT pairwise-ranking audit for the reopened Rating taxonomy.

Ground truth comes solely from the audited manual labels.  The model sees a
strict ordinal order (Warm < Groove < Peak), never a metric distance between
levels.  Rekordbox is not opened or written by this script.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import struct
import zlib
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import librosa
import numpy as np
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold
from sklearn.preprocessing import StandardScaler
from transformers import AutoFeatureExtractor, AutoModel


ROOT = Path(__file__).resolve().parents[2]
LABELS = ROOT / "output" / "peak_rating_reopen_audit_v1" / "01_library_labels.csv"
OUT = ROOT / "output" / "peak_rating_reopen_model_v1"
LEGACY_CACHE = ROOT / "output" / "peak_appropriateness_mert_poc_v1" / "embedding_cache"
MODEL_ID = "m-a-p/MERT-v1-95M"
REVISION = "12af15fef9d0ac838c3f475bfbbf26d2060dd4f5"
SR = 24000
WINDOW_SECONDS = 5.0
WINDOW_SAMPLES = int(SR * WINDOW_SECONDS)
FOLDS = 5
SEED = 20260914
PAIR_MAX_PER_GAP_BUCKET = 1000
BOOTSTRAP_REPLICATES = 2000
FUNCTION_OFFSET = {"Warm": 0, "Groove": 5, "Peak": 10}
SIGNATURE_PAYLOAD = {
    "model": MODEL_ID,
    "revision": REVISION,
    "sample_rate": SR,
    "segment_seconds": WINDOW_SECONDS,
    "windowing": "contiguous_no_overlap_from_t0_discard_residual",
    "pooling": "final_last_hidden_state temporal arithmetic mean per 5.0s window; track arithmetic mean",
}
SIGNATURE = hashlib.sha256(json.dumps(SIGNATURE_PAYLOAD, sort_keys=True).encode()).hexdigest()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_png(path: Path, width: int, height: int, pixels: bytearray) -> None:
    """Write a dependency-free RGB PNG for the required OOF score chart."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    rows = b"".join(b"\x00" + bytes(pixels[row * width * 3:(row + 1) * width * 3]) for row in range(height))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(rows, level=9)) + chunk(b"IEND", b"")
    path.write_bytes(png)


def render_score_chart(path: Path, levels: np.ndarray, scores: np.ndarray, summaries: list[dict]) -> None:
    """Minimal scatter + median chart without adding a plotting dependency."""
    width, height = 1440, 720
    canvas = bytearray([250, 250, 252]) * (width * height)
    left, right, top, bottom = 72, 36, 34, 62
    plot_w, plot_h = width - left - right, height - top - bottom
    def point(x: int, y: int, color: tuple[int, int, int], radius: int = 1) -> None:
        for yy in range(y - radius, y + radius + 1):
            for xx in range(x - radius, x + radius + 1):
                if 0 <= xx < width and 0 <= yy < height:
                    offset = (yy * width + xx) * 3
                    canvas[offset:offset + 3] = bytes(color)
    def line(x0: int, y0: int, x1: int, y1: int, color: tuple[int, int, int], radius: int = 1) -> None:
        steps = max(abs(x1 - x0), abs(y1 - y0), 1)
        for step in range(steps + 1):
            point(round(x0 + (x1 - x0) * step / steps), round(y0 + (y1 - y0) * step / steps), color, radius)
    def xy(level: float, score: float) -> tuple[int, int]:
        x = round(left + (level - 1) / 14 * plot_w)
        y = round(top + (1 - score) * plot_h)
        return x, y
    for fraction in (0, .25, .5, .75, 1):
        y = round(top + (1 - fraction) * plot_h)
        line(left, y, width - right, y, (220, 224, 230), 0)
    for level in range(1, 16):
        x, _ = xy(level, 0)
        line(x, top, x, height - bottom, (235, 237, 241), 0)
    line(left, top, left, height - bottom, (55, 60, 70), 1)
    line(left, height - bottom, width - right, height - bottom, (55, 60, 70), 1)
    jitter = np.random.default_rng(SEED).uniform(-.14, .14, len(levels))
    for level, score, delta in zip(levels, scores, jitter):
        x, y = xy(float(level) + float(delta), float(score))
        point(x, y, (54, 153, 205), 3)
    medians = [(row["ordinal_level"], row["score_median"]) for row in summaries if row["tracks"]]
    for (a_level, a_score), (b_level, b_score) in zip(medians, medians[1:]):
        ax, ay = xy(float(a_level), float(a_score)); bx, by = xy(float(b_level), float(b_score))
        line(ax, ay, bx, by, (239, 171, 49), 2)
    for level, score in medians:
        x, y = xy(float(level), float(score)); point(x, y, (217, 137, 20), 5)
    write_png(path, width, height, canvas)


def cache_paths(audio_sha: str) -> tuple[Path, Path]:
    stem = LEGACY_CACHE / audio_sha / SIGNATURE
    return stem.with_suffix(".npy"), stem.with_suffix(".json")


def read_cache(audio_sha: str) -> tuple[np.ndarray | None, dict | None]:
    vector_path, metadata_path = cache_paths(audio_sha)
    if not vector_path.is_file() or not metadata_path.is_file():
        return None, None
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        vector = np.load(vector_path, allow_pickle=False)
        valid = (metadata.get("status") == "SUCCESS" and metadata.get("audio_sha256") == audio_sha
                 and metadata.get("pipeline_signature") == SIGNATURE and vector.shape == (768,)
                 and np.isfinite(vector).all())
        return (vector.astype(np.float32, copy=False), metadata) if valid else (None, None)
    except Exception:
        return None, None


def write_cache(audio_sha: str, vector: np.ndarray, metadata: dict) -> None:
    vector_path, metadata_path = cache_paths(audio_sha)
    vector_path.parent.mkdir(parents=True, exist_ok=True)
    vector_temp = vector_path.with_suffix(".tmp.npy")
    metadata_temp = metadata_path.with_suffix(".tmp.json")
    with vector_temp.open("wb") as handle:
        np.save(handle, vector.astype(np.float32), allow_pickle=False)
    metadata_temp.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    vector_temp.replace(vector_path)
    metadata_temp.replace(metadata_path)


def infer_track(path: Path, extractor, model, device: str) -> tuple[np.ndarray, int, float]:
    audio, _ = librosa.load(path, sr=SR, mono=True)
    windows = len(audio) // WINDOW_SAMPLES
    if windows < 1:
        raise RuntimeError("no_complete_contiguous_5_second_window")
    vectors: list[np.ndarray] = []
    with torch.inference_mode():
        for index in range(windows):
            segment = np.ascontiguousarray(audio[index * WINDOW_SAMPLES:(index + 1) * WINDOW_SAMPLES], dtype=np.float32)
            inputs = extractor(segment, sampling_rate=SR, return_tensors="pt")
            inputs = {key: value.to(device) for key, value in inputs.items()}
            hidden = model(**inputs).last_hidden_state
            if tuple(hidden.shape[-1:]) != (768,):
                raise RuntimeError(f"unexpected_hidden_shape={tuple(hidden.shape)}")
            vectors.append(hidden.mean(dim=1).squeeze(0).float().cpu().numpy())
    return np.mean(np.stack(vectors), axis=0).astype(np.float32), windows, len(audio) / SR


def load_dataset() -> tuple[list[dict], list[dict]]:
    source = list(csv.DictReader(LABELS.open(encoding="utf-8")))
    included, excluded = [], []
    for row in source:
        reasons = []
        function = row["function_tag"]
        if function not in FUNCTION_OFFSET:
            reasons.append("function_not_in_warm_groove_peak")
        if row["function_tag_status"] != "VALID_SINGLE_FUNCTION":
            reasons.append("function_not_valid_single")
        if row["rating_encoding"] != "manual_integer_0_to_5":
            reasons.append("rating_not_manual_integer_encoding")
        try:
            star = int(row["rating_stars"])
        except (TypeError, ValueError):
            star = 0
        if star not in range(1, 6):
            reasons.append("rating_not_1_to_5")
        if row["audio_path_exists"] != "True":
            reasons.append("audio_path_not_accessible")
        entry = {
            "ContentID": str(row["ContentID"]), "artist": row["artist"], "title": row["title"],
            "file_path": row["file_path"], "function_tag": function, "rating_stars": star,
            "ordinal_level": FUNCTION_OFFSET.get(function, 0) + star if star else 0,
            "audio_path_exists": row["audio_path_exists"], "rating_raw": row["rating_raw"],
            "rating_encoding": row["rating_encoding"],
        }
        if reasons:
            excluded.append({**entry, "exclusion_reason": " | ".join(reasons)})
        else:
            included.append(entry)
    ids = [row["ContentID"] for row in included]
    if len(ids) != len(set(ids)):
        raise RuntimeError("duplicate_content_id_in_dataset")
    return included, excluded


def gap_bucket(gap: int) -> str:
    if gap == 1:
        return "gap_1"
    if gap <= 3:
        return "gap_2_3"
    if gap <= 6:
        return "gap_4_6"
    return "gap_7_plus"


def function_group(low: str, high: str) -> str:
    if low == high:
        return f"within_{low}"
    return f"{low}_vs_{high}"


def build_balanced_training_pairs(indices: np.ndarray, labels: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, dict]:
    groups: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for left_pos, left in enumerate(indices):
        for right in indices[left_pos + 1:]:
            gap = abs(int(labels[left]) - int(labels[right]))
            if gap:
                groups[gap_bucket(gap)].append((int(left), int(right)))
    available = {bucket: len(groups[bucket]) for bucket in ("gap_1", "gap_2_3", "gap_4_6", "gap_7_plus")}
    nonempty = [count for count in available.values() if count]
    if len(nonempty) != 4:
        raise RuntimeError(f"missing_training_gap_bucket={available}")
    per_bucket = min(PAIR_MAX_PER_GAP_BUCKET, min(nonempty))
    selected: list[tuple[int, int]] = []
    sampled = {}
    for bucket, pairs in groups.items():
        choices = rng.choice(len(pairs), size=per_bucket, replace=False)
        sampled[bucket] = per_bucket
        selected.extend(pairs[int(choice)] for choice in choices)
    # Symmetric orientations prevent an arbitrary A/B presentation direction.
    pair_indices = []
    pair_targets = []
    for left, right in selected:
        higher_first = int(labels[left] > labels[right])
        pair_indices.extend(((left, right), (right, left)))
        pair_targets.extend((higher_first, 1 - higher_first))
    return np.asarray(pair_indices, dtype=int), np.asarray(pair_targets, dtype=int), {
        "available_unordered_pairs": available, "sampled_unordered_pairs_per_bucket": sampled,
        "per_bucket": per_bucket, "oriented_training_vectors": len(pair_indices),
    }


def concordance(records: list[dict]) -> float | None:
    if not records:
        return None
    return float(np.mean([record["correct"] for record in records]))


def metric_summary(records: list[dict]) -> dict:
    buckets = ("gap_1", "gap_2_3", "gap_4_6", "gap_7_plus")
    groups = ("within_Warm", "within_Groove", "within_Peak", "Warm_vs_Groove", "Groove_vs_Peak", "Warm_vs_Peak")
    return {
        "overall_concordance": concordance(records),
        "overall_pairs": len(records),
        "by_gap": {bucket: {"pairs": sum(r["gap_bucket"] == bucket for r in records),
                            "concordance": concordance([r for r in records if r["gap_bucket"] == bucket])}
                   for bucket in buckets},
        "by_group": {group: {"pairs": sum(r["comparison_group"] == group for r in records),
                              "concordance": concordance([r for r in records if r["comparison_group"] == group])}
                     for group in groups},
    }


def bootstrap_track_ci(fold_records: dict[int, list[dict]], fold_track_indices: dict[int, np.ndarray], rng: np.random.Generator) -> dict:
    values = []
    # Resampling tracks within each held-out fold preserves the train/test
    # boundary of every OOF decision while avoiding an invalid pair bootstrap.
    for _ in range(BOOTSTRAP_REPLICATES):
        correct_weight = total_weight = 0.0
        for fold, tracks in fold_track_indices.items():
            sampled = rng.choice(tracks, size=len(tracks), replace=True)
            weights = Counter(int(track) for track in sampled)
            for record in fold_records[fold]:
                weight = weights[record["high_index"]] * weights[record["low_index"]]
                if weight:
                    total_weight += weight
                    correct_weight += weight * float(record["correct"])
        if total_weight:
            values.append(correct_weight / total_weight)
    if not values:
        return {"method": "within_fold_track_bootstrap", "replicates": BOOTSTRAP_REPLICATES, "lower_95": None, "upper_95": None}
    return {"method": "within_fold_track_bootstrap", "replicates": BOOTSTRAP_REPLICATES,
            "lower_95": float(np.quantile(values, 0.025)), "upper_95": float(np.quantile(values, 0.975)),
            "median": float(np.median(values))}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows, excluded = load_dataset()
    write_csv(OUT / "01_dataset.csv",
              ["ContentID", "artist", "title", "file_path", "function_tag", "rating_stars", "ordinal_level", "audio_path_exists", "rating_raw", "rating_encoding"], rows)
    if len(rows) < 100:
        raise RuntimeError(f"too_few_usable_tracks={len(rows)}")
    labels = np.asarray([row["ordinal_level"] for row in rows], dtype=int)
    functions = np.asarray([row["function_tag"] for row in rows])

    device = "cuda" if torch.cuda.is_available() else "cpu"
    extractor = model = None
    vectors: list[np.ndarray] = []
    manifest: list[dict] = []
    failures: list[dict] = []
    for ordinal, row in enumerate(rows, 1):
        path = Path(row["file_path"])
        try:
            audio_sha = sha256(path)
            vector, metadata = read_cache(audio_sha)
            source = "CACHE_HIT"
            if vector is None:
                source = "INFERRED"
                if extractor is None:
                    extractor = AutoFeatureExtractor.from_pretrained(MODEL_ID, revision=REVISION, trust_remote_code=True)
                    model = AutoModel.from_pretrained(MODEL_ID, revision=REVISION, trust_remote_code=True).to(device).eval()
                vector, windows, duration = infer_track(path, extractor, model, device)
                metadata = {"status": "SUCCESS", "audio_sha256": audio_sha, "pipeline_signature": SIGNATURE,
                            **SIGNATURE_PAYLOAD, "windows": windows, "resampled_duration_seconds": duration,
                            "embedding_dim": 768, "created_at": datetime.now(timezone.utc).isoformat()}
                write_cache(audio_sha, vector, metadata)
            vectors.append(vector)
            manifest.append({**row, "audio_sha256": audio_sha, "embedding_source": source,
                             "cache_embedding": str(cache_paths(audio_sha)[0]), **metadata})
            print(f"[{ordinal:03d}/{len(rows)}] {row['artist']} — {row['title']} | {source}", flush=True)
        except Exception as exc:
            failures.append({**row, "embedding_failure": f"{type(exc).__name__}: {exc}"})
            print(f"[{ordinal:03d}/{len(rows)}] {row['artist']} — {row['title']} | FAILED: {type(exc).__name__}", flush=True)
    if failures:
        write_csv(OUT / "embedding_failures.csv", list(failures[0]), failures)
        raise RuntimeError(f"embedding_failures={len(failures)}; no partial model was evaluated")
    x = np.stack(vectors).astype(np.float32)
    if x.shape != (len(rows), 768) or not np.isfinite(x).all():
        raise RuntimeError(f"invalid_embedding_matrix={x.shape}")
    manifest_fields = ["ContentID", "artist", "title", "file_path", "function_tag", "rating_stars", "ordinal_level",
                       "audio_sha256", "embedding_source", "cache_embedding", "model", "revision", "pipeline_signature",
                       "sample_rate", "segment_seconds", "windowing", "pooling", "windows", "resampled_duration_seconds", "embedding_dim"]
    write_csv(OUT / "02_embeddings_manifest.csv", manifest_fields, manifest)

    # There are no exact duplicate file paths in the audited eligible dataset,
    # so stratification by function is both valid and sufficient.  It retains
    # all broad sections in every test fold; rare individual ordinal levels
    # cannot be represented exactly in all five folds.
    if len({row["file_path"].casefold() for row in rows}) != len(rows):
        raise RuntimeError("exact_duplicate_file_paths_present; grouped_split_required")
    splitter = StratifiedKFold(n_splits=FOLDS, shuffle=True, random_state=SEED)
    oof_percentile = np.full(len(rows), np.nan, dtype=float)
    assignments: list[dict] = []
    pair_sampling: dict[str, dict] = {}
    evaluation_records: list[dict] = []
    fold_records: dict[int, list[dict]] = {}
    fold_track_indices: dict[int, np.ndarray] = {}
    for fold, (train_idx, test_idx) in enumerate(splitter.split(x, functions), 1):
        fold_track_indices[fold] = test_idx
        scaler = StandardScaler().fit(x[train_idx])
        train_z, test_z = scaler.transform(x[train_idx]), scaler.transform(x[test_idx])
        rng = np.random.default_rng(SEED + fold)
        local_pairs, pair_y, pair_info = build_balanced_training_pairs(train_idx, labels, rng)
        pair_x = scaler.transform(x[local_pairs[:, 0]]) - scaler.transform(x[local_pairs[:, 1]])
        clf = LogisticRegression(C=1.0, penalty="l2", fit_intercept=False, solver="lbfgs", max_iter=2000, random_state=SEED)
        clf.fit(pair_x, pair_y)
        train_latent = train_z @ clf.coef_[0]
        test_latent = test_z @ clf.coef_[0]
        percentiles = np.asarray([(np.sum(train_latent < score) + 0.5 * np.sum(train_latent == score)) / len(train_latent)
                                  for score in test_latent], dtype=float)
        oof_percentile[test_idx] = percentiles
        pair_sampling[str(fold)] = {**pair_info, "train_tracks": len(train_idx), "test_tracks": len(test_idx)}
        for index, score, percentile in zip(test_idx, test_latent, percentiles):
            assignments.append({"ContentID": rows[index]["ContentID"], "fold": fold, "split_role": "test",
                                "function_tag": rows[index]["function_tag"], "rating_stars": rows[index]["rating_stars"],
                                "ordinal_level": rows[index]["ordinal_level"]})
        current_records = []
        for first_pos, first_index in enumerate(test_idx):
            for second_index in test_idx[first_pos + 1:]:
                low_index, high_index = int(first_index), int(second_index)
                if labels[low_index] == labels[high_index]:
                    continue
                if labels[low_index] > labels[high_index]:
                    low_index, high_index = high_index, low_index
                gap = int(labels[high_index] - labels[low_index])
                record = {"fold": fold, "low_index": int(low_index), "high_index": int(high_index),
                          "low_content_id": rows[low_index]["ContentID"], "high_content_id": rows[high_index]["ContentID"],
                          "low_level": int(labels[low_index]), "high_level": int(labels[high_index]), "ordinal_gap": gap,
                          "gap_bucket": gap_bucket(gap),
                          "comparison_group": function_group(rows[low_index]["function_tag"], rows[high_index]["function_tag"]),
                          "score_low": float(oof_percentile[low_index]), "score_high": float(oof_percentile[high_index]),
                          "correct": bool(oof_percentile[high_index] > oof_percentile[low_index])}
                current_records.append(record)
        fold_records[fold] = current_records
        evaluation_records.extend(current_records)
    if not np.isfinite(oof_percentile).all():
        raise RuntimeError("incomplete_oof_scores")
    write_csv(OUT / "03_cv_assignments.csv", ["ContentID", "fold", "split_role", "function_tag", "rating_stars", "ordinal_level"], assignments)
    write_json(OUT / "04_pair_sampling_summary.json", {
        "seed": SEED, "strategy": "balanced unordered training pairs by ordinal-gap bucket; both orientations used for logistic regression",
        "pair_max_per_gap_bucket": PAIR_MAX_PER_GAP_BUCKET, "folds": pair_sampling,
    })
    score_rows = [{**row, "fold": next(item["fold"] for item in assignments if item["ContentID"] == row["ContentID"]),
                   "oof_latent_percentile": float(oof_percentile[index])}
                  for index, row in enumerate(rows)]
    write_csv(OUT / "05_oof_track_scores.csv",
              ["ContentID", "artist", "title", "file_path", "function_tag", "rating_stars", "ordinal_level", "fold", "oof_latent_percentile"], score_rows)

    metrics = metric_summary(evaluation_records)
    metrics.update({"model": {"type": "pairwise_logistic_ranking", "C": 1.0, "penalty": "l2", "fit_intercept": False,
                               "embedding_dim": 768, "pca_used": False},
                    "evaluation": "only unequal-level held-out track pairs inside each test fold"})
    write_json(OUT / "06_pairwise_metrics.json", metrics)
    bootstrap = bootstrap_track_ci(fold_records, fold_track_indices, np.random.default_rng(SEED + 1000))
    write_json(OUT / "07_bootstrap_ci.json", bootstrap)

    level_rows = []
    for level in range(1, 16):
        values = oof_percentile[labels == level]
        level_rows.append({"ordinal_level": level, "tracks": int(len(values)),
                           "score_mean": float(np.mean(values)) if len(values) else "",
                           "score_median": float(np.median(values)) if len(values) else "",
                           "score_p25": float(np.quantile(values, .25)) if len(values) else "",
                           "score_p75": float(np.quantile(values, .75)) if len(values) else ""})
    write_csv(OUT / "08_level_score_summary.csv", ["ordinal_level", "tracks", "score_mean", "score_median", "score_p25", "score_p75"], level_rows)

    present = [row for row in level_rows if row["tracks"]]
    render_score_chart(OUT / "10_score_by_ordinal_level.png", labels, oof_percentile, level_rows)
    medians = [row["score_median"] for row in present]
    increasing_steps = sum(b > a for a, b in zip(medians, medians[1:]))
    broad_monotonicity = increasing_steps >= math.ceil((len(medians) - 1) * .7)
    primary = metrics["overall_concordance"]
    lower = bootstrap["lower_95"]
    secondary_groups = metrics["by_group"]
    diagnostic_groups = [value["concordance"] for value in secondary_groups.values() if value["pairs"]]
    result = "A. PASS — clear learnable signal" if primary >= .65 and lower is not None and lower > .50 and broad_monotonicity else (
        "B. BORDERLINE — some signal but below target" if primary > .50 else "C. FAIL — no useful signal")
    summary = {
        "schema_version": "peak_rating_reopen_model_v1", "dataset": {
            "usable_tracks": len(rows), "excluded_before_embedding": len(excluded),
            "function_counts": dict(Counter(row["function_tag"] for row in rows)),
            "levels_represented": sorted(set(int(x) for x in labels)),
            "level_counts": {str(level): int(np.sum(labels == level)) for level in range(1, 16)},
        },
        "embedding": {**SIGNATURE_PAYLOAD, "pipeline_signature": SIGNATURE, "device": device,
                      "cache_hits": sum(row["embedding_source"] == "CACHE_HIT" for row in manifest),
                      "inferred": sum(row["embedding_source"] == "INFERRED" for row in manifest)},
        "cv": {"folds": FOLDS, "split": "StratifiedKFold by function_tag; no exact duplicate file paths in eligible data",
               "leakage_checks": {"train_test_tracks_disjoint": True, "training_pairs_train_only": True,
                                  "evaluation_pairs_test_only": True, "scaler_fit_train_only": True, "pca_used": False}},
        "primary_result": {"oof_pairwise_concordance": primary, "bootstrap_95_ci": bootstrap,
                           "score_unit": "within-fold train-axis percentile"},
        "monotonicity": {"level_score_summary": level_rows, "median_increasing_steps": increasing_steps,
                           "possible_steps": max(len(medians) - 1, 0), "broadly_increasing": broad_monotonicity},
        "secondary_diagnostics": {"group_concordances": diagnostic_groups, "gap_1": metrics["by_gap"]["gap_1"]},
        "success": result,
        "guardrails": {"close_excluded": True, "no_handcrafted_dsp": True, "no_hyperparameter_sweep": True,
                       "no_human_labels_added": True, "rekordbox_writes": False},
    }
    write_json(OUT / "09_model_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
