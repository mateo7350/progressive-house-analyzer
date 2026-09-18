"""Diagnose the fixed Track Energy Score against an independent human ranking.

The human order is used only for post-hoc diagnosis. This script does not fit,
change or propose replacement weights and never feeds Local Energy into the score.
"""

from __future__ import annotations

import argparse
import csv
import gc
import sys
import time
from pathlib import Path

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.audio_loader import load_audio  # noqa: E402
from src.features import (  # noqa: E402
    DEFAULT_HOP_LENGTH,
    TRACK_ENERGY_WEIGHTS,
    build_multidimensional_features,
    calculate_duration,
    compute_track_energy_analysis,
    detect_bpm,
)


SUPPORTED_EXTENSIONS = {".wav", ".wave", ".aif", ".aiff", ".flac", ".mp3"}
HUMAN_ORDER = (
    "Aman Anand - Disastro (Thomas Ferell Remix).wav",
    "Simon Vuarambon - Yield (Original Mix) [Moments] [Progressive House].wav",
    "Dr. Mirzoyan – Destruction (Ruben Karapetyan Remix) [RKP].wav",
    "Jel Ford - Overcast (Original Mix) [DRUMCODE].wav",
    "Julian Jeweil - Mars - Drumcode - DC199.wav",
)
COMPONENTS = (
    "absolute_intensity",
    "tempo_context",
    "transient_activity",
    "relative_spectral_flux",
    "spectral_entropy",
    "bass_ratio",
    "absolute_percussive_level",
    "pulse_clarity",
    "rhythmic_regularity",
)
RAW_NAMES = {
    "absolute_intensity": "rms_p75_dbfs",
    "tempo_context": "bpm",
    "transient_activity": "mean_onset_strength",
    "relative_spectral_flux": "mean_flux_over_mean_total_stft_magnitude",
    "spectral_entropy": "mean_spectral_entropy",
    "bass_ratio": "mean_bass_energy_over_mean_total_stft_magnitude",
    "absolute_percussive_level": "percussive_rms_p75_dbfs",
    "pulse_clarity": "pulse_clarity",
    "rhythmic_regularity": "rhythmic_regularity",
}
PAIRWISE_TRACKS = (
    ("Dr. Mirzoyan – Destruction (Ruben Karapetyan Remix) [RKP].wav",
     "Jel Ford - Overcast (Original Mix) [DRUMCODE].wav"),
    ("Dr. Mirzoyan – Destruction (Ruben Karapetyan Remix) [RKP].wav",
     "Julian Jeweil - Mars - Drumcode - DC199.wav"),
)


def write_csv(path, rows, fieldnames):
    with path.open("w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def distribution(values):
    values = np.asarray(values, dtype=float)
    return {
        "mean": float(np.mean(values)),
        "p75": float(np.percentile(values, 75)),
        "p90": float(np.percentile(values, 90)),
        "p95": float(np.percentile(values, 95)),
        "max": float(np.max(values)),
    }


def local_energy_distribution(values):
    values = np.asarray(values, dtype=float)
    return {
        "mean": float(np.mean(values)),
        "median": float(np.median(values)),
        "p75": float(np.percentile(values, 75)),
        "p90": float(np.percentile(values, 90)),
        "p95": float(np.percentile(values, 95)),
        "max": float(np.max(values)),
        "standard_deviation": float(np.std(values)),
        "percent_above_0_60": float(np.mean(values > 0.60) * 100),
        "percent_above_0_70": float(np.mean(values > 0.70) * 100),
        "percent_above_0_80": float(np.mean(values > 0.80) * 100),
    }


def raw_values(features, energy, bpm):
    references = energy["references"]
    total_magnitude = references["mean_total_stft_magnitude"]
    return {
        "absolute_intensity": references["rms_dbfs_reference_value"],
        "tempo_context": bpm,
        "transient_activity": float(np.mean(features["onset_strength"])),
        "relative_spectral_flux": references["mean_spectral_flux"] / (total_magnitude + 1e-12),
        "spectral_entropy": float(np.mean(features["spectral_entropy"])),
        "bass_ratio": references["mean_bass_energy"] / (total_magnitude + 1e-12),
        "absolute_percussive_level": references["percussive_dbfs_reference_value"],
        "pulse_clarity": float(features["pulse_clarity"]),
        "rhythmic_regularity": float(features["rhythmic_regularity"]),
    }


def analyze_tracks(audio_dir):
    paths = sorted(
        (path for path in audio_dir.iterdir() if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS),
        key=lambda path: path.name.casefold(),
    )
    actual_names = {path.name for path in paths}
    if actual_names != set(HUMAN_ORDER):
        missing = sorted(set(HUMAN_ORDER) - actual_names)
        unexpected = sorted(actual_names - set(HUMAN_ORDER))
        raise ValueError(f"Validation set differs from human ranking; missing={missing}, unexpected={unexpected}")

    tracks = []
    temporal_rows = []
    absolute_rows = []
    for index, path in enumerate(paths, start=1):
        started = time.perf_counter()
        print(f"[{index}/{len(paths)}] Diagnosing {path.name}", flush=True)
        audio, sample_rate = load_audio(str(path))
        bpm = detect_bpm(audio, sample_rate)
        features = build_multidimensional_features(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH, bpm=bpm)
        energy = compute_track_energy_analysis(
            audio, sample_rate, bpm=bpm, hop_length=DEFAULT_HOP_LENGTH, features=features
        )
        raw = raw_values(features, energy, bpm)
        tracks.append({
            "filename": path.name,
            "duration_seconds": calculate_duration(audio, sample_rate),
            "bpm": bpm,
            "score": energy["track_energy_score"],
            "components": energy["components"],
            "contributions": energy["weighted_contributions"],
            "raw": raw,
        })

        temporal_rows.append({
            "filename": path.name,
            "human_rank": HUMAN_ORDER.index(path.name) + 1,
            **local_energy_distribution(features["local_energy_curve"]),
            "interpretation_scope": "within-track shape only; Local Energy is track-relative",
        })
        for feature_name, values, unit in (
            ("absolute_intensity_rms", features["rms"], "linear amplitude RMS"),
            ("absolute_bass_energy", features["bass_energy"], "STFT magnitude sum below bass cutoff"),
            ("absolute_percussive_rms", features["percussive_rms_raw"], "linear amplitude RMS"),
            ("absolute_transient_onset_strength", features["onset_strength"], "librosa onset strength"),
        ):
            absolute_rows.append({
                "filename": path.name,
                "human_rank": HUMAN_ORDER.index(path.name) + 1,
                "feature": feature_name,
                "unit": unit,
                **distribution(values),
            })
        print(f"  score={energy['track_energy_score']:.6f} time={time.perf_counter() - started:.1f}s", flush=True)
        del audio, features, energy
        gc.collect()
    return tracks, temporal_rows, absolute_rows


def human_model_rows(tracks):
    model_order = sorted(tracks, key=lambda track: track["score"], reverse=True)
    model_ranks = {track["filename"]: index + 1 for index, track in enumerate(model_order)}
    rows = []
    for track in sorted(tracks, key=lambda item: HUMAN_ORDER.index(item["filename"])):
        for component in COMPONENTS:
            rows.append({
                "filename": track["filename"],
                "human_rank": HUMAN_ORDER.index(track["filename"]) + 1,
                "model_rank": model_ranks[track["filename"]],
                "rank_error_model_minus_human": model_ranks[track["filename"]] - (HUMAN_ORDER.index(track["filename"]) + 1),
                "track_energy_score": track["score"],
                "component": component,
                "raw_measurement": RAW_NAMES[component],
                "raw_value": track["raw"][component],
                "transformed_value": track["components"][component],
                "weight": TRACK_ENERGY_WEIGHTS[component],
                "weighted_contribution": track["contributions"][component],
            })
    return rows, model_order, model_ranks


def pairwise_rows(tracks):
    by_name = {track["filename"]: track for track in tracks}
    rows = []
    for left_name, right_name in PAIRWISE_TRACKS:
        left = by_name[left_name]
        right = by_name[right_name]
        for component in COMPONENTS:
            rows.append({
                "left_track": left_name,
                "right_track": right_name,
                "component": component,
                "raw_measurement": RAW_NAMES[component],
                "raw_left": left["raw"][component],
                "raw_right": right["raw"][component],
                "raw_difference_left_minus_right": left["raw"][component] - right["raw"][component],
                "transformed_left": left["components"][component],
                "transformed_right": right["components"][component],
                "transformed_difference_left_minus_right": left["components"][component] - right["components"][component],
                "weight": TRACK_ENERGY_WEIGHTS[component],
                "weighted_difference_left_minus_right": left["contributions"][component] - right["contributions"][component],
                "left_score": left["score"],
                "right_score": right["score"],
                "score_difference_left_minus_right": left["score"] - right["score"],
            })
    return rows


def short_name(filename):
    if "Disastro" in filename:
        return "Disastro"
    if "Yield" in filename:
        return "Yield"
    if "Destruction" in filename:
        return "Destruction"
    if "Overcast" in filename:
        return "Overcast"
    if "Mars" in filename:
        return "Mars"
    return filename


def markdown_table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines.extend("| " + " | ".join(str(value) for value in row) + " |" for row in rows)
    return "\n".join(lines)


def build_markdown(tracks, model_order, model_ranks, pairwise, temporal_rows, absolute_rows):
    by_name = {track["filename"]: track for track in tracks}
    pair_groups = {}
    for row in pairwise:
        pair_groups.setdefault((row["left_track"], row["right_track"]), []).append(row)

    lines = [
        "# Human vs model Track Energy diagnostic",
        "",
        "> Diagnostic only. The human ranking was supplied after the model run. No weights or transformations were fitted or changed.",
        "",
        "## Rankings",
        "",
        markdown_table(
            ["Track", "Human", "Model", "Score", "Model − human"],
            [
                [short_name(name), index + 1, model_ranks[name], f"{by_name[name]['score']:.6f}", model_ranks[name] - (index + 1)]
                for index, name in enumerate(HUMAN_ORDER)
            ],
        ),
        "",
        "## Complete component audit",
        "",
        "The machine-readable CSV contains raw measurement, transformed value, weight and contribution for every track/component.",
        "The compact view below shows transformed values and weighted contributions.",
        "",
    ]
    for name in HUMAN_ORDER:
        track = by_name[name]
        lines.extend([
            f"### {short_name(name)}",
            "",
            markdown_table(
                ["Component", "Raw measurement", "Raw", "Transformed", "Weight", "Contribution"],
                [[component, RAW_NAMES[component], f"{track['raw'][component]:.6f}",
                  f"{track['components'][component]:.6f}", f"{TRACK_ENERGY_WEIGHTS[component]:.3f}",
                  f"{track['contributions'][component]:.6f}"] for component in COMPONENTS],
            ),
            "",
        ])

    lines.extend(["## Pairwise mathematical diagnosis", ""])
    for (left_name, right_name), rows in pair_groups.items():
        score_delta = rows[0]["score_difference_left_minus_right"]
        penalties = sorted(
            (row for row in rows if row["weighted_difference_left_minus_right"] < 0),
            key=lambda row: row["weighted_difference_left_minus_right"],
        )
        advantages = sorted(
            (row for row in rows if row["weighted_difference_left_minus_right"] > 0),
            key=lambda row: row["weighted_difference_left_minus_right"],
            reverse=True,
        )
        lines.extend([
            f"### {short_name(left_name)} vs {short_name(right_name)}",
            "",
            f"Score difference ({short_name(left_name)} − {short_name(right_name)}): **{score_delta:+.6f}**.",
            "",
            markdown_table(
                ["Component", "Left", "Right", "Δ transformed", "Δ weighted"],
                [[row["component"], f"{row['transformed_left']:.6f}", f"{row['transformed_right']:.6f}",
                  f"{row['transformed_difference_left_minus_right']:+.6f}",
                  f"{row['weighted_difference_left_minus_right']:+.6f}"] for row in rows],
            ),
            "",
            f"The largest penalties for {short_name(left_name)} are "
            + ", ".join(f"{row['component']} ({row['weighted_difference_left_minus_right']:+.6f})" for row in penalties[:3])
            + ". Its largest countervailing advantages are "
            + ", ".join(f"{row['component']} ({row['weighted_difference_left_minus_right']:+.6f})" for row in advantages[:3])
            + f". The net remains {score_delta:+.6f}.",
            "",
        ])

    temporal_by_name = {row["filename"]: row for row in temporal_rows}
    lines.extend([
        "## Temporal Local Energy shape",
        "",
        "> Local Energy is normalized within each track. These statistics describe shape/occupancy only and are not absolute cross-track energy measurements.",
        "",
        markdown_table(
            ["Track", "Mean", "Median", "P75", "P90", "P95", "Max", "Std", ">.60 %", ">.70 %", ">.80 %"],
            [[short_name(name), *[f"{temporal_by_name[name][field]:.4f}" for field in
              ("mean", "median", "p75", "p90", "p95", "max", "standard_deviation",
               "percent_above_0_60", "percent_above_0_70", "percent_above_0_80")]] for name in HUMAN_ORDER],
        ),
        "",
        "## Absolute sustained/peak distributions",
        "",
    ])
    absolute_lookup = {(row["filename"], row["feature"]): row for row in absolute_rows}
    for feature in ("absolute_intensity_rms", "absolute_bass_energy", "absolute_percussive_rms", "absolute_transient_onset_strength"):
        lines.extend([
            f"### {feature}",
            "",
            markdown_table(
                ["Track", "Mean", "P75", "P90", "P95", "Max"],
                [[short_name(name), *[f"{absolute_lookup[(name, feature)][field]:.6f}" for field in
                  ("mean", "p75", "p90", "p95", "max")]] for name in HUMAN_ORDER],
            ),
            "",
        ])

    destruction = by_name[HUMAN_ORDER[2]]
    overcast = by_name[HUMAN_ORDER[3]]
    mars = by_name[HUMAN_ORDER[4]]
    destruction_temporal = temporal_by_name[HUMAN_ORDER[2]]
    overcast_temporal = temporal_by_name[HUMAN_ORDER[3]]
    mars_temporal = temporal_by_name[HUMAN_ORDER[4]]
    lines.extend([
        "## Track-level findings",
        "",
        "### Why Destruction is underestimated",
        "",
        f"- Destruction's RMS P75 is {destruction['raw']['absolute_intensity']:.2f} dBFS, versus "
        f"{overcast['raw']['absolute_intensity']:.2f} for Overcast and {mars['raw']['absolute_intensity']:.2f} for Mars. "
        "The 0.25 intensity weight turns this mastering/level difference into the largest pairwise penalty.",
        f"- Its percussive RMS P75 is also lower ({destruction['raw']['absolute_percussive_level']:.2f} dBFS), adding another absolute-level penalty.",
        "- Against Overcast, Destruction is actually higher in transient activity, relative spectral flux, spectral entropy, bass ratio and pulse clarity; these advantages are too small to overcome intensity and percussive level.",
        "- Against Mars, Destruction is higher in transient activity, relative flux, bass ratio, pulse clarity and rhythmic regularity, but Mars receives maximum intensity plus a larger percussive-level contribution.",
        f"- Its track-relative Local Energy has a higher P75 than Overcast ({destruction_temporal['p75']:.3f} vs {overcast_temporal['p75']:.3f}) but far less occupancy above 0.70 ({destruction_temporal['percent_above_0_70']:.2f}% vs {overcast_temporal['percent_above_0_70']:.2f}%). This suggests a sustained mid-high shape with fewer extreme peaks; it is shape evidence only.",
        "",
        "### Why Overcast is overestimated",
        "",
        f"- Overcast gains {overcast['contributions']['absolute_intensity'] - destruction['contributions']['absolute_intensity']:+.6f} over Destruction from intensity and "
        f"{overcast['contributions']['absolute_percussive_level'] - destruction['contributions']['absolute_percussive_level']:+.6f} from percussive level.",
        "- It has lower transient activity and pulse clarity than Destruction, and nearly the same bass ratio. The model ranking is therefore driven more by absolute loudness/percussive amplitude than by clearer pulse or stronger relative transient behavior.",
        "- This is consistent with possible mastering-level sensitivity: a louder/denser recording can outrank a track perceived as more energetic in DJ context.",
        "",
        "### Why Mars is overestimated",
        "",
        f"- Mars reaches the hard ceiling for absolute intensity ({mars['components']['absolute_intensity']:.3f}) and has the highest absolute percussive level ({mars['components']['absolute_percussive_level']:.3f}).",
        "- It also has the highest absolute RMS, bass-energy and percussive distributions, but those absolute levels disagree with the supplied human rank. This is direct evidence that raw mastered level is not interchangeable with DJ energy in this set.",
        "- Relative/rhythmic evidence points the other way: versus Destruction, Mars is lower in transient activity, relative flux, bass ratio, pulse clarity and rhythmic regularity.",
        f"- Mars has the largest track-relative Local Energy mean ({mars_temporal['mean']:.3f}) and >0.60 occupancy ({mars_temporal['percent_above_0_60']:.2f}%), but Local Energy is internally normalized and cannot establish greater absolute energy across tracks.",
        "",
    ])

    intensity_values = [track["components"]["absolute_intensity"] for track in tracks]
    lines.extend([
        "## Diagnostic interpretation",
        "",
        "### A. Present feature, potentially problematic transformation",
        "",
        f"- Absolute intensity is close to its ceiling in {sum(value >= .95 for value in intensity_values)}/{len(tracks)} tracks. This compresses loud mastered tracks and makes small dBFS differences dominate or disappear near clipping.",
        "- Absolute percussive level uses a similar fixed dBFS mapping; its percentile reference should be audited for compression even though it is not fully saturated here.",
        "- Bass ratio measures broad low-frequency share relative to total magnitude. It does not isolate sub-bass or kick prominence.",
        "",
        "### B. Present feature, potentially problematic aggregation",
        "",
        "- The global score reduces every track to one statistic per component. Short high-energy passages, sustained plateaus and dynamic contrast can yield the same mean/global reference.",
        "- Mean onset strength and mean spectral flux can hide transient density and peak distribution.",
        "- Pulse clarity and rhythmic regularity are global descriptors; they do not specifically measure kick prominence or the fraction of the track sustaining a stable kick pattern.",
        "- Local Energy shape can reveal occupancy and crest behavior, but its track-relative normalization prevents direct magnitude comparison and it must not be inserted into Track Energy Score as-is.",
        "",
        "### C. Potentially missing musical information",
        "",
        "- Sub-bass energy separated from broad bass ratio.",
        "- Kick prominence, kick-to-background contrast and kick regularity.",
        "- Transient event density rather than only mean onset strength.",
        "- Rhythmic and spectral density over sustained windows.",
        "- Absolute sustained high-energy occupancy and absolute peak percentiles.",
        "- Crest factor/dynamic behavior distinguishing continuously dense tracks from tracks with isolated peaks.",
        "",
        "## Recommended next investigation (no model change)",
        "",
        "1. Compare absolute feature distributions in fixed-duration windows, retaining mean, upper percentiles and high-activity occupancy.",
        "2. Audit kick/sub-bass evidence independently of broad bass ratio using the same five tracks plus additional unseen tracks.",
        "3. Measure transient event density and sustained kick regularity separately from onset magnitude.",
        "4. Expand the validation set and collect blind human rankings before evaluating any alternative aggregation.",
        "5. Keep all candidate features diagnostic-only until their behavior generalizes beyond these five examples.",
        "",
    ])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio-dir", type=Path, default=Path("audio/validation"))
    parser.add_argument("--output-dir", type=Path, default=Path("output/validation"))
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    tracks, temporal_rows, absolute_rows = analyze_tracks(args.audio_dir)
    complete_rows, model_order, model_ranks = human_model_rows(tracks)
    pairwise = pairwise_rows(tracks)
    write_csv(
        args.output_dir / "human_vs_model_diagnostic.csv",
        complete_rows,
        ("filename", "human_rank", "model_rank", "rank_error_model_minus_human", "track_energy_score",
         "component", "raw_measurement", "raw_value", "transformed_value", "weight", "weighted_contribution"),
    )
    write_csv(
        args.output_dir / "pairwise_diagnostic.csv",
        pairwise,
        ("left_track", "right_track", "component", "raw_measurement", "raw_left", "raw_right",
         "raw_difference_left_minus_right", "transformed_left", "transformed_right",
         "transformed_difference_left_minus_right", "weight", "weighted_difference_left_minus_right",
         "left_score", "right_score", "score_difference_left_minus_right"),
    )
    write_csv(
        args.output_dir / "temporal_energy_diagnostic.csv",
        temporal_rows,
        ("filename", "human_rank", "mean", "median", "p75", "p90", "p95", "max", "standard_deviation",
         "percent_above_0_60", "percent_above_0_70", "percent_above_0_80", "interpretation_scope"),
    )
    write_csv(
        args.output_dir / "absolute_feature_distribution.csv",
        absolute_rows,
        ("filename", "human_rank", "feature", "unit", "mean", "p75", "p90", "p95", "max"),
    )
    markdown = build_markdown(tracks, model_order, model_ranks, pairwise, temporal_rows, absolute_rows)
    (args.output_dir / "model_diagnostic.md").write_text(markdown, encoding="utf-8")
    print(f"Wrote human-vs-model diagnostics to {args.output_dir}")


if __name__ == "__main__":
    main()
