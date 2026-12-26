"""Harmonic Compatibility color (2026-10-16 user decision) - PRODUCTION calculation, replacing Rhythm/Harmonic/
Melody entirely in the 8-color memory-cue scheme. Only Voice is untouched (same frozen post_vocal_v2 rule as
before, called by the caller - this module only computes the color/arc side).

Explicitly authorized to reopen the closed harmonic-detection area (see CLAUDE.md's scoped exception, 2026-10-16):
this is an AGGREGATE "what notes sound together" summary per quadrature, never a per-instrument/role claim.

Validated via (see docs/HARMONIC_COMPAT_COLOR_V1.md... not written as a separate doc - this header + the
scripts/research_archive/sim_harmonic_compat_color_v2.py + sim_harmonic_arc_phase_v1.py design/simulation trail IS
the record, same as Ritmo/Melodia's own design phase):
  - A synthetic, ground-truth C-major melodic loop (notes+rests, known pitch classes only) correctly resolves to
    the Rojo(F/C) arc with high confidence (rescaled score 0.60, no near-tied rival arc) using this exact pipeline.
  - Re-run on 354 real quadratures (12 real "Prueba Melodia" tracks): 75% land on a confident color (up from 1.4%
    with a first, miscalibrated attempt - the two corrections below are what fixed it).
  - Arc phase: PHASE_B below (Naranja=Sol/Re, Amarillo=La/Mi, Celeste=Si/Fa#, Azul=Reb/Lab, Morado=Mib/Sib,
    Rojo=Fa/Do) was picked over the originally-proposed phase (Rojo=Do/Sol, ...) because it gives a meaningfully
    more balanced arc distribution on the real library (max single-arc share 32% vs 44%) - the user's own
    "ajusta la fase segun el balance de uso real" instruction, exercised with real data.

Pipeline per quadrature:
  1. HPSS (same STFT params as rhythm_kick_floor.py's shared decomposition: N_FFT=2048, HOP=512) -> harmonic STFT.
  2. Split into LOW_BAND_HZ (bass fundamentals) and MIDHIGH_BAND_HZ (chord/vocal harmonic content) by zeroing STFT
     bins outside each range, then ISTFT back to waveform.
  3. Per band: estimate_tuning once for the whole track, chroma_cqt(norm=None) (raw per-frame energy, NOT
     per-frame-normalized) for the whole track - a time series, not recomputed per quadrature.
  4. Per quadrature: ENERGY-WEIGHTED mean of that band's chroma frames inside [start_seconds, end_seconds) - each
     frame weighted by its own total chroma energy, so silent gaps between notes don't dilute real sounding
     moments the way an unweighted mean would (correction (a) from the diagnostic). L1-normalize the aggregate.
  5. Fit against 12 diatonic major-scale templates; RESCALE each score s'=(s-1/12)/(1/7-1/12) so 0=flat/no
     concentration, 1=all energy on exactly the 7 in-scale pitch classes (correction (b) - replaces an
     uncalibrated absolute-score floor that even a clean synthetic signal never reached).
  6. Confidence measured per ARC (max of its 2 circle-of-fifths-adjacent positions), not per individual root
     (correction (c)): a near-tie between circle-ADJACENT roots is expected (they share 6 of 7 scale notes) and
     not real ambiguity; only a near-tied NON-adjacent arc is.
  7. Combine bands: mid/high confident -> mid/high's arc wins; mid/high empty (no real energy, not just
     ambiguous) AND low confident -> low's arc wins; otherwise -> Neutral (color digit 0).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import librosa

import audio_load_v1 as audio
import rhythm_kick_floor as kf

N_FFT, HOP = 2048, 512  # same as rhythm_kick_floor.py's shared HPSS
LOW_BAND_HZ = (50.0, 200.0)
MIDHIGH_BAND_HZ = (200.0, 2000.0)
EMPTY_RMS_FLOOR = 0.002

FLOOR_SCORE = 1 / 12  # perfectly flat chroma - no tonal concentration at all
CEIL_SCORE = 1 / 7  # all energy on exactly the 7 in-scale pitch classes

NEAR_TIE_FRACTION = 0.95
MAX_NEAR_TIES_FOR_HIGH_CONFIDENCE = 1
LOW_SCORE_FLOOR = 0.05  # below this, no real tonal concentration at all - never colored
LOW_CONFIDENCE_CEIL = 0.10  # ["Tipo A" range, 2026-10-19 real-data measurement] LOW_SCORE_FLOOR <= score < this:
# real tonal signal, but weak - ARC_LOW_CONFIDENCE's own definition IS this range (review_flags.py reads the
# stored harm_review_flags, never recomputes it). 2026-10-21 user decision (PASO A): a Tipo A score must never
# produce a color - before this fix, color_for_quadrature()'s own confidence floor only checked ">= 0.05" (no
# ceiling), so every one of the 22 real Tipo A quadratures across 7 tracks came out colored AND flagged
# low-confidence at once (confirmed with real data - see point 3 investigation, 2026-10-19/21): two divergent
# paths computing "is this confident" with the same two numbers but different code, not a single source of truth.

NOTE_NAMES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
MAJOR_SCALE_INTERVALS = {0, 2, 4, 5, 7, 9, 11}

CIRCLE_OF_FIFTHS_PC_ORDER = [(0 + 7 * i) % 12 for i in range(12)]  # circle position -> pitch class (0=C)

# PHASE B (see module docstring for why): circle-of-fifths POSITION pairs per arc, color digit 1-6 matching
# HARMONIC_COMPAT_STATE_COLOR_BY_BITS in src/rekordbox_memorycue_colors.py (100=Rojo, 200=Naranja, ..., 600=Morado).
ARC_POSITIONS = [(1, 2), (3, 4), (5, 6), (7, 8), (9, 10), (11, 0)]
ARC_COLOR_DIGIT = {0: "2", 1: "3", 2: "4", 3: "5", 4: "6", 5: "1"}  # arc index -> digit (Naranja=2,...,Rojo=1)
ARC_NAMES_ES = ["Naranja(Sol/Re)", "Amarillo(La/Mi)", "Celeste(Si/Fa#)", "Azul(Reb/Lab)", "Morado(Mib/Sib)", "Rojo(Fa/Do)"]
NEUTRAL_DIGIT = "0"


def _diatonic_templates() -> np.ndarray:
    t = np.zeros((12, 12))
    for root in range(12):
        for pc in range(12):
            if (pc - root) % 12 in MAJOR_SCALE_INTERVALS:
                t[root, pc] = 1.0 / 7.0
    return t


_TEMPLATES = _diatonic_templates()


def _rescale(score: float) -> float:
    return (score - FLOOR_SCORE) / (CEIL_SCORE - FLOOR_SCORE)


def _band_filtered_waveform(harm_stft: np.ndarray, sr: float, lo_hz: float, hi_hz: float) -> np.ndarray:
    freqs = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)
    mask = (freqs >= lo_hz) & (freqs < hi_hz)
    return librosa.istft(harm_stft * mask[:, None], hop_length=HOP)


@dataclass
class ArcFit:
    best_arc: int | None
    best_score: float
    near_ties: int
    confident: bool
    best_root: int | None
    arc_scores: list[float] = field(default_factory=list)


def confidence_tier(near_ties: int, best_score: float) -> str:
    """THE single classification both the real color decision (_fit_arcs below) and any flag/report code must
    call - never re-copy LOW_SCORE_FLOOR/LOW_CONFIDENCE_CEIL elsewhere. Returns "confident" (colors the
    quadrature), "low" (Tipo A: real but weak tonal concentration - 2026-10-21 decision: forced to Neutral, same
    as "none"), or "none" (no usable concentration or too many near-tied arcs)."""
    if near_ties > MAX_NEAR_TIES_FOR_HIGH_CONFIDENCE or best_score < LOW_SCORE_FLOOR:
        return "none"
    if best_score < LOW_CONFIDENCE_CEIL:
        return "low"
    return "confident"


def _fit_arcs(root_scores_rescaled: np.ndarray) -> ArcFit:
    arc_scores = np.array([
        max(root_scores_rescaled[CIRCLE_OF_FIFTHS_PC_ORDER[a]], root_scores_rescaled[CIRCLE_OF_FIFTHS_PC_ORDER[b]])
        for a, b in ARC_POSITIONS
    ])
    best_arc = int(np.argmax(arc_scores))
    best_score = float(arc_scores[best_arc])
    if best_score <= 0:
        return ArcFit(None, best_score, 6, False, None, [round(float(s), 4) for s in arc_scores])
    near_ties = int(np.sum(arc_scores >= best_score * NEAR_TIE_FRACTION))
    confident = confidence_tier(near_ties, best_score) == "confident"
    return ArcFit(best_arc, best_score, near_ties, confident, None, [round(float(s), 4) for s in arc_scores])


def _band_fit(mean_chroma_energy_weighted: np.ndarray) -> ArcFit:
    total = mean_chroma_energy_weighted.sum()
    if total <= 1e-9:
        root_scores = np.zeros(12)
    else:
        root_scores = _TEMPLATES @ (mean_chroma_energy_weighted / total)
    rescaled = np.array([_rescale(s) for s in root_scores])
    fit = _fit_arcs(rescaled)
    fit.best_root = int(np.argmax(root_scores)) if total > 1e-9 else None
    return fit


@dataclass
class HarmonicColorTrack:
    """Everything needed to assign a color digit to any quadrature of this track, computed once per track (the
    expensive HPSS/chroma extraction happens here; per-quadrature aggregation below is cheap)."""
    sr: int
    band_chroma: dict  # band_name -> {"chroma": (12,n), "frame_times": (n,), "frame_energy": (n,)}


def analyze_track(audio_path: str) -> HarmonicColorTrack:
    y, sr = audio.load(audio_path)
    stft = librosa.stft(y, n_fft=N_FFT, hop_length=HOP)
    # only the rows the bands below read are separated (same values as separating everything, a fraction of the time)
    wanted, needed = kf.rows_to_separate(librosa.fft_frequencies(sr=sr, n_fft=N_FFT), max(LOW_BAND_HZ[1], MIDHIGH_BAND_HZ[1]))
    low_harm, _perc = librosa.decompose.hpss(stft[:needed])
    harm = np.zeros_like(stft)
    harm[:wanted] = low_harm[:wanted]
    band_chroma = {}
    for band_name, (lo, hi) in (("low", LOW_BAND_HZ), ("midhigh", MIDHIGH_BAND_HZ)):
        y_band = _band_filtered_waveform(harm, sr, lo, hi)
        tuning = float(librosa.estimate_tuning(y=y_band, sr=sr))
        chroma = librosa.feature.chroma_cqt(y=y_band, sr=sr, hop_length=HOP, tuning=tuning, norm=None)
        frame_times = librosa.frames_to_time(np.arange(chroma.shape[1]), sr=sr, hop_length=HOP)
        band_chroma[band_name] = {"chroma": chroma, "frame_times": frame_times, "frame_energy": chroma.sum(axis=0), "tuning": tuning}
    return HarmonicColorTrack(sr=sr, band_chroma=band_chroma)


@dataclass
class QuadratureColorResult:
    color_digit: str  # '0'=Neutral, '1'-'6'=arc (matches HARMONIC_COMPAT_STATE_COLOR_BY_BITS)
    arc_name: str | None
    reason: str  # "midhigh_confident" | "midhigh_empty_low_confident" | "neutral_ambiguous_or_contradicting"
    midhigh_fit: ArcFit
    low_fit: ArcFit
    midhigh_empty: bool
    low_empty: bool


def weighted_chroma_vector(track: HarmonicColorTrack, band_name: str, start_seconds: float, end_seconds: float) -> tuple[np.ndarray, float]:
    """The same energy-weighted mean chroma + its weight_sum color_for_quadrature fits per band - factored out so
    other callers (e.g. the loop-repetition grouping that combines several quadratures' RAW vectors before
    re-fitting, 2026-10-17) reuse the exact aggregation instead of re-deriving it. Returns (mean_chroma, weight_sum);
    weight_sum <= 1e-9 means no real energy in this band/window (mean_chroma is then all-zero)."""
    br = track.band_chroma[band_name]
    idx = (br["frame_times"] >= start_seconds) & (br["frame_times"] < end_seconds)
    if not np.any(idx):
        return np.zeros(12), 0.0
    weights = br["frame_energy"][idx]
    weight_sum = float(weights.sum())
    if weight_sum <= 1e-9:
        return np.zeros(12), weight_sum
    mean_chroma = (br["chroma"][:, idx] * weights).sum(axis=1) / weight_sum
    return mean_chroma, weight_sum


def decide_color(mid: ArcFit, low: ArcFit, midhigh_empty: bool) -> tuple[str, str | None, str]:
    """THE single place that turns two band fits into a color decision - color_for_quadrature() below calls this,
    and so must any other caller (validation/diagnostic scripts included, 2026-10-21 audit: this used to be
    duplicated inline in at least one apply script after a copy-paste of this same if/elif/else). Returns
    (color_digit, arc_name, reason)."""
    if mid.confident:
        arc, reason = mid.best_arc, "midhigh_confident"
    elif midhigh_empty and low.confident:
        arc, reason = low.best_arc, "midhigh_empty_low_confident"
    else:
        arc, reason = None, "neutral_ambiguous_or_contradicting"
    digit = NEUTRAL_DIGIT if arc is None else ARC_COLOR_DIGIT[arc]
    arc_name = None if arc is None else ARC_NAMES_ES[arc]
    return digit, arc_name, reason


def color_for_quadrature(track: HarmonicColorTrack, start_seconds: float, end_seconds: float) -> QuadratureColorResult:
    fits = {}
    empties = {}
    for band_name in ("low", "midhigh"):
        mean_chroma, weight_sum = weighted_chroma_vector(track, band_name, start_seconds, end_seconds)
        empties[band_name] = bool(weight_sum <= 1e-9)
        fits[band_name] = _band_fit(mean_chroma)

    mid, low = fits["midhigh"], fits["low"]
    digit, arc_name, reason = decide_color(mid, low, empties["midhigh"])
    return QuadratureColorResult(digit, arc_name, reason, mid, low, empties["midhigh"], empties["low"])
