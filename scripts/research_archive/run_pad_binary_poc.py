"""PAD-vs-clearly-NON-PAD probe using existing external audio and file-level splits."""

from __future__ import annotations

import json
from pathlib import Path

import librosa
import numpy as np
import torchopenl3
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, f1_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from torchopenl3.core import load_audio_embedding_model


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "pad_binary_poc"
PAD_DIR = OUT / "source" / "freesound_pads"
RISER_DIR = ROOT / "output" / "openl3_functional_external_poc" / "source" / "Free-Riser-Producer-Kit"
IMPACT_DIR = ROOT / "output" / "transition_impact_poc" / "source" / "kenney_impact-sounds" / "Audio"
PADS = {
    "pad_572565": ("572565.mp3", "Beautiful Atmosphere Pad [D Minor]", "https://freesound.org/s/572565/"),
    "pad_574337": ("574337.mp3", "Vocal Pad [140bpm] [F Sharp Minor]", "https://freesound.org/s/574337/"),
    "pad_628763": ("628763.mp3", "Lil 80s Vibe Pad Synth [114bpm] [G Minor]", "https://freesound.org/s/628763/"),
    "pad_687085": ("687085.mp3", "River Texture Pad C 1", "https://freesound.org/s/687085/"),
    "pad_699052": ("699052.mp3", "Detached Pad [86bpm C maj]", "https://freesound.org/s/699052/"),
    "pad_703684": ("703684.mp3", "80s Vibes Pad Synth [98bpm] [A Major]", "https://freesound.org/s/703684/"),
}


def temporal_features(audio: np.ndarray, sr: int) -> dict[str, float]:
    hop, n_fft = 512, 2048
    magnitude = np.abs(librosa.stft(audio, n_fft=n_fft, hop_length=hop, center=True))
    rms = librosa.feature.rms(S=magnitude)[0]
    log_rms = np.log(np.maximum(rms, 1e-10))
    flux = np.r_[0.0, np.sqrt(np.sum(np.maximum(np.diff(magnitude, axis=1), 0.0) ** 2, axis=0))]
    onset = librosa.onset.onset_strength(S=librosa.power_to_db(magnitude**2, ref=np.max), sr=sr, hop_length=hop)
    edge = max(1, int(np.ceil(len(rms) * 0.2)))
    def cv(values: np.ndarray) -> float:
        return float(np.std(values) / (np.abs(np.mean(values)) + 1e-10))
    return {
        "sustain_log_rms_cv": cv(log_rms),
        "log_rms_last20_minus_first20": float(np.mean(log_rms[-edge:]) - np.mean(log_rms[:edge])),
        "spectral_flux_mean": float(np.mean(flux)),
        "spectral_flux_cv": cv(flux),
        "onset_strength_mean": float(np.mean(onset)),
        "onset_strength_cv": cv(onset),
    }


def read_and_embed(path: Path, model) -> tuple[np.ndarray, dict[str, float]]:
    audio, sr = librosa.load(path, sr=None, mono=True)
    # Fixed, predeclared maximum support: comparable file-level evidence without
    # allowing multi-minute PAD files to dominate a minimal POC by duration.
    audio = audio[: min(len(audio), sr * 10)]
    embedding, _ = torchopenl3.get_audio_embedding(
        audio, sr, model=model, input_repr="mel128", content_type="music", embedding_size=6144,
        center=True, hop_size=0.1, batch_size=32, verbose=False,
    )
    # One mean vector per source file prevents a long pad from contributing more training examples.
    vector = embedding.detach().cpu().numpy()[0].mean(axis=0).astype(np.float32)
    return vector, temporal_features(audio, sr)


def score(y: np.ndarray, prediction: np.ndarray) -> dict[str, object]:
    return {
        "balanced_accuracy": float(balanced_accuracy_score(y, prediction)),
        "macro_f1": float(f1_score(y, prediction, average="macro")),
        "confusion_matrix_rows_true_columns_pred": {"labels": ["PAD", "NO_PAD"], "matrix": confusion_matrix(y, prediction, labels=[0, 1]).tolist()},
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    # A fixed 4/2 PAD split, disjoint by source file.
    pad_test = {"pad_628763", "pad_699052"}
    for identifier, (filename, original_label, url) in PADS.items():
        rows.append({"id": identifier, "path": PAD_DIR / filename, "label": "PAD", "original_label": original_label, "source": url, "license": "CC0 1.0", "split": "test" if identifier in pad_test else "train"})
    # Exactly two files per clearly non-PAD transition family; no family dominates the negative class.
    nonpads = [
        ("riser_00", RISER_DIR / "riser_kit/Cinematic_Risers/Riser_Orchestra_Swell_4s.wav", "RISER", "train"),
        ("riser_01", RISER_DIR / "riser_kit/Cinematic_Risers/Riser_Sub_Rumble_4s.wav", "RISER", "train"),
        ("downlifter_00", RISER_DIR / "downlifter_kit/Cinematic_Downlifters/Down_Orchestra_Fall_4s.wav", "DOWNLIFTER", "train"),
        ("downlifter_01", RISER_DIR / "downlifter_kit/Cinematic_Downlifters/Down_Sub_Bomb_4s.wav", "DOWNLIFTER", "test"),
        ("impact_00", IMPACT_DIR / "impactBell_heavy_000.ogg", "IMPACT", "train"),
        ("impact_01", IMPACT_DIR / "impactGeneric_light_000.ogg", "IMPACT", "test"),
    ]
    for identifier, path, original_label, split in nonpads:
        rows.append({"id": identifier, "path": path, "label": "NO_PAD", "original_label": original_label, "source": "existing external POC corpus", "license": "Existing documented source license", "split": split})
    if not all(Path(row["path"]).is_file() for row in rows):
        raise RuntimeError("A declared source file is unavailable")
    model = load_audio_embedding_model("mel128", "music", 6144)
    for row in rows:
        vector, descriptors = read_and_embed(Path(row["path"]), model)
        row["embedding"] = vector
        row["temporal"] = descriptors
    y = np.asarray([0 if row["label"] == "PAD" else 1 for row in rows])
    train = np.asarray([row["split"] == "train" for row in rows])
    test = ~train
    x_openl3 = np.vstack([row["embedding"] for row in rows])
    temporal_keys = list(rows[0]["temporal"])
    x_temporal = np.asarray([[row["temporal"][key] for key in temporal_keys] for row in rows])
    results = {}
    for name, matrix in (("openl3", x_openl3), ("temporal", x_temporal)):
        classifier = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=0))
        classifier.fit(matrix[train], y[train])
        results[name] = score(y[test], classifier.predict(matrix[test]))
    np.savez_compressed(OUT / "file_level_openl3_embeddings.npz", ids=np.asarray([row["id"] for row in rows]), embeddings=x_openl3)
    manifest = [{key: (str(row[key]) if key == "path" else row[key]) for key in ("id", "path", "label", "original_label", "source", "license", "split")} for row in rows]
    report = {
        "task": "PAD vs clearly non-PAD only. Not PAD-vs-CHORD/STAB and not a master-mixture evaluation.",
        "openl3": {"configuration": "music / mel128 / 6144; 1-second support, 0.1-second hop; first 10 seconds maximum per file, then embeddings averaged once per source file", **results["openl3"]},
        "temporal": {"descriptors": temporal_keys, **results["temporal"]},
        "split": {"unit": "source file", "file_disjoint": True, "train_files": [row["id"] for row in rows if row["split"] == "train"], "test_files": [row["id"] for row in rows if row["split"] == "test"]},
        "examples": {"PAD": 6, "NO_PAD": 6, "NO_PAD_by_explicit_class": {"RISER": 2, "DOWNLIFTER": 2, "IMPACT": 2}},
        "manifest": manifest,
        "temporal_values": [{"id": row["id"], "label": row["label"], "values": row["temporal"]} for row in rows],
        "limitation": "Only 12 isolated files, two PAD files held out, and NO_PAD contains transition effects rather than harmonic alternatives. It cannot validate PAD vs CHORD/STAB or PAD in full masters.",
    }
    (OUT / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
