"""Stable audio-derived low-frequency beat clock (Anchor V1)."""
from __future__ import annotations

import librosa
import numpy as np


CLOCK_SAMPLE_RATE = 44100
CLOCK_HOP_LENGTH = 128
CLOCK_N_FFT = 2048
LOW_FREQUENCY_RANGE_HZ = (30.0, 180.0)
SEARCH_WIDTH_BPM = 6.0
COARSE_BPM_STEP = 0.01
COARSE_PHASE_STEP_SECONDS = 0.005
REFINE_BPM_RADIUS = 0.02
REFINE_BPM_STEP = 0.0005
REFINE_PHASE_RADIUS_SECONDS = 0.008
REFINE_PHASE_STEP_SECONDS = 0.00025
BLOCK_SECONDS = 30.0
TRIM_FRACTION = 0.10


def _normalize(envelope):
    low, high = np.percentile(envelope, [10, 99])
    return np.clip((envelope - low) / max(high - low, np.finfo(float).eps), 0, 1)


def _score(times, frame_times, envelope):
    values = np.interp(times, frame_times, envelope)
    block_ids = np.floor(times / BLOCK_SECONDS).astype(int)
    block_means = np.sort(
        np.array([np.mean(values[block_ids == block_id]) for block_id in np.unique(block_ids)])
    )
    trim_count = int(np.floor(len(block_means) * TRIM_FRACTION))
    selected = block_means[trim_count : len(block_means) - trim_count] if trim_count else block_means
    return float(np.mean(selected))


def _search(bpms, phase_factory, duration, frame_times, envelope):
    best = None
    for bpm in bpms:
        local = None
        for phase in phase_factory(float(bpm)):
            period = 60 / bpm
            score = _score(
                np.arange(float(phase) % period, duration, period), frame_times, envelope
            )
            candidate = (score, float(phase))
            if local is None or candidate[0] > local[0]:
                local = candidate
        row = {"bpm": float(bpm), "phase": local[1], "score": local[0]}
        if best is None or row["score"] > best["score"]:
            best = row
    return best


def build_frozen_lf_lattice(audio, sample_rate):
    """Return the frozen LF global lattice without reference-derived inputs."""
    signal = np.asarray(audio, dtype=np.float32)
    if signal.ndim == 2:
        signal = np.mean(signal, axis=1)
    if sample_rate != CLOCK_SAMPLE_RATE:
        signal = librosa.resample(
            signal, orig_sr=sample_rate, target_sr=CLOCK_SAMPLE_RATE
        )
    duration = len(signal) / CLOCK_SAMPLE_RATE
    prior = float(
        np.asarray(librosa.beat.beat_track(y=signal, sr=CLOCK_SAMPLE_RATE)[0]).reshape(-1)[0]
    )
    low_bpm = prior - SEARCH_WIDTH_BPM / 2
    high_bpm = prior + SEARCH_WIDTH_BPM / 2
    magnitude = np.abs(
        librosa.stft(
            signal,
            n_fft=CLOCK_N_FFT,
            hop_length=CLOCK_HOP_LENGTH,
            center=True,
        )
    )
    frequencies = librosa.fft_frequencies(
        sr=CLOCK_SAMPLE_RATE, n_fft=CLOCK_N_FFT
    )
    log_magnitude = np.log1p(magnitude)
    flux = np.maximum(
        np.diff(log_magnitude, axis=1, prepend=log_magnitude[:, :1]), 0
    )
    low_mask = (
        (frequencies >= LOW_FREQUENCY_RANGE_HZ[0])
        & (frequencies <= LOW_FREQUENCY_RANGE_HZ[1])
    )
    envelope = _normalize(np.mean(flux[low_mask], axis=0))
    frame_times = librosa.frames_to_time(
        np.arange(len(envelope)),
        sr=CLOCK_SAMPLE_RATE,
        hop_length=CLOCK_HOP_LENGTH,
    )
    coarse = _search(
        np.arange(low_bpm, high_bpm + COARSE_BPM_STEP / 2, COARSE_BPM_STEP),
        lambda bpm: np.arange(0, 60 / bpm, COARSE_PHASE_STEP_SECONDS),
        duration,
        frame_times,
        envelope,
    )
    refined = _search(
        np.arange(
            coarse["bpm"] - REFINE_BPM_RADIUS,
            coarse["bpm"] + REFINE_BPM_RADIUS + REFINE_BPM_STEP / 2,
            REFINE_BPM_STEP,
        ),
        lambda bpm: np.mod(
            np.arange(
                coarse["phase"] - REFINE_PHASE_RADIUS_SECONDS,
                coarse["phase"] + REFINE_PHASE_RADIUS_SECONDS + REFINE_PHASE_STEP_SECONDS / 2,
                REFINE_PHASE_STEP_SECONDS,
            ),
            60 / bpm,
        ),
        duration,
        frame_times,
        envelope,
    )
    bpm = float(refined["bpm"])
    period = 60 / bpm
    anchor = float(refined["phase"] % period)
    beat_times = np.arange(anchor, duration, period)
    return {
        "bpm": bpm,
        "period_seconds": period,
        "anchor_seconds": anchor,
        "beat_times": beat_times,
        "beat_count": int(len(beat_times)),
        "anchor_method": "lf_clock_v1",
    }
