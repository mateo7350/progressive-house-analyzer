"""Kick-vs-grid offset review (2026-10-28). Replaces LARGE_OFFSET's old definition (analyzer-window time vs the
grid, i.e. the analyzer's own reference clock) with a measurement against the REAL audio: the median SIGNED
distance (ms) between detected kick onsets, during REGULAR (non-fill) groove runs only, and the nearest
Rekordbox grid beat. Never touches cue positions - this is an additional, read-only Review doubt, same pattern
as harm_review_flags/melody_flags (precomputed offline, attached to the plan, review_flags.py only reads it).

Calibration: the kick-onset detector has its own small systematic bias (it tends to mark a hit a few ms after
it truly starts). Measured once, pooled over 86,127 regular-run kick onsets across the real 217-track library
(2026-10-28): +6.7ms. Subtracted before the threshold is ever applied, so the flag measures grid misalignment,
never detector lag. Re-measure (scripts/research_archive or a successor script) rather than hand-tuning this
number if the detector itself ever changes.

Threshold: 50ms (same magnitude LARGE_OFFSET always used).

Dispersion ("constant" vs "tempo doesn't follow the audio"): MAD (median absolute deviation) of the per-kick
offsets within one track. Across the whole real library this never exceeds ~5ms (every real track measured has
a rock-steady grid) - DISPERSION_MS=15 (3x the observed real max) is the cut chosen for lack of ANY real
drifting example to calibrate against. This specific number is new, NOT independently validated against a real
drifting case - if one ever surfaces, re-measure against it before trusting this cut, per the project's own
rule against inventing thresholds without real-data validation.
"""
import statistics

DETECTOR_BIAS_MS = 6.7
THRESHOLD_MS = 50.0
DISPERSION_MS = 15.0


def review(offsets_ms: list[float]) -> dict:
    """``offsets_ms``: signed kick-minus-nearest-beat distances (ms) from regular, non-fill groove runs only.
    Always returns a dict - {"unmeasurable": True} when there is no real kick evidence (too few/no regular runs;
    the caller shows a separate, non-blocking preview note instead of a Review flag - see review_flags.py)."""
    if not offsets_ms:
        return {"unmeasurable": True}
    median = statistics.median(offsets_ms)
    calibrated = median - DETECTOR_BIAS_MS
    mad = statistics.median([abs(o - median) for o in offsets_ms])
    drifting = mad >= DISPERSION_MS
    flagged = abs(calibrated) > THRESHOLD_MS
    out = {"unmeasurable": False, "calibrated_ms": round(calibrated, 1), "mad_ms": round(mad, 1),
           "n": len(offsets_ms), "flagged": flagged, "drifting": drifting}
    if flagged:
        out["message"] = _message(calibrated, drifting)
    return out


def _message(calibrated_ms: float, drifting: bool) -> str:
    if drifting:
        return ("El tempo de la grilla no sigue al audio: la distancia entre los golpes de kick y la grilla "
                "cambia a lo largo del tema.")
    ms = abs(calibrated_ms)
    side, direction = ("después", "atrás") if calibrated_ms < 0 else ("antes", "adelante")
    return (f"La grilla de Rekordbox marca el compás {ms:.0f} ms {side} del golpe real: corregila en Rekordbox "
            f"moviéndola hacia {direction} esa cantidad.")
