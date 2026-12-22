"""loop_halves_v1 (2026-12-22): PREPARED, NOT APPLIED. Opus's proposal for judging a doubtful stretch against a loop's
family using the arc fit scores of the whole quadrature AND of each half (4 bars each). Pure; it adds NO threshold: the
tie fraction and the confidence threshold are the system's own (hc.NEAR_TIE_FRACTION = 0.95, hc.LOW_CONFIDENCE_CEIL = 0.10)
and arrive as arguments from the record that carries them (loop_inputs_v1).

For a doubtful stretch (a green with harmony, or voice whose arc underneath is not reliable) and loop X:
  fits(scores)        best score inside the family of X is within the tie fraction of the best overall AND is at least the
                      confidence threshold ("it matches the family as well as anything, and well enough to trust").
  compatible          the whole quadrature fits AND each half fits.
  incompatible        the whole quadrature matches colours OUTSIDE the family clearly better (family best < tie fraction of
                      the overall best) and that overall best is itself above the confidence threshold.
  duda                everything else: a poor fit with everything, or a half that goes elsewhere (a real mix in time).
"""
from __future__ import annotations

COMPATIBLE, DUDA, INCOMPATIBLE = "compatible", "duda", "incompatible"


def ring_dist(a: int, b: int) -> int:
    d = abs(a - b) % 6
    return min(d, 6 - d)


def family(loop: int) -> list[int]:
    return sorted({loop, (loop + 1) % 6, (loop - 1) % 6})


def family_best(scores: list[float], loop: int) -> tuple[int, float]:
    """(arc, score) of the best arc inside the family; the lowest arc index wins an exact tie (deterministic)."""
    arc = max(family(loop), key=lambda a: (scores[a], -a))
    return arc, scores[arc]


def fits(scores: list[float], loop: int, tie_fraction: float, confidence: float) -> bool:
    best = max(scores)
    _arc, fam = family_best(scores, loop)
    return best > 0 and fam >= best * tie_fraction and fam >= confidence


def classify(whole: list[float], halves: list[list[float]], loop: int, tie_fraction: float, confidence: float) -> dict:
    """-> {verdict, whole_fits, halves_fit, family_arc, why}. `halves` is the two half-quadrature score lists."""
    best = max(whole)
    arc, fam = family_best(whole, loop)
    whole_fits = fits(whole, loop, tie_fraction, confidence)
    halves_fit = [fits(h, loop, tie_fraction, confidence) for h in halves]
    if best > 0 and fam < best * tie_fraction and best >= confidence:
        verdict, why = INCOMPATIBLE, "fuera"
    elif whole_fits and all(halves_fit):
        verdict, why = COMPATIBLE, "ok"
    elif whole_fits:
        verdict, why = DUDA, "mitad"
    else:
        verdict, why = DUDA, "pobre"
    return {"verdict": verdict, "whole_fits": whole_fits, "halves_fit": halves_fit, "family_arc": arc, "why": why}
