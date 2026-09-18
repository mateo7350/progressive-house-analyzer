"""Frozen MERT preference-learning diagnostic POC (no product integration)."""
from __future__ import annotations

import csv
import hashlib
import json
import platform
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import librosa
import numpy as np
import torch
import transformers
from sklearn.decomposition import PCA
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from transformers import AutoFeatureExtractor, AutoModel

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "peak_appropriateness_mert_poc_v1"
CACHE = OUT / "embedding_cache"
MANIFEST = ROOT / "output" / "rhythmic_energy_batch_v1" / "playlist_rating_validation_manifest.json"
PAIR_SOURCE = ROOT / "output" / "track_energy_poc_v1" / "playlist_rating_validation_20260913" / "pairwise_candidates.json"
RESPONSES = ROOT / "output" / "track_energy_poc_v1" / "playlist_rating_validation_20260913" / "human_validation" / "responses .json"

MODEL_ID = "m-a-p/MERT-v1-95M"
REVISION = "12af15fef9d0ac838c3f475bfbbf26d2060dd4f5"
SR = 24000
SEGMENT_SECONDS = 5.0
SEGMENT_SAMPLES = int(SR * SEGMENT_SECONDS)
POOLING = "final_last_hidden_state temporal arithmetic mean per 5.0s window; track arithmetic mean"
SIGNATURE_INPUT = {"model": MODEL_ID, "revision": REVISION, "sample_rate": SR,
                   "segment_seconds": SEGMENT_SECONDS, "windowing": "contiguous_no_overlap_from_t0_discard_residual",
                   "pooling": POOLING}
PIPELINE_SIGNATURE = hashlib.sha256(json.dumps(SIGNATURE_INPUT, sort_keys=True).encode()).hexdigest()


def dump_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def csv_write(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise RuntimeError(f"Refusing empty CSV {path.name}")
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()), extrasaction="ignore")
        writer.writeheader(); writer.writerows(rows)


def track_name(t: dict) -> str:
    return (f"{t.get('artist') or ''} — {t.get('title') or ''}").strip(" —")


def cache_paths(audio_sha: str) -> tuple[Path, Path]:
    base = CACHE / audio_sha / PIPELINE_SIGNATURE
    return base.with_suffix(".npy"), base.with_suffix(".json")


def valid_cached_embedding(audio_sha: str) -> tuple[np.ndarray | None, dict | None]:
    vec_path, meta_path = cache_paths(audio_sha)
    if not vec_path.exists() or not meta_path.exists(): return None, None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        vec = np.load(vec_path, allow_pickle=False)
        if (meta.get("status") != "SUCCESS" or meta.get("audio_sha256") != audio_sha or
            meta.get("pipeline_signature") != PIPELINE_SIGNATURE or vec.shape != (768,) or
            not np.isfinite(vec).all()):
            return None, None
        return vec.astype(np.float32, copy=False), meta
    except Exception:
        return None, None


def atomic_cache(audio_sha: str, vec: np.ndarray, meta: dict) -> None:
    vec_path, meta_path = cache_paths(audio_sha); vec_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_vec = vec_path.with_suffix(".tmp.npy"); tmp_meta = meta_path.with_suffix(".tmp.json")
    with tmp_vec.open("wb") as f: np.save(f, vec.astype(np.float32), allow_pickle=False)
    tmp_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp_vec.replace(vec_path); tmp_meta.replace(meta_path)


def make_embedding(path: Path, extractor, model, device: str) -> tuple[np.ndarray, int, float]:
    # Entire-file 24 kHz mono resampling ensures deterministic contiguous windows at t=0.
    audio, _ = librosa.load(path, sr=SR, mono=True)
    n_windows = len(audio) // SEGMENT_SAMPLES
    if n_windows < 1: raise RuntimeError("no complete 5.0s window")
    vectors: list[np.ndarray] = []
    with torch.inference_mode():
        for idx in range(n_windows):
            segment = np.ascontiguousarray(audio[idx * SEGMENT_SAMPLES:(idx + 1) * SEGMENT_SAMPLES], dtype=np.float32)
            inputs = extractor(segment, sampling_rate=SR, return_tensors="pt")
            inputs = {k: v.to(device) for k, v in inputs.items()}
            output = model(**inputs)
            hidden = output.last_hidden_state
            if hidden.shape[-1] != 768: raise RuntimeError(f"unexpected hidden dimension {hidden.shape}")
            vectors.append(hidden.mean(dim=1).squeeze(0).float().cpu().numpy())
    return np.mean(np.stack(vectors), axis=0).astype(np.float32), n_windows, len(audio) / SR


def extract_unique_labels(tracks_by_id: dict[str, dict]) -> list[dict]:
    source = json.loads(PAIR_SOURCE.read_text(encoding="utf-8"))
    answers = json.loads(RESPONSES.read_text(encoding="utf-8"))["responses"]
    by_id = {f"{r['candidate']}__{r['phase']}__{r['pair']}": r for r in source}
    if len(source) != 18 or len(answers) != 18 or len(by_id) != 18:
        raise RuntimeError("expected exactly 18 source presentations and 18 answers")
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for answer in answers:
        item = by_id.get(answer["pair_id"])
        if item is None: raise RuntimeError(f"answer refers to unknown pair {answer['pair_id']}")
        a, b = item["track_A"], item["track_B"]
        ids = tuple(sorted((str(a["content_id"]), str(b["content_id"])), key=int))
        selection = answer.get("selected_track_identity")
        relation = "SIMILAR" if answer["answer"] == "SIMILAR" else "DIRECTIONAL"
        if relation == "DIRECTIONAL" and selection not in ids: raise RuntimeError(f"invalid selection for {answer['pair_id']}")
        grouped[ids].append({"source_pair_id": answer["pair_id"], "relation": relation, "preferred": selection})
    if len(grouped) != 16: raise RuntimeError(f"expected 16 unique unordered pairs, got {len(grouped)}")
    records = []
    for ids, appearances in sorted(grouped.items(), key=lambda x: tuple(map(int, x[0]))):
        rels = {x["relation"] for x in appearances}; prefs = {x["preferred"] for x in appearances if x["preferred"]}
        if len(rels) != 1 or ("DIRECTIONAL" in rels and len(prefs) != 1):
            raise RuntimeError(f"inconsistent duplicate human answer for pair {ids}")
        i, j = ids; relation = rels.pop(); preferred = next(iter(prefs), "")
        if i not in tracks_by_id or j not in tracks_by_id: raise RuntimeError(f"pair track missing from 30 manifest: {ids}")
        records.append({"unique_pair_id": f"{i}__{j}", "track_i_content_id": i, "track_i": track_name(tracks_by_id[i]),
                        "track_j_content_id": j, "track_j": track_name(tracks_by_id[j]), "relation": relation,
                        "human_preferred_content_id": preferred, "target_i_preferred": (1 if preferred == i else 0) if relation == "DIRECTIONAL" else "",
                        "source_presentations": " | ".join(x["source_pair_id"] for x in appearances)})
    if sum(r["relation"] == "DIRECTIONAL" for r in records) != 13 or sum(r["relation"] == "SIMILAR" for r in records) != 3:
        raise RuntimeError("expected 13 directional and 3 similar unique labels")
    return records


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True); CACHE.mkdir(parents=True, exist_ok=True)
    config = {"schema_version": "peak_appropriateness_mert_poc_v1", **SIGNATURE_INPUT,
              "pipeline_signature": PIPELINE_SIGNATURE, "pca_components": 3,
              "pca_scaling": "StandardScaler fit over all 30 unlabeled library tracks (transductive)",
              "logistic_regression": {"penalty": "l2", "C": 0.1, "fit_intercept": False, "solver": "lbfgs", "max_iter": 1000},
              "cv": "leave-one-unique-directional-pair-out; augmented reverse orientation excluded with held-out pair"}
    dump_json(OUT / "config.json", config)
    env = {"python": sys.version, "platform": platform.platform(), "torch": torch.__version__, "transformers": transformers.__version__,
           "cuda_runtime": torch.version.cuda, "cuda_available": torch.cuda.is_available(),
           "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None, "model": MODEL_ID, "revision": REVISION}
    dump_json(OUT / "environment.json", env)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")); entries = manifest["entries"]
    if len(entries) != 30 or not all(e.get("path_exists") for e in entries): raise RuntimeError("expected 30 valid manifest entries")
    tracks_by_id = {str(e["content_id"]): e for e in entries}
    labels = extract_unique_labels(tracks_by_id)
    csv_write(OUT / "unique_pair_labels.csv", labels)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    extractor = model = None; embedding_rows = []; vectors = []
    for pos, entry in enumerate(entries, 1):
        path = Path(entry["folder_path"]); audio_sha = sha256(path)
        vec, metadata = valid_cached_embedding(audio_sha)
        cache_status = "HIT"
        if vec is None:
            cache_status = "MISS"
            if extractor is None:
                extractor = AutoFeatureExtractor.from_pretrained(MODEL_ID, revision=REVISION, trust_remote_code=True)
                model = AutoModel.from_pretrained(MODEL_ID, revision=REVISION, trust_remote_code=True).to(device).eval()
            vec, windows, duration = make_embedding(path, extractor, model, device)
            metadata = {"status": "SUCCESS", "audio_sha256": audio_sha, "pipeline_signature": PIPELINE_SIGNATURE,
                        "model": MODEL_ID, "revision": REVISION, "sample_rate": SR, "segment_seconds": SEGMENT_SECONDS,
                        "windows": windows, "resampled_duration_seconds": duration, "embedding_dim": int(vec.shape[0]),
                        "created_at": datetime.now(timezone.utc).isoformat()}
            atomic_cache(audio_sha, vec, metadata)
        print(f"[{pos:02d}/30] {track_name(entry)} {cache_status}", flush=True)
        embedding_rows.append({"content_id": str(entry["content_id"]), "artist": entry.get("artist", ""), "title": entry.get("title", ""),
                               "folder_path": entry["folder_path"], "audio_sha256": audio_sha, "cache_status": cache_status,
                               "cache_embedding": str(cache_paths(audio_sha)[0]), **metadata})
        vectors.append(vec)
    matrix = np.stack(vectors).astype(np.float32)
    if matrix.shape != (30, 768) or not np.isfinite(matrix).all(): raise RuntimeError(f"unexpected embedding matrix {matrix.shape}")
    np.save(OUT / "track_embeddings.npy", matrix, allow_pickle=False)
    dump_json(OUT / "embedding_manifest.json", {"schema_version": "mert_embedding_manifest_v1", "cache_root": str(CACHE), "tracks": embedding_rows})

    pca = PCA(n_components=3, svd_solver="full").fit(matrix)
    coordinates = pca.transform(matrix); scaler = StandardScaler().fit(coordinates); z = scaler.transform(coordinates)
    pca_rows = []
    for entry, raw, standard in zip(entries, coordinates, z):
        pca_rows.append({"content_id": str(entry["content_id"]), "artist": entry.get("artist", ""), "title": entry.get("title", ""),
                         "folder_path": entry["folder_path"], "PC1": raw[0], "PC2": raw[1], "PC3": raw[2],
                         "zPC1": standard[0], "zPC2": standard[1], "zPC3": standard[2]})
    csv_write(OUT / "track_pca_coordinates.csv", pca_rows)
    ratios = pca.explained_variance_ratio_.tolist()
    dump_json(OUT / "pca_summary.json", {"components": 3, "explained_variance_ratio": {"PC1": ratios[0], "PC2": ratios[1], "PC3": ratios[2]},
                                            "cumulative_explained_variance": float(sum(ratios)),
                                            "scaler": {"mean": scaler.mean_.tolist(), "scale": scaler.scale_.tolist()},
                                            "design": "PCA and scaling fit on all 30 unlabeled library tracks; transductive within-library diagnostic, not out-of-library generalization."})
    index = {str(e["content_id"]): idx for idx, e in enumerate(entries)}
    directional = [r for r in labels if r["relation"] == "DIRECTIONAL"]; similar = [r for r in labels if r["relation"] == "SIMILAR"]
    predictions = []; all_weights = []
    for fold, held in enumerate(directional, 1):
        train = [r for r in directional if r["unique_pair_id"] != held["unique_pair_id"]]
        x, y = [], []
        for r in train:
            diff = z[index[r["track_i_content_id"]]] - z[index[r["track_j_content_id"]]]; target = int(r["target_i_preferred"])
            x += [diff, -diff]; y += [target, 1-target]
        clf = LogisticRegression(penalty="l2", C=0.1, fit_intercept=False, solver="lbfgs", max_iter=1000, random_state=0).fit(np.asarray(x), y)
        all_weights.append(clf.coef_[0])
        diff = z[index[held["track_i_content_id"]]] - z[index[held["track_j_content_id"]]]
        prob_i = float(clf.predict_proba(diff.reshape(1, -1))[0, 1]); decision = float(clf.decision_function(diff.reshape(1, -1))[0])
        predicted = held["track_i_content_id"] if prob_i >= 0.5 else held["track_j_content_id"]
        preferred = held["human_preferred_content_id"]
        training_ids = {r[k] for r in train for k in ("track_i_content_id", "track_j_content_id")}
        predictions.append({"fold": fold, **held, "probability_track_i_preferred": prob_i, "decision_value_track_i_minus_j": decision,
                            "predicted_preferred_content_id": predicted, "predicted_preferred_track": track_name(tracks_by_id[predicted]),
                            "correct": predicted == preferred, "heldout_track_i_in_training": held["track_i_content_id"] in training_ids,
                            "heldout_track_j_in_training": held["track_j_content_id"] in training_ids})
    csv_write(OUT / "cv_predictions.csv", predictions)
    # Full directional fit is descriptive only for SIMILAR score differences; never used for CV metrics.
    Xall=[]; yall=[]
    for r in directional:
        diff=z[index[r["track_i_content_id"]]]-z[index[r["track_j_content_id"]]]; target=int(r["target_i_preferred"])
        Xall += [diff, -diff]; yall += [target, 1-target]
    full = LogisticRegression(penalty="l2", C=0.1, fit_intercept=False, solver="lbfgs", max_iter=1000, random_state=0).fit(np.asarray(Xall), yall)
    scores = z @ full.coef_[0]
    similar_rows=[]
    for r in similar:
        si=float(scores[index[r["track_i_content_id"]]]); sj=float(scores[index[r["track_j_content_id"]]])
        similar_rows.append({**r, "track_i_linear_score": si, "track_j_linear_score": sj, "absolute_predicted_score_difference": abs(si-sj),
                             "note": "descriptive only; full directional fit after CV; no Similar threshold or accuracy"})
    csv_write(OUT / "similar_pair_analysis.csv", similar_rows)
    correct=sum(bool(r["correct"]) for r in predictions); total=len(predictions)
    summary={"schema_version":"peak_appropriateness_mert_poc_v1", "model":MODEL_ID, "revision":REVISION, "device":device,
             "embedding_dim":768, "pca":{"pc1_variance":ratios[0],"pc2_variance":ratios[1],"pc3_variance":ratios[2],"cumulative_variance":sum(ratios),
                    "transductive_library_design":True}, "data":{"tracks":30,"unique_pairs":len(labels),"directional_pairs":len(directional),"similar_pairs":len(similar)},
             "lopo_cv":{"folds":total,"correct":correct,"incorrect":total-correct,"accuracy":correct/total,"random_baseline":0.5,
                        "training_accuracy_reported":False}, "similar":{"rows":similar_rows,"reference_model":"frozen logistic regression full directional data, descriptive only"},
             "license":{"checkpoint":"CC-BY-NC-4.0","commercial_use_assumed":False}, "technical_issues":[]}
    dump_json(OUT / "summary.json", summary)
    print(json.dumps(summary["lopo_cv"], indent=2), flush=True)


if __name__ == "__main__": main()
