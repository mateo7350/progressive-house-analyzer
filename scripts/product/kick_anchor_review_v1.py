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

PHRASE_SUBDIVISION_PULSES = 16  # 4 compases - PASO B (2026-10-21): the unit PHRASE_UNCERTAIN checks kick anchors against


def phrase_uncertain_severity(anchors: list[pa.Anchor], origin_beat: int,
                               subdivision_pulses: int = PHRASE_SUBDIVISION_PULSES) -> str:
    """PASO B (2026-10-21, user decision after a real-data validation: 71.9% of real kick anchors land exactly on
    a 4-compas subdivision from the quadrature origin, vs only 65.6% for 8 compases): classifies PHRASE_UNCERTAIN's
    severity from real kick anchors. ZERO tolerance - only an EXACT multiple of `subdivision_pulses` counts as
    aligned (the +-1 pulse near-misses seen in the real 47-track validation are NOT trusted here, pending the
    separate investigation into why they occur). Requires AT LEAST 2 agreeing anchors - a single aligned anchor is
    not enough evidence (Deepmind and the Solee "Loslassen" case both show a single anchor can be a false one: an
    ornamental/tonal hit that happens to land on-grid). Returns "informative" or "blocking" - never "aligned" or any
    status that would change evaluate_phrase_rule()'s own cue positions; this is a pure severity classifier layered
    on top of its already-computed UNCERTAIN status, exactly like needs_review() is for KICK_ANCHOR_UNCONFIRMED."""
    aligned = sum(1 for a in anchors if (a.beat - origin_beat) % subdivision_pulses == 0)
    return "informative" if aligned >= 2 else "blocking"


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


def compute_phrase_kick_support(audio_path: str, grid: list[dict], quadratures: list[dict],
                                  quadrature_1_real_cue_ms: float) -> str:
    """PASO B (2026-10-21): real kick anchors (not the inicio anchor - PHRASE_UNCERTAIN is specifically about
    whether the analyzer's own quadrature origin sits on a real musical subdivision, which the inicio anchor by
    definition cannot answer) against the quadrature origin, classified by phrase_uncertain_severity(). Returns
    "informative" or "blocking" - never touches evaluate_phrase_rule()'s own cue positions.

    `quadrature_1_real_cue_ms` MUST be the real, already shift-corrected quadrature-1 cue position (the same
    `ms` the real cue-writing pipeline would place - e.g. src.rekordbox_pqtz.snap_cues_to_downbeat()'s own
    result, or the caller's already-decided plan), NEVER raw `quadratures[0]["start_seconds"]`. 2026-10-21 bug
    (found in a same-day audit, fixed before any further use): this function used to compute its own origin via
    a raw nearest-beat lookup on quadratures[0]["start_seconds"], bypassing the shift_beats correction the real
    pipeline applies - for 12/51 real tracks that raw origin landed 1-5 pulses away from the true, validated
    downbeat the real cue sits on. The caller now supplies the corrected value directly; this function never
    re-derives it."""
    beats = np.array(sorted(b["time_ms"] for b in grid)) / 1000.0
    sr = librosa.get_samplerate(str(audio_path))
    kicks = _kick_onsets(audio_path, sr)
    y, sr2 = librosa.load(str(audio_path), sr=None, mono=True)
    corroborate = lm.make_corroborator(y, sr2, beats)
    anchors = pa.find_kick_anchors(beats, kicks, corroborate=corroborate)
    origin_beat = int(np.argmin(np.abs(beats - quadrature_1_real_cue_ms / 1000.0)))
    return phrase_uncertain_severity(anchors, origin_beat)
