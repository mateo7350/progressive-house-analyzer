"""Surfaces the ALREADY-VALIDATED kick-anchor phase result (phase_anchors_v1 + local_marker_v1, 2026-10-18/19) as
a review flag: a track segment left "extrapolado" from a SINGLE kick anchor (not the inicio anchor, which has its
own first-audible-sound validation) has no second, independent confirmation - the Deepmind case showed this can
be wrong (P2d and the margin metric both failed to catch it; see docs/KICK_ANCHOR_SPECTRAL_P2D_2026-10-19.md).

This module only READS the result of find_kick_anchors()/resolve_phase() and reports which quadratures fall in
such a segment, with the real kick-return timestamp that produced it - it never changes which anchors are found,
never changes resolve_phase()'s own decision logic, and never touches color or cues. Pure read-only reporting.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import librosa

import local_marker_v1 as lm
import phase_anchors_v1 as pa
import rhythm_kick_floor as kf

def _inicio_anchor(beats: np.ndarray, grid: list[dict], first_audible_ms: float | None) -> pa.Anchor | None:
    """Thin alias (2026-10-28): the real logic moved to phase_anchors_v1.inicio_anchor() so track_plan_v1.py
    (no librosa dependency) can reuse it without importing this module's librosa/rhythm_kick_floor imports."""
    return pa.inicio_anchor(beats, grid, first_audible_ms)


def _kick_onsets(audio_path: str, sr: int) -> np.ndarray:
    power, freqs, t = kf._percussive_spectrum(audio_path)
    sel = freqs < kf.KICK_BAND_HZ
    band_energy = power[sel].sum(axis=0)
    onset_frames = librosa.onset.onset_detect(onset_envelope=band_energy, sr=sr, hop_length=kf.HOP, units="frames")
    return t[onset_frames]


def _source_anchor_for_beat(anchors: list[pa.Anchor], cue_beat: int) -> pa.Anchor | None:
    """The anchor a given beat's phase is extrapolated from - same rule pa.needs_review() uses internally
    (the last anchor at or before cue_beat, or the first one if cue_beat precedes every anchor)."""
    a = sorted(anchors, key=lambda x: x.beat)
    if not a:
        return None
    before = [x for x in a if x.beat <= cue_beat]
    return before[-1] if before else a[0]


@dataclass
class KickAnchorWindow:
    start_seconds: float
    end_seconds: float
    quadratures: list[int]
    kick_return_seconds: float


def compute_kick_anchor_unconfirmed(audio_path: str, grid: list[dict], quadratures: list[dict],
                                     first_audible_ms: float | None) -> list[KickAnchorWindow]:
    """Runs the validated find_kick_anchors()/resolve_phase()/needs_review() pipeline for one track and returns
    the quadrature windows pa.needs_review() flags: a KICK anchor with anchor_support()==1 (not backed by any
    other agreeing anchor, inicio included) - never a tail covered by >=2 agreeing anchors, never the inicio
    anchor itself. needs_review() never changes any phase; this only reports its verdict per quadrature."""
    beats = np.array(sorted(b["time_ms"] for b in grid)) / 1000.0
    sr = librosa.get_samplerate(str(audio_path))
    kicks = _kick_onsets(audio_path, sr)
    y, sr2 = librosa.load(str(audio_path), sr=None, mono=True)
    corroborate = lm.make_corroborator(y, sr2, beats)
    kick_anchors = pa.find_kick_anchors(beats, kicks, corroborate=corroborate)
    inicio = _inicio_anchor(beats, grid, first_audible_ms)
    anchors = ([inicio] if inicio is not None else []) + kick_anchors
    if not anchors:
        return []
    segs = pa.resolve_phase(anchors, len(beats))

    flagged_by_anchor_beat: dict[int, list[dict]] = {}
    for q in quadratures:
        beat_idx = int(np.argmin(np.abs(beats - float(q["start_seconds"]))))
        if not pa.needs_review(anchors, segs, beat_idx):
            continue
        src = _source_anchor_for_beat(anchors, beat_idx)
        flagged_by_anchor_beat.setdefault(src.beat, []).append(q)

    windows = []
    for anchor_beat, qs in flagged_by_anchor_beat.items():
        kick_return = float(beats[anchor_beat])
        # start/end_seconds IS the clickable point the UI seeks to (review_flags._mm_ss / the frontend's seek-to-
        # flag-time both read a window's own start_seconds) - it must be the exact kick return, not the
        # quadrature range, which only the "quadratures" list documents for highlighting.
        windows.append(KickAnchorWindow(
            start_seconds=kick_return, end_seconds=kick_return + 2.0,
            quadratures=[q["quadrature"] for q in qs], kick_return_seconds=kick_return,
        ))
    return windows
