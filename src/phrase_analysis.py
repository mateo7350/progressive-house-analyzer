"""Beat, bar, and eight-bar phrase utilities for diagnostic analysis."""

from __future__ import annotations

import librosa
import numpy as np


BEATS_PER_BAR = 4
BARS_PER_PHRASE = 8
BEATS_PER_PHRASE = BEATS_PER_BAR * BARS_PER_PHRASE


def _robust_unit(values):
    values = np.asarray(values, dtype=float)
    if not values.size:
        return values
    low, high = np.percentile(values, [10, 90])
    if high - low <= 1e-12:
        return np.zeros_like(values)
    return np.clip((values - low) / (high - low), 0.0, 1.0)


def infer_downbeat_phase(beat_frames, onset_envelope, bass_curve, spectral_flux):
    """Choose one of four bar phases from beat-synchronous accent evidence.

    This is a transparent heuristic, not a trained downbeat detector. It tests
    which beat position most consistently has stronger onset, low-end, and
    novelty evidence than the other three positions.
    """
    beat_frames = np.asarray(beat_frames, dtype=int)
    if beat_frames.size < 8:
        return 0, 0.0, [0.0] * BEATS_PER_BAR
    max_frame = min(len(onset_envelope), len(bass_curve), len(spectral_flux)) - 1
    valid_frames = np.clip(beat_frames, 0, max_frame)
    accent = (
        0.45 * _robust_unit(np.asarray(onset_envelope)[valid_frames])
        + 0.35 * _robust_unit(np.asarray(bass_curve)[valid_frames])
        + 0.20 * _robust_unit(np.asarray(spectral_flux)[valid_frames])
    )
    scores = []
    for phase in range(BEATS_PER_BAR):
        candidate_mask = np.arange(len(accent)) % BEATS_PER_BAR == phase
        candidate = accent[candidate_mask]
        others = accent[~candidate_mask]
        score = float(np.mean(candidate) - np.mean(others)) if candidate.size and others.size else 0.0
        scores.append(score)
    order = np.argsort(scores)[::-1]
    best = int(order[0])
    margin = float(scores[order[0]] - scores[order[1]])
    confidence = float(np.clip(margin / (np.std(scores) + 1e-12), 0.0, 1.0))
    return best, confidence, scores


def build_phrase_grid(beat_times, duration, downbeat_offset):
    """Build non-overlapping 4/4 bars and 32-beat phrase boundaries."""
    beat_times = np.asarray(beat_times, dtype=float)
    if beat_times.ndim != 1 or not np.all(np.isfinite(beat_times)):
        raise ValueError("beat_times must be a finite one-dimensional array")
    if beat_times.size and np.any(np.diff(beat_times) <= 0):
        raise ValueError("beat timestamps must be strictly increasing")
    if not 0 <= downbeat_offset < BEATS_PER_BAR:
        raise ValueError("downbeat_offset must be between 0 and 3")
    if duration <= 0 or not np.isfinite(duration):
        raise ValueError("duration must be positive and finite")

    anchor_index = min(int(downbeat_offset), len(beat_times))
    anchor_time = float(beat_times[anchor_index]) if anchor_index < len(beat_times) else float(duration)
    phrases = []
    if anchor_time > 1e-9:
        phrases.append({
            "phrase_index": -1,
            "start_time": 0.0,
            "end_time": anchor_time,
            "start_beat_index": 0,
            "end_beat_index": anchor_index,
            "beat_count": anchor_index,
            "start_bar": -1,
            "end_bar": -1,
            "is_complete": False,
            "partial_position": "initial",
        })

    phrase_index = 0
    start_index = anchor_index
    while start_index < len(beat_times):
        next_index = start_index + BEATS_PER_PHRASE
        complete = next_index < len(beat_times)
        end_time = float(beat_times[next_index]) if complete else float(duration)
        beat_count = min(next_index, len(beat_times)) - start_index
        phrases.append({
            "phrase_index": phrase_index,
            "start_time": float(beat_times[start_index]),
            "end_time": end_time,
            "start_beat_index": start_index,
            "end_beat_index": min(next_index, len(beat_times)),
            "beat_count": beat_count,
            "start_bar": phrase_index * BARS_PER_PHRASE,
            "end_bar": phrase_index * BARS_PER_PHRASE + int(np.ceil(beat_count / BEATS_PER_BAR)) - 1,
            "is_complete": complete,
            "partial_position": "none" if complete else "final",
        })
        if not complete:
            break
        phrase_index += 1
        start_index = next_index

    beat_rows = []
    phrase_by_index = {phrase["phrase_index"]: phrase for phrase in phrases}
    for beat_index, beat_time in enumerate(beat_times):
        relative = beat_index - anchor_index
        bar_index = int(np.floor(relative / BEATS_PER_BAR))
        beat_in_bar = int(relative % BEATS_PER_BAR) + 1
        phrase_index_for_beat = int(np.floor(bar_index / BARS_PER_PHRASE))
        phrase = phrase_by_index.get(phrase_index_for_beat)
        bar_start_index = anchor_index + bar_index * BEATS_PER_BAR
        bar_start = float(beat_times[max(0, bar_start_index)]) if len(beat_times) else 0.0
        beat_rows.append({
            "beat_index": beat_index,
            "beat_time": float(beat_time),
            "beat_in_bar": beat_in_bar,
            "bar_index": bar_index,
            "bar_start": bar_start,
            "phrase_8bar_index": phrase_index_for_beat,
            "phrase_start": phrase["start_time"] if phrase else None,
            "phrase_end": phrase["end_time"] if phrase else None,
        })
    return beat_rows, phrases


def detect_musical_grid(audio, sample_rate, onset_envelope, bass_curve, spectral_flux, hop_length=512):
    tempo, beat_frames = librosa.beat.beat_track(
        y=audio, sr=sample_rate, hop_length=hop_length, onset_envelope=onset_envelope
    )
    bpm = float(np.asarray(tempo).reshape(-1)[0])
    beat_frames = np.asarray(beat_frames, dtype=int)
    beat_times = librosa.frames_to_time(beat_frames, sr=sample_rate, hop_length=hop_length)
    phase, confidence, phase_scores = infer_downbeat_phase(
        beat_frames, onset_envelope, bass_curve, spectral_flux
    )
    beat_rows, phrases = build_phrase_grid(beat_times, len(audio) / sample_rate, phase)
    return {
        "bpm": bpm,
        "beat_frames": beat_frames,
        "beat_times": beat_times,
        "downbeat_offset": phase,
        "downbeat_confidence": confidence,
        "downbeat_phase_scores": phase_scores,
        "beat_rows": beat_rows,
        "phrases": phrases,
    }
