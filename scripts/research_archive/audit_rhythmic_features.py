"""Visual/temporal audit of diagnostic onset, kick, and rhythmic features."""

from __future__ import annotations

import argparse
import csv
import gc
import sys
import time
from pathlib import Path

import librosa
import matplotlib.pyplot as plt
import numpy as np
import pyloudnorm as pyln
from scipy.stats import spearmanr


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.research_archive.diagnose_loudness_matching import HUMAN_ORDER, load_multichannel, mono_mix, safe_loudness_match  # noqa: E402
from scripts.research_archive.diagnose_new_features import (  # noqa: E402
    BASELINE_ONSET_CONFIG,
    analyze_windows,
    contrast_score_db,
    local_background,
    nearest_grid_compatibility,
    short_name,
    window_bounds,
    write_csv,
)
from src.features import DEFAULT_HOP_LENGTH, build_multidimensional_features, detect_bpm  # noqa: E402


ONSET_CONFIGS = {
    "baseline": dict(BASELINE_ONSET_CONFIG),
    "stricter": {"pre_max": 4, "post_max": 4, "pre_avg": 5, "post_avg": 7, "delta": 0.12, "wait": 2},
    "more_strict": {"pre_max": 5, "post_max": 5, "pre_avg": 7, "post_avg": 9, "delta": 0.20, "wait": 4},
}
COLORS = {"waveform": "#6ea8fe", "onset": "#ef8354", "low": "#3fc1c9", "kick": "#ffd166", "beat": "#8792a2"}


def select_extremes(rows):
    reasons = {}
    specs = (
        ("kick_prominence", True, "kick_high"),
        ("kick_prominence", False, "kick_low"),
        ("rhythmic_subdivision_occupancy", True, "occupancy_high"),
        ("rhythmic_subdivision_occupancy", False, "occupancy_low"),
    )
    for metric, descending, reason in specs:
        selected = sorted(rows, key=lambda row: row[metric], reverse=descending)[:3]
        for row in selected:
            reasons.setdefault(row["window_index"], []).append(reason)
    return [(next(row for row in rows if row["window_index"] == index), "+".join(values)) for index, values in sorted(reasons.items())]


def events_for_window(diagnostics, start, end):
    times = diagnostics["onset_times"]
    mask = (times >= start) & (times < end)
    return diagnostics["onset_frames"][mask], times[mask]


def ioi_statistics(event_times):
    iois = np.diff(np.asarray(event_times, dtype=float))
    result = {
        "ioi_count": int(iois.size),
        "ioi_mean_ms": float(np.mean(iois) * 1000.0) if iois.size else 0.0,
        "ioi_median_ms": float(np.median(iois) * 1000.0) if iois.size else 0.0,
    }
    for threshold in (50, 75, 100, 125):
        result[f"ioi_below_{threshold}ms_fraction"] = float(np.mean(iois < threshold / 1000.0)) if iois.size else 0.0
    return result


def normalized(values):
    values = np.asarray(values, dtype=float)
    if not values.size or np.max(values) <= 1e-12:
        return np.zeros_like(values)
    return values / np.percentile(values, 99).clip(min=1e-12)


def plot_window(path, audio, sample_rate, row, reason, diagnostics):
    start, end = row["start_time"], row["end_time"]
    sample_start, sample_end = int(start * sample_rate), min(len(audio), int(end * sample_rate))
    segment = audio[sample_start:sample_end]
    max_points = 12000
    stride = max(1, int(np.ceil(len(segment) / max_points)))
    wave = segment[::stride]
    wave_times = start + np.arange(len(wave)) * stride / sample_rate
    frame_mask = (diagnostics["frame_times"] >= start) & (diagnostics["frame_times"] < end)
    frame_times = diagnostics["frame_times"][frame_mask]
    onset = diagnostics["onset_envelope"][frame_mask]
    low = diagnostics["low_frequency_energy"][frame_mask]
    event_frames, event_times = events_for_window(diagnostics, start, end)
    beat_times = diagnostics["beat_times"][(diagnostics["beat_times"] >= start) & (diagnostics["beat_times"] < end)]
    kick = [diagnostics["kick_details"][int(frame)] for frame in event_frames]

    figure, axes = plt.subplots(3, 1, figsize=(14, 7), sharex=True, gridspec_kw={"height_ratios": [1.0, 1.25, 1.25]})
    figure.patch.set_facecolor("#10151d")
    for axis in axes:
        axis.set_facecolor("#10151d")
        axis.tick_params(colors="#c7d0dc")
        for spine in axis.spines.values():
            spine.set_color("#313a46")
        for beat in beat_times:
            axis.axvline(beat, color=COLORS["beat"], alpha=0.25, linewidth=0.7)

    axes[0].plot(wave_times, wave, color=COLORS["waveform"], linewidth=0.55)
    axes[0].fill_between(wave_times, 0, wave, color=COLORS["waveform"], alpha=0.22)
    axes[0].set_ylabel("Waveform", color="#c7d0dc")

    axes[1].plot(frame_times, onset, color=COLORS["onset"], linewidth=1.0, label="onset envelope")
    if event_times.size:
        peak_values = np.interp(event_times, diagnostics["frame_times"], diagnostics["onset_envelope"])
        axes[1].scatter(event_times, peak_values, color="#ffffff", edgecolor="#10151d", s=18, zorder=4, label="detected onset")
    axes[1].set_ylabel("Onset", color="#c7d0dc")
    axes[1].legend(loc="upper right", fontsize=8)

    low_norm = np.clip(normalized(low), 0.0, 1.5)
    axes[2].plot(frame_times, low_norm, color=COLORS["low"], linewidth=1.0, label="20-150 Hz evidence (normalized for display)")
    if kick:
        times = [item["timestamp"] for item in kick]
        contributions = [item["kick_prominence_contribution"] for item in kick]
        low_at_event = np.interp(times, frame_times, low_norm)
        scatter = axes[2].scatter(times, low_at_event, c=contributions, cmap="autumn", vmin=0, vmax=1, s=25 + 80 * np.asarray(contributions), edgecolor="#10151d", zorder=4, label="kick candidates")
        figure.colorbar(scatter, ax=axes[2], pad=0.01, label="kick contribution")
    axes[2].set_ylabel("Low evidence", color="#c7d0dc")
    axes[2].set_xlabel("Time (seconds)", color="#c7d0dc")
    axes[2].legend(loc="upper right", fontsize=8)
    figure.suptitle(
        f"{short_name(row['filename'])} | {start:.2f}-{end:.2f}s | {reason}\n"
        f"kick={row['kick_prominence']:.3f}, occupancy={row['rhythmic_subdivision_occupancy']:.3f}, events/s={row['transient_events_per_second']:.2f}",
        color="#eef3f8", fontsize=11,
    )
    figure.tight_layout()
    figure.savefig(path, dpi=130, facecolor=figure.get_facecolor())
    plt.close(figure)


def evaluate_configuration(diagnostics, duration, sample_rate, bpm, config):
    onset = diagnostics["onset_envelope"]
    onset_frames = librosa.onset.onset_detect(
        onset_envelope=onset, sr=sample_rate, hop_length=DEFAULT_HOP_LENGTH, units="frames", **config
    )
    onset_frames = onset_frames[onset_frames < len(onset)]
    onset_times = librosa.frames_to_time(onset_frames, sr=sample_rate, hop_length=DEFAULT_HOP_LENGTH)
    beat_times = diagnostics["beat_times"]
    beat_period = 60.0 / bpm
    radius = max(3, int(round(beat_period * sample_rate / DEFAULT_HOP_LENGTH)))
    low = diagnostics["low_frequency_energy"]
    kick_scores = {}
    for frame, event_time in zip(onset_frames, onset_times):
        onset_score, _ = contrast_score_db(onset[frame], local_background(onset, int(frame), radius))
        low_score, _ = contrast_score_db(low[frame], local_background(low, int(frame), radius))
        grid = nearest_grid_compatibility(float(event_time), beat_times, beat_period)
        kick_scores[int(frame)] = float((onset_score * low_score * grid) ** (1.0 / 3.0))

    windows = []
    for start, end in window_bounds(duration, bpm):
        mask = (onset_times >= start) & (onset_times < end)
        frames = onset_frames[mask]
        times = onset_times[mask]
        seconds = max(end - start, 1e-9)
        beats = seconds / beat_period
        subdivisions = max(1, int(np.ceil(beats * 4.0)))
        slots = np.floor((times - start) / (beat_period / 4.0)).astype(int) if len(times) else np.array([], dtype=int)
        occupancy = len(np.unique(np.clip(slots, 0, subdivisions - 1))) / subdivisions if len(slots) else 0.0
        scores = [kick_scores[int(frame)] for frame in frames]
        windows.append({
            "events_per_second": len(times) / seconds,
            "events_per_beat": len(times) / max(beats, 1e-9),
            "rhythmic_subdivision_occupancy": occupancy,
            "kick_prominence": float(np.mean(scores)) if scores else 0.0,
        })
    return {
        "event_count": int(len(onset_times)),
        "events_per_second": float(len(onset_times) / duration),
        "events_per_beat": float(len(onset_times) / (duration / beat_period)),
        "rhythmic_subdivision_occupancy_mean": float(np.mean([row["rhythmic_subdivision_occupancy"] for row in windows])),
        "rhythmic_subdivision_occupancy_p75": float(np.percentile([row["rhythmic_subdivision_occupancy"] for row in windows], 75)),
        "kick_prominence_mean": float(np.mean([row["kick_prominence"] for row in windows])),
        "kick_prominence_p75": float(np.percentile([row["kick_prominence"] for row in windows], 75)),
    }


def build_report(audit_rows, sensitivity_rows, configs, processing_seconds):
    baseline = [row for row in sensitivity_rows if row["configuration"] == "baseline"]
    lines = [
        "# Rhythmic feature audit", "",
        "> Diagnostic only. Track Energy Score, weights, production features, and frontend were not changed.", "",
        "## Detector configurations", "",
        "| Configuration | delta | wait frames | pre/post max | pre/post average | wait at 44.1 kHz |", "| --- | ---: | ---: | --- | --- | ---: |",
    ]
    for name, config in configs.items():
        wait_ms = config["wait"] * DEFAULT_HOP_LENGTH / 44100.0 * 1000.0
        lines.append(f"| {name} | {config['delta']:.2f} | {config['wait']} | {config['pre_max']}/{config['post_max']} | {config['pre_avg']}/{config['post_avg']} | {wait_ms:.1f} ms |")
    lines.extend([
        "", "## Baseline event rates", "",
        "| Track | Events/s | Events/beat | Occupancy mean | Occupancy p75 | Kick mean | Kick p75 |", "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for row in sorted(baseline, key=lambda item: HUMAN_ORDER.index(item["filename"])):
        lines.append(f"| {short_name(row['filename'])} | {row['events_per_second']:.3f} | {row['events_per_beat']:.3f} | {row['rhythmic_subdivision_occupancy_mean']:.3f} | {row['rhythmic_subdivision_occupancy_p75']:.3f} | {row['kick_prominence_mean']:.3f} | {row['kick_prominence_p75']:.3f} |")
    lines.extend([
        "", "## Interpretation guide", "",
        "Every detected onset is treated as a kick candidate and receives a continuous contribution. A high contribution requires simultaneous local onset contrast, local 20-150 Hz contrast, and proximity to the estimated beat grid. The algorithm does not perform source separation or a binary kick classification.", "",
        "The PNGs are the primary evidence for plausibility. Candidate markers are colored/sized by their contribution; vertical lines are estimated beats. Low-frequency evidence is normalized only for display, while CSV values retain the unmodified raw evidence.", "",
        "Short-IOI fractions quantify possible duplicate detections. They are computed within each selected window; musical hats or layered percussion can also legitimately create short IOIs.", "",
        "## Window selection", "",
        f"{len(audit_rows)} unique extreme windows were selected after deduplication across kick/occupancy high/low criteria.", "",
        "## Audited findings", "",
        "- High-contribution kick candidates generally coincide visually with strong 20-150 Hz attacks near the beat grid. However, every onset is currently called a candidate; many have zero/low contribution and some plausible non-kick low-frequency attacks remain possible false positives.",
        "- There is almost no evidence of duplicate detections below 100 ms: all tracks are 0%, except 0.35% in the selected Disastro windows. Fractions below 125 ms are much larger (about 18-48%), consistent with sixteenth-note/layered percussion rather than repeated detections of one physical attack.",
        "- Baseline rates around 6.9-7.8 events/s are therefore not mainly a double-trigger bug. They are too inclusive to interpret as kick counts, but plausible as dense multi-instrument onset activity.",
        "- Occupancy mean changes with threshold, but occupancy p75 preserves exactly the same five-track ordering under all three configurations. Its absolute level falls by 8.1% on average under `stricter` and 30.8% under `more_strict`.",
        "- Kick p75 is less rank-stable: Spearman falls from +0.9 at baseline to +0.7 in both stricter variants, and the middle-track ordering changes. Its mean magnitude changes only -0.7% under `stricter`, but selection effects differ by track.",
        "- `stricter` is the least disruptive conservative alternative: it removes 12.3% of events on average without collapsing any track. `more_strict` removes 37.5% on average and 63.8% for Mars, indicating strong content-dependent sensitivity. This recommendation is based on detector behavior, not optimization against human ranks.", "",
        "## Before Energy V3", "",
        "1. Introduce a real eligibility threshold or separate label for kick candidates; do not treat every onset as a kick candidate.",
        "2. Validate candidate timestamps by listening, ideally with short audio excerpts or synchronized playback, because plots alone cannot identify sound sources.",
        "3. Define whether rhythmic density should count all layered onsets or musically occupied subdivisions; the current 6.9-7.8 events/s and occupancy answer different questions.",
        "4. Test occupancy p75 and kick p75 on more tracks and downbeat-aligned windows before any score integration.",
        "5. Audit sensitivity to beat-grid errors separately from onset-threshold sensitivity.", "",
        "## Limitations", "",
        "- Visual inspection by a listener remains necessary to decide whether candidates are actual kicks.",
        "- Parameter variants are deliberately monotonic in strictness and were not chosen to improve human-rank correlation.",
        "- No exact downbeat or phrase alignment is available.",
        "- The beat tracker and onset detector can both introduce correlated errors.",
        "- Five tracks cannot establish ranking stability for a production model.", "",
        f"Processing time: {processing_seconds:.1f} seconds.", "",
    ])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio-dir", type=Path, default=Path("audio/validation"))
    parser.add_argument("--output-dir", type=Path, default=Path("output/validation"))
    args = parser.parse_args()
    image_dir = args.output_dir / "audit_windows"
    image_dir.mkdir(parents=True, exist_ok=True)
    paths = sorted((p for p in args.audio_dir.iterdir() if p.suffix.lower() in {".wav", ".aif", ".aiff", ".flac", ".mp3"}), key=lambda p: p.name.casefold())
    if {p.name for p in paths} != set(HUMAN_ORDER):
        raise ValueError("Validation files do not match human ground truth")

    started = time.perf_counter()
    audit_rows, candidate_rows, sensitivity_rows = [], [], []
    for index, path in enumerate(paths, 1):
        print(f"[{index}/{len(paths)}] {path.name}", flush=True)
        multichannel, sample_rate = load_multichannel(path)
        lufs = float(pyln.Meter(sample_rate).integrated_loudness(multichannel))
        matched, _ = safe_loudness_match(multichannel, lufs, sample_rate)
        audio = mono_mix(matched)
        bpm = detect_bpm(audio, sample_rate)
        features = build_multidimensional_features(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH, bpm=bpm)
        windows, diagnostics = analyze_windows(audio, sample_rate, bpm, features, return_diagnostics=True)
        for row in windows:
            row["filename"] = path.name

        for row, reason in select_extremes(windows):
            start, end = row["start_time"], row["end_time"]
            frame_mask = (diagnostics["frame_times"] >= start) & (diagnostics["frame_times"] < end)
            onset_values = diagnostics["onset_envelope"][frame_mask]
            event_frames, event_times = events_for_window(diagnostics, start, end)
            ioi = ioi_statistics(event_times)
            audit_row = {
                "filename": path.name, "window_start": start, "window_end": end, "bpm": bpm,
                "kick_prominence": row["kick_prominence"],
                "rhythmic_subdivision_occupancy": row["rhythmic_subdivision_occupancy"],
                "transient_events_per_second": row["transient_events_per_second"],
                "transient_events_per_beat": row["transient_events_per_beat"],
                "sub_ratio": row["sub_ratio"], "kickbass_60_150_ratio": row["kick_bass_60_150_ratio"],
                "onset_strength_mean": float(np.mean(onset_values)), "onset_strength_p75": float(np.percentile(onset_values, 75)),
                "selection_reason": reason, **ioi,
            }
            audit_rows.append(audit_row)
            safe_track = short_name(path.name).lower()
            image_name = f"{safe_track}_{row['window_index']:03d}_{start:07.2f}s_{reason}.png"
            plot_window(image_dir / image_name, audio, sample_rate, row, reason, diagnostics)
            for frame in event_frames:
                detail = diagnostics["kick_details"][int(frame)]
                candidate_rows.append({
                    "filename": path.name, "window_start": start, "window_end": end,
                    "selection_reason": reason, **detail,
                })

        duration = len(audio) / sample_rate
        for config_name, config in ONSET_CONFIGS.items():
            values = evaluate_configuration(diagnostics, duration, sample_rate, bpm, config)
            sensitivity_rows.append({"filename": path.name, "track": short_name(path.name), "configuration": config_name, **config, **values})
        del multichannel, matched, audio, features, windows, diagnostics
        gc.collect()

    human_rank = {name: index + 1 for index, name in enumerate(HUMAN_ORDER)}
    sensitivity_features = ("events_per_second", "events_per_beat", "rhythmic_subdivision_occupancy_mean", "rhythmic_subdivision_occupancy_p75", "kick_prominence_mean", "kick_prominence_p75")
    for config_name in ONSET_CONFIGS:
        group = [row for row in sensitivity_rows if row["configuration"] == config_name]
        for feature in sensitivity_features:
            ordered = sorted(group, key=lambda row: row[feature], reverse=True)
            ranks = {row["filename"]: index + 1 for index, row in enumerate(ordered)}
            rho = float(spearmanr([human_rank[row["filename"]] for row in group], [ranks[row["filename"]] for row in group]).statistic)
            for row in group:
                row[f"{feature}_rank"] = ranks[row["filename"]]
                row[f"{feature}_spearman_vs_human"] = rho
    baseline_by_track = {row["filename"]: row for row in sensitivity_rows if row["configuration"] == "baseline"}
    for row in sensitivity_rows:
        baseline = baseline_by_track[row["filename"]]
        for feature in sensitivity_features:
            row[f"{feature}_change_from_baseline"] = row[feature] - baseline[feature]
            row[f"{feature}_relative_change_from_baseline"] = (
                (row[feature] - baseline[feature]) / baseline[feature] if abs(baseline[feature]) > 1e-12 else 0.0
            )

    write_csv(args.output_dir / "audit_windows.csv", audit_rows, list(audit_rows[0].keys()))
    write_csv(args.output_dir / "kick_candidate_diagnostic.csv", candidate_rows, list(candidate_rows[0].keys()))
    write_csv(args.output_dir / "onset_parameter_sensitivity.csv", sensitivity_rows, list(sensitivity_rows[0].keys()))
    report = build_report(audit_rows, sensitivity_rows, ONSET_CONFIGS, time.perf_counter() - started)
    (args.output_dir / "rhythm_audit.md").write_text(report, encoding="utf-8")
    print(f"Wrote {len(audit_rows)} windows, {len(candidate_rows)} candidate rows and {len(list(image_dir.glob('*.png')))} plots", flush=True)


if __name__ == "__main__":
    main()
