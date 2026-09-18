"""Diagnostic chord-level probe for frozen Melody Pair development stimuli."""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import platform
import sys
import time
import tracemalloc
import wave
from pathlib import Path

import numpy as np

from madmom_infer.audio.chroma import DeepChromaProcessor
from madmom_infer.features.chords import (
    CNNChordFeatureProcessor,
    CRFChordRecognitionProcessor,
    DeepChromaChordRecognitionProcessor,
)
from madmom_infer.models import chords_cfcrf, chords_cnn_feat, chords_dccrf, chroma_dnn


ROOT = Path(__file__).resolve().parents[2]
PAIR_ROOT = ROOT / "output" / "melody_pair_gt"
OUT = ROOT / "output" / "melody_chord_probe"
RAW = OUT / "raw"
FPS = 10.0
REVISION = "a3419d4043abeb8cdb73c1f678f93cc1c1016a52"
EXPECTED_MODELS = {
    "chroma_dnn.pkl": "d91aff59113ec6b85de9c9b1aafb065ed0c756072284cebc61564237e901ca94",
    "chords_dccrf.pkl": "64e72027c989d6db8ecaa2f097592d3124b94f0362bde225d0c686a8a68d8d03",
    "chords_cnnfeat.pkl": "59ac731a514880d7ec22ed9ee33935fc1683d2a03d8a7b4b81d26a3da944ce7d",
    "chords_cnncrf.pkl": "4b8a63b4bb5bea076cf1babc76d5cb0a3618e6125d9a3a998f441d61308676af",
}
ROOTS = {name: index for index, name in enumerate(("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"))}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def segment_rows(segments: np.ndarray) -> list[dict]:
    return [
        {"start": float(item["start"]), "end": float(item["end"]), "label": str(item["label"])}
        for item in segments
    ]


def label_at(segments: list[dict], timestamp: float) -> str:
    for segment in segments:
        if segment["start"] <= timestamp < segment["end"]:
            return segment["label"]
    return segments[-1]["label"] if segments else "N"


def beat_labels(segments: list[dict], duration: float) -> list[str]:
    return [label_at(segments, (beat + 0.5) * duration / 32.0) for beat in range(32)]


def chord_tones(label: str, shift: int = 0) -> set[int]:
    if label == "N" or ":" not in label:
        return set()
    root_name, quality = label.split(":", 1)
    root = (ROOTS[root_name] + shift) % 12
    third = 4 if quality == "maj" else 3
    return {root, (root + third) % 12, (root + 7) % 12}


def root_quality(label: str, shift: int = 0) -> tuple[int | None, str]:
    if label == "N" or ":" not in label:
        return None, "N"
    root_name, quality = label.split(":", 1)
    return (ROOTS[root_name] + shift) % 12, quality


def infer_one(path: Path, processors: dict) -> dict:
    started = time.perf_counter()
    deep = np.asarray(processors["deep"](str(path)), dtype=np.float32)
    deep_segments = segment_rows(processors["deep_decode"](deep))
    cnn = np.asarray(processors["cnn"](str(path)), dtype=np.float32)
    cnn_segments = segment_rows(processors["cnn_decode"](cnn))
    runtime = time.perf_counter() - started
    with wave.open(str(path), "rb") as wav_file:
        duration = wav_file.getnframes() / wav_file.getframerate()
    stem = path.stem
    np.savez_compressed(
        RAW / f"{stem}.npz",
        deep_chroma=deep,
        deep_times=np.arange(deep.shape[0], dtype=np.float32) / FPS,
        cnn_chord_features=cnn,
        cnn_times=np.arange(cnn.shape[0], dtype=np.float32) / FPS,
    )
    payload = {
        "fragment": stem,
        "path": path.relative_to(ROOT).as_posix(),
        "sha256": sha256(path),
        "runtime_seconds": runtime,
        "duration_seconds": duration,
        "deep_chroma_shape": list(deep.shape),
        "cnn_feature_shape": list(cnn.shape),
        "deep_chroma_segments": deep_segments,
        "cnn_crf_segments": cnn_segments,
        "deep_chroma_beat_labels": beat_labels(deep_segments, duration),
        "cnn_crf_beat_labels": beat_labels(cnn_segments, duration),
        "confidence_available": False,
        "raw_npz": (RAW / f"{stem}.npz").relative_to(ROOT).as_posix(),
    }
    (RAW / f"{stem}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def model_inventory() -> list[dict]:
    paths = [*chroma_dnn(), *chords_dccrf(), *chords_cnn_feat(), *chords_cfcrf()]
    inventory = []
    for path_value in paths:
        path = Path(path_value)
        digest = sha256(path)
        assert digest == EXPECTED_MODELS[path.name], (path, digest)
        inventory.append({"name": path.name, "path": str(path), "size": path.stat().st_size, "sha256": digest})
    return inventory


def make_processors() -> dict:
    return {
        "deep": DeepChromaProcessor(),
        "deep_decode": DeepChromaChordRecognitionProcessor(),
        "cnn": CNNChordFeatureProcessor(),
        "cnn_decode": CRFChordRecognitionProcessor(),
    }


def pair_observation(pair_id: str, a: dict, b: dict) -> dict:
    observations = []
    for shift in range(-6, 7):
        common_tones = []
        same_label = []
        same_quality = []
        root_intervals = []
        for la, lb in zip(a["cnn_crf_beat_labels"], b["cnn_crf_beat_labels"]):
            ta, tb = chord_tones(la), chord_tones(lb, shift)
            ra, qa = root_quality(la)
            rb, qb = root_quality(lb, shift)
            if ta and tb:
                common_tones.append(len(ta & tb))
                same_label.append(ta == tb)
                same_quality.append(qa == qb)
                root_intervals.append((rb - ra) % 12)
        observations.append({
            "additional_label_shift": shift,
            "mean_common_tones": float(np.mean(common_tones)) if common_tones else None,
            "exact_triad_fraction": float(np.mean(same_label)) if same_label else None,
            "same_quality_fraction": float(np.mean(same_quality)) if same_quality else None,
            "root_interval_histogram": {str(i): root_intervals.count(i) for i in sorted(set(root_intervals))},
        })
    deep_agreement = float(np.mean(np.asarray(a["deep_chroma_beat_labels"]) == np.asarray(a["cnn_crf_beat_labels"])))
    deep_agreement_b = float(np.mean(np.asarray(b["deep_chroma_beat_labels"]) == np.asarray(b["cnn_crf_beat_labels"])))
    return {
        "pair_id": pair_id,
        "a": a["fragment"], "b": b["fragment"],
        "pipeline_agreement_a": deep_agreement,
        "pipeline_agreement_b": deep_agreement_b,
        "cnn_crf_a": a["cnn_crf_beat_labels"],
        "cnn_crf_b": b["cnn_crf_beat_labels"],
        "deep_chroma_crf_a": a["deep_chroma_beat_labels"],
        "deep_chroma_crf_b": b["deep_chroma_beat_labels"],
        "transpose_observations": observations,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke-only", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    tracemalloc.start()
    setup_started = time.perf_counter()
    models = model_inventory()
    processors = make_processors()
    setup_seconds = time.perf_counter() - setup_started
    smoke_path = PAIR_ROOT / "clips" / "P02_A.wav"
    smoke = infer_one(smoke_path, processors)
    _, peak_memory = tracemalloc.get_traced_memory()
    environment = {
        "repo": "https://github.com/openmirlab/madmom-infer",
        "revision": REVISION,
        "package_version": importlib.metadata.version("madmom-infer"),
        "python": sys.version,
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "processor": platform.processor(),
        "compute": "CPU / NumPy; no GPU backend used for chord inference",
        "code_license": "BSD-2-Clause",
        "weights_license": "CC BY-NC-SA 4.0 / NON-COMMERCIAL",
        "models": models,
        "setup_seconds": setup_seconds,
        "smoke_runtime_seconds": smoke["runtime_seconds"],
        "tracemalloc_peak_bytes_approximate_python_allocations_only": peak_memory,
        "native_windows": True,
    }
    (OUT / "environment.json").write_text(json.dumps(environment, indent=2), encoding="utf-8")
    (OUT / "smoke.json").write_text(json.dumps(smoke, indent=2), encoding="utf-8")
    if args.smoke_only:
        print(json.dumps({"smoke": "PASS", "environment": environment, "output": str(OUT)}, indent=2))
        return

    rows = list(csv.DictReader((PAIR_ROOT / "pairs.csv").open(encoding="utf-8")))
    fragments = {smoke_path.stem: smoke}
    for path in sorted((PAIR_ROOT / "clips").glob("*.wav")):
        if path.stem not in fragments:
            fragments[path.stem] = infer_one(path, processors)
    pairs = [pair_observation(row["pair_id"], fragments[f'{row["pair_id"]}_A'], fragments[f'{row["pair_id"]}_B']) for row in rows]
    controls = [
        pair_observation(f"SELF_{pair_id}_A", fragments[f"{pair_id}_A"], fragments[f"{pair_id}_A"])
        for pair_id in ("P02", "P05", "P10")
    ]
    report = {
        "status": "CHORD_LEVEL_DIAGNOSTIC_NOT_PRODUCT",
        "dataset": "DEVELOPMENT_CONTAMINATED_NOT_FRESH_HOLDOUT",
        "new_audio_created": False,
        "pair_count": len(pairs),
        "positive_controls": "same frozen fragment versus itself",
        "pairs": pairs,
        "controls": controls,
    }
    (OUT / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"smoke": "PASS", "fragments": len(fragments), "pairs": len(pairs), "controls": len(controls), "output": str(OUT)}, indent=2))


if __name__ == "__main__":
    main()
