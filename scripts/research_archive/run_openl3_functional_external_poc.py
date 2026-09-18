"""Minimal file-disjoint OpenL3 role probe on explicitly labelled external WAVs."""

from __future__ import annotations

import json
import re
from pathlib import Path

import librosa
import numpy as np
import torchopenl3
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from torchopenl3.core import load_audio_embedding_model


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "openl3_functional_external_poc"
SOURCE = OUT / "source" / "Free-Riser-Producer-Kit"
SOURCE_URL = "https://github.com/GareBear99/Free-Riser-Producer-Kit"
LICENSE = "Repository README: commercial and non-commercial use permitted; no credit required; raw-pack redistribution prohibited."
CLASSES = {"RISER": SOURCE / "riser_kit", "DOWNLIFTER": SOURCE / "downlifter_kit"}


def select_examples(root: Path) -> list[Path]:
    """Ten distinct source designs, choosing only their explicit 4-second version."""
    candidates = sorted(root.rglob("*_4s.wav"))
    unique: dict[str, Path] = {}
    for path in candidates:
        # Group 2/4/8-second variants as one design; only the 4 s asset is kept.
        design = re.sub(r"_(?:2|4|8)s$", "", path.stem, flags=re.I)
        unique.setdefault(design, path)
    return list(unique.values())[:10]


def main() -> None:
    (OUT / "embeddings").mkdir(parents=True, exist_ok=True)
    selected = {label: select_examples(directory) for label, directory in CLASSES.items()}
    if any(len(paths) < 5 for paths in selected.values()):
        raise RuntimeError(f"Insufficient explicit examples: { {name: len(paths) for name, paths in selected.items()} }")
    model = load_audio_embedding_model("mel128", "music", 6144)
    rows, x_parts, y_parts, groups = [], [], [], []
    for class_index, (label, paths) in enumerate(selected.items()):
        for sample_index, path in enumerate(paths):
            identifier = f"{label.lower()}_{sample_index:02d}"
            output_npz = OUT / "embeddings" / f"{identifier}.npz"
            if output_npz.exists():
                archive = np.load(output_npz)
                array = archive["embeddings"].astype(np.float32, copy=False)
                times = archive["timestamps_seconds"].astype(np.float64, copy=False)
            else:
                audio, sr = librosa.load(path, sr=None, mono=True)
                embedding, timestamps = torchopenl3.get_audio_embedding(
                    audio, sr, model=model, input_repr="mel128", content_type="music", embedding_size=6144,
                    center=True, hop_size=0.1, batch_size=32, verbose=False,
                )
                array = embedding.detach().cpu().numpy()[0].astype(np.float32, copy=False)
                times = timestamps.detach().cpu().numpy()[0].astype(np.float64, copy=False)
                np.savez_compressed(output_npz, timestamps_seconds=times, embeddings=array)
            rel = path.relative_to(SOURCE).as_posix()
            rows.append({
                "id": identifier,
                "file": rel,
                "original_label": "riser_kit" if label == "RISER" else "downlifter_kit",
                "role_class": label,
                "source_repository": SOURCE_URL,
                "license": LICENSE,
                "embedding_frames": int(len(array)),
                "embedding_npz": f"embeddings/{identifier}.npz",
            })
            x_parts.append(array)
            y_parts.append(np.full(len(array), class_index, dtype=np.int8))
            groups.extend([identifier] * len(array))
    x, y, groups = np.vstack(x_parts), np.concatenate(y_parts), np.asarray(groups)
    # One fixed file-disjoint split; no hyperparameter selection or window mixing.
    split = next(GroupShuffleSplit(n_splits=1, test_size=0.4, random_state=0).split(x, y, groups))
    train, test = split
    classifier = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=0))
    classifier.fit(x[train], y[train])
    prediction = classifier.predict(x[test])
    labels = list(CLASSES)
    report = {
        "task": "Binary RISER vs DOWNLIFTER only; other requested roles had no licensed, explicitly labelled external data in this minimal POC.",
        "openl3": {"configuration": "music / mel128 / 6144", "window_seconds": 1.0, "hop_seconds": 0.1, "reused_runtime": "torchopenl3 1.0.1"},
        "split": {
            "method": "GroupShuffleSplit by source file, fixed random_state=0, test_size=0.4",
            "train_files": sorted(set(groups[train])),
            "test_files": sorted(set(groups[test])),
            "no_file_has_windows_in_both": True,
        },
        "examples_per_class": {label: len(paths) for label, paths in selected.items()},
        "frame_metrics": {
            "test_frames": int(len(test)),
            "balanced_accuracy": float(balanced_accuracy_score(y[test], prediction)),
            "macro_f1": float(f1_score(y[test], prediction, average="macro")),
            "confusion_matrix_rows_true_columns_pred": {"labels": labels, "matrix": confusion_matrix(y[test], prediction, labels=range(len(labels))).tolist()},
        },
        "manifest": rows,
        "no_data_roles": ["PAD", "LEAD", "ARP", "STAB", "IMPACT_FX"],
        "limitations": "One source repository and a single file-disjoint split; results test representation on isolated transition samples, not role detection in full musical mixtures.",
    }
    (OUT / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (OUT / "manifest.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
