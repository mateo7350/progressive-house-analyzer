"""Presentation-only export for the React validation interface."""

import json
from pathlib import Path

import numpy as np
import librosa


FRONTEND_METRICS = (
    "intensity", "bass_presence", "percussive_activity", "spectral_activity",
    "brightness", "density_proxy", "drive", "pulse_clarity",
    "rhythmic_regularity", "rhythmic_activity", "baseline_energy_score",
    "energy_v2", "energy_v2_movement", "local_energy_curve",
)

# Presentation-only frequency bands. They do not participate in analyzer metrics.
# The edges are deliberately kept in the export so they can be revised without
# changing the waveform schema or implying that they are Pioneer/rekordbox cuts.
WAVEFORM_BANDS_HZ = (20.0, 250.0, 4000.0, 20000.0)


def _waveform_peaks(audio, bucket_count=1800):
    """Return compact min/max waveform buckets without changing analysis data."""
    audio = np.asarray(audio, dtype=float)
    if audio.size == 0:
        return []
    bucket_count = min(max(1, int(bucket_count)), audio.size)
    boundaries = np.linspace(0, audio.size, bucket_count + 1, dtype=int)
    peaks = []
    for start, end in zip(boundaries[:-1], boundaries[1:]):
        bucket = audio[start:max(start + 1, end)]
        peaks.append([float(np.min(bucket)), float(np.max(bucket))])
    return peaks


def _waveform_spectral_bands(audio, sample_rate, bucket_count=1800, bands_hz=WAVEFORM_BANDS_HZ):
    """Return compact LOW/MID/HIGH power shares for presentation coloring only."""
    audio = np.asarray(audio, dtype=float)
    if audio.size == 0 or sample_rate <= 0:
        return []

    bucket_count = min(max(1, int(bucket_count)), audio.size)
    hop_length = max(1, int(np.ceil(audio.size / bucket_count)))
    n_fft = min(4096, 2 ** int(np.floor(np.log2(audio.size))))
    spectrum = np.abs(librosa.stft(audio, n_fft=n_fft, hop_length=hop_length, center=True)) ** 2
    frequencies = librosa.fft_frequencies(sr=sample_rate, n_fft=n_fft)
    nyquist = sample_rate / 2.0
    edges = np.clip(np.asarray(bands_hz, dtype=float), 0.0, nyquist)

    band_power = []
    for low, high in zip(edges[:-1], edges[1:]):
        mask = (frequencies >= low) & (frequencies < high)
        band_power.append(np.sum(spectrum[mask], axis=0) if np.any(mask) else np.zeros(spectrum.shape[1]))
    powers = np.stack(band_power, axis=1)
    totals = np.sum(powers, axis=1, keepdims=True)
    shares = np.divide(powers, totals, out=np.zeros_like(powers), where=totals > 1e-18)

    source_positions = np.linspace(0.0, 1.0, shares.shape[0])
    target_positions = (np.arange(bucket_count) + 0.5) / bucket_count
    resampled = np.column_stack([
        np.interp(target_positions, source_positions, shares[:, band]) for band in range(3)
    ])
    return np.round(resampled, 4).tolist()


def export_frontend_analysis(path, *, track_name, audio_url, audio, sample_rate, bpm, windows, track_energy_score=None, bars_per_window=8):
    """Write analyzer results in a frontend-oriented JSON representation."""
    duration = float(len(audio) / sample_rate) if sample_rate > 0 else 0.0
    serializable_windows = [
        {
            "start_time": float(window["start_time"]),
            "end_time": float(window["end_time"]),
            **{metric: float(window[metric]) for metric in FRONTEND_METRICS},
        }
        for window in windows
    ]
    payload = {
        "schema_version": 1,
        "track": {
            "name": track_name,
            "audio_url": audio_url,
            "sample_rate": int(sample_rate),
            "duration": duration,
            "bpm": float(bpm),
            "track_energy_score": float(track_energy_score) if track_energy_score is not None else None,
        },
        "analysis": {
            "bars_per_window": int(bars_per_window),
            "window_seconds": float(windows[0]["end_time"] - windows[0]["start_time"]) if windows else 0.0,
            "windows": serializable_windows,
            "waveform_peaks": _waveform_peaks(audio),
            "waveform": {
                "bands_hz": list(WAVEFORM_BANDS_HZ),
                "spectral_bands": _waveform_spectral_bands(audio, sample_rate),
            },
        },
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
