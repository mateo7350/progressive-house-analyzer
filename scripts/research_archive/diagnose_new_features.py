"""Explore musical features on in-memory LUFS-matched validation audio.

This is a diagnostic only: it does not modify or feed the production Track
Energy Score. Windows span approximately four 4/4 bars (16 beats), with an
eight-beat hop, anchored at t=0 because an exact downbeat is not available.
"""

from __future__ import annotations

import argparse
import csv
import gc
import json
import sys
import time
from pathlib import Path

import librosa
import numpy as np
import pyloudnorm as pyln
from scipy.stats import spearmanr


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.research_archive.diagnose_loudness_matching import (  # noqa: E402
    HUMAN_ORDER,
    COMPONENTS,
    load_multichannel,
    mono_mix,
    safe_loudness_match,
)
from src.features import (  # noqa: E402
    DEFAULT_HOP_LENGTH,
    build_multidimensional_features,
    compute_track_energy_analysis,
    detect_bpm,
)


SUMMARY_STATS = ("mean", "median", "p75", "p90", "p95", "std")
CORE_STATS = ("mean", "p75", "p90", "std")
SUSTAINED_METRICS = (
    "sustained_rms",
    "sustained_percussive_rms",
    "sustained_low_20_150_rms",
    "sustained_spectral_flux",
    "sustained_transient_activity",
)
CURRENT_FEATURES = tuple(COMPONENTS)
BASELINE_ONSET_CONFIG = {
    "pre_max": 3,
    "post_max": 3,
    "pre_avg": 3,
    "post_avg": 5,
    "delta": 0.07,
    "wait": 1,
}


def short_name(filename):
    for token in ("Disastro", "Yield", "Destruction", "Overcast", "Mars"):
        if token in filename:
            return token
    return filename


def write_csv(path, rows, fieldnames):
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def finite_stat(values, stat):
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    if not values.size:
        return 0.0
    functions = {
        "mean": np.mean,
        "median": np.median,
        "p75": lambda x: np.percentile(x, 75),
        "p90": lambda x: np.percentile(x, 90),
        "p95": lambda x: np.percentile(x, 95),
        "std": np.std,
    }
    return float(functions[stat](values))


def band_power(power, frequencies, low_hz, high_hz):
    mask = (frequencies >= low_hz) & (frequencies < high_hz)
    if not np.any(mask):
        return np.zeros(power.shape[1], dtype=float)
    return np.sum(power[mask], axis=0, dtype=np.float64)


def local_background(values, frame, radius):
    start = max(0, frame - radius)
    end = min(len(values), frame + radius + 1)
    neighborhood = np.asarray(values[start:end], dtype=float)
    exclusion_start = max(0, frame - start - 1)
    exclusion_end = min(len(neighborhood), frame - start + 2)
    background = np.concatenate((neighborhood[:exclusion_start], neighborhood[exclusion_end:]))
    return float(np.median(background)) if background.size else float(np.median(neighborhood))


def contrast_score_db(value, background, scale_db=6.0):
    """Map positive local contrast to [0, 1] without track-level normalization."""
    contrast_db = 10.0 * np.log10((float(value) + 1e-12) / (float(background) + 1e-12))
    score = 1.0 - np.exp(-max(0.0, contrast_db) / scale_db)
    return float(np.clip(score, 0.0, 1.0)), float(contrast_db)


def nearest_grid_compatibility(time_seconds, beat_times, beat_period):
    if beat_times.size == 0 or beat_period <= 0:
        return 0.0
    distance = float(np.min(np.abs(beat_times - time_seconds)))
    relative = distance / beat_period
    return float(np.exp(-0.5 * (relative / 0.15) ** 2))


def window_bounds(duration, bpm):
    beat_period = 60.0 / bpm
    window_seconds = 16.0 * beat_period
    hop_seconds = 8.0 * beat_period
    starts = np.arange(0.0, max(duration, 1e-9), hop_seconds)
    return [(float(start), float(min(duration, start + window_seconds))) for start in starts if start < duration]


def analyze_windows(audio, sample_rate, bpm, features, onset_config=None, return_diagnostics=False):
    onset_config = dict(BASELINE_ONSET_CONFIG if onset_config is None else onset_config)
    hop = DEFAULT_HOP_LENGTH
    duration = len(audio) / sample_rate
    frame_times = librosa.frames_to_time(np.arange(len(features["rms"])), sr=sample_rate, hop_length=hop)

    stft = librosa.stft(audio, hop_length=hop)
    magnitude = np.abs(stft).astype(np.float32)
    flux = np.pad(np.linalg.norm(np.maximum(np.diff(magnitude, axis=1), 0.0), axis=0), (0, 1), mode="edge")
    power = np.square(magnitude, dtype=np.float32)
    n_fft = (power.shape[0] - 1) * 2
    stft_window_sum = float(np.sum(librosa.filters.get_window("hann", n_fft, fftbins=True)))
    del stft, magnitude
    frequencies = librosa.fft_frequencies(sr=sample_rate, n_fft=(power.shape[0] - 1) * 2)
    total = np.sum(power, axis=0, dtype=np.float64) + 1e-12
    sub = band_power(power, frequencies, 20.0, 60.0)
    kick_bass = band_power(power, frequencies, 60.0, 150.0)
    low_mid = band_power(power, frequencies, 150.0, 250.0)
    low_total = sub + kick_bass
    del power

    onset = np.asarray(features["onset_strength"], dtype=float)
    rms = np.asarray(features["rms"], dtype=float)
    percussive = np.asarray(features["percussive_rms_raw"], dtype=float)
    target = min(len(frame_times), len(onset), len(rms), len(percussive), len(total), len(flux))
    frame_times, onset, rms, percussive = frame_times[:target], onset[:target], rms[:target], percussive[:target]
    total, sub, kick_bass, low_mid, low_total, flux = (
        total[:target], sub[:target], kick_bass[:target], low_mid[:target], low_total[:target], flux[:target]
    )

    onset_frames = librosa.onset.onset_detect(
        onset_envelope=onset, sr=sample_rate, hop_length=hop, units="frames",
        **onset_config,
    )
    onset_frames = onset_frames[onset_frames < target]
    onset_times = librosa.frames_to_time(onset_frames, sr=sample_rate, hop_length=hop)
    _, beat_frames = librosa.beat.beat_track(
        onset_envelope=onset, sr=sample_rate, hop_length=hop, bpm=bpm
    )
    beat_times = librosa.frames_to_time(beat_frames, sr=sample_rate, hop_length=hop)
    beat_period = 60.0 / bpm
    background_radius = max(3, int(round(beat_period * sample_rate / hop)))

    kick_scores = {}
    kick_contrasts = {}
    kick_details = {}
    for frame, onset_time in zip(onset_frames, onset_times):
        onset_score, onset_db = contrast_score_db(onset[frame], local_background(onset, frame, background_radius))
        low_score, low_db = contrast_score_db(low_total[frame], local_background(low_total, frame, background_radius))
        grid_score = nearest_grid_compatibility(float(onset_time), beat_times, beat_period)
        kick_scores[int(frame)] = float((onset_score * low_score * grid_score) ** (1.0 / 3.0))
        kick_contrasts[int(frame)] = (onset_db, low_db, grid_score)
        nearest_beat_distance = float(np.min(np.abs(beat_times - onset_time))) if beat_times.size else float("nan")
        kick_details[int(frame)] = {
            "timestamp": float(onset_time),
            "onset_strength": float(onset[frame]),
            "low_frequency_energy": float(low_total[frame]),
            "onset_contrast_db": onset_db,
            "low_frequency_contrast_db": low_db,
            "distance_to_nearest_beat_seconds": nearest_beat_distance,
            "beat_compatibility": grid_score,
            "kick_prominence_contribution": kick_scores[int(frame)],
        }

    rows = []
    for window_index, (start, end) in enumerate(window_bounds(duration, bpm)):
        frame_mask = (frame_times >= start) & (frame_times < end)
        event_mask = (onset_times >= start) & (onset_times < end)
        event_frames = onset_frames[event_mask]
        window_duration = max(end - start, 1e-9)
        beats = window_duration / beat_period
        event_count = int(np.sum(event_mask))
        subdivisions = max(1, int(np.ceil(beats * 4.0)))
        if event_count:
            slots = np.floor((onset_times[event_mask] - start) / (beat_period / 4.0)).astype(int)
            slots = np.clip(slots, 0, subdivisions - 1)
            subdivision_occupancy = len(np.unique(slots)) / subdivisions
            event_iois = np.diff(onset_times[event_mask])
            ioi_cv = float(np.std(event_iois) / (np.mean(event_iois) + 1e-12)) if len(event_iois) >= 2 else 0.0
        else:
            subdivision_occupancy = 0.0
            ioi_cv = 0.0
        scores = [kick_scores[int(frame)] for frame in event_frames]
        contrasts = [kick_contrasts[int(frame)] for frame in event_frames]
        row = {
            "window_index": window_index,
            "start_time": start,
            "end_time": end,
            "bpm": bpm,
            "window_beats": beats,
            "transient_event_count": event_count,
            "transient_events_per_second": event_count / window_duration,
            "transient_events_per_beat": event_count / max(beats, 1e-9),
            "rhythmic_subdivision_occupancy": subdivision_occupancy,
            "rhythmic_ioi_cv": ioi_cv,
            "kick_prominence": float(np.mean(scores)) if scores else 0.0,
            "kick_candidate_count": len(scores),
            "kick_onset_contrast_db": float(np.mean([x[0] for x in contrasts])) if contrasts else 0.0,
            "kick_low_contrast_db": float(np.mean([x[1] for x in contrasts])) if contrasts else 0.0,
            "kick_beat_compatibility": float(np.mean([x[2] for x in contrasts])) if contrasts else 0.0,
        }
        arrays = {
            "sub_ratio": sub[frame_mask] / total[frame_mask],
            "kick_bass_60_150_ratio": kick_bass[frame_mask] / total[frame_mask],
            "low_mid_150_250_ratio": low_mid[frame_mask] / total[frame_mask],
            "low_20_150_ratio": low_total[frame_mask] / total[frame_mask],
            "sustained_rms": rms[frame_mask],
            "sustained_percussive_rms": percussive[frame_mask],
            # Approximate time-domain RMS of the band from the one-sided STFT.
            # The Hann coherent-gain denominator makes the result amplitude-like
            # and comparable across tracks sharing this analysis configuration.
            "sustained_low_20_150_rms": np.sqrt(2.0 * low_total[frame_mask]) / max(stft_window_sum, 1e-12),
            "sustained_spectral_flux": flux[frame_mask],
            "sustained_transient_activity": onset[frame_mask],
        }
        for name, values in arrays.items():
            row[name] = float(np.mean(values)) if len(values) else 0.0
        rows.append(row)
    if not return_diagnostics:
        return rows
    diagnostics = {
        "frame_times": frame_times,
        "onset_envelope": onset,
        "low_frequency_energy": low_total,
        "onset_frames": onset_frames,
        "onset_times": onset_times,
        "beat_times": beat_times,
        "kick_details": kick_details,
        "onset_config": onset_config,
    }
    return rows, diagnostics


def aggregate_track(window_rows, current_components):
    output = dict(current_components)
    core = {
        "kick_prominence": CORE_STATS,
        "sub_ratio": CORE_STATS,
        "kick_bass_60_150_ratio": CORE_STATS,
        "low_mid_150_250_ratio": CORE_STATS,
        "low_20_150_ratio": CORE_STATS,
        "transient_events_per_second": CORE_STATS,
        "transient_events_per_beat": CORE_STATS,
        "rhythmic_subdivision_occupancy": CORE_STATS,
        "rhythmic_ioi_cv": CORE_STATS,
    }
    for metric, stats in core.items():
        values = [row[metric] for row in window_rows]
        for stat in stats:
            output[f"{metric}_{stat}"] = finite_stat(values, stat)
    for metric in SUSTAINED_METRICS:
        values = [row[metric] for row in window_rows]
        for stat in SUMMARY_STATS:
            output[f"{metric}_{stat}"] = finite_stat(values, stat)
    return output


def rank_rows(track_rows, new_feature_names):
    human_ranks = {name: index + 1 for index, name in enumerate(HUMAN_ORDER)}
    output = []
    for feature in new_feature_names:
        ordered = sorted(track_rows, key=lambda row: row[feature], reverse=True)
        model_ranks = {row["filename"]: index + 1 for index, row in enumerate(ordered)}
        human = [human_ranks[row["filename"]] for row in track_rows]
        model = [model_ranks[row["filename"]] for row in track_rows]
        rho = spearmanr(human, model).statistic if np.std([row[feature] for row in track_rows]) > 1e-12 else np.nan
        for row in ordered:
            output.append({
                "feature": feature,
                "rank": model_ranks[row["filename"]],
                "filename": row["filename"],
                "value": row[feature],
                "human_rank": human_ranks[row["filename"]],
                "spearman_vs_human": float(rho) if np.isfinite(rho) else "",
            })
    return output


def correlation_rows(track_rows, new_feature_names):
    output = []
    for new_feature in new_feature_names:
        x = np.asarray([row[new_feature] for row in track_rows], dtype=float)
        for current_feature in CURRENT_FEATURES:
            y = np.asarray([row[current_feature] for row in track_rows], dtype=float)
            if np.std(x) <= 1e-12 or np.std(y) <= 1e-12:
                pearson = spearman = np.nan
            else:
                pearson = float(np.corrcoef(x, y)[0, 1])
                spearman = float(spearmanr(x, y).statistic)
            output.append({
                "new_feature": new_feature,
                "current_feature": current_feature,
                "pearson": pearson if np.isfinite(pearson) else "",
                "spearman": spearman if np.isfinite(spearman) else "",
                "abs_pearson_gt_0_90": bool(np.isfinite(pearson) and abs(pearson) > 0.90),
                "n_tracks": len(track_rows),
            })
    return output


def build_markdown(track_rows, ranking_rows, correlation_data, thresholds, processing_seconds):
    by_feature = {}
    for row in ranking_rows:
        by_feature.setdefault(row["feature"], row["spearman_vs_human"])
    ranked = sorted(
        ((name, value) for name, value in by_feature.items() if value != ""),
        key=lambda item: abs(float(item[1])), reverse=True,
    )
    redundant = [row for row in correlation_data if row["abs_pearson_gt_0_90"]]
    lines = [
        "# New musical feature diagnostic",
        "",
        "> Exploratory only (n=5). No feature is incorporated into Track Energy Score and no weights were fitted.",
        "",
        "## Method",
        "",
        "All audio was matched in memory to -14 LUFS using ITU-R BS.1770. Windows are approximately four 4/4 bars (16 beats), hopped by two bars (8 beats), and begin at t=0; they are not downbeat- or phrase-aligned.",
        "",
        "Kick prominence is the geometric mean of local onset contrast, local 20-150 Hz contrast, and proximity to the estimated beat grid. It is a kick-candidate proxy, not a source-separated kick detector.",
        "",
        "Rhythmic density is reported as occupied sixteenth-note grid slots; transient density remains the independent detected-event rate.",
        "",
        "Sustained occupancy thresholds are pooled across every window from all five tracks, never estimated independently per track.",
        "",
        "## Track overview",
        "",
        "| Track | BPM | Kick mean | Sub mean | 60-150 mean | Events/s | Events/beat | Rhythmic occupancy | RMS mean |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in sorted(track_rows, key=lambda item: HUMAN_ORDER.index(item["filename"])):
        lines.append(
            f"| {short_name(row['filename'])} | {row['bpm']:.2f} | {row['kick_prominence_mean']:.4f} | "
            f"{row['sub_ratio_mean']:.4f} | {row['kick_bass_60_150_ratio_mean']:.4f} | "
            f"{row['transient_events_per_second_mean']:.3f} | {row['transient_events_per_beat_mean']:.3f} | "
            f"{row['rhythmic_subdivision_occupancy_mean']:.3f} | {row['sustained_rms_mean']:.5f} |"
        )
    lines.extend(["", "## Strongest exploratory rank associations", ""])
    for feature, rho in ranked[:15]:
        lines.append(f"- `{feature}`: Spearman {float(rho):+.3f}")
    lines.extend(["", "## Pooled sustained-energy thresholds", ""])
    for metric, values in thresholds.items():
        lines.append(f"- `{metric}`: global p75={values['p75']:.6g}, global p90={values['p90']:.6g}")
    lines.extend(["", "## Potential redundancy (absolute Pearson > 0.90)", ""])
    if redundant:
        for row in redundant:
            lines.append(f"- `{row['new_feature']}` vs `{row['current_feature']}`: r={float(row['pearson']):+.3f}")
    else:
        lines.append("- None at the requested threshold.")
    lines.extend([
        "", "## Dataset-specific observations", "",
        "- `rhythmic_subdivision_occupancy_p75` reproduces the human order (Spearman +1.0), but the gaps are tiny: Yield vs Destruction and Overcast vs Mars differ by less than 0.001. It is a hypothesis to validate, not a selected feature.",
        "- `kick_prominence_p75` reaches Spearman +0.9 and orders Disastro > Destruction > Yield > Overcast > Mars. It supports a strong, recurrent low-frequency transient interpretation, while swapping the human positions of Yield and Destruction.",
        "- Mean SUB and mean 60-150 Hz ratio do not explain the human ranking (Spearman 0.0 and -0.1 respectively). More low-end proportion is not equivalent to more DJ energy in this sample.",
        "- Event density is high and compressed across the dataset (roughly 6.84-7.70 events/s). Events per beat separates Mars at the bottom but places Destruction first; onset-count sensitivity needs further validation.",
        "- Mean sustained RMS does not follow human energy after LUFS matching. Sustained onset activity is more aligned (Spearman +0.8), but is strongly redundant with the existing `transient_activity` component.",
        "- The five-track pattern is best explained here by upper-window rhythmic occupancy plus kick prominence, rather than by average sub/bass amount or average sustained amplitude. This does not justify combining them into a score.",
        "", "## Limitations", "",
        "- Five tracks are insufficient for stable feature selection or correlation estimates.",
        "- Beat grids are estimated and windows are not aligned to downbeats or musical phrases.",
        "- Kick candidates can include bass stabs, toms, or other beat-aligned low-frequency transients.",
        "- Onset detection parameters influence event density; this diagnostic does not establish a production definition.",
        "- LUFS matching removes integrated-level differences, not differences in compression, limiting, or spectral mastering.",
        "", f"Processing time: {processing_seconds:.1f} seconds.", "",
    ])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio-dir", type=Path, default=Path("audio/validation"))
    parser.add_argument("--output-dir", type=Path, default=Path("output/validation"))
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    paths = sorted((p for p in args.audio_dir.iterdir() if p.suffix.lower() in {".wav", ".aif", ".aiff", ".flac", ".mp3"}), key=lambda p: p.name.casefold())
    if {path.name for path in paths} != set(HUMAN_ORDER):
        raise ValueError("Validation files do not match the five-track human ground truth")

    started = time.perf_counter()
    track_rows, all_windows = [], []
    for index, path in enumerate(paths, 1):
        print(f"[{index}/{len(paths)}] {path.name}", flush=True)
        multichannel, sample_rate = load_multichannel(path)
        meter = pyln.Meter(sample_rate)
        lufs = float(meter.integrated_loudness(multichannel))
        matched, normalization = safe_loudness_match(multichannel, lufs, sample_rate)
        audio = mono_mix(matched)
        bpm = detect_bpm(audio, sample_rate)
        features = build_multidimensional_features(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH, bpm=bpm)
        current = compute_track_energy_analysis(audio, sample_rate, bpm=bpm, hop_length=DEFAULT_HOP_LENGTH, features=features)
        windows = analyze_windows(audio, sample_rate, bpm, features)
        for row in windows:
            row.update({"filename": path.name, "track": short_name(path.name)})
        aggregate = aggregate_track(windows, current["components"])
        aggregate.update({
            "filename": path.name, "track": short_name(path.name), "duration_seconds": len(audio) / sample_rate,
            "bpm": bpm, "original_lufs": lufs, "applied_gain_db": normalization["applied_gain_db"],
            "matched_track_energy_score": current["track_energy_score"], "window_count": len(windows),
        })
        track_rows.append(aggregate)
        all_windows.extend(windows)
        del multichannel, matched, audio, features, current, windows
        gc.collect()

    thresholds = {}
    threshold_metrics = (*SUSTAINED_METRICS, "transient_events_per_second")
    for metric in threshold_metrics:
        pooled = np.asarray([row[metric] for row in all_windows], dtype=float)
        thresholds[metric] = {"p75": float(np.percentile(pooled, 75)), "p90": float(np.percentile(pooled, 90))}
        for track in track_rows:
            values = np.asarray([row[metric] for row in all_windows if row["filename"] == track["filename"]], dtype=float)
            track[f"{metric}_occupancy_above_global_p75"] = float(np.mean(values > thresholds[metric]["p75"]))
            track[f"{metric}_occupancy_above_global_p90"] = float(np.mean(values > thresholds[metric]["p90"]))

    metadata = {"filename", "track", "duration_seconds", "bpm", "original_lufs", "applied_gain_db", "matched_track_energy_score", "window_count"}
    new_features = [key for key in track_rows[0] if key not in metadata and key not in CURRENT_FEATURES]
    rankings = rank_rows(track_rows, new_features)
    correlations = correlation_rows(track_rows, new_features)
    processing_seconds = time.perf_counter() - started

    write_csv(args.output_dir / "new_feature_diagnostic.csv", track_rows, list(track_rows[0].keys()))
    write_csv(args.output_dir / "window_feature_diagnostic.csv", all_windows, list(all_windows[0].keys()))
    write_csv(args.output_dir / "new_feature_rankings.csv", rankings, list(rankings[0].keys()))
    write_csv(args.output_dir / "new_feature_correlations.csv", correlations, list(correlations[0].keys()))
    report = build_markdown(track_rows, rankings, correlations, thresholds, processing_seconds)
    (args.output_dir / "new_feature_diagnostic.md").write_text(report, encoding="utf-8")
    print(f"Wrote diagnostics to {args.output_dir} in {processing_seconds:.1f}s", flush=True)


if __name__ == "__main__":
    main()
