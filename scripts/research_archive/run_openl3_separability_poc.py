"""Weak-label, leave-one-track-out separability probe for existing OpenL3 outputs.

This is not a role detector: labels are conservative extremes of already-generated
Layer Map evidence and only test whether the frozen embeddings carry that signal.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


ROOT = Path(__file__).resolve().parents[2]
MAP = ROOT / "output" / "unified_layer_map"
EMBEDDINGS = ROOT / "output" / "openl3_poc"
OUT = ROOT / "output" / "openl3_separability_poc"
TRACKS = ("deadly_valentine", "neurotransmitter", "lane8")


def extreme_labels(values: np.ndarray) -> np.ndarray:
    """Per-track 15% high/low evidence tails; middle 70% is discarded."""
    low, high = np.quantile(values, (0.15, 0.85))
    labels = np.full(len(values), -1, dtype=np.int8)
    labels[values <= low] = 0
    labels[values >= high] = 1
    return labels


def evidence_labels(signals: dict[str, list[float]]) -> dict[str, np.ndarray]:
    # Vocal/melody are probabilities from the frozen specialist models. The two
    # bounds deliberately select only unambiguous model evidence, not an adopted
    # production threshold. Stems supply BASS and DRUMS evidence.
    vocal = np.asarray(signals["vocal_probability"])
    melody = np.asarray(signals["melody_probability"])
    drums = np.sqrt(sum(np.square(np.asarray(signals[key])) for key in ("kick_rms", "snare_rms", "hh_rms", "toms_rms")))
    labels = {
        "BASS": extreme_labels(np.asarray(signals["bass_rms"])),
        "PERCUSSION_DRUMS": extreme_labels(drums),
        "VOCAL": np.where(vocal >= 0.80, 1, np.where(vocal <= 0.05, 0, -1)).astype(np.int8),
        "MELODY": np.where(melody >= 0.80, 1, np.where(melody <= 0.05, 0, -1)).astype(np.int8),
    }
    return labels


def track_data(track: str) -> dict[str, object]:
    layer_map = json.loads((MAP / f"{track}.json").read_text(encoding="utf-8"))
    archive = np.load(EMBEDDINGS / f"{track}.npz")
    timestamps = archive["timestamps_seconds"]
    features = archive["embeddings"].astype(np.float32, copy=False)
    starts = np.asarray(layer_map["grid"]["beat_start_seconds"])
    ends = np.asarray(layer_map["grid"]["beat_end_seconds"])
    beat = np.searchsorted(starts, timestamps, side="right") - 1
    valid = (beat >= 0) & (beat < len(starts)) & (timestamps < ends[np.clip(beat, 0, len(ends) - 1)])
    labels_by_beat = evidence_labels(layer_map["signals"])
    return {
        "features": features[valid],
        "labels": {name: labels[beat[valid]] for name, labels in labels_by_beat.items()},
        "frames": int(np.sum(valid)),
    }


def evaluate_class(name: str, data: dict[str, dict[str, object]]) -> dict[str, object]:
    y_parts: list[np.ndarray] = []
    score_parts: list[np.ndarray] = []
    folds: list[dict[str, object]] = []
    for held_out in TRACKS:
        train_x, train_y = [], []
        for track in TRACKS:
            labels = data[track]["labels"][name]
            if track != held_out:
                mask = labels >= 0
                train_x.append(data[track]["features"][mask])
                train_y.append(labels[mask])
        x_train, y_train = np.vstack(train_x), np.concatenate(train_y)
        test_labels = data[held_out]["labels"][name]
        mask = test_labels >= 0
        x_test, y_test = data[held_out]["features"][mask], test_labels[mask]
        if len(np.unique(y_train)) != 2 or len(y_test) == 0:
            folds.append({"held_out_track": held_out, "status": "not_fit_or_no_examples", "examples": int(len(y_test))})
            continue
        # No parameter search: sklearn's default L2 logistic regression,
        # preceded only by training-fold standardization.
        model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=0))
        model.fit(x_train, y_train)
        scores = model.predict_proba(x_test)[:, 1]
        y_parts.append(y_test)
        score_parts.append(scores)
        folds.append({
            "held_out_track": held_out,
            "examples": int(len(y_test)),
            "positive": int(np.sum(y_test)),
            "negative": int(np.sum(y_test == 0)),
            "status": "included",
        })
    y, scores = np.concatenate(y_parts), np.concatenate(score_parts)
    return {
        "class": name,
        "protocol": "leave-one-track-out; each prediction is from a model trained on the other two tracks",
        "examples": int(len(y)),
        "positive": int(np.sum(y)),
        "negative": int(np.sum(y == 0)),
        "prevalence_baseline_pr_auc": float(np.mean(y)),
        "roc_auc": float(roc_auc_score(y, scores)),
        "pr_auc": float(average_precision_score(y, scores)),
        "folds": folds,
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    data = {track: track_data(track) for track in TRACKS}
    classes = tuple(next(iter(data.values()))["labels"])
    result = {
        "purpose": "weak-label separability only; not a trained or validated role detector",
        "inputs": {
            "embeddings": "output/openl3_poc/*.npz (reused; OpenL3 was not run)",
            "evidence": "output/unified_layer_map/{deadly_valentine,neurotransmitter,lane8}.json",
        },
        "pseudo_label_policy": {
            "BASS": "bottom/top 15% per-track existing separated bass RMS; middle discarded",
            "PERCUSSION_DRUMS": "bottom/top 15% per-track L2 aggregate of existing separated kick/snare/hh/toms RMS; middle discarded",
            "VOCAL": "existing frozen vocal probability <=0.05 vs >=0.80; middle discarded",
            "MELODY": "existing frozen melody probability <=0.05 vs >=0.80; middle discarded",
            "HARMONIC_BACKGROUND": "not evaluated: existing harmonic features are evidence only, without sufficiently clear role labels",
        },
        "frame_counts": {track: data[track]["frames"] for track in TRACKS},
        "results": [evaluate_class(name, data) for name in classes],
        "limitation": "Only three tracks and weak labels derived from existing models/separators; overlapping 0.1 s frames are correlated. LOTO avoids cross-track leakage but cannot establish true role accuracy or PAD/LEAD/PLUCK/ARP/STAB/FX separability.",
    }
    (OUT / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
