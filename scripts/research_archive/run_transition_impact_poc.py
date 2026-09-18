"""File-disjoint RISER/DOWNLIFTER/IMPACT trajectory POC; no learned audio encoder."""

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
PRIOR = ROOT / "output" / "openl3_functional_external_poc"
KENNEY = ROOT / "output" / "transition_impact_poc" / "source" / "kenney_impact-sounds"
OUT = ROOT / "output" / "transition_impact_poc"
FEATURES = ("log_rms", "spectral_centroid", "spectral_rolloff", "spectral_bandwidth", "spectral_flux")
SUMMARY_KEYS = ("theil_slope_per_second", "last20_minus_first20", "pearson_r_time")
IMPACT_FILES = (
    "impactBell_heavy_000.ogg", "impactGeneric_light_000.ogg", "impactGlass_heavy_000.ogg",
    "impactGlass_light_000.ogg", "impactMetal_heavy_000.ogg", "impactMetal_light_000.ogg",
    "impactMining_000.ogg", "impactPlank_medium_000.ogg", "impactPunch_heavy_000.ogg",
    "impactWood_heavy_000.ogg",
)


def trajectory(values: np.ndarray, time: np.ndarray) -> dict[str, float]:
    edge = max(1, int(np.ceil(len(values) * 0.2)))
    peak = int(np.argmax(values))
    post_values, post_time = values[peak:], time[peak:]
    return {
        "theil_slope_per_second": float(theilslopes(values, time)[0]) if len(values) >= 3 else 0.0,
        "last20_minus_first20": float(np.mean(values[-edge:]) - np.mean(values[:edge])),
        "pearson_r_time": float(np.corrcoef(time, values)[0, 1]) if np.std(values) > 1e-12 else 0.0,
    }


def extract(path: Path) -> dict[str, dict[str, float]]:
    audio, sr = librosa.load(path, sr=None, mono=True)
    n_fft, hop = 2048, 512
    magnitude = np.abs(librosa.stft(audio, n_fft=n_fft, hop_length=hop, center=True))
    time = librosa.frames_to_time(np.arange(magnitude.shape[1]), sr=sr, hop_length=hop, n_fft=n_fft)
    rms = librosa.feature.rms(S=magnitude)[0]
    values = {
        "log_rms": np.log(np.maximum(rms, 1e-10)),
        "spectral_centroid": librosa.feature.spectral_centroid(S=magnitude, sr=sr)[0],
        "spectral_rolloff": librosa.feature.spectral_rolloff(S=magnitude, sr=sr, roll_percent=0.85)[0],
        "spectral_bandwidth": librosa.feature.spectral_bandwidth(S=magnitude, sr=sr)[0],
        "spectral_flux": np.r_[0.0, np.sqrt(np.sum(np.maximum(np.diff(magnitude, axis=1), 0.0) ** 2, axis=0))],
    }
    result = {name: trajectory(series, time) for name, series in values.items()}
    # IMPACT-specific descriptors derive solely from the pre-existing log-RMS trajectory.
    edge = max(1, int(np.ceil(len(rms) * 0.2)))
    peak = int(np.argmax(rms))
    post_rms, post_time = np.log(np.maximum(rms[peak:], 1e-10)), time[peak:]
    result["impact_shape"] = {
        "initial20_energy_share": float(np.sum(rms[:edge] ** 2) / np.sum(rms**2)) if np.sum(rms**2) > 0 else 0.0,
        "peak_time_fraction": float(peak / max(1, len(rms) - 1)),
        "post_peak_log_rms_slope": float(theilslopes(post_rms, post_time)[0]) if len(post_rms) >= 3 else 0.0,
    }
    return result


def metrics(y_true: np.ndarray, y_pred: np.ndarray, labels: list[int]) -> dict[str, object]:
    return {
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "macro_f1": float(f1_score(y_true, y_pred, average="macro")),
        "confusion_matrix_rows_true_columns_pred": confusion_matrix(y_true, y_pred, labels=labels).tolist(),
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    prior = json.loads((PRIOR / "summary.json").read_text(encoding="utf-8"))
    previous_test = set(prior["split"]["test_files"])
    rows: list[dict[str, object]] = []
    for item in prior["manifest"]:
        rows.append({"id": item["id"], "file": item["file"], "role_class": item["role_class"], "source": "GareBear99/Free-Riser-Producer-Kit", "split": "test" if item["id"] in previous_test else "train", "features": extract(PRIOR / "source" / "Free-Riser-Producer-Kit" / item["file"])})
    # A fixed file-level 60/40 partition: no sample/window belongs to both sets.
    for index, filename in enumerate(IMPACT_FILES):
        rows.append({"id": f"impact_{index:02d}", "file": f"Audio/{filename}", "role_class": "IMPACT", "source": "Kenney Impact Sounds", "split": "test" if index in (1, 4, 6, 8) else "train", "features": extract(KENNEY / "Audio" / filename)})
    labels = {"RISER": 0, "DOWNLIFTER": 1, "IMPACT": 2}
    y = np.asarray([labels[str(row["role_class"])] for row in rows])
    train = np.asarray([row["split"] == "train" for row in rows])
    test = ~train
    tests = {role: int(np.sum(y[test] == value)) for role, value in labels.items()}
    if any(count == 0 for count in tests.values()):
        raise RuntimeError("A class is absent from the held-out file split")
    feature_results = {}
    for feature in FEATURES:
        x = np.asarray([[row["features"][feature][key] for key in SUMMARY_KEYS] for row in rows])
        model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=0))
        model.fit(x[train], y[train])
        feature_results[feature] = metrics(y[test], model.predict(x[test]), list(labels.values()))
    all_keys = [(feature, key) for feature in FEATURES for key in SUMMARY_KEYS] + [("impact_shape", key) for key in ("initial20_energy_share", "peak_time_fraction", "post_peak_log_rms_slope")]
    x = np.asarray([[row["features"][feature][key] for feature, key in all_keys] for row in rows])
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=0))
    model.fit(x[train], y[train])
    prediction = model.predict(x[test])
    manifest = [{key: row[key] for key in ("id", "file", "role_class", "source", "split")} for row in rows]
    report = {
        "task": "Three-class temporal trajectory POC; no OpenL3 inference, learned audio model, tuning, or production use.",
        "sources": [
            {"role": "RISER/DOWNLIFTER", "source": "https://github.com/GareBear99/Free-Riser-Producer-Kit", "license": "Repository permission: commercial/noncommercial use permitted; no attribution required."},
            {"role": "IMPACT", "source": "https://kenney.nl/assets/impact-sounds", "license": "CC0 1.0; Kenney page identifies the 130-file pack as Impact Sounds."},
        ],
        "impact_label_policy": "Only files beginning impact* from the explicitly named Kenney Impact Sounds pack; no ambiguous filename labels.",
        "manifest": manifest,
        "feature_design": "n_fft=2048, hop=512. Each ordinary feature uses Theil slope, last20-first20, and Pearson r(time). IMPACT adds log-RMS initial20 energy share, peak-time fraction, and post-peak log-RMS slope.",
        "split": {"unit": "file", "file_disjoint": True, "reused_riser_downlifter_split": True, "test_examples_per_class": tests},
        "per_feature": feature_results,
        "combined_linear": {**metrics(y[test], prediction, list(labels.values())), "labels": list(labels)},
        "sample_features": [{"id": row["id"], "role_class": row["role_class"], "split": row["split"], "features": row["features"]} for row in rows],
        "limitation": "30 isolated files from two sources and one fixed split; this is not a mixture-domain or production-detector validation.",
    }
    (OUT / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
