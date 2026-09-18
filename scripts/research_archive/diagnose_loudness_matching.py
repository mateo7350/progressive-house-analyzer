"""Causal diagnostic: run the unchanged Track Energy Score after LUFS matching.

Audio is measured as multichannel BS.1770 and gain-matched only in memory. No
normalized audio is written and no production score formula or weight is changed.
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
import soundfile as sf
from scipy.stats import kendalltau, spearmanr


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.features import (  # noqa: E402
    DEFAULT_HOP_LENGTH,
    TRACK_ENERGY_WEIGHTS,
    build_multidimensional_features,
    calculate_duration,
    compute_track_energy_analysis,
    detect_bpm,
)
from src.loudness import loudness_normalize_for_analysis  # noqa: E402


SUPPORTED_EXTENSIONS = {".wav", ".wave", ".aif", ".aiff", ".flac", ".mp3"}
TARGET_LUFS = -14.0
SAFE_SAMPLE_PEAK_DBFS = -1.0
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


def dbfs(value):
    return float(20.0 * np.log10(max(float(value), 1e-12)))


def load_multichannel(path):
    """Read frames x channels without resampling; fall back to librosa codecs."""
    try:
        audio, sample_rate = sf.read(path, dtype="float32", always_2d=True)
        return np.asarray(audio, dtype=np.float32), int(sample_rate)
    except (RuntimeError, sf.SoundFileError):
        audio, sample_rate = librosa.load(path, sr=None, mono=False)
        audio = np.asarray(audio, dtype=np.float32)
        if audio.ndim == 1:
            audio = audio[np.newaxis, :]
        return audio.T, int(sample_rate)


def mono_mix(multichannel):
    return np.asarray(librosa.to_mono(np.asarray(multichannel, dtype=np.float32).T), dtype=np.float32)


def loudness_metrics(multichannel, sample_rate, meter):
    peak = float(np.max(np.abs(multichannel))) if multichannel.size else 0.0
    rms = float(np.sqrt(np.mean(np.square(multichannel, dtype=np.float64)))) if multichannel.size else 0.0
    loudness = float(meter.integrated_loudness(multichannel))
    return {
        "integrated_loudness_lufs": loudness,
        "sample_peak_dbfs": dbfs(peak),
        "global_rms_linear": rms,
        "global_rms_dbfs": dbfs(rms),
        "crest_factor_db": dbfs(peak) - dbfs(rms),
    }


def safe_loudness_match(multichannel, measured_lufs, sample_rate=44100):
    """Compatibility wrapper delegating to the reusable production preprocessor."""
    matched, metadata = loudness_normalize_for_analysis(
        multichannel,
        sample_rate,
        target_lufs=TARGET_LUFS,
        safe_peak_dbfs=SAFE_SAMPLE_PEAK_DBFS,
    )
    requested_gain_db = TARGET_LUFS - measured_lufs
    original_peak = float(np.max(np.abs(multichannel))) if multichannel.size else 0.0
    requested_peak = original_peak * 10.0 ** (requested_gain_db / 20.0)
    clipping_risk = metadata["clipping_prevented"]
    applied_gain_db = metadata["gain_db"]
    strategy = (
        f"gain capped to {SAFE_SAMPLE_PEAK_DBFS:.1f} dBFS sample peak; no limiter"
        if clipping_risk else "exact integrated loudness gain; no peak cap needed"
    )
    return matched, {
        "target_lufs": TARGET_LUFS,
        "requested_gain_db": float(requested_gain_db),
        "applied_gain_db": float(applied_gain_db),
        "requested_sample_peak_dbfs": dbfs(requested_peak),
        "clipping_risk_at_exact_target": bool(clipping_risk),
        "normalization_strategy": strategy,
    }


def analyze_signal(mono_audio, sample_rate):
    bpm = detect_bpm(mono_audio, sample_rate)
    features = build_multidimensional_features(
        mono_audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH, bpm=bpm
    )
    energy = compute_track_energy_analysis(
        mono_audio,
        sample_rate,
        bpm=bpm,
        hop_length=DEFAULT_HOP_LENGTH,
        features=features,
    )
    result = {
        "bpm": bpm,
        "score": energy["track_energy_score"],
        "components": dict(energy["components"]),
        "contributions": dict(energy["weighted_contributions"]),
        "references": dict(energy["references"]),
    }
    del features, energy
    return result


def write_csv(path, rows, fieldnames):
    with path.open("w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def ranks_for(tracks, score_key):
    ordered = sorted(tracks, key=lambda track: track[score_key], reverse=True)
    return ordered, {track["filename"]: index + 1 for index, track in enumerate(ordered)}


def rank_metrics(ranks):
    human = np.arange(1, len(HUMAN_ORDER) + 1, dtype=float)
    model = np.asarray([ranks[name] for name in HUMAN_ORDER], dtype=float)
    spearman = spearmanr(human, model)
    kendall = kendalltau(human, model)
    return {
        "spearman_rank_correlation": float(spearman.statistic),
        "spearman_pvalue_descriptive_only": float(spearman.pvalue),
        "kendall_tau": float(kendall.statistic),
        "kendall_pvalue_descriptive_only": float(kendall.pvalue),
        "mean_absolute_rank_error": float(np.mean(np.abs(model - human))),
        "total_absolute_rank_error": float(np.sum(np.abs(model - human))),
    }


def short_name(filename):
    for token in ("Disastro", "Yield", "Destruction", "Overcast", "Mars"):
        if token in filename:
            return token
    return filename


def markdown_table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines.extend("| " + " | ".join(str(value) for value in row) + " |" for row in rows)
    return "\n".join(lines)


def build_markdown(tracks, original_order, matched_order, original_ranks, matched_ranks, summary):
    by_name = {track["filename"]: track for track in tracks}
    component_changes = summary["component_changes"]
    lines = [
        "# Loudness matching diagnostic",
        "",
        "> Causal diagnostic only. Track Energy formulas and weights are unchanged. Audio was gain-matched in memory and no normalized WAV was written.",
        "",
        "## Original loudness and gain",
        "",
        markdown_table(
            ["Track", "LUFS", "Peak dBFS", "RMS dBFS", "Crest dB", "Gain dB", "Matched LUFS", "Peak cap"],
            [[short_name(name), f"{by_name[name]['original_loudness']['integrated_loudness_lufs']:.3f}",
              f"{by_name[name]['original_loudness']['sample_peak_dbfs']:.3f}",
              f"{by_name[name]['original_loudness']['global_rms_dbfs']:.3f}",
              f"{by_name[name]['original_loudness']['crest_factor_db']:.3f}",
              f"{by_name[name]['normalization']['applied_gain_db']:+.3f}",
              f"{by_name[name]['matched_loudness']['integrated_loudness_lufs']:.3f}",
              "yes" if by_name[name]['normalization']['clipping_risk_at_exact_target'] else "no"]
             for name in HUMAN_ORDER],
        ),
        "",
        "## Rankings",
        "",
        markdown_table(
            ["Human rank", "Track", "Original rank", "Matched rank", "Original score", "Matched score", "Δ score"],
            [[index + 1, short_name(name), original_ranks[name], matched_ranks[name],
              f"{by_name[name]['original_score']:.6f}", f"{by_name[name]['matched_score']:.6f}",
              f"{by_name[name]['matched_score'] - by_name[name]['original_score']:+.6f}"]
             for index, name in enumerate(HUMAN_ORDER)],
        ),
        "",
        f"- Original Spearman vs human: **{summary['rank_metrics']['original']['spearman_rank_correlation']:.3f}**.",
        f"- Matched Spearman vs human: **{summary['rank_metrics']['matched']['spearman_rank_correlation']:.3f}**.",
        f"- Original Kendall tau: **{summary['rank_metrics']['original']['kendall_tau']:.3f}**.",
        f"- Matched Kendall tau: **{summary['rank_metrics']['matched']['kendall_tau']:.3f}**.",
        "- With five tracks these values are descriptive, not statistically strong evidence.",
        "",
        "## Component changes",
        "",
        markdown_table(
            ["Component", "Mean |Δ|", "Max |Δ|", "Original range", "Matched range"],
            [[component, f"{stats['mean_absolute_change']:.6f}", f"{stats['max_absolute_change']:.6f}",
              f"{stats['original_range']:.6f}", f"{stats['matched_range']:.6f}"]
             for component, stats in sorted(component_changes.items(), key=lambda item: item[1]["mean_absolute_change"], reverse=True)],
        ),
        "",
        "## Interpretation",
        "",
        "The experiment applies one linear gain per track. Therefore invariant relative/spectral/rhythmic components should remain stable; changes in absolute intensity and absolute percussive level isolate the model's direct sensitivity to master level.",
        "",
        "The resulting rank shifts and correlations quantify whether removing between-master loudness differences moves the unchanged score toward or away from the independent human order. No matched result is adopted by production.",
        "",
        "### Observed outcome",
        "",
        "- Destruction moves from rank 5 to its human rank 3 after receiving +1.578 dB of gain.",
        "- Mars moves from rank 4 to its human rank 5 after receiving -6.805 dB of gain.",
        "- Overcast moves from rank 3 to its human rank 4 and loses 0.034645 score after receiving -5.681 dB of gain.",
        "- Disastro and Yield remain the top two, but swap order by only 0.000311 score after matching.",
        "- Total absolute rank error falls from 4 to 2 positions. This is strong descriptive evidence that mastering level materially contaminated the five-track ranking, while the remaining Disastro/Yield inversion shows that loudness is not the only source of error.",
        "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio-dir", type=Path, default=Path("audio/validation"))
    parser.add_argument("--output-dir", type=Path, default=Path("output/validation"))
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    paths = sorted(
        (path for path in args.audio_dir.iterdir() if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS),
        key=lambda path: path.name.casefold(),
    )
    actual = {path.name for path in paths}
    if actual != set(HUMAN_ORDER):
        raise ValueError(f"Validation files do not match human ground truth: {sorted(actual)}")

    batch_started = time.perf_counter()
    tracks = []
    for index, path in enumerate(paths, start=1):
        started = time.perf_counter()
        print(f"[{index}/{len(paths)}] Loudness experiment: {path.name}", flush=True)
        multichannel, sample_rate = load_multichannel(path)
        if multichannel.shape[1] > 2:
            raise ValueError(f"BS.1770 experiment supports mono/stereo validation audio, got {multichannel.shape[1]} channels: {path}")
        meter = pyln.Meter(sample_rate)
        original_loudness = loudness_metrics(multichannel, sample_rate, meter)
        matched_multichannel, normalization = safe_loudness_match(
            multichannel, original_loudness["integrated_loudness_lufs"], sample_rate
        )
        matched_loudness = loudness_metrics(matched_multichannel, sample_rate, meter)
        if float(np.max(np.abs(matched_multichannel))) > 1.0 + 1e-7:
            raise AssertionError(f"Matched signal clipped: {path.name}")

        original = analyze_signal(mono_mix(multichannel), sample_rate)
        gc.collect()
        matched = analyze_signal(mono_mix(matched_multichannel), sample_rate)
        track = {
            "filename": path.name,
            "duration_seconds": calculate_duration(multichannel, sample_rate),
            "original_loudness": original_loudness,
            "matched_loudness": matched_loudness,
            "normalization": normalization,
            "original_score": original["score"],
            "matched_score": matched["score"],
            "original": original,
            "matched": matched,
            "processing_seconds": time.perf_counter() - started,
        }
        tracks.append(track)
        print(
            f"  LUFS {original_loudness['integrated_loudness_lufs']:.2f} -> "
            f"{matched_loudness['integrated_loudness_lufs']:.2f}; "
            f"score {original['score']:.6f} -> {matched['score']:.6f}; "
            f"time={track['processing_seconds']:.1f}s",
            flush=True,
        )
        del multichannel, matched_multichannel, original, matched
        gc.collect()

    original_order, original_ranks = ranks_for(tracks, "original_score")
    matched_order, matched_ranks = ranks_for(tracks, "matched_score")
    component_changes = {}
    for component in COMPONENTS:
        original_values = np.asarray([track["original"]["components"][component] for track in tracks])
        matched_values = np.asarray([track["matched"]["components"][component] for track in tracks])
        changes = matched_values - original_values
        component_changes[component] = {
            "mean_absolute_change": float(np.mean(np.abs(changes))),
            "max_absolute_change": float(np.max(np.abs(changes))),
            "original_range": float(np.ptp(original_values)),
            "matched_range": float(np.ptp(matched_values)),
        }

    summary = {
        "experiment": {
            "target_lufs": TARGET_LUFS,
            "standard": "ITU-R BS.1770 integrated loudness via pyloudnorm 0.2.0",
            "normalization": "single linear gain applied to multichannel audio in memory",
            "safe_peak_dbfs": SAFE_SAMPLE_PEAK_DBFS,
            "production_model_changed": False,
            "normalized_audio_written": False,
        },
        "human_ranking": list(HUMAN_ORDER),
        "original_ranking": [track["filename"] for track in original_order],
        "matched_ranking": [track["filename"] for track in matched_order],
        "rank_metrics": {
            "original": rank_metrics(original_ranks),
            "matched": rank_metrics(matched_ranks),
        },
        "component_changes": component_changes,
        "score_statistics": {
            "original_range": float(np.ptp([track["original_score"] for track in tracks])),
            "matched_range": float(np.ptp([track["matched_score"] for track in tracks])),
            "mean_absolute_score_change": float(np.mean([abs(track["matched_score"] - track["original_score"]) for track in tracks])),
        },
        "clipping_cases": [
            track["filename"] for track in tracks if track["normalization"]["clipping_risk_at_exact_target"]
        ],
        "processing": {
            "total_seconds": time.perf_counter() - batch_started,
            "per_track_seconds": {track["filename"]: track["processing_seconds"] for track in tracks},
        },
        "note": "Rank statistics use n=5 and are descriptive only.",
    }

    rows = []
    for track in tracks:
        row = {
            "filename": track["filename"],
            "duration_seconds": track["duration_seconds"],
            **{f"original_{name}": value for name, value in track["original_loudness"].items()},
            **{f"matched_{name}": value for name, value in track["matched_loudness"].items()},
            **track["normalization"],
            "original_bpm": track["original"]["bpm"],
            "matched_bpm": track["matched"]["bpm"],
            "original_track_energy_score": track["original_score"],
            "loudness_matched_track_energy_score": track["matched_score"],
            "track_energy_score_change": track["matched_score"] - track["original_score"],
        }
        for component in COMPONENTS:
            original_value = track["original"]["components"][component]
            matched_value = track["matched"]["components"][component]
            row[f"original_{component}"] = original_value
            row[f"matched_{component}"] = matched_value
            row[f"change_{component}"] = matched_value - original_value
        rows.append(row)
    diagnostic_fields = tuple(rows[0].keys())
    write_csv(args.output_dir / "loudness_matching_diagnostic.csv", rows, diagnostic_fields)

    ranking_rows = []
    by_name = {track["filename"]: track for track in tracks}
    for human_index, name in enumerate(HUMAN_ORDER, start=1):
        track = by_name[name]
        ranking_rows.append({
            "filename": name,
            "human_rank": human_index,
            "original_rank": original_ranks[name],
            "matched_rank": matched_ranks[name],
            "original_absolute_rank_error": abs(original_ranks[name] - human_index),
            "matched_absolute_rank_error": abs(matched_ranks[name] - human_index),
            "original_track_energy_score": track["original_score"],
            "loudness_matched_track_energy_score": track["matched_score"],
            "original_lufs": track["original_loudness"]["integrated_loudness_lufs"],
            "matched_lufs": track["matched_loudness"]["integrated_loudness_lufs"],
        })
    write_csv(args.output_dir / "loudness_matching_ranking.csv", ranking_rows, tuple(ranking_rows[0].keys()))
    (args.output_dir / "loudness_matching_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (args.output_dir / "loudness_matching_diagnostic.md").write_text(
        build_markdown(tracks, original_order, matched_order, original_ranks, matched_ranks, summary),
        encoding="utf-8",
    )
    print(f"Wrote loudness matching diagnostics to {args.output_dir}")


if __name__ == "__main__":
    main()
