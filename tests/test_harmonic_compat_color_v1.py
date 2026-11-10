"""PASO A (2026-10-21): verifica que confidence_tier() es la UNICA clasificacion que decide color-vs-Neutro en
harmonic_compat_color_v1.py, y que un puntaje "Tipo A" (0.05 <= score < 0.10) sale SIEMPRE en Neutro a traves del
camino real (color_for_quadrature), no solo en la funcion de clasificacion aislada - esta es la prueba de
mutacion que pidio el usuario: forzar un puntaje Tipo A en el camino de salida y confirmar que la cuadratura
sale en Neutro."""
from __future__ import annotations  # noqa: E402 - 2026-11-10 (E15): defers the `-> hc.HarmonicColorTrack`
# annotation below so it doesn't crash at def-time when hc failed to import (.venv-rekordbox-audit).

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

try:
    import harmonic_compat_color_v1 as hc  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)


def _track_from_chroma(chroma: np.ndarray, band: str) -> hc.HarmonicColorTrack:
    """A minimal HarmonicColorTrack with all its energy in one band's single pitch-class vector, so
    color_for_quadrature() runs the real pipeline (weighted_chroma_vector -> _band_fit -> confidence_tier) end to
    end on a score the test controls, instead of calling confidence_tier() in isolation."""
    frame_times = np.array([0.0, 1.0])
    other = "low" if band == "midhigh" else "midhigh"
    band_chroma = {
        band: {"chroma": np.tile(chroma[:, None], (1, 2)), "frame_times": frame_times, "frame_energy": np.array([1.0, 1.0])},
        other: {"chroma": np.zeros((12, 2)), "frame_times": frame_times, "frame_energy": np.array([0.0, 0.0])},
    }
    return hc.HarmonicColorTrack(sr=22050, band_chroma=band_chroma)


def _chroma_for_target_score(target: float) -> np.ndarray:
    """Binary-searches how much of a 12-bin chroma vector's energy sits on a single pitch class (root 0) so that
    _band_fit() on it reproduces `target` as its rescaled best_score - exercises the real template-fit math
    instead of inverting _rescale() by hand."""
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        chroma = np.full(12, (1 - mid) / 11)
        chroma[0] = mid
        if hc._band_fit(chroma).best_score < target:
            lo = mid
        else:
            hi = mid
    chroma = np.full(12, (1 - hi) / 11)
    chroma[0] = hi
    return chroma


def test_confidence_tier_edges_match_the_original_two_code_paths():
    # LOW_SCORE_FLOOR=0.05 inclusive (the real decision's old ">=" floor), LOW_CONFIDENCE_CEIL=0.10 exclusive
    # (the flag script's old "< LOW_CONFIDENCE_CEIL") - both edges verified explicitly, not assumed.
    assert hc.confidence_tier(1, 0.049999) == "none"
    assert hc.confidence_tier(1, 0.05) == "low"
    assert hc.confidence_tier(1, 0.099) == "low"
    assert hc.confidence_tier(1, 0.0999999) == "low"
    assert hc.confidence_tier(1, 0.10) == "confident"
    assert hc.confidence_tier(1, 0.5) == "confident"
    assert hc.confidence_tier(2, 0.5) == "none"  # too many near-tied arcs, regardless of score


def test_mutation_tipo_a_score_through_color_for_quadrature_forces_neutral():
    """The real mutation test: force a Tipo A best_score (0.099, taken from the real q1 of track 296198380,
    the Morado/600 case from the point-3 investigation) through the production color_for_quadrature() path
    end-to-end. Before PASO A this exact score produced color_digit="6" (Morado); it must now come out "0"."""
    chroma = _chroma_for_target_score(0.099)
    track = _track_from_chroma(chroma, "midhigh")
    result = hc.color_for_quadrature(track, 0.0, 2.0)
    assert hc.LOW_SCORE_FLOOR <= result.midhigh_fit.best_score < hc.LOW_CONFIDENCE_CEIL, result.midhigh_fit.best_score
    assert result.color_digit == "0", (
        f"Tipo A score {result.midhigh_fit.best_score} produced color_digit={result.color_digit} instead of Neutral - "
        "the unification is broken: color_for_quadrature is not using confidence_tier()'s Tipo A->Neutro rule."
    )


def test_no_quadrature_can_come_out_colored_with_a_tipo_a_score():
    """Sweeps the whole Tipo A range through the real _band_fit()/color_for_quadrature() path, confirming every
    score in [0.05, 0.10) is non-confident and every resulting color is Neutral - not just one hand-picked value."""
    for target in np.linspace(0.05, 0.0999, 15):
        chroma = _chroma_for_target_score(float(target))
        fit = hc._band_fit(chroma)
        if not (hc.LOW_SCORE_FLOOR <= fit.best_score < hc.LOW_CONFIDENCE_CEIL) or fit.near_ties > 1:
            continue  # binary search landed outside the Tipo A band, or hit a near-tie (covered separately above)
        assert not fit.confident
        assert hc.confidence_tier(fit.near_ties, fit.best_score) == "low"
        track = _track_from_chroma(chroma, "midhigh")
        result = hc.color_for_quadrature(track, 0.0, 2.0)
        assert result.color_digit == "0"
