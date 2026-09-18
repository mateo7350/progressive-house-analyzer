"""Blind conservative internal-gap repair over frozen madmom beat timestamps."""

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
from beat_this.inference import Audio2Frames
from beat_this.preprocessing import load_audio


ROOT = Path(__file__).resolve().parents[2]
FPS = 50.0
EVIDENCE_WINDOW_SECONDS = 0.050
LOCAL_HALF_WINDOW_BEATS = 16
GEOMETRIC_MULTIPLE_TOLERANCE = 0.15
MAX_GAP_MULTIPLE = 4
BEAT_THRESHOLD_PERCENTILE = 25.0


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows, fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def project_max(frame_times: np.ndarray, probabilities: np.ndarray, timestamp: float):
    selected = np.abs(frame_times - timestamp) <= EVIDENCE_WINDOW_SECONDS + 1e-12
    if not np.any(selected):
        raise RuntimeError(f"no model frame near {timestamp}")
    selected_indices = np.flatnonzero(selected)
    best_index = int(selected_indices[np.argmax(probabilities[selected])])
    return float(probabilities[best_index]), float(frame_times[best_index])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", type=Path, default=ROOT / "audio/test.wav")
    parser.add_argument("--madmom-grid", type=Path, default=ROOT / "output/madmom_infer_validation/raw_grid.csv")
    parser.add_argument("--downbeat-frames", type=Path, default=ROOT / "output/fusion_validation/beatthis_downbeat_frames.csv")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output/fusion_repair_validation")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    madmom_rows = read_csv(args.madmom_grid)
    timestamps = np.asarray([float(row["timestamp"]) for row in madmom_rows])
    downbeat_rows = read_csv(args.downbeat_frames)
    downbeat_frame_times = np.asarray([float(row["timestamp"]) for row in downbeat_rows])
    downbeat_probabilities = np.asarray([float(row["downbeat_probability"]) for row in downbeat_rows])

    signal, sample_rate = load_audio(str(args.audio.resolve()))
    started = time.perf_counter()
    processor = Audio2Frames(checkpoint_path="final0", device="cpu", float16=False)
    beat_logits_tensor, _ = processor(signal, sample_rate)
    elapsed = time.perf_counter() - started
    beat_logits = beat_logits_tensor.cpu().numpy().astype(float)
    beat_probabilities = torch.sigmoid(beat_logits_tensor).cpu().numpy().astype(float)
    beat_frame_times = np.arange(len(beat_logits), dtype=float) / FPS
    write_csv(
        args.output_dir / "beatthis_beat_frames.csv",
        (
            {
                "timestamp": f"{timestamp:.9f}",
                "beat_logit": f"{logit:.9f}",
                "beat_probability": f"{probability:.9f}",
            }
            for timestamp, logit, probability in zip(beat_frame_times, beat_logits, beat_probabilities)
        ),
        ["timestamp", "beat_logit", "beat_probability"],
    )

    existing_beat_evidence = np.asarray(
        [project_max(beat_frame_times, beat_probabilities, timestamp)[0] for timestamp in timestamps]
    )
    evidence_threshold = float(np.percentile(existing_beat_evidence, BEAT_THRESHOLD_PERCENTILE))
    iois = np.diff(timestamps)
    gap_rows = []
    candidates = []
    for index, timestamp in enumerate(timestamps):
        if index == 0:
            gap_rows.append({"beat_index": 0, "timestamp": f"{timestamp:.9f}", "local_period": "", "previous_ioi": "", "gap_ratio": ""})
            continue
        current_ioi_index = index - 1
        start = max(0, current_ioi_index - LOCAL_HALF_WINDOW_BEATS)
        end = min(len(iois), current_ioi_index + LOCAL_HALF_WINDOW_BEATS + 1)
        neighbor_indices = [candidate for candidate in range(start, end) if candidate != current_ioi_index]
        local_period = float(np.median(iois[neighbor_indices]))
        previous_ioi = float(iois[current_ioi_index])
        ratio = previous_ioi / local_period
        gap_rows.append(
            {
                "beat_index": index,
                "timestamp": f"{timestamp:.9f}",
                "local_period": f"{local_period:.9f}",
                "previous_ioi": f"{previous_ioi:.9f}",
                "gap_ratio": f"{ratio:.9f}",
            }
        )
        multiple = int(round(ratio))
        geometric = 2 <= multiple <= MAX_GAP_MULTIPLE and abs(ratio - multiple) <= GEOMETRIC_MULTIPLE_TOLERANCE
        if not geometric:
            continue
        for missing_number in range(1, multiple):
            expected = float(timestamps[index - 1] + missing_number * local_period)
            probability, peak_time = project_max(beat_frame_times, beat_probabilities, expected)
            accepted = probability >= evidence_threshold
            candidates.append(
                {
                    "gap_end_beat_index": index,
                    "expected_timestamp": f"{expected:.9f}",
                    "gap_ratio": f"{ratio:.9f}",
                    "integer_multiple": multiple,
                    "geometric_tolerance": GEOMETRIC_MULTIPLE_TOLERANCE,
                    "beatthis_probability": f"{probability:.9f}",
                    "probability_threshold": f"{evidence_threshold:.9f}",
                    "nearest_beatthis_peak_time": f"{peak_time:.9f}",
                    "distance_ms": f"{abs(peak_time - expected) * 1000:.6f}",
                    "accepted": accepted,
                }
            )
    write_csv(args.output_dir / "lattice_gap_diagnostic.csv", gap_rows, list(gap_rows[0]))
    candidate_fields = [
        "gap_end_beat_index", "expected_timestamp", "gap_ratio", "integer_multiple",
        "geometric_tolerance", "beatthis_probability", "probability_threshold",
        "nearest_beatthis_peak_time", "distance_ms", "accepted",
    ]
    write_csv(args.output_dir / "repair_candidates.csv", candidates, candidate_fields)

    repaired = [(float(timestamp), "madmom") for timestamp in timestamps]
    repaired.extend(
        (float(row["expected_timestamp"]), "inserted_beatthis")
        for row in candidates if row["accepted"]
    )
    repaired.sort(key=lambda item: item[0])
    repaired_rows = [
        {"beat_index": index, "timestamp": f"{timestamp:.9f}", "source": source}
        for index, (timestamp, source) in enumerate(repaired)
    ]
    write_csv(args.output_dir / "repaired_lattice.csv", repaired_rows, ["beat_index", "timestamp", "source"])

    repaired_timestamps = np.asarray([timestamp for timestamp, _ in repaired])
    repaired_downbeat_evidence = np.asarray(
        [project_max(downbeat_frame_times, downbeat_probabilities, timestamp)[0] for timestamp in repaired_timestamps]
    )
    phase_scores = []
    for offset in range(4):
        indices = np.arange(offset, len(repaired_timestamps), 4)
        phase_scores.append(
            {
                "offset": offset,
                "downbeat_count": len(indices),
                "probability_sum": float(np.sum(repaired_downbeat_evidence[indices])),
                "probability_mean": float(np.mean(repaired_downbeat_evidence[indices])),
            }
        )
    ranked = sorted(phase_scores, key=lambda row: row["probability_mean"], reverse=True)
    winner = int(ranked[0]["offset"])
    write_csv(args.output_dir / "global_phase_scores.csv", phase_scores, list(phase_scores[0]))
    phase_rows = []
    for index, (timestamp, source) in enumerate(repaired):
        position = int((index - winner) % 4 + 1)
        phase_rows.append(
            {
                "beat_index": index,
                "timestamp": f"{timestamp:.9f}",
                "beat_position": position,
                "is_downbeat": position == 1,
                "source": source,
            }
        )
    write_csv(
        args.output_dir / "repaired_global_phase_grid.csv",
        phase_rows,
        ["beat_index", "timestamp", "beat_position", "is_downbeat", "source"],
    )

    metadata = {
        "blind_repair": True,
        "reference_data_read": False,
        "madmom_beat_positions_ignored": True,
        "inputs": {
            "madmom_grid": str(args.madmom_grid.resolve()),
            "madmom_grid_sha256": sha256(args.madmom_grid),
            "frozen_downbeat_frames": str(args.downbeat_frames.resolve()),
            "frozen_downbeat_frames_sha256": sha256(args.downbeat_frames),
        },
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "beat_this_version": importlib.metadata.version("beat-this"),
        "torch_version": torch.__version__,
        "checkpoint": "final0",
        "device": "cpu",
        "dbn": False,
        "frame_rate_hz": FPS,
        "beat_probability_transform": "sigmoid(raw beat logit)",
        "evidence_window_seconds": EVIDENCE_WINDOW_SECONDS,
        "evidence_projection": "maximum probability in inclusive +/-50 ms",
        "local_period_rule": "median of up to 16 preceding and 16 following IOIs, excluding the tested IOI",
        "geometric_rule": f"nearest integer multiple 2..{MAX_GAP_MULTIPLE}, absolute gap-ratio distance <= {GEOMETRIC_MULTIPLE_TOLERANCE}",
        "beat_evidence_threshold_rule": f"{BEAT_THRESHOLD_PERCENTILE:g}th percentile of projected Beat This beat probabilities at all existing madmom beats",
        "beat_evidence_threshold": evidence_threshold,
        "geometric_holes_detected": len({row["gap_end_beat_index"] for row in candidates}),
        "repair_candidates": len(candidates),
        "accepted_insertions": sum(row["accepted"] for row in candidates),
        "inserted_timestamps": [float(row["expected_timestamp"]) for row in candidates if row["accepted"]],
        "original_beats": len(timestamps),
        "repaired_beats": len(repaired),
        "phase_scores": phase_scores,
        "winning_offset": winner,
        "runner_up_offset": int(ranked[1]["offset"]),
        "winning_mean_margin": float(ranked[0]["probability_mean"] - ranked[1]["probability_mean"]),
        "inference_seconds": elapsed,
        "outro_extrapolation": False,
    }
    (args.output_dir / "inference_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
