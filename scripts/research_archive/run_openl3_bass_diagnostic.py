"""BASS-only diagnostic using stored OpenL3 embeddings; it never runs OpenL3."""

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
OUT = ROOT / "output" / "openl3_bass_diagnostic"
TRACKS = ("deadly_valentine", "neurotransmitter", "lane8")
BLEED_START, BLEED_END = 156.595, 172.205


def load_track(track: str) -> dict[str, np.ndarray]:
    layer = json.loads((MAP / f"{track}.json").read_text(encoding="utf-8"))
    archive = np.load(EMBEDDINGS / f"{track}.npz")
    timestamps = archive["timestamps_seconds"]
    starts = np.asarray(layer["grid"]["beat_start_seconds"])
    ends = np.asarray(layer["grid"]["beat_end_seconds"])
    beat = np.searchsorted(starts, timestamps, side="right") - 1
    valid = (beat >= 0) & (beat < len(starts)) & (timestamps < ends[np.clip(beat, 0, len(ends) - 1)])
    return {
        "features": archive["embeddings"][valid].astype(np.float32, copy=False),
        "timestamps": timestamps[valid],
        "bass_rms": np.asarray(layer["signals"]["bass_rms"])[beat[valid]],
        "beat_bass_rms": np.asarray(layer["signals"]["bass_rms"]),
        "bass_source": layer["signals"]["bass_rms"],
    }


def labels_from_train_threshold(values: np.ndarray, low: float, high: float) -> np.ndarray:
    labels = np.full(values.shape, -1, dtype=np.int8)
    labels[values <= low] = 0
    labels[values >= high] = 1
    return labels


def metric_or_none(y: np.ndarray, score: np.ndarray) -> dict[str, float | None]:
    if len(y) == 0 or len(np.unique(y)) != 2:
        return {"roc_auc": None, "pr_auc": None, "prevalence_baseline_pr_auc": None}
    return {
        "roc_auc": float(roc_auc_score(y, score)),
        "pr_auc": float(average_precision_score(y, score)),
        "prevalence_baseline_pr_auc": float(np.mean(y)),
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    data = {track: load_track(track) for track in TRACKS}
    folds = []
    for held_out in TRACKS:
        train_tracks = [track for track in TRACKS if track != held_out]
        train_values = np.concatenate([data[track]["bass_rms"] for track in train_tracks])
        low, high = np.quantile(train_values, (0.20, 0.80))
        train_x = np.vstack([data[track]["features"] for track in train_tracks])
        train_y = labels_from_train_threshold(train_values, low, high)
        train_mask = train_y >= 0
        test = data[held_out]
        test_y = labels_from_train_threshold(test["bass_rms"], low, high)
        test_mask = test_y >= 0
        model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=0))
        model.fit(train_x[train_mask], train_y[train_mask])
        score = model.predict_proba(test["features"][test_mask])[:, 1]
        y = test_y[test_mask]
        metrics = metric_or_none(y, score)
        # This is deliberately tautological: labels are formed from htdemucs_ft
        # RMS, so it verifies label alignment rather than creating a detector.
        stem_baseline = metric_or_none(y, test["bass_rms"][test_mask])
        bleed = (test["timestamps"][test_mask] >= BLEED_START) & (test["timestamps"][test_mask] <= BLEED_END) if held_out == "neurotransmitter" else np.zeros(len(y), bool)
        fold = {
            "held_out_track": held_out,
            "train_thresholds_from_other_tracks": {"p20": float(low), "p80": float(high)},
            "extreme_test_examples": int(len(y)),
            "positive": int(np.sum(y)),
            "negative": int(np.sum(y == 0)),
            "openl3": metrics,
            "htdemucs_ft_rms_sanity_baseline": stem_baseline,
            "bleed_region": None if held_out != "neurotransmitter" else {
                "range_seconds": [BLEED_START, BLEED_END],
                "extreme_examples": int(np.sum(bleed)),
                "mean_absolute_probability_error": None if not np.any(bleed) else float(np.mean(np.abs(score[bleed] - y[bleed]))),
                "outside_mean_absolute_probability_error": None if np.all(bleed) else float(np.mean(np.abs(score[~bleed] - y[~bleed]))),
                "note": "Known shared KICK/BASS low-end region; this quantifies score error only, not audible bass ground truth.",
            },
        }
        folds.append(fold)
    result = {
        "purpose": "diagnose BASS separability only; stored OpenL3 embeddings reused without inference",
        "protocol": "LOTO. p20/p80 are calculated only from the two training tracks in each fold, then applied unchanged to the held-out track.",
        "pseudo_label_audit": {
            "current_label_source": "unified_layer_map bass_rms, whose provenance is htdemucs_ft BASS stem native RMS",
            "implication": "The prior BASS labels are not independent of htdemucs_ft; the RMS sanity baseline is alignment-only and expected to be near perfect.",
            "previous_policy": "per-track p15/p85",
            "diagnostic_policy": "train-fold p20/p80 applied unchanged to test",
        },
        "folds": folds,
        "interpretation": "Do not turn this into a bass detector. It diagnoses encoder transfer under weak htdemucs_ft-derived labels only.",
    }
    (OUT / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
