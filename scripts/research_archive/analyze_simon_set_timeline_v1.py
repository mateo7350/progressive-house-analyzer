"""Fixed-window descriptive timeline for the Simon Stereo set.

This creates separate physical/descriptive series. It intentionally contains no
single intensity score, no Rating logic, and no inferred timestamps for IDs.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import librosa
import matplotlib.pyplot as plt
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "output" / "set_intensity_study" / "simon_stereo_montreal_2024"
AUDIO = ROOT / "audio" / "sets" / "Simon Vuarambon - Live at Stereo, Montreal - 21.09.2024.wav"
SEGMENTS = BASE / "03_track_segments.csv"
WINDOW_SECONDS = 60.0
HOP_SECONDS = 30.0
ANALYSIS_SR = 22050
N_FFT = 2048
HOP_LENGTH = 512
FEATURES = ["rms", "low_freq_ratio", "percussive_activity", "spectral_centroid", "spectral_flatness"]


def hhmmss(seconds: float) -> str:
    seconds = int(round(seconds))
    return f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"


def as_float(value: str) -> float | None:
    try:
        return float(value) if value != "" else None
    except (TypeError, ValueError):
        return None


def robust_normalize(values: np.ndarray) -> tuple[np.ndarray, dict]:
    median = float(np.median(values))
    mad = float(np.median(np.abs(values - median)))
    scale = 1.4826 * mad
    if scale > 0:
        return (values - median) / scale, {"method": "robust_z_median_mad", "center": median, "scale": scale}
    standard_deviation = float(np.std(values))
    if standard_deviation > 0:
        return (values - float(np.mean(values))) / standard_deviation, {"method": "zscore_fallback_zero_mad", "center": float(np.mean(values)), "scale": standard_deviation}
    return np.zeros_like(values), {"method": "constant_feature_zero", "center": median, "scale": 0.0}


def percussive_onset_density(y: np.ndarray) -> float:
    # The component is only a diagnostic source for count density; no drum or
    # instrument identity is inferred.
    harmonic, percussive = librosa.effects.hpss(y)
    envelope = librosa.onset.onset_strength(y=percussive, sr=ANALYSIS_SR, hop_length=HOP_LENGTH)
    events = librosa.onset.onset_detect(onset_envelope=envelope, sr=ANALYSIS_SR, hop_length=HOP_LENGTH)
    return float(len(events) / WINDOW_SECONDS)


def window_features(y: np.ndarray) -> dict:
    spectrum = np.abs(librosa.stft(y, n_fft=N_FFT, hop_length=HOP_LENGTH, center=True))
    power = spectrum ** 2
    frequencies = librosa.fft_frequencies(sr=ANALYSIS_SR, n_fft=N_FFT)
    total = float(np.sum(power))
    low = float(np.sum(power[(frequencies >= 30.0) & (frequencies <= 250.0), :]))
    return {
        "rms": float(np.sqrt(np.mean(np.square(y), dtype=np.float64))),
        "low_freq_ratio": low / total if total > 0 else 0.0,
        "percussive_activity": percussive_onset_density(y),
        "spectral_centroid": float(np.mean(librosa.feature.spectral_centroid(S=spectrum, freq=frequencies))),
        "spectral_flatness": float(np.mean(librosa.feature.spectral_flatness(S=spectrum, power=1.0))),
    }


def read_windows() -> tuple[list[dict], float]:
    info = sf.info(AUDIO)
    duration = info.frames / info.samplerate
    starts = np.arange(0.0, duration - WINDOW_SECONDS + 1e-9, HOP_SECONDS)
    rows = []
    with sf.SoundFile(AUDIO, "r") as handle:
        for index, start in enumerate(starts, 1):
            handle.seek(int(round(start * info.samplerate)))
            source = handle.read(int(round(WINDOW_SECONDS * info.samplerate)), dtype="float32", always_2d=True)
            if len(source) != int(round(WINDOW_SECONDS * info.samplerate)):
                raise RuntimeError(f"incomplete fixed window {index}")
            mono = np.mean(source, axis=1, dtype=np.float32)
            resampled = resample_poly(mono, ANALYSIS_SR, int(info.samplerate)).astype(np.float32, copy=False)
            expected = int(round(WINDOW_SECONDS * ANALYSIS_SR))
            if len(resampled) < expected:
                raise RuntimeError(f"resampling shortened window {index}")
            values = window_features(resampled[:expected])
            rows.append({"window_index": index, "start_seconds": float(start), "end_seconds": float(start + WINDOW_SECONDS),
                         "mid_seconds": float(start + WINDOW_SECONDS / 2.0), **values})
            if index % 10 == 0 or index == len(starts):
                print(f"[{index}/{len(starts)}] {hhmmss(start)}", flush=True)
    return rows, duration


def known_context(change_seconds: float, segments: list[dict]) -> tuple[str, str]:
    # The source explicitly has no direct cue for 38/39. Its entire enclosing
    # interval remains ambiguous rather than inheriting either neighbour.
    known = [(int(row["track_index"]), as_float(row["cue_seconds"]), row) for row in segments]
    cue_37 = next(cue for index, cue, _row in known if index == 37)
    cue_40 = next(cue for index, cue, _row in known if index == 40)
    if cue_37 <= change_seconds <= cue_40:
        return "AMBIGUOUS", "between_position_37_and_40_missing_direct_cues"
    candidates = [(abs(change_seconds - cue), index, row) for index, cue, row in known if cue is not None]
    _distance, index, row = min(candidates, key=lambda item: item[0])
    return f"{index:02d} — {row['artist']} — {row['title']}", "nearest_known_1001_cue"


def select_changes(rows: list[dict], z: dict[str, np.ndarray], segments: list[dict]) -> list[dict]:
    matrix = np.column_stack([z[name] for name in FEATURES])
    distances = np.linalg.norm(np.diff(matrix, axis=0), axis=1)
    # Fixed non-maximum suppression prevents a single multi-window transition
    # from filling the report. It is not fitted or tuned from any label.
    candidates = sorted(range(1, len(rows)), key=lambda index: (-distances[index - 1], index))
    selected = []
    for index in candidates:
        if all(abs(index - other) > 2 for other in selected):
            selected.append(index)
        if len(selected) == 10:
            break
    selected.sort(key=lambda index: rows[index]["mid_seconds"])
    output = []
    for rank, index in enumerate(sorted(selected, key=lambda item: -distances[item - 1]), 1):
        delta = matrix[index] - matrix[index - 1]
        order = np.argsort(-np.abs(delta))
        context, context_method = known_context(rows[index]["mid_seconds"], segments)
        record = {"rank": rank, "window_index": rows[index]["window_index"], "timestamp_seconds": rows[index]["mid_seconds"],
                  "timestamp_hhmmss": hhmmss(rows[index]["mid_seconds"]), "change_distance": float(distances[index - 1]),
                  "track_context": context, "track_context_method": context_method,
                  "largest_feature_changes": "; ".join(f"{FEATURES[i]}:{delta[i]:+.3f}z" for i in order[:3])}
        for feature, value in zip(FEATURES, delta):
            record[f"delta_{feature}_z"] = float(value)
        output.append(record)
    return output


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader(); writer.writerows(rows)


def make_plot(rows: list[dict], segments: list[dict]) -> None:
    figure, axis = plt.subplots(figsize=(18, 8))
    colors = {"rms": "#ef476f", "low_freq_ratio": "#118ab2", "percussive_activity": "#06d6a0", "spectral_centroid": "#ffd166", "spectral_flatness": "#9b5de5"}
    for feature in FEATURES:
        axis.plot([row["mid_seconds"] / 60.0 for row in rows], [row[f"{feature}_z"] for row in rows], label=feature.replace("_", " "), lw=1.45, color=colors[feature])
    for segment in segments:
        cue = as_float(segment["cue_seconds"])
        if cue is not None:
            axis.axvline(cue / 60.0, color="#777", alpha=0.18, lw=0.65)
    cue_37 = as_float(next(row["cue_seconds"] for row in segments if row["track_index"] == "37"))
    cue_40 = as_float(next(row["cue_seconds"] for row in segments if row["track_index"] == "40"))
    axis.axvspan(cue_37 / 60.0, cue_40 / 60.0, color="#9b5de5", alpha=0.13, label="ambiguous cue region")
    axis.axhline(0.0, color="#222", lw=0.8); axis.set(xlabel="time (minutes)", ylabel="within-set robust z-score", title="Simon Vuarambon — descriptive audio timeline")
    axis.legend(ncol=3, loc="upper right"); axis.grid(alpha=0.18); figure.tight_layout()
    figure.savefig(BASE / "08_timeline_features.png", dpi=160); plt.close(figure)


def main() -> None:
    segments = list(csv.DictReader(SEGMENTS.open(encoding="utf-8")))
    # Derived alignment table: no source values are rewritten.
    aligned = []
    for index, row in enumerate(segments):
        current, following = as_float(row["cue_seconds"]), as_float(segments[index + 1]["cue_seconds"]) if index + 1 < len(segments) else 0.0
        if current is None or (index + 1 < len(segments) and following is None):
            status = "ambiguous_missing_cue"
        elif index + 1 < len(segments) and following - current < 60.0:
            status = "suspicious_short_interval"
        else:
            status = "exact_cue"
        aligned.append({**row, "alignment_status": status})
    write_csv(BASE / "03_track_segments_alignment.csv", aligned, list(aligned[0]) )

    rows, duration = read_windows()
    z, normalization = {}, {}
    for feature in FEATURES:
        z[feature], normalization[feature] = robust_normalize(np.asarray([row[feature] for row in rows]))
        for row, value in zip(rows, z[feature]):
            row[f"{feature}_z"] = float(value)
    feature_fields = ["window_index", "start_seconds", "end_seconds", "mid_seconds", *FEATURES, *[f"{name}_z" for name in FEATURES]]
    write_csv(BASE / "05_audio_timeline_features.csv", rows, feature_fields)
    changes = select_changes(rows, z, segments)
    change_fields = ["rank", "window_index", "timestamp_seconds", "timestamp_hhmmss", "change_distance", "largest_feature_changes", "track_context", "track_context_method", *[f"delta_{name}_z" for name in FEATURES]]
    write_csv(BASE / "06_change_points.csv", changes, change_fields)
    make_plot(rows, segments)
    summary = {"schema_version": "set_intensity_study_timeline_v1", "windowing": {"window_seconds": WINDOW_SECONDS, "hop_seconds": HOP_SECONDS, "analysis_sample_rate_hz": ANALYSIS_SR, "n_fft": N_FFT, "hop_length": HOP_LENGTH},
               "audio_duration_seconds": duration, "window_count": len(rows), "features": {"names": FEATURES, "normalization": normalization, "raw_ranges": {name: {"min": float(min(row[name] for row in rows)), "max": float(max(row[name] for row in rows))} for name in FEATURES}},
               "change_method": "Euclidean distance between consecutive five-feature robust-z vectors; top 10 with fixed ±2-window non-maximum suppression", "change_points": changes,
               "alignment": {"ambiguous_region": {"from_track_position": 37, "to_track_position": 40, "start_seconds": 9100.0, "end_seconds": 10275.0},
                             "suspicious_short_segment": {"from_track_position": 19, "to_track_position": 20, "duration_seconds": 49.0},
                             "derived_alignment_table": "03_track_segments_alignment.csv"}}
    (BASE / "07_timeline_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"windows": len(rows), "changes": changes, "normalization": normalization}, indent=2))


if __name__ == "__main__":
    main()
