"""Generate a diagnostic eight-bar musical phrase analysis for one track."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import librosa
import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.research_archive.diagnose_loudness_matching import load_multichannel, mono_mix  # noqa: E402
from src.features import (  # noqa: E402
    DEFAULT_HOP_LENGTH,
    build_multidimensional_features,
    compute_bass_energy,
    compute_onset_strength,
    compute_pulse_clarity,
    compute_rhythmic_regularity,
    compute_spectral_flux,
)
from src.loudness import loudness_normalize_for_analysis  # noqa: E402
from src.phrase_analysis import BEATS_PER_BAR, BEATS_PER_PHRASE, build_phrase_grid, detect_musical_grid  # noqa: E402


def write_csv(path, rows, fieldnames):
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def dbfs(value):
    return float(20.0 * np.log10(max(float(value), 1e-12)))


def phrase_feature_rows(audio, sample_rate, features, grid, loudness_metadata):
    hop = DEFAULT_HOP_LENGTH
    frame_times = librosa.frames_to_time(np.arange(len(features["rms"])), sr=sample_rate, hop_length=hop)
    global_onset_mean = float(np.mean(features["onset_strength"])) + 1e-12
    global_flux_mean = float(np.mean(features["spectral_flux"])) + 1e-12
    rows = []
    for phrase in grid["phrases"]:
        start, end = phrase["start_time"], phrase["end_time"]
        frame_mask = (frame_times >= start) & (frame_times < end)
        sample_start, sample_end = int(round(start * sample_rate)), min(len(audio), int(round(end * sample_rate)))
        segment = audio[sample_start:sample_end]
        if not np.any(frame_mask) or segment.size < 32:
            continue
        rms = np.asarray(features["rms"])[frame_mask]
        percussion_raw = np.asarray(features["percussive_rms_raw"])[frame_mask]
        onset = np.asarray(features["onset_strength"])[frame_mask]
        flux = np.asarray(features["spectral_flux"])[frame_mask]
        bass_energy = np.asarray(features["bass_energy"])[frame_mask]

        # Spectral band ratio is gain-invariant and cross-track interpretable.
        magnitude = np.abs(librosa.stft(segment, hop_length=hop))
        frequencies = librosa.fft_frequencies(sr=sample_rate, n_fft=(magnitude.shape[0] - 1) * 2)
        low_mask = (frequencies >= 20.0) & (frequencies < 150.0)
        bass_ratio = float(np.sum(magnitude[low_mask]) / (np.sum(magnitude) + 1e-12))
        row = {
            "phrase_index": phrase["phrase_index"],
            "start_time": start,
            "end_time": end,
            "start_bar": phrase["start_bar"],
            "end_bar": phrase["end_bar"],
            "duration": end - start,
            "bpm": grid["bpm"],
            "beat_count": phrase["beat_count"],
            "expected_beats": BEATS_PER_PHRASE,
            "is_complete": phrase["is_complete"],
            "partial_position": phrase["partial_position"],
            # Absolute/amplitude features on the common -14 LUFS signal.
            "absolute_rms_mean": float(np.mean(rms)),
            "absolute_rms_p75": float(np.percentile(rms, 75)),
            "absolute_rms_dbfs": dbfs(np.mean(rms)),
            "absolute_percussive_rms_mean": float(np.mean(percussion_raw)),
            "absolute_percussive_dbfs": dbfs(np.mean(percussion_raw)),
            "absolute_onset_strength_mean": float(np.mean(onset)),
            "absolute_bass_energy_mean": float(np.mean(bass_energy)),
            # Relative/internal-to-track feature curves from the existing builder.
            "relative_intensity": float(np.mean(np.asarray(features["intensity"])[frame_mask])),
            "transient_activity": float(np.mean(onset) / global_onset_mean),
            "relative_spectral_flux": float(np.mean(flux) / global_flux_mean),
            "spectral_entropy": float(np.mean(np.asarray(features["spectral_entropy"])[frame_mask])),
            "bass_ratio": bass_ratio,
            "relative_bass_presence": float(np.mean(np.asarray(features["bass_presence"])[frame_mask])),
            "relative_percussive_activity": float(np.mean(np.asarray(features["percussive_activity"])[frame_mask])),
            "pulse_clarity": compute_pulse_clarity(segment, sample_rate, bpm=grid["bpm"], hop_length=hop),
            "rhythmic_regularity": compute_rhythmic_regularity(segment, sample_rate, bpm=grid["bpm"], hop_length=hop),
            "relative_density_proxy": float(np.mean(np.asarray(features["density_proxy"])[frame_mask])),
            "relative_drive": float(np.mean(np.asarray(features["drive"])[frame_mask])),
            "original_lufs": loudness_metadata["original_lufs"],
            "gain_applied_db": loudness_metadata["gain_db"],
        }
        rows.append(row)
    return rows


def build_report(input_path, grid, phrase_rows, loudness_metadata):
    complete = sum(bool(row["is_complete"]) for row in phrase_rows)
    initial = sum(row["partial_position"] == "initial" for row in phrase_rows)
    final = sum(row["partial_position"] == "final" for row in phrase_rows)
    iois = np.diff(grid["beat_times"])
    mean_ioi = float(np.mean(iois)) if iois.size else 0.0
    ioi_cv = float(np.std(iois) / mean_ioi) if mean_ioi > 0 else 0.0
    bar_groups = len({row["bar_index"] for row in grid["beat_rows"]})
    bar_counts = {}
    for row in grid["beat_rows"]:
        bar_counts[row["bar_index"]] = bar_counts.get(row["bar_index"], 0) + 1
    complete_bars = sum(count == BEATS_PER_BAR for count in bar_counts.values())
    confidence_label = "low" if grid["downbeat_confidence"] < 0.35 else "moderate" if grid["downbeat_confidence"] < 0.70 else "heuristically high"
    return "\n".join([
        "# Phrase analysis diagnostic", "",
        f"- Input: `{input_path}`",
        f"- BPM: {grid['bpm']:.6f}",
        f"- Detected beats: {len(grid['beat_times'])}",
        f"- Beat IOI mean/CV: {mean_ioi:.6f} s / {ioi_cv:.3%}",
        f"- Bar groups: {bar_groups} ({complete_bars} complete four-beat bars)",
        f"- Inferred beat-1 offset: detected beat index {grid['downbeat_offset']} (0-based)",
        f"- Downbeat heuristic confidence: {grid['downbeat_confidence']:.3f} ({confidence_label})",
        f"- Phase scores: {', '.join(f'{value:+.5f}' for value in grid['downbeat_phase_scores'])}",
        f"- Complete 8-bar phrases: {complete}",
        f"- Initial partial blocks: {initial}",
        f"- Final partial blocks: {final}", "",
        "## Method", "",
        "Librosa estimates tempo and beat timestamps. Because librosa has no trained downbeat detector, beat 1 is inferred by testing the four possible 4/4 phases and comparing beat-synchronous onset (45%), 20-150 Hz bass evidence (35%), and spectral novelty (20%). This is a transparent heuristic, not reliable downbeat recognition.", "",
        "Bars contain four beats and complete phrases contain 32 beats. Segmentation is non-overlapping after the inferred anchor. Audio before the anchor and the final remainder are retained as explicitly incomplete blocks.", "",
        "## Comparability", "",
        "Absolute RMS, raw percussive RMS, onset strength, and bass energy are measured on the common -14 LUFS in-memory signal. Bass ratio, spectral entropy, pulse clarity, and rhythmic regularity are gain-invariant/normalized definitions and are potentially cross-track comparable, subject to feature validation.", "",
        "Columns prefixed `relative_`, plus transient activity and relative spectral flux, depend on track-global normalization or a track-global reference and must be interpreted only within the analyzed track.", "",
        "## Limitations", "",
        "- Progressive house often accents every quarter note similarly, making bar phase ambiguous.",
        "- The heuristic cannot reliably distinguish a true downbeat from another strongly accented beat.",
        "- No source separation or trained downbeat model is used.",
        "- Beat-tracker omissions or half/double-tempo errors propagate to bars and phrases.",
        "- Partial blocks should not be compared directly with complete 8-bar phrases.",
        "- No 0-100 energy score, color, cue, or model calibration is produced.", "",
        f"Original LUFS: {loudness_metadata['original_lufs']:.4f}; gain: {loudness_metadata['gain_db']:+.4f} dB.", "",
    ])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("audio", nargs="?", type=Path, default=Path("audio/test.wav"))
    parser.add_argument("--output-dir", type=Path, default=Path("output/phrase_analysis"))
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    multichannel, sample_rate = load_multichannel(args.audio)
    normalized, loudness_metadata = loudness_normalize_for_analysis(multichannel, sample_rate)
    audio = mono_mix(normalized)
    onset_envelope = compute_onset_strength(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH)
    bass_curve = compute_bass_energy(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH)
    spectral_flux = compute_spectral_flux(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH)
    grid = detect_musical_grid(
        audio,
        sample_rate,
        onset_envelope,
        bass_curve,
        spectral_flux,
        hop_length=DEFAULT_HOP_LENGTH,
    )
    # Rebuild only to ensure tempo-dependent existing curves use detected BPM.
    features = build_multidimensional_features(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH, bpm=grid["bpm"])
    phrase_rows = phrase_feature_rows(audio, sample_rate, features, grid, loudness_metadata)
    write_csv(args.output_dir / "beat_grid.csv", grid["beat_rows"], list(grid["beat_rows"][0].keys()))
    write_csv(args.output_dir / "phrase_features.csv", phrase_rows, list(phrase_rows[0].keys()))
    report = build_report(args.audio, grid, phrase_rows, loudness_metadata)
    (args.output_dir / "diagnostic.md").write_text(report, encoding="utf-8")
    print(report, flush=True)


if __name__ == "__main__":
    main()
