"""Build a blind global-phase fusion grid without reading Rekordbox data."""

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

import numpy as np
import torch
from beat_this.inference import Audio2Frames, CHECKPOINT_URL
from beat_this.preprocessing import load_audio


ROOT = Path(__file__).resolve().parents[2]
FRAME_RATE_HZ = 50.0
EVIDENCE_WINDOW_SECONDS = 0.050


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_madmom_timestamps(path: Path) -> np.ndarray:
    with path.open(newline="", encoding="utf-8") as handle:
        return np.asarray([float(row["timestamp"]) for row in csv.DictReader(handle)])


def write_csv(path: Path, rows, fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", type=Path, default=ROOT / "audio/test.wav")
    parser.add_argument(
        "--madmom-grid",
        type=Path,
        default=ROOT / "output/madmom_infer_validation/raw_grid.csv",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=ROOT / "output/fusion_validation"
    )
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    madmom_timestamps = read_madmom_timestamps(args.madmom_grid)
    signal, sample_rate = load_audio(str(args.audio.resolve()))
    started = time.perf_counter()
    processor = Audio2Frames(checkpoint_path="final0", device="cpu", float16=False)
    _, downbeat_logits_tensor = processor(signal, sample_rate)
    elapsed = time.perf_counter() - started
    downbeat_logits = downbeat_logits_tensor.cpu().numpy().astype(float)
    downbeat_probabilities = torch.sigmoid(downbeat_logits_tensor).cpu().numpy().astype(float)
    frame_timestamps = np.arange(len(downbeat_logits), dtype=float) / FRAME_RATE_HZ

    frame_rows = (
        {
            "timestamp": f"{timestamp:.9f}",
            "downbeat_logit": f"{logit:.9f}",
            "downbeat_probability": f"{probability:.9f}",
        }
        for timestamp, logit, probability in zip(
            frame_timestamps, downbeat_logits, downbeat_probabilities
        )
    )
    write_csv(
        args.output_dir / "beatthis_downbeat_frames.csv",
        frame_rows,
        ["timestamp", "downbeat_logit", "downbeat_probability"],
    )

    evidence = []
    for beat_index, timestamp in enumerate(madmom_timestamps):
        selected = np.abs(frame_timestamps - timestamp) <= EVIDENCE_WINDOW_SECONDS + 1e-12
        if not np.any(selected):
            raise RuntimeError(f"no Beat This frame within evidence window at {timestamp}")
        evidence.append(
            {
                "beat_index": beat_index,
                "timestamp": f"{timestamp:.9f}",
                "downbeat_probability": f"{float(np.max(downbeat_probabilities[selected])):.9f}",
                "frames_in_window": int(np.sum(selected)),
            }
        )
    write_csv(
        args.output_dir / "beat_evidence.csv",
        evidence,
        ["beat_index", "timestamp", "downbeat_probability", "frames_in_window"],
    )

    probabilities = np.asarray([float(row["downbeat_probability"]) for row in evidence])
    phase_scores = []
    for offset in range(4):
        indices = np.arange(offset, len(madmom_timestamps), 4)
        phase_scores.append(
            {
                "offset": offset,
                "downbeat_count": len(indices),
                "probability_sum": float(np.sum(probabilities[indices])),
                "probability_mean": float(np.mean(probabilities[indices])),
            }
        )
    ranked = sorted(phase_scores, key=lambda row: row["probability_mean"], reverse=True)
    winner = int(ranked[0]["offset"])
    margin = float(ranked[0]["probability_mean"] - ranked[1]["probability_mean"])
    write_csv(
        args.output_dir / "global_phase_scores.csv",
        phase_scores,
        ["offset", "downbeat_count", "probability_sum", "probability_mean"],
    )

    grid_rows = []
    for beat_index, timestamp in enumerate(madmom_timestamps):
        position = int((beat_index - winner) % 4 + 1)
        grid_rows.append(
            {
                "timestamp": f"{timestamp:.9f}",
                "beat_position": position,
                "is_downbeat": position == 1,
            }
        )
    write_csv(
        args.output_dir / "global_phase_grid.csv",
        grid_rows,
        ["timestamp", "beat_position", "is_downbeat"],
    )

    checkpoint = Path(torch.hub.get_dir()) / "checkpoints" / "beat_this-final0.ckpt"
    metadata = {
        "blind_fusion": True,
        "reference_data_read": False,
        "madmom_beat_positions_ignored": True,
        "audio_path": str(args.audio.resolve()),
        "madmom_grid_path": str(args.madmom_grid.resolve()),
        "madmom_grid_sha256": sha256(args.madmom_grid),
        "madmom_beat_count": len(madmom_timestamps),
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "beat_this_version": importlib.metadata.version("beat-this"),
        "torch_version": torch.__version__,
        "device": "cpu",
        "checkpoint_shortname": "final0",
        "checkpoint_url": f"{CHECKPOINT_URL}/final0.ckpt",
        "checkpoint_path": str(checkpoint),
        "checkpoint_size_bytes": checkpoint.stat().st_size,
        "checkpoint_sha256": sha256(checkpoint),
        "dbn": False,
        "raw_output": "Audio2Frames downbeat logits before postprocessing",
        "probability_transform": "sigmoid(downbeat_logit)",
        "model_sample_rate_hz": 22050,
        "spectrogram_hop_samples": 441,
        "frame_rate_hz": FRAME_RATE_HZ,
        "frame_period_seconds": 1.0 / FRAME_RATE_HZ,
        "frame_count": len(downbeat_logits),
        "evidence_projection": "maximum probability within inclusive +/-50 ms",
        "evidence_window_seconds": EVIDENCE_WINDOW_SECONDS,
        "phase_score_primary": "mean downbeat probability at candidate position-1 beats",
        "phase_scores": phase_scores,
        "winning_offset": winner,
        "runner_up_offset": int(ranked[1]["offset"]),
        "winning_mean_margin": margin,
        "inference_seconds": elapsed,
    }
    (args.output_dir / "inference_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
