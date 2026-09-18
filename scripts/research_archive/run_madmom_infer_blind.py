"""Freeze blind madmom-infer downbeat predictions without reading PQTZ."""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import platform
import sys
import time
import wave
from pathlib import Path

import numpy as np
from madmom_infer.features.downbeats import (
    DBNDownBeatTrackingProcessor,
    RNNDownBeatProcessor,
)
from madmom_infer.models import (
    MODELS_REPO_RAW_BASE,
    _DOWNBEATS_BLSTM_FILES,
    _cache_root,
)


ROOT = Path(__file__).resolve().parents[2]
FPS = 100


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def audit_grid(grid: np.ndarray) -> tuple[list[dict], dict]:
    timestamps = grid[:, 0]
    positions = grid[:, 1].astype(int)
    intervals = np.diff(timestamps)
    median_interval = float(np.median(intervals)) if len(intervals) else None
    rows = []
    for index, (timestamp, position) in enumerate(zip(timestamps, positions)):
        if index == 0:
            interval = implicit_bpm = tempo_change = None
            expected = sequence_valid = phase_reset = position_jump = None
            abnormal_interval = None
        else:
            interval = float(timestamp - timestamps[index - 1])
            implicit_bpm = 60.0 / interval if interval > 0 else None
            previous_interval = float(intervals[index - 2]) if index > 1 else None
            tempo_change = (
                abs(interval / previous_interval - 1.0)
                if previous_interval and previous_interval > 0
                else None
            )
            expected = int(positions[index - 1] % 4 + 1)
            sequence_valid = position == expected
            phase_reset = position == 1 and expected != 1
            position_jump = not sequence_valid
            abnormal_interval = bool(
                median_interval
                and (interval < median_interval * 0.5 or interval > median_interval * 1.5)
            )
        rows.append(
            {
                "beat_index": index,
                "timestamp": f"{float(timestamp):.9f}",
                "beat_position": position,
                "previous_interval_seconds": "" if interval is None else f"{interval:.9f}",
                "implicit_bpm": "" if implicit_bpm is None else f"{implicit_bpm:.6f}",
                "expected_beat_position": "" if expected is None else expected,
                "sequence_valid": "" if sequence_valid is None else sequence_valid,
                "phase_reset": "" if phase_reset is None else phase_reset,
                "position_jump": "" if position_jump is None else position_jump,
                "abnormal_interval": "" if abnormal_interval is None else abnormal_interval,
                "abrupt_tempo_change": "" if tempo_change is None else tempo_change > 0.15,
                "relative_tempo_change": "" if tempo_change is None else f"{tempo_change:.6f}",
            }
        )
    audit = {
        "invalid_sequences": sum(row["sequence_valid"] is False for row in rows),
        "phase_resets": sum(row["phase_reset"] is True for row in rows),
        "beat_position_jumps": sum(row["position_jump"] is True for row in rows),
        "abnormal_intervals": sum(row["abnormal_interval"] is True for row in rows),
        "abrupt_tempo_changes": sum(row["abrupt_tempo_change"] is True for row in rows),
        "median_inter_beat_interval_seconds": median_interval,
        "interval_rule": "abnormal if <0.5x or >1.5x global median",
        "tempo_change_rule": "abrupt if consecutive inter-beat intervals differ by >15%",
    }
    return rows, audit


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", type=Path, default=ROOT / "audio/test.wav")
    parser.add_argument(
        "--output-dir", type=Path, default=ROOT / "output/madmom_infer_validation"
    )
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    with wave.open(str(args.audio.resolve()), "rb") as audio:
        duration = audio.getnframes() / audio.getframerate()
        sample_rate = audio.getframerate()

    started = time.perf_counter()
    rnn = RNNDownBeatProcessor()
    activations = rnn(str(args.audio.resolve()))
    decoder = DBNDownBeatTrackingProcessor(beats_per_bar=[4], fps=FPS)
    grid = np.asarray(decoder(activations), dtype=float)
    elapsed = time.perf_counter() - started

    raw_rows = [
        {"timestamp": f"{timestamp:.9f}", "beat_position": int(position)}
        for timestamp, position in grid
    ]
    write_csv(args.output_dir / "raw_grid.csv", raw_rows, ["timestamp", "beat_position"])

    meter_rows, meter_audit = audit_grid(grid)
    write_csv(args.output_dir / "meter_diagnostic.csv", meter_rows, list(meter_rows[0]))

    cache_root = _cache_root()
    weights = []
    for model in _DOWNBEATS_BLSTM_FILES:
        path = cache_root / model.relpath
        weights.append(
            {
                "filename": path.name,
                "relative_upstream_path": model.relpath,
                "source_url": f"{MODELS_REPO_RAW_BASE}/{model.relpath}",
                "local_path": str(path.resolve()),
                "size_bytes": path.stat().st_size,
                "sha256": sha256(path),
                "expected_sha256": model.sha256,
                "license": "CC BY-NC-SA 4.0",
                "provenance": "official CPJKU/madmom_models master",
            }
        )

    downbeats = grid[grid[:, 1] == 1, 0]
    metadata = {
        "blind_inference": True,
        "reference_data_read": False,
        "audio_path": str(args.audio.resolve()),
        "audio_duration_seconds": duration,
        "audio_sample_rate_hz": sample_rate,
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "madmom_infer_version": importlib.metadata.version("madmom-infer"),
        "numpy_version": np.__version__,
        "scipy_version": importlib.metadata.version("scipy"),
        "processor_pipeline": "RNNDownBeatProcessor -> DBNDownBeatTrackingProcessor",
        "processor_parameters": {
            "beats_per_bar": [4],
            "fps": FPS,
            "min_bpm": 55.0,
            "max_bpm": 215.0,
            "num_tempi": 60,
            "transition_lambda": 100,
            "observation_lambda": 16,
            "threshold": 0.05,
            "correct": True,
        },
        "fps_note": "Explicit 100 fps, matching RNNDownBeatProcessor framing and standard madmom pipeline.",
        "total_beats": len(grid),
        "beat_position_1_count": int(len(downbeats)),
        "first_beat_seconds": float(grid[0, 0]) if len(grid) else None,
        "last_beat_seconds": float(grid[-1, 0]) if len(grid) else None,
        "first_downbeat_seconds": float(downbeats[0]) if len(downbeats) else None,
        "last_downbeat_seconds": float(downbeats[-1]) if len(downbeats) else None,
        "inference_seconds": elapsed,
        "meter_audit": meter_audit,
        "weights": weights,
    }
    (args.output_dir / "inference_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
