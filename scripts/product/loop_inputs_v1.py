"""loop_inputs_v1 (2026-12-22): step 0 of "playlists de loops por color" - READ-ONLY inputs.

For every quadrature of a track it answers, from the cached chroma (never the audio, never a stored plan's
fingerprint): what colour it has, and when it is green (Neutro) or voice, WHY and what the harmony under it looks
like. Nothing here decides which playlist a track belongs to (that is the later rule) and nothing writes anywhere.

The colour decision itself is hc.decide_color / hc.confidence_tier - the ONE place that decides it; this module only
reads the same two band fits and explains the result. A row's stored colour is compared with the recomputed one so a
disagreement (a plan older than the cache, a human voice answer) shows up instead of being trusted silently.

Causes of a green quadrature (decisive band = midhigh, or low when midhigh has no energy):
  sin_armonia      the decisive band has no real tonal concentration (score under hc.LOW_SCORE_FLOOR) or no energy
  confianza_baja   real but weak concentration (hc "low" tier); doubt = [the most probable arc]
  empate           near-tied arcs (more than hc.MAX_NEAR_TIES_FOR_HIGH_CONFIDENCE); doubt = every tied arc
Arc numbers are hc's arc indexes 0..5 around the circle of fifths (ring_dist is the circular distance on them).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harmonic_compat_color_v1 as hc  # noqa: E402

DIGIT_TO_ARC = {digit: arc for arc, digit in hc.ARC_COLOR_DIGIT.items()}

SIN_ARMONIA, CONFIANZA_BAJA, EMPATE = "sin_armonia", "confianza_baja", "empate"


def ring_dist(a: int, b: int) -> int:
    d = abs(a - b) % 6
    return min(d, 6 - d)


def tied_arcs(fit: hc.ArcFit) -> list[int]:
    if fit.best_arc is None or fit.best_score <= 0:
        return []
    return [i for i, s in enumerate(fit.arc_scores) if s >= fit.best_score * hc.NEAR_TIE_FRACTION]


def explain_fit(fit: hc.ArcFit, empty: bool) -> dict:
    """Why the decisive band did (not) give a colour. Pure: only the fit and whether the band had energy."""
    tier = "none" if empty else hc.confidence_tier(fit.near_ties, fit.best_score)
    if empty or fit.best_arc is None or fit.best_score < hc.LOW_SCORE_FLOOR:
        cause, doubt = SIN_ARMONIA, []
    elif tier == "low":
        cause, doubt = CONFIANZA_BAJA, [fit.best_arc]
    elif tier == "none":
        cause, doubt = EMPATE, tied_arcs(fit)
    else:
        cause, doubt = None, [fit.best_arc]
    tie_far = any(ring_dist(a, b) >= 2 for a in doubt for b in doubt) if cause == EMPATE else False
    return {"tier": tier, "cause": cause, "doubt_arcs": doubt, "tie_far": tie_far,
            "best_arc": fit.best_arc, "best_score": round(float(fit.best_score), 4)}


def quadrature_inputs(track, quadrature: int, start: float, end: float, is_voice: bool) -> dict:
    """The per-quadrature record. kind: color | green | voice. For voice, `under` is what the full mix says below it."""
    mid_c, mid_w = hc.weighted_chroma_vector(track, "midhigh", start, end)
    low_c, low_w = hc.weighted_chroma_vector(track, "low", start, end)
    mid, low = hc._band_fit(mid_c), hc._band_fit(low_c)
    mid_empty = mid_w <= 1e-9
    digit, _name, reason = hc.decide_color(mid, low, mid_empty)
    arc = DIGIT_TO_ARC.get(digit)
    seconds = max(end - start, 1e-9)
    decisive_is_low = mid_empty
    why = explain_fit(low if decisive_is_low else mid, low_w <= 1e-9 if decisive_is_low else mid_empty)
    record = {"quadrature": quadrature, "start_seconds": start, "end_seconds": end,
              "digit": digit, "arc": arc, "reason": reason,
              "energy": {"midhigh_per_s": round(mid_w / seconds, 4), "low_per_s": round(low_w / seconds, 4),
                         "midhigh_score": round(float(mid.best_score), 4), "low_score": round(float(low.best_score), 4)},
              "decisive_band": "low" if decisive_is_low else "midhigh"}
    if arc is not None:
        record["kind"] = "voice" if is_voice else "color"
        record["reliable"] = True
        if is_voice:
            record["under_arc"] = arc
        return record
    record["kind"] = "voice" if is_voice else "green"
    record["reliable"] = False
    record.update({"cause": why["cause"], "doubt_arcs": why["doubt_arcs"], "tie_far": why["tie_far"], "tier": why["tier"]})
    if why["cause"] in (CONFIANZA_BAJA, EMPATE):
        # what the halves-of-the-quadrature rule needs (loop_halves_v1, prepared and not applied): the six arc fits of the
        # decisive band for the whole window and for each half, plus the system's own two thresholds
        band = "low" if decisive_is_low else "midhigh"
        mid_t = (start + end) / 2.0

        def scores(a: float, b: float) -> list[float]:
            chroma, _w = hc.weighted_chroma_vector(track, band, a, b)
            return [round(float(x), 4) for x in hc._band_fit(chroma).arc_scores]
        record["arc_scores"] = [round(float(x), 4) for x in (low if decisive_is_low else mid).arc_scores]
        record["half_scores"] = [scores(start, mid_t), scores(mid_t, end)]
        record["half_start_seconds"] = round(mid_t, 3)
        record["thresholds"] = {"tie_fraction": hc.NEAR_TIE_FRACTION, "confidence": hc.LOW_CONFIDENCE_CEIL}
    if is_voice:
        record["under_arc"] = None
    return record
