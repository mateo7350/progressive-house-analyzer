"""Materialize official Essentia engagement regression predictions read-only.

The script intentionally reuses the benchmark's already-resolved playback
paths. It runs only the official EffNet embedding extractor plus the official
engagement-regression head. No metadata or audio file is written.
"""

from __future__ import annotations

import csv
import json
import os
import time
from pathlib import Path
from typing import Any

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
BENCHMARK = ROOT / "output" / "external_energy_benchmark_v1" / "dj_tagger_per_track_outputs.csv"
MODEL_DIR = ROOT / "output" / "external_energy_benchmark_v1" / "dj_tagger_models"
OUT = ROOT / "output" / "peak_appropriateness_explicit_features_v1"
RAW = OUT / "engagement_raw_results.jsonl"

EMBED_MODEL = "discogs-effnet-bs64-1.pb"
HEAD_MODEL = "engagement_regression-discogs-effnet-1.pb"


def to_wsl_path(path: str) -> str:
    if len(path) >= 3 and path[1:3] in (":/", ":\\"):
        rest = path[3:].replace("\\", "/")
        return f"/mnt/{path[0].lower()}/{rest}"
    return path.replace("\\", "/")


def load_cache() -> dict[str, dict[str, Any]]:
    if not RAW.exists():
        return {}
    results: dict[str, dict[str, Any]] = {}
    for line in RAW.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("status") == "OK" and row.get("head_model") == HEAD_MODEL:
            results[str(row["ContentID"])] = row
    return results


def append_raw(row: dict[str, Any]) -> None:
    with RAW.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        fh.flush()


def main() -> int:
    # Essentia TensorFlow is available only in the previously validated WSL
    # runtime. Keep the model setup explicit instead of changing DJ Tagger.
    import essentia.standard as es  # noqa: PLC0415

    if not (MODEL_DIR / EMBED_MODEL).is_file() or not (MODEL_DIR / HEAD_MODEL).is_file():
        raise RuntimeError("missing official EffNet embedding or engagement model")
    OUT.mkdir(parents=True, exist_ok=True)
    with BENCHMARK.open("r", encoding="utf-8", newline="") as fh:
        tracks = [row for row in csv.DictReader(fh) if row.get("status") == "OK"]
    if len(tracks) != 210:
        raise RuntimeError(f"expected 210 successful benchmark tracks, found {len(tracks)}")

    shard_index = int(os.environ.get("ENGAGEMENT_SHARD_INDEX", "0"))
    shard_count = int(os.environ.get("ENGAGEMENT_SHARD_COUNT", "1"))
    if shard_count < 1 or not 0 <= shard_index < shard_count:
        raise RuntimeError("invalid engagement shard configuration")
    assigned = [track for index, track in enumerate(tracks) if index % shard_count == shard_index]
    cache = load_cache()
    embed = es.TensorflowPredictEffnetDiscogs(
        graphFilename=str(MODEL_DIR / EMBED_MODEL), output="PartitionedCall:1"
    )
    head = es.TensorflowPredict2D(
        graphFilename=str(MODEL_DIR / HEAD_MODEL), output="model/Identity"
    )
    print("Loaded official Essentia engagement_regression-discogs-effnet-1.pb", flush=True)

    for index, track in enumerate(assigned, start=1):
        content_id = track["ContentID"]
        if content_id in cache:
            print(f"[{index}/{len(assigned)}] CACHE HIT | {track['artist']} - {track['title']}", flush=True)
            continue
        started = time.monotonic()
        record: dict[str, Any] = {
            "ContentID": content_id,
            "status": "OK",
            "embedding_model": EMBED_MODEL,
            "head_model": HEAD_MODEL,
            "input_path": track["benchmark_path"],
        }
        try:
            audio = es.MonoLoader(filename=to_wsl_path(track["benchmark_path"]), sampleRate=16000)()
            predictions = head(embed(audio))
            record["engagement"] = float(np.mean(predictions))
            record["frame_count"] = int(len(predictions))
            record["elapsed_seconds"] = round(time.monotonic() - started, 3)
            print(f"[{index}/{len(assigned)}] DONE | {track['artist']} - {track['title']} | engagement={record['engagement']:.6f}", flush=True)
        except Exception as exc:  # Preserve failures explicitly; never coerce to a score.
            record["status"] = "FAILED"
            record["error"] = f"{type(exc).__name__}: {exc}"
            record["elapsed_seconds"] = round(time.monotonic() - started, 3)
            print(f"[{index}/{len(assigned)}] FAILED | {record['error']}", flush=True)
        append_raw(record)

    successful = len(load_cache())
    print(f"complete={successful}/210", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
