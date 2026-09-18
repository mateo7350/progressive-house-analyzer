"""Estimate three blind global beat clocks directly from audio periodicity."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import sys
import time
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf


ROOT = Path(__file__).resolve().parents[2]
SAMPLE_RATE = 44100
HOP_LENGTH = 128
N_FFT = 2048
BROADBAND_HZ = (30.0, 16000.0)
LOWFREQ_HZ = (30.0, 180.0)
BPM_RANGE = (120.0, 126.0)
COARSE_BPM_STEP = 0.01
COARSE_PHASE_STEP_SECONDS = 0.005
REFINE_BPM_RADIUS = 0.02
REFINE_BPM_STEP = 0.0005
REFINE_PHASE_RADIUS_SECONDS = 0.008
REFINE_PHASE_STEP_SECONDS = 0.00025
BLOCK_SECONDS = 30.0
BLOCK_TRIM_FRACTION = 0.10
COMBINATION_WEIGHTS = (0.5, 0.5)
DOWNBEAT_WINDOW_SECONDS = 0.050
TARGETS = ("broadband", "lowfreq", "combined")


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


def normalize_envelope(values: np.ndarray) -> tuple[np.ndarray, dict]:
    lower = float(np.percentile(values, 10))
    upper = float(np.percentile(values, 99))
    scale = max(upper - lower, np.finfo(float).eps)
    normalized = np.clip((values - lower) / scale, 0.0, 1.0)
    return normalized, {"p10": lower, "p99": upper}


def robust_periodic_score(times, frame_times, envelope):
    values = np.interp(times, frame_times, envelope)
    block_ids = np.floor(times / BLOCK_SECONDS).astype(int)
    block_scores = np.asarray([np.mean(values[block_ids == block]) for block in np.unique(block_ids)])
    ordered = np.sort(block_scores)
    trim = int(np.floor(len(ordered) * BLOCK_TRIM_FRACTION))
    used = ordered[trim : len(ordered) - trim] if trim else ordered
    return float(np.mean(used))


def evaluate(bpm, phase, duration, frame_times, broadband, lowfreq):
    period = 60.0 / bpm
    phase = float(phase % period)
    times = np.arange(phase, duration, period)
    broad_score = robust_periodic_score(times, frame_times, broadband)
    low_score = robust_periodic_score(times, frame_times, lowfreq)
    combined = COMBINATION_WEIGHTS[0] * broad_score + COMBINATION_WEIGHTS[1] * low_score
    return broad_score, low_score, combined


def search_stage(bpms, phase_factory, duration, frame_times, broadband, lowfreq, stage):
    rows = []
    best = {target: None for target in TARGETS}
    for bpm in bpms:
        phases = phase_factory(float(bpm))
        per_target = {target: None for target in TARGETS}
        for phase in phases:
            scores = evaluate(float(bpm), float(phase), duration, frame_times, broadband, lowfreq)
            score_map = dict(zip(TARGETS, scores))
            for target in TARGETS:
                candidate = (score_map[target], float(phase), scores)
                if per_target[target] is None or candidate[0] > per_target[target][0]:
                    per_target[target] = candidate
        for target in TARGETS:
            target_score, phase, scores = per_target[target]
            row = {
                "stage": stage,
                "target": target,
                "candidate_bpm": float(bpm),
                "best_phase": phase,
                "broadband_score": scores[0],
                "lowfreq_score": scores[1],
                "combined_score": scores[2],
                "target_score": target_score,
            }
            rows.append(row)
            if best[target] is None or target_score > best[target]["target_score"]:
                best[target] = row
    return rows, best


def phase_scores(timestamps, frame_times, probabilities):
    evidence = []
    for timestamp in timestamps:
        selected = np.abs(frame_times - timestamp) <= DOWNBEAT_WINDOW_SECONDS + 1e-12
        evidence.append(float(np.max(probabilities[selected])))
    evidence = np.asarray(evidence)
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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", type=Path, default=ROOT / "audio/test.wav")
    parser.add_argument("--downbeat-frames", type=Path, default=ROOT / "output/fusion_validation/beatthis_downbeat_frames.csv")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output/audio_clock_validation")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    started = time.perf_counter()
    audio, native_sr = sf.read(args.audio, dtype="float32", always_2d=False)
    if audio.ndim == 2:
        audio = np.mean(audio, axis=1)
    if native_sr != SAMPLE_RATE:
        audio = librosa.resample(audio, orig_sr=native_sr, target_sr=SAMPLE_RATE)
    duration = len(audio) / SAMPLE_RATE
    spectrum = np.abs(librosa.stft(audio, n_fft=N_FFT, hop_length=HOP_LENGTH, center=True))
    frequencies = librosa.fft_frequencies(sr=SAMPLE_RATE, n_fft=N_FFT)
    log_spectrum = np.log1p(spectrum)
    positive_flux = np.maximum(np.diff(log_spectrum, axis=1, prepend=log_spectrum[:, :1]), 0.0)
    broad_mask = (frequencies >= BROADBAND_HZ[0]) & (frequencies <= BROADBAND_HZ[1])
    low_mask = (frequencies >= LOWFREQ_HZ[0]) & (frequencies <= LOWFREQ_HZ[1])
    broadband_raw = np.mean(positive_flux[broad_mask], axis=0)
    lowfreq_raw = np.mean(positive_flux[low_mask], axis=0)
    broadband, broad_norm = normalize_envelope(broadband_raw)
    lowfreq, low_norm = normalize_envelope(lowfreq_raw)
    combined = COMBINATION_WEIGHTS[0] * broadband + COMBINATION_WEIGHTS[1] * lowfreq
    frame_times = librosa.frames_to_time(np.arange(len(broadband)), sr=SAMPLE_RATE, hop_length=HOP_LENGTH)
    envelope_rows = (
        {
            "timestamp": f"{timestamp:.9f}",
            "broadband_onset": f"{broad:.9f}",
            "lowfreq_onset": f"{low:.9f}",
            "combined_onset": f"{combo:.9f}",
        }
        for timestamp, broad, low, combo in zip(frame_times, broadband, lowfreq, combined)
    )
    write_csv(args.output_dir / "onset_envelopes.csv", envelope_rows, ["timestamp", "broadband_onset", "lowfreq_onset", "combined_onset"])

    coarse_bpms = np.arange(BPM_RANGE[0], BPM_RANGE[1] + COARSE_BPM_STEP / 2, COARSE_BPM_STEP)
    coarse_rows, coarse_best = search_stage(
        coarse_bpms,
        lambda bpm: np.arange(0.0, 60.0 / bpm, COARSE_PHASE_STEP_SECONDS),
        duration,
        frame_times,
        broadband,
        lowfreq,
        "coarse",
    )
    all_rows = list(coarse_rows)
    final_best = {}
    for target in TARGETS:
        coarse = coarse_best[target]
        refine_bpms = np.arange(coarse["candidate_bpm"] - REFINE_BPM_RADIUS, coarse["candidate_bpm"] + REFINE_BPM_RADIUS + REFINE_BPM_STEP / 2, REFINE_BPM_STEP)
        refine_rows, refine_best = search_stage(
            refine_bpms,
            lambda bpm, center=coarse["best_phase"]: np.mod(
                np.arange(center - REFINE_PHASE_RADIUS_SECONDS, center + REFINE_PHASE_RADIUS_SECONDS + REFINE_PHASE_STEP_SECONDS / 2, REFINE_PHASE_STEP_SECONDS),
                60.0 / bpm,
            ),
            duration,
            frame_times,
            broadband,
            lowfreq,
            f"refine_{target}",
        )
        target_rows = [row for row in refine_rows if row["target"] == target]
        all_rows.extend(target_rows)
        final_best[target] = refine_best[target]
    write_csv(args.output_dir / "tempo_search_scores.csv", all_rows, list(all_rows[0]))

    downbeat_rows = read_csv(args.downbeat_frames)
    downbeat_times = np.asarray([float(row["timestamp"]) for row in downbeat_rows])
    downbeat_probabilities = np.asarray([float(row["downbeat_probability"]) for row in downbeat_rows])
    phase_score_rows = []
    estimates = {}
    for target in TARGETS:
        selected = final_best[target]
        bpm = float(selected["candidate_bpm"])
        period = 60.0 / bpm
        anchor = float(selected["best_phase"] % period)
        lattice = np.arange(anchor, duration, period)
        write_csv(
            args.output_dir / f"lattice_{target}.csv",
            ({"beat_index": index, "timestamp": f"{timestamp:.9f}"} for index, timestamp in enumerate(lattice)),
            ["beat_index", "timestamp"],
        )
        scores, offset, margin = phase_scores(lattice, downbeat_times, downbeat_probabilities)
        phase_score_rows.extend(dict(variant=target, **row) for row in scores)
        grid_rows = []
        for index, timestamp in enumerate(lattice):
            position = int((index - offset) % 4 + 1)
            grid_rows.append(
                {
                    "beat_index": index,
                    "timestamp": f"{timestamp:.9f}",
                    "beat_position": position,
                    "is_downbeat": position == 1,
                    "variant": target,
                }
            )
        write_csv(args.output_dir / f"global_phase_grid_{target}.csv", grid_rows, list(grid_rows[0]))
        estimates[target] = {
            "bpm": bpm,
            "period_seconds": period,
            "anchor_seconds": anchor,
            "beats": len(lattice),
            "last_timestamp": float(lattice[-1]),
            "winning_metric_offset": offset,
            "metric_phase_margin": margin,
            "acoustic_scores": {
                "broadband": selected["broadband_score"],
                "lowfreq": selected["lowfreq_score"],
                "combined": selected["combined_score"],
            },
        }
    write_csv(args.output_dir / "global_phase_scores.csv", phase_score_rows, ["variant", "offset", "downbeat_count", "probability_sum", "probability_mean"])

    metadata = {
        "blind_construction": True,
        "reference_data_read": False,
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "audio_path": str(args.audio.resolve()),
        "audio_sha256": sha256(args.audio),
        "duration_seconds": duration,
        "sample_rate_hz": SAMPLE_RATE,
        "n_fft": N_FFT,
        "hop_length": HOP_LENGTH,
        "frame_rate_hz": SAMPLE_RATE / HOP_LENGTH,
        "broadband_hz": list(BROADBAND_HZ),
        "lowfreq_hz": list(LOWFREQ_HZ),
        "onset_definition": "positive first difference of log1p STFT magnitude, averaged within band",
        "normalization": {"broadband": broad_norm, "lowfreq": low_norm, "rule": "clip((x-p10)/(p99-p10), 0, 1)"},
        "combined_weights": {"broadband": COMBINATION_WEIGHTS[0], "lowfreq": COMBINATION_WEIGHTS[1]},
        "robust_aggregation": {"block_seconds": BLOCK_SECONDS, "block_trim_fraction_each_tail": BLOCK_TRIM_FRACTION, "within_block": "mean"},
        "search": {
            "bpm_range": list(BPM_RANGE),
            "coarse_bpm_step": COARSE_BPM_STEP,
            "coarse_phase_step_seconds": COARSE_PHASE_STEP_SECONDS,
            "refine_bpm_radius": REFINE_BPM_RADIUS,
            "refine_bpm_step": REFINE_BPM_STEP,
            "refine_phase_radius_seconds": REFINE_PHASE_RADIUS_SECONDS,
            "refine_phase_step_seconds": REFINE_PHASE_STEP_SECONDS,
        },
        "estimates": estimates,
        "downbeat_frames_sha256": sha256(args.downbeat_frames),
        "no_tracker_timestamp_alignment": True,
        "elapsed_seconds": time.perf_counter() - started,
    }
    (args.output_dir / "inference_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
