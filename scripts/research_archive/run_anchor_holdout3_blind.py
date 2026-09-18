"""ANCHOR HOLDOUT3: frozen LF clock plus frozen Beat This anchor shift, audio only."""
from __future__ import annotations

import csv
import hashlib
import importlib.metadata
import json
import platform
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
from beat_this.inference import Audio2Frames
from beat_this.preprocessing import load_audio

ROOT = Path(__file__).resolve().parents[2]
AUDIO = ROOT / "audio/anchor_holdout3"
OUT = ROOT / "output/anchor_holdout3"
BLIND = OUT / "blind"
AVAILABILITY = OUT / "gt_availability_pre_inference.json"
CHECKPOINT = Path.home() / ".cache/torch/hub/checkpoints/beat_this-final0.ckpt"
FPS = 50.0
BLOCK = 30.0
TRIM = 0.10
AGGREGATIONS = ("mean", "median", "trimmed_mean", "p75", "p90", "blockwise_robust")
EXTENSIONS = {".wav", ".mp3", ".flac", ".aiff", ".aif", ".m4a", ".ogg"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def trimmed_mean(values: np.ndarray) -> float:
    values = np.sort(values)
    count = int(len(values) * TRIM)
    selected = values[count : len(values) - count] if count else values
    return float(np.mean(selected))


def aggregate_stats(values: np.ndarray, times: np.ndarray) -> dict[str, float]:
    blocks = []
    for block_index in range(int(times[-1] // BLOCK) + 1):
        selected = values[(times >= block_index * BLOCK) & (times < (block_index + 1) * BLOCK)]
        if len(selected) >= 8:
            blocks.append(trimmed_mean(selected))
    return {
        "mean": float(np.mean(values)),
        "median": float(np.median(values)),
        "trimmed_mean": trimmed_mean(values),
        "p75": float(np.percentile(values, 75)),
        "p90": float(np.percentile(values, 90)),
        "blockwise_robust": float(np.median(blocks)),
    }


def peak_shape(shifts: np.ndarray, curve: list[float]) -> dict[str, float | int]:
    curve_array = np.asarray(curve)
    local = np.array(
        [index for index in range(1, len(curve_array) - 1) if curve_array[index] >= curve_array[index - 1] and curve_array[index] >= curve_array[index + 1]]
    )
    if not len(local):
        local = np.array([int(np.argmax(curve_array))])
    order = local[np.argsort(curve_array[local])[::-1]]
    top = int(order[0])
    second = int(order[1]) if len(order) > 1 else int(np.argmin(curve_array))
    base = float(np.min(curve_array))
    half = base + (float(curve_array[top]) - base) / 2
    left = top
    right = top
    while left > 0 and curve_array[left] >= half:
        left -= 1
    while right < len(curve_array) - 1 and curve_array[right] >= half:
        right += 1
    return {
        "peak_shift_ms": float(shifts[top] * 1000),
        "peak_value": float(curve_array[top]),
        "second_peak_shift_ms": float(shifts[second] * 1000),
        "second_peak_value": float(curve_array[second]),
        "prominence": float(curve_array[top] - curve_array[second]),
        "best_second_ratio": float(curve_array[top] / max(curve_array[second], 1e-12)),
        "half_height_width_ms": float((right - left) * (shifts[1] - shifts[0]) * 1000),
        "competitive_peaks": int(np.sum(curve_array[local] >= curve_array[top] - 0.05 * max(curve_array[top] - base, 1e-12))),
    }


def write_beats(path: Path, beats: np.ndarray) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["beat_index", "timestamp"])
        writer.writerows((index, f"{timestamp:.9f}") for index, timestamp in enumerate(beats))


def main() -> None:
    if not BLIND.is_dir():
        raise RuntimeError(f"missing frozen baseline directory {BLIND}")
    if (BLIND / "summary.json").exists():
        raise RuntimeError(f"refusing to overwrite completed blind run in {BLIND}")
    if not CHECKPOINT.is_file():
        raise RuntimeError(f"missing checkpoint {CHECKPOINT}")
    availability = json.loads(AVAILABILITY.read_text(encoding="utf-8"))
    availability_hashes = {row["track"]: row["audio_sha256"] for row in availability}
    audios = sorted(
        (path for path in AUDIO.iterdir() if path.is_file() and path.suffix.lower() in EXTENSIONS),
        key=lambda path: path.name.casefold(),
    )
    if len(audios) != 15:
        raise RuntimeError(f"expected exactly 15 tracks, found {len(audios)}")
    for audio in audios:
        if sha256(audio) != availability_hashes.get(audio.name):
            raise RuntimeError(f"dataset changed after availability audit: {audio}")

    model = Audio2Frames(checkpoint_path="final0", device="cpu", float16=False)
    reports = []
    frozen_files = []
    for audio in audios:
        track_dir = BLIND / audio.stem
        baseline_path = track_dir / "baseline.json"
        beats_path = track_dir / "beats.csv"
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        if baseline["audio_sha256"] != sha256(audio):
            raise RuntimeError(f"baseline identity mismatch: {audio}")
        with beats_path.open(newline="", encoding="utf-8") as handle:
            beats = np.array([float(row["timestamp"]) for row in csv.DictReader(handle)])
        clock = baseline["baseline_clock"]
        period = float(baseline["frozen_period_seconds"])

        signal, sample_rate = load_audio(str(audio.resolve()))
        with torch.inference_mode():
            beat_logits, _ = model(signal, sample_rate)
        probabilities = torch.sigmoid(beat_logits).cpu().numpy().astype(float)
        frame_times = np.arange(len(probabilities)) / FPS
        shift_step = 1 / FPS
        shifts = np.arange(-period / 2, period / 2 + shift_step / 2, shift_step)
        valid_beats = beats[(beats > period) & (beats < frame_times[-1] - period)]
        curves = {aggregation: [] for aggregation in AGGREGATIONS}
        for shift in shifts:
            times = valid_beats + shift
            values = np.interp(times, frame_times, probabilities)
            stats = aggregate_stats(values, times)
            for aggregation in AGGREGATIONS:
                curves[aggregation].append(stats[aggregation])
        shapes = {aggregation: peak_shape(shifts, curve) for aggregation, curve in curves.items()}
        predicted_shift = float(shifts[int(np.argmax(curves["blockwise_robust"]))])

        block_peaks = []
        for block_index in range(int(frame_times[-1] // BLOCK) + 1):
            selected = valid_beats[(valid_beats >= block_index * BLOCK) & (valid_beats < (block_index + 1) * BLOCK)]
            if len(selected) >= 12:
                block_peaks.append(float(shifts[int(np.argmax([np.median(np.interp(selected + shift, frame_times, probabilities)) for shift in shifts]))]))
        support = float(np.mean([abs((peak - predicted_shift + period / 2) % period - period / 2) <= 0.04 for peak in block_peaks]))
        dispersion = float(np.median([abs((peak - predicted_shift + period / 2) % period - period / 2) for peak in block_peaks]))
        report = {
            "track": audio.name,
            "audio_path": str(audio.relative_to(ROOT)),
            "audio_sha256": sha256(audio),
            "frozen_bpm": float(baseline["frozen_bpm"]),
            "frozen_period_seconds": period,
            "frozen_anchor_seconds": float(baseline["frozen_anchor_seconds"]),
            "beat_count": int(len(beats)),
            "beatthis_predicted_shift_ms": predicted_shift * 1000,
            "beatthis_resulting_anchor_seconds": float((baseline["frozen_anchor_seconds"] + predicted_shift) % period),
            "frame_rate_hz": FPS,
            "shift_grid_seconds": shifts.tolist(),
            "representation": {
                "model_output": "raw beat logit, first Audio2Frames output",
                "stored_curve_input": "sigmoid(raw beat logit)",
                "downbeat_output_used": False,
            },
            "aggregation_curves": {aggregation: [float(value) for value in curve] for aggregation, curve in curves.items()},
            "peak_metrics": shapes,
            "blocks": {
                "seconds": BLOCK,
                "preferred_shifts_ms": [peak * 1000 for peak in block_peaks],
                "median_shift_ms": float(np.median(block_peaks) * 1000),
                "circular_dispersion_ms": dispersion * 1000,
                "support_global_within_40ms_percent": support * 100,
                "stable": support >= 0.7,
            },
            "baseline_clock": clock,
            "blind": True,
            "reference_data_read": False,
        }
        activation_path = track_dir / "activation.json"
        activation_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        frozen_files.extend([beats_path, baseline_path, activation_path])
        reports.append(report)
        print(json.dumps({"track": audio.name, "blind_prediction_complete": True}), flush=True)

    summary_path = BLIND / "summary.json"
    summary_path.write_text(
        json.dumps(
            {
                "status": "ANCHOR HOLDOUT3 PREDICTIONS FROZEN BEFORE GROUND TRUTH",
                "tracks": reports,
                "predicted_aggregation": "blockwise_robust fixed before reference",
                "reference_data_read": False,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    frozen_files.append(summary_path)

    script_path = Path(__file__).resolve()
    baseline_path = ROOT / "scripts/run_downbeat_holdout2_blind.py"
    baseline_runner_path = ROOT / "scripts/run_anchor_holdout3_baseline_blind.py"
    availability_script = ROOT / "scripts/audit_anchor_holdout3_gt_availability.py"
    method_snapshot = OUT / "method_snapshot.md"
    method_snapshot.write_text(
        "\n".join(
            [
                "# ANCHOR HOLDOUT3 frozen method snapshot",
                "",
                "**ANCHOR HOLDOUT3 PREDICTIONS FROZEN BEFORE GROUND TRUTH.**",
                "",
                "- Baseline: current frozen audio-derived LF global clock, unchanged.",
                "- Beat This: version 1.1.0, checkpoint `final0`.",
                "- Representation: `sigmoid(raw beat logit)`, first `Audio2Frames` output only.",
                "- Downbeat activation: unused.",
                "- Frame resolution: 50 Hz (20 ms shift grid).",
                "- Search: shifts spanning plus/minus half the frozen lattice period.",
                "- Aggregation: `blockwise_robust` = median of 10% trimmed means in 30-second blocks.",
                "- Peak selection: global maximum of the frozen `blockwise_robust` curve.",
                "- Beat This changes only the global temporal anchor; BPM, period, beat count and continuity remain fixed.",
                f"- Blind script: `{script_path.relative_to(ROOT)}` SHA256 `{sha256(script_path)}`.",
                f"- Baseline implementation: `{baseline_path.relative_to(ROOT)}` SHA256 `{sha256(baseline_path)}`.",
                f"- Baseline runner: `{baseline_runner_path.relative_to(ROOT)}` SHA256 `{sha256(baseline_runner_path)}`.",
                f"- Availability audit script: `{availability_script.relative_to(ROOT)}` SHA256 `{sha256(availability_script)}`.",
                f"- Beat This version: `{importlib.metadata.version('beat-this')}`.",
                f"- Checkpoint: `{CHECKPOINT}` SHA256 `{sha256(CHECKPOINT)}`.",
                f"- Python: `{platform.python_version()}`.",
                "",
                "## Dataset SHA256",
                "",
                *[f"- `{report['audio_path']}`: `{report['audio_sha256']}`" for report in reports],
                "",
            ]
        ),
        encoding="utf-8",
    )
    frozen_files.extend([AVAILABILITY, method_snapshot])

    timestamp = datetime.now(timezone.utc).isoformat()
    manifest = {
        "status": "ANCHOR HOLDOUT3 PREDICTIONS FROZEN BEFORE GROUND TRUTH",
        "timestamp": timestamp,
        "track_count": len(reports),
        "audio_hashes": {report["track"]: report["audio_sha256"] for report in reports},
        "method": {
            "blind_script_sha256": sha256(script_path),
            "baseline_implementation_sha256": sha256(baseline_path),
            "baseline_runner_sha256": sha256(baseline_runner_path),
            "availability_script_sha256": sha256(availability_script),
            "beat_this_version": importlib.metadata.version("beat-this"),
            "checkpoint_path": str(CHECKPOINT),
            "checkpoint_sha256": sha256(CHECKPOINT),
            "frame_rate_hz": FPS,
            "block_seconds": BLOCK,
            "trim_fraction": TRIM,
            "predicted_aggregation": "blockwise_robust",
        },
        "files": [
            {"path": str(path.relative_to(ROOT)), "sha256": sha256(path), "size": path.stat().st_size}
            for path in frozen_files
        ],
    }
    manifest_path = OUT / "freeze_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({"freeze": True, "tracks": len(reports), "files": len(frozen_files), "manifest_sha256": sha256(manifest_path)}))


if __name__ == "__main__":
    main()
