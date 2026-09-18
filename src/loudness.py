"""Reusable loudness preprocessing for cross-track analysis.

The functions in this module never write audio and never mutate their input.
Integrated loudness is measured with ITU-R BS.1770 through pyloudnorm.
"""

from __future__ import annotations

import numpy as np
import pyloudnorm as pyln


DEFAULT_ANALYSIS_TARGET_LUFS = -14.0
DEFAULT_SAFE_SAMPLE_PEAK_DBFS = -1.0


def amplitude_to_dbfs(value):
    value = float(value)
    if not np.isfinite(value) or value <= 0.0:
        return None
    return float(20.0 * np.log10(value))


def loudness_normalize_for_analysis(
    audio,
    sample_rate,
    target_lufs=DEFAULT_ANALYSIS_TARGET_LUFS,
    safe_peak_dbfs=DEFAULT_SAFE_SAMPLE_PEAK_DBFS,
):
    """Return an in-memory loudness-matched copy plus diagnostic metadata.

    Audio must be mono (samples) or multichannel (frames x channels). A single
    linear gain is used. If the requested gain would exceed the configured
    sample-peak ceiling, gain is capped without limiting or waveform alteration.
    """
    source = np.asarray(audio)
    if source.ndim not in (1, 2):
        raise ValueError("audio must be mono or frames x channels")
    if source.size == 0:
        raise ValueError("audio must not be empty")
    if source.ndim == 2 and source.shape[1] > 2:
        raise ValueError("ITU-R BS.1770 preprocessing currently supports mono or stereo audio")
    if not np.all(np.isfinite(source)):
        raise ValueError("audio contains NaN or infinite samples")
    if not np.isfinite(sample_rate) or sample_rate <= 0:
        raise ValueError("sample_rate must be positive and finite")
    if not np.isfinite(target_lufs) or not np.isfinite(safe_peak_dbfs):
        raise ValueError("loudness targets must be finite")

    working = np.array(source, dtype=np.float32, copy=True)
    original_peak = float(np.max(np.abs(working)))
    if original_peak <= 1e-12:
        metadata = {
            "original_lufs": None,
            "target_lufs": float(target_lufs),
            "gain_db": 0.0,
            "original_peak_dbfs": None,
            "normalized_peak_dbfs": None,
            "clipping_prevented": False,
            "effective_target_lufs": None,
            "status": "silence",
        }
        return working, metadata

    meter = pyln.Meter(int(sample_rate))
    original_lufs = float(meter.integrated_loudness(working))
    if not np.isfinite(original_lufs):
        metadata = {
            "original_lufs": None,
            "target_lufs": float(target_lufs),
            "gain_db": 0.0,
            "original_peak_dbfs": amplitude_to_dbfs(original_peak),
            "normalized_peak_dbfs": amplitude_to_dbfs(original_peak),
            "clipping_prevented": False,
            "effective_target_lufs": None,
            "status": "unmeasurable_loudness",
        }
        return working, metadata

    requested_gain_db = float(target_lufs - original_lufs)
    requested_peak = original_peak * 10.0 ** (requested_gain_db / 20.0)
    safe_peak = 10.0 ** (float(safe_peak_dbfs) / 20.0)
    clipping_prevented = bool(requested_peak > safe_peak)
    if clipping_prevented:
        gain_db = float(20.0 * np.log10(safe_peak / original_peak))
    else:
        gain_db = requested_gain_db
    normalized = np.asarray(working * (10.0 ** (gain_db / 20.0)), dtype=np.float32)
    normalized_peak = float(np.max(np.abs(normalized)))
    effective_lufs = float(original_lufs + gain_db)
    metadata = {
        "original_lufs": original_lufs,
        "target_lufs": float(target_lufs),
        "gain_db": gain_db,
        "original_peak_dbfs": amplitude_to_dbfs(original_peak),
        "normalized_peak_dbfs": amplitude_to_dbfs(normalized_peak),
        "clipping_prevented": clipping_prevented,
        "effective_target_lufs": effective_lufs,
        "status": "peak_limited" if clipping_prevented else "normalized",
    }
    return normalized, metadata
