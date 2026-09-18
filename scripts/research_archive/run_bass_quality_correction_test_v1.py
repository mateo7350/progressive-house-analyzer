"""First perceptual correction experiment for bass-swap low-end quality.

Strictly experimental and isolated:
    - Only touches files under
      output/bass_quality_diagnostic_v1/correction_test_v1/.
    - Does not modify src/, main.py, frontend/, Rekordbox, original audio
      files, or any prior diagnostic output.
    - Only the two WEAK tracks (closure, coaster) are processed. GOOD
      tracks are not processed; their existing metrics
      (output/bass_quality_diagnostic_v1/*) are read only as descriptive
      reference in comparison_notes.md.
    - No detector, no threshold meant for production, no batch tooling,
      no parameter tuning against the outcome metrics (parameters below
      were fixed before this script was ever run against the audio).

Processing: FULL LOW-BAND DYNAMICS (a 2-band crossover compressor)
    Crossover (transparent by construction): low = zero-phase Butterworth
    lowpass at 150 Hz (order 4, sosfiltfilt); high = original - low. Since
    "high" is defined as the residual, low + high reconstructs the input
    exactly whenever no gain is applied - the crossover cannot leak or
    color the spectrum on its own.

    Detector: 5 ms block RMS of the *mono* low band (L+R summed low band,
    so the same gain is applied to both channels - this keeps stereo
    image/tonal balance untouched, per the brief). Asymmetric one-pole
    ballistics in the dB domain: attack 50 ms (slow enough to let the
    kick transient through before gain reduction engages), release
    300 ms (musical, chosen to avoid audible pumping).

    Static curve: soft-knee downward compression only (never expansion/
    boost). Threshold = that track's own 75th-percentile low-band block
    level (a fixed, generic rule applied identically to both tracks, not
    picked to hit a target number). Ratio 2:1 (gentle). Knee width 6 dB.
    Gain reduction is capped at -3 dB maximum (hard floor on the
    correction's strength, chosen for conservatism before listening).
    No makeup gain in the low band.

    Reconstruction: gain(t) (identical for L and R) is applied to each
    channel's own low band only; high band passes through completely
    unprocessed; channels are summed back (low_processed + high).

    Global loudness match (separate from the compressor): after
    reconstruction, integrated loudness (ITU-R BS.1770 via pyloudnorm) is
    measured on the untouched original and on the processed signal. A
    single frequency-independent linear scalar (same gain for both
    channels, the whole spectrum) is applied to the processed signal so
    its integrated loudness matches the original to within 0.5 dB. This
    is a whole-signal trim for fair A/B comparison, not low-band makeup
    gain, and does not touch the compressor's own parameters.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import librosa
import numpy as np
import pyloudnorm
import soundfile as sf
from scipy import signal as sps

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
from run_bass_quality_diagnostic_v1 import analyze_quadrature, db, rms  # noqa: E402

DIAG_DIR = ROOT / "output" / "bass_quality_diagnostic_v1"
TIMELINES_DIR = DIAG_DIR / "timelines"
OUT_DIR = DIAG_DIR / "correction_test_v1"
AUDIO_DIR = ROOT / "audio" / "bass"

WEAK_TRACKS = {
    "closure": "closure__extended_mix_.mp3",
    "coaster": "coaster___durante_remix_.mp3",
}
GOOD_TRACKS = {
    "running_in_circles": "running_in_circles__dion_paola_aus_remix_.mp3",
    "escape_velocity": "escape_velocity__ezequiel_arias_remix___free_download_.mp3",
}

CROSSOVER_HZ = 150.0
CROSSOVER_ORDER = 4
DETECTOR_BLOCK_SECONDS = 0.005
ATTACK_SECONDS = 0.050
RELEASE_SECONDS = 0.300
THRESHOLD_PERCENTILE = 75.0
RATIO = 2.0
KNEE_DB = 6.0
MAX_GAIN_REDUCTION_DB = 3.0
LOUDNESS_MATCH_TOLERANCE_DB = 0.5


def low_high_split(channel, sr):
    sos = sps.butter(CROSSOVER_ORDER, CROSSOVER_HZ / (sr / 2), btype="low", output="sos")
    low = sps.sosfiltfilt(sos, channel)
    high = channel - low
    return low, high


def block_rms_db(x, sr, block_seconds):
    block_len = max(1, int(round(block_seconds * sr)))
    n_blocks = len(x) // block_len
    if n_blocks < 2:
        return np.array([db(rms(x) ** 2)]), np.array([len(x) / (2 * sr)]), block_len
    blocks = x[: n_blocks * block_len].reshape(n_blocks, block_len)
    block_rms_vals = np.sqrt(np.mean(blocks ** 2, axis=1))
    block_db = np.asarray([db(v ** 2) for v in block_rms_vals])
    block_times = (np.arange(n_blocks) + 0.5) * block_len / sr
    return block_db, block_times, block_len


def ballistics(block_db, sr, block_len):
    attack_coeff = float(np.exp(-block_len / (sr * ATTACK_SECONDS)))
    release_coeff = float(np.exp(-block_len / (sr * RELEASE_SECONDS)))
    control = np.empty_like(block_db)
    control[0] = block_db[0]
    for i in range(1, len(block_db)):
        coeff = attack_coeff if block_db[i] > control[i - 1] else release_coeff
        control[i] = coeff * control[i - 1] + (1 - coeff) * block_db[i]
    return control


def soft_knee_gain_reduction_db(control_db, threshold_db):
    excess = control_db - threshold_db
    gain_reduction = np.zeros_like(control_db)
    slope = (1.0 / RATIO) - 1.0  # negative
    below_knee = excess <= -KNEE_DB / 2
    above_knee = excess >= KNEE_DB / 2
    in_knee = ~below_knee & ~above_knee
    gain_reduction[above_knee] = slope * excess[above_knee]
    knee_excess = excess[in_knee] + KNEE_DB / 2
    gain_reduction[in_knee] = slope * (knee_excess ** 2) / (2 * KNEE_DB)
    gain_reduction = np.maximum(gain_reduction, -MAX_GAIN_REDUCTION_DB)
    return gain_reduction


def process_lowband_dynamics(stereo, sr):
    left, right = stereo[0], stereo[1]
    left_low, left_high = low_high_split(left, sr)
    right_low, right_high = low_high_split(right, sr)
    mono_low = (left_low + right_low) / 2.0

    block_db, block_times, block_len = block_rms_db(mono_low, sr, DETECTOR_BLOCK_SECONDS)
    control_db = ballistics(block_db, sr, block_len)
    threshold_db = float(np.percentile(block_db, THRESHOLD_PERCENTILE))
    gain_reduction_db = soft_knee_gain_reduction_db(control_db, threshold_db)

    sample_times = np.arange(len(mono_low)) / sr
    gain_reduction_db_full = np.interp(sample_times, block_times, gain_reduction_db)
    gain_linear = 10 ** (gain_reduction_db_full / 20.0)

    left_out = left_low * gain_linear + left_high
    right_out = right_low * gain_linear + right_high
    processed = np.stack([left_out, right_out], axis=0)

    diagnostics = {
        "threshold_db": threshold_db,
        "mean_gain_reduction_db": float(np.mean(gain_reduction_db)),
        "max_gain_reduction_db_applied": float(np.min(gain_reduction_db)),
        "fraction_blocks_reduced": float(np.mean(gain_reduction_db < -0.05)),
    }
    return processed, diagnostics


def integrated_loudness(stereo, sr):
    meter = pyloudnorm.Meter(sr)
    return float(meter.integrated_loudness(stereo.T))


def true_peak_proxy(stereo, oversample=4):
    peaks = []
    for ch in stereo:
        up = sps.resample_poly(ch, oversample, 1)
        peaks.append(float(np.max(np.abs(up))))
    return max(peaks)


def measure(stereo, sr, label):
    broadband = np.mean(stereo, axis=0)
    return {
        "label": label,
        "integrated_loudness_lufs": integrated_loudness(stereo, sr),
        "broadband_rms_dbfs": db(rms(broadband) ** 2),
        "low_30_150_rms_dbfs": db(rms(low_high_split(broadband, sr)[0]) ** 2),
        "peak": float(np.max(np.abs(stereo))),
        "true_peak_proxy": true_peak_proxy(stereo),
    }


def quadrature_metric_summary(stereo, sr, quadratures):
    envelope_cvs, crest_dbs, ratio_30_60, level_30_150_db = [], [], [], []
    for q in quadratures:
        feats = analyze_quadrature(stereo, sr, q["start_seconds"], q["end_seconds"])
        if feats is None:
            continue
        envelope_cvs.append(feats["low_30_150_envelope_cv"])
        crest_dbs.append(feats["low_30_150_crest_db"])
        ratio_30_60.append(feats["b_30_60_energy_ratio_db_vs_broadband"])
        level_30_150_db.append(db(feats["b_30_150_rms"] ** 2))

    def iqr(values):
        values = [v for v in values if v is not None and np.isfinite(v)]
        if not values:
            return None
        p25, p75 = np.percentile(values, [25, 75])
        return float(p75 - p25)

    def med(values):
        values = [v for v in values if v is not None and np.isfinite(v)]
        return float(np.median(values)) if values else None

    return {
        "master_low_envelope_cv_median": med(envelope_cvs),
        "master_low_envelope_cv_iqr": iqr(envelope_cvs),
        "crest_30_150_iqr_db": iqr(crest_dbs),
        "sub30_60_vs_broadband_iqr_db": iqr(ratio_30_60),
        "level_30_150_iqr_db": iqr(level_30_150_db),
    }


def load_stereo(path):
    stereo, sr = librosa.load(str(path), sr=None, mono=False)
    if stereo.ndim == 1:
        stereo = np.stack([stereo, stereo], axis=0)
    return stereo.astype(np.float64), sr


def process_track(track_id, filename):
    audio_path = AUDIO_DIR / filename
    stereo, sr = load_stereo(audio_path)
    timeline = json.loads((TIMELINES_DIR / f"{track_id}.json").read_text(encoding="utf-8"))
    quadratures = timeline["quadratures"]

    processed_raw, comp_diag = process_lowband_dynamics(stereo, sr)

    loud_before = integrated_loudness(stereo, sr)
    loud_after_raw = integrated_loudness(processed_raw, sr)
    delta_db = loud_before - loud_after_raw
    trim_linear = 10 ** (delta_db / 20.0)
    processed = processed_raw * trim_linear

    # The source mp3 decode itself already exceeds +-1.0 (peak ~1.29-1.37,
    # a property of the original master/lossy encode, not introduced here).
    # To write a standard PCM_24 WAV pair without clipping either file
    # (needed for reliable cross-browser A/B playback) while keeping the
    # measured loudness difference between the two files unchanged, the
    # SAME safety scalar - derived from whichever of the two peaks is
    # higher - is applied to both original and corrected. This is not a
    # limiter or maximizer: it is one fixed linear divisor shared
    # identically by both files, so their relative loudness/metrics are
    # preserved exactly; only the common headroom changes.
    common_peak = max(float(np.max(np.abs(stereo))), float(np.max(np.abs(processed))))
    safety_scalar = 1.0 / common_peak if common_peak > 1.0 else 1.0
    stereo_out = stereo * safety_scalar
    processed_out = processed * safety_scalar

    metrics_before = measure(stereo_out, sr, "original")
    metrics_after = measure(processed_out, sr, "processed")
    loudness_diff_db = metrics_after["integrated_loudness_lufs"] - metrics_before["integrated_loudness_lufs"]

    quad_before = quadrature_metric_summary(stereo_out, sr, quadratures)
    quad_after = quadrature_metric_summary(processed_out, sr, quadratures)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ref_path = OUT_DIR / f"{track_id}_original_reference.wav"
    corrected_path = OUT_DIR / f"{track_id}_lowband_corrected_v1.wav"
    sf.write(ref_path, stereo_out.T, sr, subtype="PCM_24")
    sf.write(corrected_path, processed_out.T, sr, subtype="PCM_24")

    return {
        "track_id": track_id,
        "processing": {
            "crossover_hz": CROSSOVER_HZ,
            "crossover_type": "zero-phase Butterworth low-pass (order 4, sosfiltfilt); high = original - low (exact complement)",
            "detector_block_seconds": DETECTOR_BLOCK_SECONDS,
            "attack_seconds": ATTACK_SECONDS,
            "release_seconds": RELEASE_SECONDS,
            "threshold_rule": f"track's own {THRESHOLD_PERCENTILE:.0f}th percentile of low-band block level (dB)",
            "threshold_db_applied": comp_diag["threshold_db"],
            "ratio": RATIO,
            "knee_db": KNEE_DB,
            "max_gain_reduction_db": MAX_GAIN_REDUCTION_DB,
            "makeup_gain_low_band": 0.0,
            "channel_linking": "gain derived from summed L+R low band, applied identically to both channels",
            "library": "numpy + scipy.signal (custom implementation); pyloudnorm for loudness measurement/match",
            "mean_gain_reduction_db_applied": comp_diag["mean_gain_reduction_db"],
            "max_gain_reduction_db_applied": comp_diag["max_gain_reduction_db_applied"],
            "fraction_blocks_with_reduction": comp_diag["fraction_blocks_reduced"],
            "global_loudness_trim_db": delta_db,
            "shared_safety_scalar_applied_to_both_files": safety_scalar,
            "common_peak_before_safety_scalar": common_peak,
        },
        "loudness_match": {
            "target_max_diff_db": LOUDNESS_MATCH_TOLERANCE_DB,
            "achieved_diff_db": loudness_diff_db,
            "within_tolerance": abs(loudness_diff_db) <= LOUDNESS_MATCH_TOLERANCE_DB,
        },
        "metrics_before": metrics_before,
        "metrics_after": metrics_after,
        "quadrature_metrics_before": quad_before,
        "quadrature_metrics_after": quad_after,
        "audio": {"original_reference": str(ref_path.relative_to(ROOT)), "corrected": str(corrected_path.relative_to(ROOT))},
    }


def load_good_reference():
    reference = {}
    for track_id in GOOD_TRACKS:
        summary_path = DIAG_DIR / "features_summary.csv"
        # Pull only the metrics we need, descriptively, from the already-materialized summary.
        import csv

        rows = list(csv.DictReader(summary_path.open(encoding="utf-8")))
        wanted = {
            "low_30_150_envelope_cv": "master_low_envelope_cv",
            "low_30_150_crest_db": "crest_30_150",
            "b_30_60_energy_ratio_db_vs_broadband": "sub30_60_vs_broadband",
        }
        track_metrics = {}
        for row in rows:
            if row["track_id"] == track_id and row["metric"] in wanted:
                track_metrics[wanted[row["metric"]]] = {"median": row["median"], "iqr": row["iqr"]}
        reference[track_id] = track_metrics
    return reference


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    results = {}
    for track_id, filename in WEAK_TRACKS.items():
        print(f"[{track_id}] processing correction test ...", flush=True)
        results[track_id] = process_track(track_id, filename)
        print(
            f"[{track_id}] loudness diff = {results[track_id]['loudness_match']['achieved_diff_db']:.3f} dB, "
            f"mean GR = {results[track_id]['processing']['mean_gain_reduction_db_applied']:.3f} dB",
            flush=True,
        )

    results["good_reference_descriptive_only"] = load_good_reference()
    (OUT_DIR / "correction_test_report.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps({tid: results[tid]["loudness_match"] for tid in WEAK_TRACKS}, indent=2))


if __name__ == "__main__":
    main()
