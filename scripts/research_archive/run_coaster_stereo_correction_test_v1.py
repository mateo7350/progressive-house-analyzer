"""Isolated stereo-integrity correction experiment - Coaster only.

Strictly experimental and isolated:
    - Only touches files under
      output/bass_quality_diagnostic_v1/coaster_stereo_test_v1/.
    - Does not modify src/, main.py, frontend/, Rekordbox, original audio
      files, the prior correction_test_v1 outputs, or any other track.
    - Does not combine with the earlier low-band dynamics correction: no
      compression, no limiter, no makeup gain, no EQ boost, no dynamics
      of any kind here - gain-only, frequency-dependent, Side-channel
      only.
    - Parameters below were fixed before running against the audio (no
      tuning against outcome metrics).

Hypothesis under test: part of Coaster's "weak/broken" low-end
perception is stereo-image instability in 30-150 Hz (higher/variable
stereo correlation drift, higher/variable mono-fold loss, weaker
bass-stem/master-low correlation than the tracks where the earlier
dynamics-only correction worked) - not purely a dynamics problem.

Processing: MID/SIDE LOW-BAND STEREO NARROWING (no dynamics, no EQ boost)
    Mid = (L+R)/2, Side = (L-R)/2 (full band, standard M/S; Mid alone
    carries the low end untouched).

    The Side signal only is split into three fixed sub-bands via
    zero-phase Butterworth low-pass filters (order 4, sosfiltfilt) at
    80 Hz and 150 Hz, using the same "low = lowpass(x); high = x - low"
    exact-complement construction as the prior experiments, so the three
    sub-bands always sum back to the exact original Side signal when no
    gain is applied:
        side_below_80   = LP80(side)
        side_80_to_150   = LP150(side) - LP80(side)
        side_above_150  = side - LP150(side)

    Fixed gains (no tuning, chosen before listening):
        g_below_80   = 0.15  (~ -16.5 dB; "muy reducido", not hard mono)
        g_80_to_150  = 0.55  (~ -5.2 dB; partial/gradual reduction)
        g_above_150  = 1.00  (untouched)

    side_out = g_below_80*side_below_80 + g_80_to_150*side_80_to_150 + g_above_150*side_above_150
    L_out = mid + side_out
    R_out = mid - side_out

    Mid is never modified. No filter is applied to Mid. No compression,
    no limiter, no makeup gain, no EQ boost, no widening (all gains
    <= 1.0), no arbitrary phase shift (only zero-phase filters are used).

    Global loudness match (separate step, whole signal, both channels
    equally): after reconstruction, a single frequency-independent
    linear scalar is applied so integrated loudness matches the
    original to within 0.5 dB - the same fairness step used in
    correction_test_v1, not a dynamics or tonal change.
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
OUT_DIR = DIAG_DIR / "coaster_stereo_test_v1"
AUDIO_DIR = ROOT / "audio" / "bass"

TRACK_ID = "coaster"
TRACK_FILE = "coaster___durante_remix_.mp3"

CROSSOVER_LOW_HZ = 80.0
CROSSOVER_HIGH_HZ = 150.0
CROSSOVER_ORDER = 4
GAIN_BELOW_80 = 0.15
GAIN_80_TO_150 = 0.55
GAIN_ABOVE_150 = 1.00
LOUDNESS_MATCH_TOLERANCE_DB = 0.5


def zero_phase_lowpass(x, sr, cutoff_hz, order=CROSSOVER_ORDER):
    sos = sps.butter(order, cutoff_hz / (sr / 2), btype="low", output="sos")
    return sps.sosfiltfilt(sos, x)


def process_stereo_narrowing(stereo, sr):
    left, right = stereo[0], stereo[1]
    mid = (left + right) / 2.0
    side = (left - right) / 2.0

    side_lp80 = zero_phase_lowpass(side, sr, CROSSOVER_LOW_HZ)
    side_lp150 = zero_phase_lowpass(side, sr, CROSSOVER_HIGH_HZ)
    side_below_80 = side_lp80
    side_80_150 = side_lp150 - side_lp80
    side_above_150 = side - side_lp150

    side_out = (
        GAIN_BELOW_80 * side_below_80
        + GAIN_80_TO_150 * side_80_150
        + GAIN_ABOVE_150 * side_above_150
    )

    left_out = mid + side_out
    right_out = mid - side_out
    return np.stack([left_out, right_out], axis=0)


def integrated_loudness(stereo, sr):
    meter = pyloudnorm.Meter(sr)
    return float(meter.integrated_loudness(stereo.T))


def true_peak_proxy(stereo, oversample=4):
    peaks = []
    for ch in stereo:
        up = sps.resample_poly(ch, oversample, 1)
        peaks.append(float(np.max(np.abs(up))))
    return max(peaks)


def measure(stereo, sr):
    broadband = np.mean(stereo, axis=0)
    low = zero_phase_lowpass(broadband, sr, CROSSOVER_HIGH_HZ)
    return {
        "integrated_loudness_lufs": integrated_loudness(stereo, sr),
        "broadband_rms_dbfs": db(rms(broadband) ** 2),
        "low_30_150_rms_dbfs": db(rms(low) ** 2),
        "peak": float(np.max(np.abs(stereo))),
        "true_peak_proxy": true_peak_proxy(stereo),
    }


def quadrature_stereo_summary(stereo, sr, quadratures):
    rows = []
    for q in quadratures:
        feats = analyze_quadrature(stereo, sr, q["start_seconds"], q["end_seconds"])
        if feats is None:
            continue
        rows.append(feats)

    def iqr(values):
        values = [v for v in values if v is not None and np.isfinite(v)]
        if not values:
            return None
        p25, p75 = np.percentile(values, [25, 75])
        return float(p75 - p25)

    def med(values):
        values = [v for v in values if v is not None and np.isfinite(v)]
        return float(np.median(values)) if values else None

    def band_series(band, field):
        return [
            (row["stereo_integrity"].get(band) or {}).get(field) for row in rows
        ]

    return {
        "n_quadratures": len(rows),
        "stereo_b_30_80_correlation_median": med(band_series("b_30_80", "correlation")),
        "stereo_b_30_80_correlation_iqr": iqr(band_series("b_30_80", "correlation")),
        "stereo_b_30_80_mid_side_ratio_db_median": med(band_series("b_30_80", "mid_side_ratio_db")),
        "stereo_b_30_80_mid_side_ratio_db_iqr": iqr(band_series("b_30_80", "mid_side_ratio_db")),
        "stereo_b_30_80_mono_fold_loss_db_median": med(band_series("b_30_80", "mono_fold_loss_db")),
        "stereo_b_30_80_mono_fold_loss_db_iqr": iqr(band_series("b_30_80", "mono_fold_loss_db")),
        "stereo_b_30_150_correlation_median": med(band_series("b_30_150", "correlation")),
        "stereo_b_30_150_correlation_iqr": iqr(band_series("b_30_150", "correlation")),
        "stereo_b_30_150_mid_side_ratio_db_median": med(band_series("b_30_150", "mid_side_ratio_db")),
        "stereo_b_30_150_mid_side_ratio_db_iqr": iqr(band_series("b_30_150", "mid_side_ratio_db")),
        "stereo_b_30_150_mono_fold_loss_db_median": med(band_series("b_30_150", "mono_fold_loss_db")),
        "stereo_b_30_150_mono_fold_loss_db_iqr": iqr(band_series("b_30_150", "mono_fold_loss_db")),
        "low_30_150_envelope_cv_median": med([r["low_30_150_envelope_cv"] for r in rows]),
        "low_30_150_envelope_cv_iqr": iqr([r["low_30_150_envelope_cv"] for r in rows]),
        "low_30_150_crest_db_median": med([r["low_30_150_crest_db"] for r in rows]),
        "low_30_150_crest_db_iqr": iqr([r["low_30_150_crest_db"] for r in rows]),
        "level_30_150_db_iqr": iqr([db(r["b_30_150_rms"] ** 2) for r in rows]),
    }


def load_stereo(path):
    stereo, sr = librosa.load(str(path), sr=None, mono=False)
    if stereo.ndim == 1:
        stereo = np.stack([stereo, stereo], axis=0)
    return stereo.astype(np.float64), sr


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    audio_path = AUDIO_DIR / TRACK_FILE
    stereo, sr = load_stereo(audio_path)
    timeline = json.loads((TIMELINES_DIR / f"{TRACK_ID}.json").read_text(encoding="utf-8"))
    quadratures = timeline["quadratures"]

    processed_raw = process_stereo_narrowing(stereo, sr)

    loud_before = integrated_loudness(stereo, sr)
    loud_after_raw = integrated_loudness(processed_raw, sr)
    delta_db = loud_before - loud_after_raw
    trim_linear = 10 ** (delta_db / 20.0)
    processed = processed_raw * trim_linear

    common_peak = max(float(np.max(np.abs(stereo))), float(np.max(np.abs(processed))))
    safety_scalar = 1.0 / common_peak if common_peak > 1.0 else 1.0
    stereo_out = stereo * safety_scalar
    processed_out = processed * safety_scalar

    metrics_before = measure(stereo_out, sr)
    metrics_after = measure(processed_out, sr)
    loudness_diff_db = metrics_after["integrated_loudness_lufs"] - metrics_before["integrated_loudness_lufs"]

    quad_before = quadrature_stereo_summary(stereo_out, sr, quadratures)
    quad_after = quadrature_stereo_summary(processed_out, sr, quadratures)

    ref_path = OUT_DIR / "coaster_original_reference.wav"
    corrected_path = OUT_DIR / "coaster_stereo_corrected_v1.wav"
    sf.write(ref_path, stereo_out.T, sr, subtype="PCM_24")
    sf.write(corrected_path, processed_out.T, sr, subtype="PCM_24")

    report = {
        "track_id": TRACK_ID,
        "processing": {
            "method": "mid/side low-band stereo narrowing (Side-only, gain-only, no dynamics)",
            "crossover_low_hz": CROSSOVER_LOW_HZ,
            "crossover_high_hz": CROSSOVER_HIGH_HZ,
            "crossover_type": "zero-phase Butterworth low-pass (order 4, sosfiltfilt); complementary sub-bands via subtraction (exact reconstruction at unity gain)",
            "gain_below_80hz_side": GAIN_BELOW_80,
            "gain_80_to_150hz_side": GAIN_80_TO_150,
            "gain_above_150hz_side": GAIN_ABOVE_150,
            "mid_channel_modified": False,
            "dynamics_applied": False,
            "eq_boost_applied": False,
            "widening_applied": False,
            "global_loudness_trim_db": delta_db,
            "shared_safety_scalar_applied_to_both_files": safety_scalar,
            "common_peak_before_safety_scalar": common_peak,
            "library": "numpy + scipy.signal (custom implementation); pyloudnorm for loudness measurement/match",
        },
        "loudness_match": {
            "target_max_diff_db": LOUDNESS_MATCH_TOLERANCE_DB,
            "achieved_diff_db": loudness_diff_db,
            "within_tolerance": abs(loudness_diff_db) <= LOUDNESS_MATCH_TOLERANCE_DB,
        },
        "metrics_before": metrics_before,
        "metrics_after": metrics_after,
        "quadrature_stereo_metrics_before": quad_before,
        "quadrature_stereo_metrics_after": quad_after,
        "audio": {
            "original_reference": str(ref_path.relative_to(ROOT)),
            "corrected": str(corrected_path.relative_to(ROOT)),
        },
    }
    (OUT_DIR / "coaster_stereo_test_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"loudness_match": report["loudness_match"], "metrics_before": metrics_before, "metrics_after": metrics_after}, indent=2))


if __name__ == "__main__":
    main()
