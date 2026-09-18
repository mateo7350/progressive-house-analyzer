"""Run blind Beat This! inference without reading any Rekordbox reference data."""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import platform
import sys
import time
from pathlib import Path

import torch
import soundfile as sf
from beat_this.inference import CHECKPOINT_URL, File2Beats


ROOT = Path(__file__).resolve().parents[2]


def write_timestamps(path: Path, column: str, values) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["index", column])
        writer.writeheader()
        writer.writerows(
            {"index": index, column: f"{float(value):.9f}"}
            for index, value in enumerate(values)
        )


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", type=Path, default=ROOT / "audio/test.wav")
    parser.add_argument(
        "--output-dir", type=Path, default=ROOT / "output/beatthis_validation"
    )
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    audio_info = sf.info(str(args.audio.resolve()))

    started = time.perf_counter()
    tracker = File2Beats(checkpoint_path="final0", device="cpu", dbn=False)
    # File2Beats follows Postprocessor.__call__: (beats, downbeats). Note that
    # Beat This 1.1.0's File2File helper misleadingly unpacks this in reverse.
    beats, downbeats = tracker(str(args.audio.resolve()))
    elapsed = time.perf_counter() - started

    # Freeze raw model outputs before any Rekordbox reference is inspected.
    write_timestamps(args.output_dir / "raw_beats.csv", "timestamp", beats)
    write_timestamps(args.output_dir / "raw_downbeats.csv", "timestamp", downbeats)

    checkpoint = (
        Path(torch.hub.get_dir()) / "checkpoints" / "beat_this-final0.ckpt"
    )
    metadata = {
        "blind_inference": True,
        "reference_data_read": False,
        "audio_path": str(args.audio.resolve()),
        "audio_size_bytes": args.audio.stat().st_size,
        "audio_sample_rate_hz": audio_info.samplerate,
        "audio_duration_seconds": audio_info.duration,
        "model_sample_rate_hz": 22050,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "beat_this_version": importlib.metadata.version("beat-this"),
        "torch_version": torch.__version__,
        "device": "cpu",
        "cuda_available": torch.cuda.is_available(),
        "checkpoint_shortname": "final0",
        "checkpoint_url": f"{CHECKPOINT_URL}/final0.ckpt",
        "checkpoint_path": str(checkpoint),
        "checkpoint_size_bytes": checkpoint.stat().st_size,
        "checkpoint_sha256": sha256(checkpoint),
        "postprocessor": "minimal",
        "dbn": False,
        "beat_count": len(beats),
        "downbeat_count": len(downbeats),
        "first_beat_seconds": float(beats[0]) if len(beats) else None,
        "last_beat_seconds": float(beats[-1]) if len(beats) else None,
        "first_downbeat_seconds": float(downbeats[0]) if len(downbeats) else None,
        "last_downbeat_seconds": float(downbeats[-1]) if len(downbeats) else None,
        "inference_seconds": elapsed,
        "command_python": sys.executable,
    }
    (args.output_dir / "inference_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
