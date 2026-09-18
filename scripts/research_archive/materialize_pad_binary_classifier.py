"""Serialize the exact PAD-binary OpenL3 pipeline from its stored file embeddings."""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "pad_binary_poc"


def main() -> None:
    summary = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
    archive = np.load(OUT / "file_level_openl3_embeddings.npz")
    ids, x = archive["ids"].astype(str), archive["embeddings"].astype(np.float32)
    labels = {item["id"]: item["label"] for item in summary["manifest"]}
    splits = {item["id"]: item["split"] for item in summary["manifest"]}
    if set(ids) != set(labels):
        raise RuntimeError("Stored embedding IDs differ from the frozen PAD-binary manifest")
    y = np.asarray([0 if labels[identifier] == "PAD" else 1 for identifier in ids], dtype=np.int8)
    train = np.asarray([splits[identifier] == "train" for identifier in ids])
    # Exact prior algorithm and settings; this is artifact materialization, not a new experiment.
    pipeline = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=0))
    pipeline.fit(x[train], y[train])
    artifact = OUT / "pad_binary_openl3_classifier.joblib"
    joblib.dump(pipeline, artifact)
    provenance = {
        "purpose": "Exact serialization of the existing PAD-vs-NO-PAD OpenL3 POC pipeline for inference only.",
        "retrained_from_stored_embeddings_only": True,
        "no_audio_reextraction": True,
        "no_tuning_or_parameter_change": True,
        "input_embeddings": "output/pad_binary_poc/file_level_openl3_embeddings.npz",
        "frozen_manifest": "output/pad_binary_poc/summary.json#manifest",
        "sample_ids_in_archive_order": ids.tolist(),
        "train_ids": ids[train].tolist(),
        "test_ids": ids[~train].tolist(),
        "labels": {"0": "PAD", "1": "NO_PAD"},
        "pipeline": {"scaler": "StandardScaler defaults", "classifier": "LogisticRegression(max_iter=1000, random_state=0)"},
        "openl3_input": summary["openl3"]["configuration"],
        "sklearn_version": sklearn.__version__,
        "artifact": artifact.name,
    }
    (OUT / "classifier_provenance.json").write_text(json.dumps(provenance, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
