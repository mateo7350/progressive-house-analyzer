"""Peak Rating MVP V1: MERT embeddings plus two fixed ordinal baselines.

Only direct anchor stars are used. This script intentionally has no PCA,
no handcrafted DSP, no historic pair labels, and no Rekordbox access.
"""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import librosa
import numpy as np
import torch
from scipy.stats import spearmanr
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.preprocessing import StandardScaler
from transformers import AutoFeatureExtractor, AutoModel

ROOT = Path(__file__).resolve().parents[2]
RESPONSES = ROOT / "output" / "peak_rating_mvp_v1" / "anchor_elicitation" / "anchor_responses.json"
OUT = ROOT / "output" / "peak_rating_mvp_v1" / "model_v1"
LEGACY_CACHE = ROOT / "output" / "peak_appropriateness_mert_poc_v1" / "embedding_cache"
MODEL_ID = "m-a-p/MERT-v1-95M"
REVISION = "12af15fef9d0ac838c3f475bfbbf26d2060dd4f5"
SR = 24000
WINDOW_SECONDS = 5.0
WINDOW_SAMPLES = int(SR * WINDOW_SECONDS)
SIGNATURE_PAYLOAD = {
    "model": MODEL_ID, "revision": REVISION, "sample_rate": SR,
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


def cache_paths(audio_sha: str) -> tuple[Path, Path]:
    stem = LEGACY_CACHE / audio_sha / SIGNATURE
    return stem.with_suffix(".npy"), stem.with_suffix(".json")


def read_compatible_cache(audio_sha: str) -> tuple[np.ndarray | None, dict | None]:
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
    metadata_temp.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    vector_temp.replace(vector_path)
    metadata_temp.replace(metadata_path)


def infer_track(path: Path, extractor, model, device: str) -> tuple[np.ndarray, int, float]:
    audio, _ = librosa.load(path, sr=SR, mono=True)
    windows = len(audio) // WINDOW_SAMPLES
    if windows < 1:
        raise RuntimeError("no complete contiguous 5-second window")
    parts: list[np.ndarray] = []
    with torch.inference_mode():
        for index in range(windows):
            segment = np.ascontiguousarray(audio[index * WINDOW_SAMPLES:(index + 1) * WINDOW_SAMPLES], dtype=np.float32)
            inputs = extractor(segment, sampling_rate=SR, return_tensors="pt")
            inputs = {key: value.to(device) for key, value in inputs.items()}
            hidden = model(**inputs).last_hidden_state
            if tuple(hidden.shape[-1:]) != (768,):
                raise RuntimeError(f"unexpected MERT hidden shape: {tuple(hidden.shape)}")
            parts.append(hidden.mean(dim=1).squeeze(0).float().cpu().numpy())
    return np.mean(np.stack(parts), axis=0).astype(np.float32), windows, len(audio) / SR


def anchors() -> list[dict]:
    payload = json.loads(RESPONSES.read_text(encoding="utf-8"))
    records = payload.get("responses")
    if not isinstance(records, list) or len(records) != 30:
        raise RuntimeError("expected exactly 30 anchor response records")
    ids = set()
    output = []
    for record in records:
        content_id = str(record.get("ContentID", ""))
        star = record.get("selected_star")
        if not content_id or content_id in ids:
            raise RuntimeError("missing or duplicate ContentID in anchor responses")
        ids.add(content_id)
        if star == "SKIP":
            continue
        if not isinstance(star, int) or star not in (1, 2, 3, 4, 5):
            raise RuntimeError(f"invalid anchor star for {content_id}: {star!r}")
        path = Path(str(record.get("path", "")))
        if not path.is_file():
            raise RuntimeError(f"anchor audio missing: {path}")
        output.append({"ContentID": content_id, "artist": str(record.get("artist", "")), "title": str(record.get("title", "")),
                       "path": str(path), "star": star, "presentation_order": int(record.get("presentation_order", 0))})
    distribution = {star: sum(row["star"] == star for row in output) for star in range(1, 6)}
    if len(output) != 29 or distribution != {1: 3, 2: 4, 3: 9, 4: 8, 5: 5}:
        raise RuntimeError(f"unexpected usable anchor labels: n={len(output)}, distribution={distribution}")
    return sorted(output, key=lambda row: row["presentation_order"])


def star_from_continuous(value: float) -> int:
    return int(np.clip(np.floor(value + 0.5), 1, 5))


def ordinal_metrics(true: np.ndarray, continuous: np.ndarray) -> dict:
    clipped = np.clip(continuous, 1.0, 5.0)
    stars = np.asarray([star_from_continuous(value) for value in clipped])
    rho = spearmanr(true, clipped).statistic
    return {"spearman": None if not np.isfinite(rho) else float(rho),
            "mae": float(np.mean(np.abs(clipped - true))),
            "exact_accuracy": float(np.mean(stars == true)),
            "within_1_accuracy": float(np.mean(np.abs(stars - true) <= 1)),
            "predicted_stars": stars, "clipped_scores": clipped}


def training_pair_data(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    diffs: list[np.ndarray] = []
    targets: list[int] = []
    for first in range(len(y)):
        for second in range(first + 1, len(y)):
            if y[first] == y[second]:
                continue
            difference = x[first] - x[second]
            preferred_first = int(y[first] > y[second])
            diffs.extend((difference, -difference))
            targets.extend((preferred_first, 1 - preferred_first))
    return np.asarray(diffs), np.asarray(targets)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = anchors()
    label_fields = ["ContentID", "artist", "title", "path", "star", "presentation_order"]
    write_csv(OUT / "anchor_labels.csv", label_fields, rows)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    extractor = model = None
    matrix_parts: list[np.ndarray] = []
    manifest: list[dict] = []
    for number, row in enumerate(rows, 1):
        path = Path(row["path"])
        audio_sha = sha256(path)
        vector, metadata = read_compatible_cache(audio_sha)
        status = "CACHE_HIT"
        if vector is None:
            status = "INFERRED"
            if extractor is None:
                extractor = AutoFeatureExtractor.from_pretrained(MODEL_ID, revision=REVISION, trust_remote_code=True)
                model = AutoModel.from_pretrained(MODEL_ID, revision=REVISION, trust_remote_code=True).to(device).eval()
            vector, windows, duration = infer_track(path, extractor, model, device)
            metadata = {"status": "SUCCESS", "audio_sha256": audio_sha, "pipeline_signature": SIGNATURE,
                        "model": MODEL_ID, "revision": REVISION, "sample_rate": SR, "segment_seconds": WINDOW_SECONDS,
                        "windows": windows, "resampled_duration_seconds": duration, "embedding_dim": 768,
                        "created_at": datetime.now(timezone.utc).isoformat()}
            write_cache(audio_sha, vector, metadata)
        print(f"[{number:02d}/29] {row['artist']} — {row['title']} | {status}", flush=True)
        matrix_parts.append(vector)
        manifest.append({**row, "audio_sha256": audio_sha, "embedding_source": status,
                         "cache_embedding": str(cache_paths(audio_sha)[0]), **metadata})
    x = np.stack(matrix_parts).astype(np.float32)
    y = np.asarray([row["star"] for row in rows], dtype=int)
    if x.shape != (29, 768) or not np.isfinite(x).all():
        raise RuntimeError(f"invalid embedding matrix: {x.shape}")
    np.save(OUT / "anchor_embeddings.npy", x, allow_pickle=False)
    manifest_fields = label_fields + ["audio_sha256", "embedding_source", "cache_embedding", "model", "revision", "pipeline_signature", "sample_rate", "segment_seconds", "windows", "resampled_duration_seconds", "embedding_dim"]
    write_csv(OUT / "anchor_embedding_manifest.csv", manifest_fields, manifest)

    ridge_rows: list[dict] = []
    pairwise_rows: list[dict] = []
    ridge_scores = np.empty(len(rows), dtype=float)
    pairwise_scores = np.empty(len(rows), dtype=float)
    for held in range(len(rows)):
        train_mask = np.ones(len(rows), dtype=bool); train_mask[held] = False
        train_x, train_y = x[train_mask], y[train_mask]
        scaler = StandardScaler().fit(train_x)
        train_z = scaler.transform(train_x); held_z = scaler.transform(x[held:held + 1])

        ridge = Ridge(alpha=10.0, fit_intercept=True).fit(train_z, train_y)
        ridge_score = float(ridge.predict(held_z)[0])
        ridge_scores[held] = ridge_score
        ridge_rows.append({**rows[held], "fold": held + 1, "predicted_score_raw": ridge_score,
                           "predicted_score_clipped": float(np.clip(ridge_score, 1, 5)),
                           "predicted_star": star_from_continuous(ridge_score), "true_star": int(y[held]),
                           "absolute_error": abs(float(np.clip(ridge_score, 1, 5)) - int(y[held]))})

        pair_x, pair_y = training_pair_data(train_z, train_y)
        logistic = LogisticRegression(C=0.1, penalty="l2", fit_intercept=False, solver="lbfgs", max_iter=1000, random_state=0).fit(pair_x, pair_y)
        # The learned axis is only ordinal. Map the held score by its empirical
        # percentile among training-anchor scores: 1 + 4 * rank/(n_train).
        train_latent = train_z @ logistic.coef_[0]
        held_latent = float((held_z @ logistic.coef_[0]).item())
        rank = (np.sum(train_latent < held_latent) + 0.5 * np.sum(train_latent == held_latent)) / len(train_latent)
        pair_score = float(1.0 + 4.0 * rank)
        pairwise_scores[held] = pair_score
        pairwise_rows.append({**rows[held], "fold": held + 1, "latent_score": held_latent,
                              "empirical_percentile_training_axis": float(rank), "predicted_score_1_to_5": pair_score,
                              "predicted_star": star_from_continuous(pair_score), "true_star": int(y[held]),
                              "absolute_error": abs(pair_score - int(y[held]))})

    ridge_metrics = ordinal_metrics(y, ridge_scores)
    pair_metrics = ordinal_metrics(y, pairwise_scores)
    # LOTO baseline predicts only the training median. It is reported using the
    # same continuous-to-star conversion but does not use audio or MERT.
    baseline_scores = np.asarray([float(np.median(y[np.arange(len(y)) != held])) for held in range(len(y))])
    baseline_metrics = ordinal_metrics(y, baseline_scores)
    for record, clipped, star in zip(ridge_rows, ridge_metrics["clipped_scores"], ridge_metrics["predicted_stars"]):
        record["predicted_score_clipped"] = float(clipped); record["predicted_star"] = int(star)
    for record, clipped, star in zip(pairwise_rows, pair_metrics["clipped_scores"], pair_metrics["predicted_stars"]):
        record["predicted_score_1_to_5"] = float(clipped); record["predicted_star"] = int(star)
    prediction_fields = label_fields + ["fold", "true_star", "predicted_score_raw", "predicted_score_clipped", "predicted_star", "absolute_error"]
    write_csv(OUT / "loto_predictions_ridge.csv", prediction_fields, ridge_rows)
    pairwise_fields = label_fields + ["fold", "true_star", "latent_score", "empirical_percentile_training_axis", "predicted_score_1_to_5", "predicted_star", "absolute_error"]
    write_csv(OUT / "loto_predictions_pairwise.csv", pairwise_fields, pairwise_rows)

    def means_by_star(scores: np.ndarray) -> dict[str, float]:
        return {str(star): float(np.mean(scores[y == star])) for star in range(1, 6)}

    def increasing(values: dict[str, float]) -> bool:
        sequence = [values[str(star)] for star in range(1, 6)]
        return all(a < b for a, b in zip(sequence, sequence[1:]))

    def json_metrics(metrics: dict) -> dict:
        return {key: value for key, value in metrics.items() if key not in {"predicted_stars", "clipped_scores"}}

    ridge_means = means_by_star(ridge_metrics["clipped_scores"])
    pair_means = means_by_star(pair_metrics["clipped_scores"])
    summary = {
        "schema_version": "peak_rating_mvp_model_v1", "data": {"anchors_used": len(rows), "skipped": 1,
            "star_distribution": {str(star): int(np.sum(y == star)) for star in range(1, 6)}},
        "embedding": {**SIGNATURE_PAYLOAD, "pipeline_signature": SIGNATURE, "embedding_dim": 768, "device": device,
            "cache_hits": sum(m["embedding_source"] == "CACHE_HIT" for m in manifest),
            "inferred": sum(m["embedding_source"] == "INFERRED" for m in manifest)},
        "evaluation": {"unit": "leave-one-track-out", "scaling": "StandardScaler fit only on the 28 training embeddings in each fold",
            "ridge": {"alpha": 10.0, "metrics": json_metrics(ridge_metrics), "mean_prediction_by_true_star": ridge_means,
                      "means_strictly_monotonic": increasing(ridge_means)},
            "pairwise": {"C": 0.1, "fit_intercept": False, "metrics": json_metrics(pair_metrics),
                         "score_mapping": "1 + 4 * empirical percentile of held latent score among 28 training-anchor latent scores",
                         "mean_prediction_by_true_star": pair_means, "means_strictly_monotonic": increasing(pair_means)},
            "trivial_training_median": {"metrics": json_metrics(baseline_metrics)}},
        "guardrails": {"pca_used": False, "dsp_features_used": False, "pairwise_labels_mixed": False,
                       "full_corpus_embedded": False, "hyperparameter_tuning": False, "rekordbox_writes": False},
    }
    (OUT / "evaluation_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
