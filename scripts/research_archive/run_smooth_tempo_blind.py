"""Build three blind smooth-tempo integrated beat lattices."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import sys
import wave
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
ANCHOR_SECONDS = 0.010
WINDOWS = (32, 64, 128)
HISTOGRAM_BIN_SECONDS = 0.010
CLUSTER_HALF_WIDTH_SECONDS = 0.030
DOWNBEAT_WINDOW_SECONDS = 0.050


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


def centered_rolling_median(values: np.ndarray, window: int) -> np.ndarray:
    result = np.empty(len(values), dtype=float)
    left = window // 2
    right = window - left
    for index in range(len(values)):
        start = max(0, index - left)
        end = min(len(values), index + right)
        result[index] = np.median(values[start:end])
    return result


def projected_probability(frame_times, probabilities, timestamp):
    selected = np.flatnonzero(np.abs(frame_times - timestamp) <= DOWNBEAT_WINDOW_SECONDS + 1e-12)
    if not len(selected):
        raise RuntimeError(f"no downbeat frame near {timestamp}")
    return float(np.max(probabilities[selected]))


def score_phase(timestamps, frame_times, probabilities):
    evidence = np.asarray([projected_probability(frame_times, probabilities, timestamp) for timestamp in timestamps])
    scores = []
    for offset in range(4):
        indices = np.arange(offset, len(timestamps), 4)
        scores.append(
            {
                "offset": offset,
                "downbeat_count": len(indices),
                "probability_sum": float(np.sum(evidence[indices])),
                "probability_mean": float(np.mean(evidence[indices])),
            }
        )
    ranked = sorted(scores, key=lambda row: row["probability_mean"], reverse=True)
    return scores, int(ranked[0]["offset"]), float(ranked[0]["probability_mean"] - ranked[1]["probability_mean"])


def integrate_lattice(curve_times, curve_periods, duration):
    timestamps = [ANCHOR_SECONDS]
    while True:
        period = float(np.interp(timestamps[-1], curve_times, curve_periods))
        next_timestamp = timestamps[-1] + period
        if next_timestamp > duration:
            break
        timestamps.append(next_timestamp)
    return np.asarray(timestamps)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", type=Path, default=ROOT / "audio/test.wav")
    parser.add_argument("--madmom-grid", type=Path, default=ROOT / "output/madmom_infer_validation/raw_grid.csv")
    parser.add_argument("--downbeat-frames", type=Path, default=ROOT / "output/fusion_validation/beatthis_downbeat_frames.csv")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output/smooth_tempo_validation")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    madmom_times = np.asarray([float(row["timestamp"]) for row in read_csv(args.madmom_grid)])
    iois = np.diff(madmom_times)
    midpoints = (madmom_times[:-1] + madmom_times[1:]) / 2
    quantized = np.round(iois / HISTOGRAM_BIN_SECONDS) * HISTOGRAM_BIN_SECONDS
    values, counts = np.unique(quantized, return_counts=True)
    modal_center = float(values[np.argmax(counts)])
    accepted = np.abs(iois - modal_center) <= CLUSTER_HALF_WIDTH_SECONDS + 1e-12
    raw_rows = [
        {
            "ioi_index": index,
            "timestamp_mid": f"{midpoint:.9f}",
            "ioi": f"{ioi:.9f}",
            "instantaneous_bpm": f"{60.0 / ioi:.9f}",
            "accepted": bool(is_accepted),
            "reason": "dominant_cluster" if is_accepted else "outside_modal_cluster_+/-30ms",
        }
        for index, (midpoint, ioi, is_accepted) in enumerate(zip(midpoints, iois, accepted))
    ]
    write_csv(args.output_dir / "raw_ioi.csv", raw_rows, list(raw_rows[0]))

    accepted_times = midpoints[accepted]
    accepted_iois = iois[accepted]
    median = float(np.median(accepted_iois))
    mad = float(np.median(np.abs(accepted_iois - median)))
    with wave.open(str(args.audio.resolve()), "rb") as audio:
        duration = audio.getnframes() / audio.getframerate()
    downbeat_rows = read_csv(args.downbeat_frames)
    downbeat_times = np.asarray([float(row["timestamp"]) for row in downbeat_rows])
    downbeat_probabilities = np.asarray([float(row["downbeat_probability"]) for row in downbeat_rows])

    phase_score_rows = []
    variants = {}
    for window in WINDOWS:
        rolling_at_accepted = centered_rolling_median(accepted_iois, window)
        curve_periods = np.interp(midpoints, accepted_times, rolling_at_accepted)
        curve_bpm = 60.0 / curve_periods
        curve_rows = [
            {"timestamp": f"{timestamp:.9f}", "period_seconds": f"{period:.9f}", "bpm": f"{bpm:.9f}"}
            for timestamp, period, bpm in zip(midpoints, curve_periods, curve_bpm)
        ]
        write_csv(args.output_dir / f"tempo_curve_w{window}.csv", curve_rows, list(curve_rows[0]))

        lattice = integrate_lattice(midpoints, curve_periods, duration)
        lattice_rows = [{"beat_index": index, "timestamp": f"{timestamp:.9f}"} for index, timestamp in enumerate(lattice)]
        write_csv(args.output_dir / f"lattice_w{window}.csv", lattice_rows, list(lattice_rows[0]))
        scores, winning_offset, margin = score_phase(lattice, downbeat_times, downbeat_probabilities)
        phase_score_rows.extend(dict(variant=f"w{window}", **row) for row in scores)
        grid_rows = []
        for index, timestamp in enumerate(lattice):
            position = int((index - winning_offset) % 4 + 1)
            grid_rows.append(
                {
                    "beat_index": index,
                    "timestamp": f"{timestamp:.9f}",
                    "beat_position": position,
                    "is_downbeat": position == 1,
                    "variant": f"w{window}",
                }
            )
        write_csv(args.output_dir / f"global_phase_grid_w{window}.csv", grid_rows, list(grid_rows[0]))
        slope_bpm_per_second = float(np.polyfit(midpoints, curve_bpm, 1)[0])
        variants[f"w{window}"] = {
            "window_beats": window,
            "generated_beats": len(lattice),
            "last_timestamp": float(lattice[-1]),
            "winning_offset": winning_offset,
            "winning_margin": margin,
            "bpm_min": float(np.min(curve_bpm)),
            "bpm_max": float(np.max(curve_bpm)),
            "bpm_range": float(np.ptp(curve_bpm)),
            "bpm_std": float(np.std(curve_bpm)),
            "bpm_trend_per_minute": slope_bpm_per_second * 60,
        }

    write_csv(
        args.output_dir / "global_phase_scores.csv",
        phase_score_rows,
        ["variant", "offset", "downbeat_count", "probability_sum", "probability_mean"],
    )
    metadata = {
        "blind_construction": True,
        "reference_data_read": False,
        "algorithm": "dominant-cluster filtering; centered rolling median W32/W64/W128; linear interpolation; forward integration",
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "inputs": {
            "madmom_grid_sha256": sha256(args.madmom_grid),
            "downbeat_frames_sha256": sha256(args.downbeat_frames),
        },
        "anchor_timestamp": ANCHOR_SECONDS,
        "anchor_source": "fixed from prior blind stable-tempo experiment",
        "audio_duration_seconds": duration,
        "filter": {
            "histogram_bin_seconds": HISTOGRAM_BIN_SECONDS,
            "dominant_cluster_center_seconds": modal_center,
            "cluster_half_width_seconds": CLUSTER_HALF_WIDTH_SECONDS,
            "total_iois": len(iois),
            "accepted_iois": int(np.sum(accepted)),
            "rejected_iois": int(np.sum(~accepted)),
            "accepted_median_seconds": median,
            "accepted_mad_seconds": mad,
            "accepted_robust_std_seconds": 1.4826 * mad,
        },
        "windows_frozen_together_before_reference": list(WINDOWS),
        "variants": variants,
        "no_snap": True,
        "no_dynamic_phase": True,
    }
    (args.output_dir / "inference_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
