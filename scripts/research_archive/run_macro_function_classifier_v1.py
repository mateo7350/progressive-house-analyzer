"""OOF MERT classification of the user-defined macro-function labels.

Uses only the frozen dataset and compatible cached embeddings from the prior
reopen experiment.  No audio is opened and Rekordbox is never accessed.
"""
from __future__ import annotations

import csv
import json
import struct
import zlib
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, f1_score, precision_recall_fscore_support
from sklearn.model_selection import StratifiedKFold
from sklearn.preprocessing import StandardScaler


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "output" / "peak_rating_reopen_model_v1"
OUT = ROOT / "output" / "macro_function_classifier_v1"
CLASSES = ("Warm", "Groove", "Peak")
CLASS_ORDER = {name: index for index, name in enumerate(CLASSES)}
FOLDS, SEED, BOOTSTRAP_REPLICATES = 5, 20260914, 2000


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader(); writer.writerows(rows)


def write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_png(path: Path, width: int, height: int, pixels: bytearray) -> None:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    raw = b"".join(b"\x00" + bytes(pixels[y * width * 3:(y + 1) * width * 3]) for y in range(height))
    payload = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    path.write_bytes(payload + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def render_confusion(path: Path, matrix: np.ndarray) -> None:
    """Dependency-free 3x3 heatmap; labels remain explicit in the CSV."""
    width = height = 720; canvas = bytearray([250, 250, 252]) * (width * height)
    margin, cell = 90, 180; maximum = max(int(matrix.max()), 1)
    def pixel(x: int, y: int, color: tuple[int, int, int]) -> None:
        if 0 <= x < width and 0 <= y < height:
            offset = (y * width + x) * 3; canvas[offset:offset + 3] = bytes(color)
    for row in range(3):
        for col in range(3):
            ratio = int(matrix[row, col]) / maximum
            color = (int(239 - ratio * 160), int(246 - ratio * 88), int(250 - ratio * 28))
            x0, y0 = margin + col * cell, margin + row * cell
            for y in range(y0, y0 + cell - 4):
                for x in range(x0, x0 + cell - 4): pixel(x, y, color)
    for line in range(4):
        pos = margin + line * cell
        for x in range(margin, margin + 3 * cell):
            for thickness in (-1, 0, 1): pixel(x, pos + thickness, (55, 60, 70))
        for y in range(margin, margin + 3 * cell):
            for thickness in (-1, 0, 1): pixel(pos + thickness, y, (55, 60, 70))
    write_png(path, width, height, canvas)


def load_data() -> tuple[list[dict], np.ndarray]:
    data = list(csv.DictReader((SOURCE / "01_dataset.csv").open(encoding="utf-8")))
    manifest = {row["ContentID"]: row for row in csv.DictReader((SOURCE / "02_embeddings_manifest.csv").open(encoding="utf-8"))}
    rows, vectors = [], []
    for row in data:
        if row["function_tag"] not in CLASSES:
            raise RuntimeError("source_dataset_contains_non_macro_function")
        source = manifest.get(row["ContentID"])
        if source is None:
            raise RuntimeError(f"missing_embedding_manifest={row['ContentID']}")
        vector_path = Path(source["cache_embedding"])
        vector = np.load(vector_path, allow_pickle=False)
        if vector.shape != (768,) or not np.isfinite(vector).all():
            raise RuntimeError(f"invalid_cached_embedding={row['ContentID']}")
        rows.append({"ContentID": row["ContentID"], "artist": row["artist"], "title": row["title"],
                     "file_path": row["file_path"], "function_tag": row["function_tag"],
                     "embedding_source": source["embedding_source"], "cache_embedding": str(vector_path)})
        vectors.append(vector.astype(np.float32, copy=False))
    if len({row["file_path"].casefold() for row in rows}) != len(rows):
        raise RuntimeError("exact_duplicate_paths_present; grouped_cv_required")
    return rows, np.stack(vectors)


def pairwise_records(indices: np.ndarray, labels: np.ndarray, score: np.ndarray, folds: np.ndarray) -> list[dict]:
    records = []
    for first_pos, first in enumerate(indices):
        for second in indices[first_pos + 1:]:
            if labels[first] == labels[second]: continue
            low, high = (int(first), int(second)) if labels[first] < labels[second] else (int(second), int(first))
            records.append({"fold": int(folds[low]), "low_index": low, "high_index": high,
                            "low_class": CLASSES[labels[low]], "high_class": CLASSES[labels[high]],
                            "comparison": f"{CLASSES[labels[low]]}_vs_{CLASSES[labels[high]]}",
                            "correct": bool(score[high] > score[low])})
    return records


def pairwise_metrics(records: list[dict]) -> dict:
    result = {"overall": {"pairs": len(records), "concordance": float(np.mean([x["correct"] for x in records]))}}
    for key in ("Warm_vs_Groove", "Groove_vs_Peak", "Warm_vs_Peak"):
        subset = [record for record in records if record["comparison"] == key]
        result[key] = {"pairs": len(subset), "concordance": float(np.mean([x["correct"] for x in subset])) if subset else None}
    return result


def bootstrap_balanced_accuracy(labels: np.ndarray, predicted: np.ndarray, rng: np.random.Generator) -> dict:
    values = []
    for _ in range(BOOTSTRAP_REPLICATES):
        choice = rng.integers(0, len(labels), len(labels))
        values.append(balanced_accuracy_score(labels[choice], predicted[choice]))
    return {"method": "track_bootstrap_oof_predictions", "replicates": BOOTSTRAP_REPLICATES,
            "lower_95": float(np.quantile(values, .025)), "upper_95": float(np.quantile(values, .975)),
            "median": float(np.median(values))}


def bootstrap_pairwise(fold_records: dict[int, list[dict]], test_idx: dict[int, np.ndarray], rng: np.random.Generator) -> dict:
    values = []
    for _ in range(BOOTSTRAP_REPLICATES):
        correct = total = 0.0
        for fold, indices in test_idx.items():
            weights = Counter(int(index) for index in rng.choice(indices, len(indices), replace=True))
            for record in fold_records[fold]:
                weight = weights[record["low_index"]] * weights[record["high_index"]]
                if weight: total += weight; correct += weight * float(record["correct"])
        values.append(correct / total)
    return {"method": "within_fold_track_bootstrap", "replicates": BOOTSTRAP_REPLICATES,
            "lower_95": float(np.quantile(values, .025)), "upper_95": float(np.quantile(values, .975)),
            "median": float(np.median(values))}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows, x = load_data()
    labels = np.asarray([CLASS_ORDER[row["function_tag"]] for row in rows], dtype=int)
    y_names = np.asarray([row["function_tag"] for row in rows])
    write_csv(OUT / "01_dataset.csv", ["ContentID", "artist", "title", "file_path", "function_tag", "embedding_source", "cache_embedding"], rows)

    splitter = StratifiedKFold(n_splits=FOLDS, shuffle=True, random_state=SEED)
    oof_prob = np.full((len(rows), 3), np.nan); oof_pred = np.full(len(rows), -1, dtype=int); folds = np.full(len(rows), -1, dtype=int)
    assignments, test_idx, fold_records = [], {}, {}
    for fold, (train, test) in enumerate(splitter.split(x, y_names), 1):
        scaler = StandardScaler().fit(x[train])
        # sklearn 1.9's LogisticRegression uses multinomial handling for this
        # three-class lbfgs configuration; the former multi_class argument was removed.
        clf = LogisticRegression(C=1.0, penalty="l2", class_weight="balanced",
                                 max_iter=2000, solver="lbfgs", random_state=SEED)
        clf.fit(scaler.transform(x[train]), labels[train])
        probabilities = clf.predict_proba(scaler.transform(x[test]))
        # classes are guaranteed 0,1,2 by stratification; assert rather than silently reorder.
        if tuple(clf.classes_) != (0, 1, 2): raise RuntimeError(f"unexpected_classes={clf.classes_}")
        oof_prob[test] = probabilities; oof_pred[test] = np.argmax(probabilities, axis=1); folds[test] = fold
        test_idx[fold] = test
        for index in test:
            assignments.append({"ContentID": rows[index]["ContentID"], "fold": fold, "split_role": "test", "function_tag": rows[index]["function_tag"]})
    if not np.isfinite(oof_prob).all() or np.any(oof_pred < 0): raise RuntimeError("incomplete_oof_predictions")
    if len({row["ContentID"] for row in assignments}) != len(rows): raise RuntimeError("cv_assignment_duplicate_or_missing")
    write_csv(OUT / "02_cv_assignments.csv", ["ContentID", "fold", "split_role", "function_tag"], assignments)

    ordinal_score = oof_prob[:, 1] + 2 * oof_prob[:, 2]
    predictions = []
    for index, row in enumerate(rows):
        predictions.append({**row, "fold": int(folds[index]), "true_function": row["function_tag"],
                            "predicted_function": CLASSES[oof_pred[index]], "P_Warm": float(oof_prob[index, 0]),
                            "P_Groove": float(oof_prob[index, 1]), "P_Peak": float(oof_prob[index, 2]),
                            "ordinal_score": float(ordinal_score[index]), "correct": bool(labels[index] == oof_pred[index])})
    write_csv(OUT / "03_oof_predictions.csv", ["ContentID", "artist", "title", "file_path", "fold", "true_function", "predicted_function", "P_Warm", "P_Groove", "P_Peak", "ordinal_score", "correct"], predictions)

    matrix = confusion_matrix(labels, oof_pred, labels=(0, 1, 2))
    precision, recall, fscore, support = precision_recall_fscore_support(labels, oof_pred, labels=(0, 1, 2), zero_division=0)
    metrics = {"primary": {"balanced_accuracy": float(balanced_accuracy_score(labels, oof_pred)), "macro_f1": float(f1_score(labels, oof_pred, average="macro"))},
               "per_class": {CLASSES[index]: {"precision": float(precision[index]), "recall": float(recall[index]), "f1": float(fscore[index]), "support": int(support[index])} for index in range(3)},
               "confusion_matrix": {"rows_true_columns_predicted": list(CLASSES), "values": matrix.tolist()},
               "model": {"type": "multinomial_logistic_regression", "C": 1.0, "penalty": "l2", "class_weight": "balanced", "pca_used": False}}
    write_json(OUT / "04_metrics.json", metrics)
    matrix_rows = [{"true_function": CLASSES[row], **{f"pred_{CLASSES[col]}": int(matrix[row, col]) for col in range(3)}} for row in range(3)]
    write_csv(OUT / "05_confusion_matrix.csv", ["true_function", "pred_Warm", "pred_Groove", "pred_Peak"], matrix_rows)
    render_confusion(OUT / "09_confusion_matrix.png", matrix)

    all_records = []
    for fold, indices in test_idx.items():
        current = pairwise_records(indices, labels, ordinal_score, folds)
        fold_records[fold] = current; all_records.extend(current)
    macro_pairs = pairwise_metrics(all_records)
    write_json(OUT / "07_pairwise_macro_metrics.json", macro_pairs)
    bootstrap = {"balanced_accuracy": bootstrap_balanced_accuracy(labels, oof_pred, np.random.default_rng(SEED + 1)),
                 "pairwise_concordance": bootstrap_pairwise(fold_records, test_idx, np.random.default_rng(SEED + 2))}
    write_json(OUT / "06_bootstrap_ci.json", bootstrap)
    primary_pass = metrics["primary"]["balanced_accuracy"] >= .50 and bootstrap["balanced_accuracy"]["lower_95"] > 1 / 3
    status = "A. PASS" if primary_pass else ("B. BORDERLINE" if metrics["primary"]["balanced_accuracy"] > 1 / 3 else "C. FAIL")
    summary = {"schema_version": "macro_function_classifier_v1", "dataset": {"total": len(rows), **dict(Counter(y_names))},
               "cv": {"folds": FOLDS, "seed": SEED, "split": "StratifiedKFold by macro-function",
                      "leakage_checks": {"train_test_tracks_disjoint": True, "scaler_fit_train_only": True,
                                         "exact_duplicate_paths": 0, "pca_used": False}},
               "primary": metrics["primary"], "bootstrap": bootstrap, "pairwise_macro": macro_pairs,
               "success": status,
               "guardrails": {"mert_recalculated": False, "audio_opened": False, "rating_target_used": False,
                              "close_excluded": True, "rekordbox_writes": False, "hyperparameter_tuning": False}}
    write_json(OUT / "08_model_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
