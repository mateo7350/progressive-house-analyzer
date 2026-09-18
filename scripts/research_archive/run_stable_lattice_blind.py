"""Build blind fixed-tempo and fixed-tempo-plus-snap beat lattices."""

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
HISTOGRAM_BIN_SECONDS = 0.010
CLUSTER_HALF_WIDTH_SECONDS = 0.030
TRIM_FRACTION = 0.10
SNAP_WINDOW_SECONDS = 0.080
DOWNBEAT_WINDOW_SECONDS = 0.050
SNAP_THRESHOLD_PERCENTILE = 25.0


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


def projected_peak(frame_times, probabilities, timestamp, window):
    selected = np.flatnonzero(np.abs(frame_times - timestamp) <= window + 1e-12)
    if not len(selected):
        raise RuntimeError(f"no evidence frame near {timestamp}")
    best = int(selected[np.argmax(probabilities[selected])])
    return float(frame_times[best]), float(probabilities[best])


def phase_scores(timestamps, frame_times, downbeat_probabilities):
    evidence = np.asarray(
        [projected_peak(frame_times, downbeat_probabilities, timestamp, DOWNBEAT_WINDOW_SECONDS)[1] for timestamp in timestamps]
    )
    rows = []
    for offset in range(4):
        indices = np.arange(offset, len(timestamps), 4)
        rows.append(
            {
                "offset": offset,
                "downbeat_count": len(indices),
                "probability_sum": float(np.sum(evidence[indices])),
                "probability_mean": float(np.mean(evidence[indices])),
            }
        )
    ranked = sorted(rows, key=lambda row: row["probability_mean"], reverse=True)
    return rows, int(ranked[0]["offset"]), float(ranked[0]["probability_mean"] - ranked[1]["probability_mean"])


def phase_grid(timestamps, offset, variant):
    return [
        {
            "beat_index": index,
            "timestamp": f"{timestamp:.9f}",
            "beat_position": int((index - offset) % 4 + 1),
            "is_downbeat": int((index - offset) % 4 + 1) == 1,
            "variant": variant,
        }
        for index, timestamp in enumerate(timestamps)
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", type=Path, default=ROOT / "audio/test.wav")
    parser.add_argument("--madmom-grid", type=Path, default=ROOT / "output/madmom_infer_validation/raw_grid.csv")
    parser.add_argument("--beat-frames", type=Path, default=ROOT / "output/fusion_repair_validation/beatthis_beat_frames.csv")
    parser.add_argument("--downbeat-frames", type=Path, default=ROOT / "output/fusion_validation/beatthis_downbeat_frames.csv")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output/stable_lattice_validation")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    madmom_rows = read_csv(args.madmom_grid)
    madmom_times = np.asarray([float(row["timestamp"]) for row in madmom_rows])
    iois = np.diff(madmom_times)
    quantized = np.round(iois / HISTOGRAM_BIN_SECONDS) * HISTOGRAM_BIN_SECONDS
    values, counts = np.unique(quantized, return_counts=True)
    modal_center = float(values[np.argmax(counts)])
    cluster_mask = np.abs(iois - modal_center) <= CLUSTER_HALF_WIDTH_SECONDS + 1e-12
    cluster = np.sort(iois[cluster_mask])
    trim_count = int(np.floor(len(cluster) * TRIM_FRACTION))
    trimmed = cluster[trim_count : len(cluster) - trim_count] if trim_count else cluster
    global_period = float(np.mean(trimmed))
    median = float(np.median(cluster))
    mad = float(np.median(np.abs(cluster - median)))
    percentiles = {str(p): float(np.percentile(cluster, p)) for p in (1, 5, 25, 50, 75, 95, 99)}
    tempo = {
        "blind_estimation": True,
        "reference_data_read": False,
        "method": "10 ms modal IOI bin; accept +/-30 ms; 10% trimmed mean of accepted cluster",
        "histogram_bin_seconds": HISTOGRAM_BIN_SECONDS,
        "dominant_cluster_center_seconds": modal_center,
        "cluster_half_width_seconds": CLUSTER_HALF_WIDTH_SECONDS,
        "trim_fraction_each_tail": TRIM_FRACTION,
        "global_period_seconds": global_period,
        "global_bpm": 60.0 / global_period,
        "total_iois": len(iois),
        "cluster_iois": len(cluster),
        "used_after_trim": len(trimmed),
        "rejected_outside_cluster": int(np.sum(~cluster_mask)),
        "trimmed_from_cluster": len(cluster) - len(trimmed),
        "cluster_median_seconds": median,
        "cluster_mad_seconds": mad,
        "cluster_robust_std_seconds": 1.4826 * mad,
        "cluster_percentiles_seconds": percentiles,
    }
    (args.output_dir / "tempo_estimation.json").write_text(json.dumps(tempo, indent=2), encoding="utf-8")

    with wave.open(str(args.audio.resolve()), "rb") as audio:
        duration = audio.getnframes() / audio.getframerate()
    anchor = float(madmom_times[0])
    beat_count = int(np.floor((duration - anchor) / global_period)) + 1
    ideal_times = anchor + np.arange(beat_count) * global_period
    write_csv(
        args.output_dir / "ideal_lattice.csv",
        ({"beat_index": index, "ideal_timestamp": f"{timestamp:.9f}"} for index, timestamp in enumerate(ideal_times)),
        ["beat_index", "ideal_timestamp"],
    )

    beat_rows = read_csv(args.beat_frames)
    beat_frame_times = np.asarray([float(row["timestamp"]) for row in beat_rows])
    beat_probabilities = np.asarray([float(row["beat_probability"]) for row in beat_rows])
    existing_probabilities = np.asarray(
        [projected_peak(beat_frame_times, beat_probabilities, timestamp, 0.050)[1] for timestamp in madmom_times]
    )
    snap_threshold = float(np.percentile(existing_probabilities, SNAP_THRESHOLD_PERCENTILE))
    snap_rows = []
    snapped_times = []
    rejected_for_regularity = 0
    for index, ideal in enumerate(ideal_times):
        peak_time, probability = projected_peak(beat_frame_times, beat_probabilities, ideal, SNAP_WINDOW_SECONDS)
        proposed_snap = probability >= snap_threshold
        selected = peak_time if proposed_snap else float(ideal)
        regular = index == 0 or selected - snapped_times[-1] >= global_period * 0.5
        if proposed_snap and not regular:
            selected = float(ideal)
            proposed_snap = False
            rejected_for_regularity += 1
        snapped_times.append(selected)
        snap_rows.append(
            {
                "beat_index": index,
                "ideal_timestamp": f"{ideal:.9f}",
                "snapped_timestamp": f"{selected:.9f}",
                "offset_ms": f"{(selected - ideal) * 1000:.6f}",
                "beat_probability": f"{probability:.9f}",
                "snapped": proposed_snap,
            }
        )
    snapped_times = np.asarray(snapped_times)
    write_csv(
        args.output_dir / "snapped_lattice.csv",
        snap_rows,
        ["beat_index", "ideal_timestamp", "snapped_timestamp", "offset_ms", "beat_probability", "snapped"],
    )

    downbeat_rows = read_csv(args.downbeat_frames)
    downbeat_frame_times = np.asarray([float(row["timestamp"]) for row in downbeat_rows])
    downbeat_probabilities = np.asarray([float(row["downbeat_probability"]) for row in downbeat_rows])
    ideal_scores, ideal_offset, ideal_margin = phase_scores(ideal_times, downbeat_frame_times, downbeat_probabilities)
    snapped_scores, snapped_offset, snapped_margin = phase_scores(snapped_times, downbeat_frame_times, downbeat_probabilities)
    combined_scores = [dict(variant="ideal_fixed_tempo", **row) for row in ideal_scores]
    combined_scores += [dict(variant="fixed_tempo_snap", **row) for row in snapped_scores]
    write_csv(
        args.output_dir / "global_phase_scores.csv",
        combined_scores,
        ["variant", "offset", "downbeat_count", "probability_sum", "probability_mean"],
    )
    ideal_grid = phase_grid(ideal_times, ideal_offset, "ideal_fixed_tempo")
    snapped_grid = phase_grid(snapped_times, snapped_offset, "fixed_tempo_snap")
    write_csv(args.output_dir / "ideal_global_phase_grid.csv", ideal_grid, list(ideal_grid[0]))
    write_csv(args.output_dir / "stable_global_phase_grid.csv", snapped_grid, list(snapped_grid[0]))

    offsets_ms = (snapped_times - ideal_times) * 1000
    snapped_mask = np.asarray([row["snapped"] for row in snap_rows], dtype=bool)
    snapped_offsets = np.abs(offsets_ms[snapped_mask])
    snapped_iois = np.diff(snapped_times)
    metadata = {
        "blind_construction": True,
        "reference_data_read": False,
        "inputs": {
            "madmom_grid_sha256": sha256(args.madmom_grid),
            "beat_frames_sha256": sha256(args.beat_frames),
            "downbeat_frames_sha256": sha256(args.downbeat_frames),
        },
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "audio_duration_seconds": duration,
        "anchor_timestamp": anchor,
        "anchor_source": "first frozen madmom beat timestamp",
        "global_period_seconds": global_period,
        "global_bpm": 60.0 / global_period,
        "generated_beats": beat_count,
        "snap_window_seconds": SNAP_WINDOW_SECONDS,
        "snap_threshold_rule": f"{SNAP_THRESHOLD_PERCENTILE:g}th percentile of max Beat This beat probability within +/-50 ms of existing madmom beats",
        "snap_probability_threshold": snap_threshold,
        "snapped_beats": int(np.sum(snapped_mask)),
        "unsnapped_beats": int(np.sum(~snapped_mask)),
        "regularity_rejections": rejected_for_regularity,
        "strictly_increasing": bool(np.all(snapped_iois > 0)),
        "minimum_snapped_ioi_seconds": float(np.min(snapped_iois)),
        "maximum_snapped_ioi_seconds": float(np.max(snapped_iois)),
        "snap_absolute_offset_ms": {
            "p50": float(np.percentile(snapped_offsets, 50)) if len(snapped_offsets) else None,
            "p95": float(np.percentile(snapped_offsets, 95)) if len(snapped_offsets) else None,
            "max": float(np.max(snapped_offsets)) if len(snapped_offsets) else None,
        },
        "ideal_phase": {"winning_offset": ideal_offset, "margin": ideal_margin, "scores": ideal_scores},
        "snapped_phase": {"winning_offset": snapped_offset, "margin": snapped_margin, "scores": snapped_scores},
        "no_beats_deleted": True,
    }
    (args.output_dir / "inference_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps({"tempo": tempo, "metadata": metadata}, indent=2))


if __name__ == "__main__":
    main()
