"""File-disjoint RISER/DOWNLIFTER trajectory POC using existing external WAVs."""

from __future__ import annotations

import json
from pathlib import Path

import librosa
import numpy as np
from scipy.stats import theilslopes
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, f1_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


ROOT = Path(__file__).resolve().parents[2]
EXTERNAL = ROOT / "output" / "openl3_functional_external_poc"
OUT = ROOT / "output" / "transition_directionality_poc"
SOURCE = EXTERNAL / "source" / "Free-Riser-Producer-Kit"
FEATURES = ("log_rms", "spectral_centroid", "spectral_rolloff", "spectral_bandwidth", "spectral_flux")


def summaries(values: np.ndarray, time: np.ndarray) -> tuple[float, float, float]:
    n = len(values)
    edge = max(1, int(np.ceil(n * 0.2)))
    slope = float(theilslopes(values, time)[0]) if n >= 3 else 0.0
    edge_difference = float(np.mean(values[-edge:]) - np.mean(values[:edge]))
    correlation = float(np.corrcoef(time, values)[0, 1]) if np.std(values) > 1e-12 else 0.0
    return slope, edge_difference, correlation


def extract(path: Path) -> dict[str, tuple[float, float, float]]:
    audio, sr = librosa.load(path, sr=None, mono=True)
    n_fft, hop = 2048, 512
    stft = librosa.stft(audio, n_fft=n_fft, hop_length=hop, center=True)
    magnitude = np.abs(stft)
    power = magnitude**2
    time = librosa.frames_to_time(np.arange(magnitude.shape[1]), sr=sr, hop_length=hop, n_fft=n_fft)
    rms = librosa.feature.rms(S=magnitude)[0]
    frame_features = {
        "log_rms": np.log(np.maximum(rms, 1e-10)),
        "spectral_centroid": librosa.feature.spectral_centroid(S=magnitude, sr=sr)[0],
        "spectral_rolloff": librosa.feature.spectral_rolloff(S=magnitude, sr=sr, roll_percent=0.85)[0],
        "spectral_bandwidth": librosa.feature.spectral_bandwidth(S=magnitude, sr=sr)[0],
        "spectral_flux": np.r_[0.0, np.sqrt(np.sum(np.maximum(np.diff(magnitude, axis=1), 0.0) ** 2, axis=0))],
    }
    return {name: summaries(values, time) for name, values in frame_features.items()}


def scores(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    return {
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "macro_f1": float(f1_score(y_true, y_pred, average="macro")),
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    prior = json.loads((EXTERNAL / "summary.json").read_text(encoding="utf-8"))
    train_ids = set(prior["split"]["train_files"])
    test_ids = set(prior["split"]["test_files"])
    rows = []
    for item in prior["manifest"]:
        values = extract(SOURCE / item["file"])
        row = {"id": item["id"], "file": item["file"], "role_class": item["role_class"], "split": "train" if item["id"] in train_ids else "test"}
        for feature, triple in values.items():
            row[feature] = {"theil_slope_per_second": triple[0], "last20_minus_first20": triple[1], "pearson_r_time": triple[2]}
        rows.append(row)
    if {row["id"] for row in rows if row["split"] == "test"} != test_ids:
        raise RuntimeError("Existing file-disjoint split does not match manifest")
    labels = {"RISER": 0, "DOWNLIFTER": 1}
    y = np.asarray([labels[row["role_class"]] for row in rows])
    train = np.asarray([row["split"] == "train" for row in rows])
    test = ~train
    feature_results = {}
    for feature in FEATURES:
        x = np.asarray([[row[feature][key] for key in ("theil_slope_per_second", "last20_minus_first20", "pearson_r_time")] for row in rows])
        classifier = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=0))
        classifier.fit(x[train], y[train])
        prediction = classifier.predict(x[test])
        feature_results[feature] = {**scores(y[test], prediction), "confusion_matrix_rows_true_columns_pred": confusion_matrix(y[test], prediction, labels=[0, 1]).tolist()}
    x_all = np.asarray([[row[feature][key] for feature in FEATURES for key in ("theil_slope_per_second", "last20_minus_first20", "pearson_r_time")] for row in rows])
    classifier = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=0))
    classifier.fit(x_all[train], y[train])
    prediction = classifier.predict(x_all[test])
    direction_means = {
        feature: {
            role: {
                key: float(np.mean([row[feature][key] for row in rows if row["role_class"] == role]))
                for key in ("theil_slope_per_second", "last20_minus_first20", "pearson_r_time")
            }
            for role in labels
        }
        for feature in FEATURES
    }
    report = {
        "task": "RISER vs DOWNLIFTER using temporal trajectories only; no OpenL3 inference or new audio/model/dataset.",
        "input_manifest": "output/openl3_functional_external_poc/manifest.json",
        "features": "n_fft=2048, hop=512; Theil slope, last 20% minus first 20%, and Pearson r(feature,time) per sample.",
        "split": {"reused_from_openl3_poc": True, "train_files": sorted(train_ids), "test_files": sorted(test_ids), "file_disjoint": True},
        "per_feature": feature_results,
        "per_class_temporal_summary_means": direction_means,
        "combined_linear": {**scores(y[test], prediction), "confusion_matrix_rows_true_columns_pred": {"labels": ["RISER", "DOWNLIFTER"], "matrix": confusion_matrix(y[test], prediction, labels=[0, 1]).tolist()}},
        "openl3_comparison": {"balanced_accuracy": 0.24074074074074076, "macro_f1": 0.21391304347826087, "same_test_file_split": True},
        "sample_summaries": rows,
        "limitation": "Only 20 isolated samples from one source repository and one fixed split. This is evidence about trajectory representation, not a production FX detector or mixture-domain validation.",
    }
    (OUT / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
