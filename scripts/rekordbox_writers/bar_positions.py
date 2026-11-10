"""Bar/pulse positions on a Rekordbox PQTZ grid (pure, no I/O) and the exact meaning of "phase".

The user judges by pulses, not by times (the BPM varies), so every cue is
described as "Compás N · pulso M":

* N = bar number counted from the FIRST beat of the Rekordbox grid whose
  beat_in_bar == 1 (that beat starts bar 1). Beats before it belong to bar 0.
* M = beat_in_bar of the PQTZ beat the cue sits on (1..4).

PHASE (one sentence): "phase k (0..3) means the real bar starts on the pulses
whose Rekordbox beat_in_bar == k + 1; every cue is moved to the nearest such
pulse", so after applying phase k every cue reads "pulso k + 1".
"""
from __future__ import annotations

import bisect


def phase_bar_pulse(phase: int) -> int:
    """beat_in_bar every cue ends on under ``phase`` (0..3)."""
    return ((phase % 4) + 4) % 4 + 1


def phase_sentence(phase: int) -> str:
    return f"El compás real empieza en el pulso {phase_bar_pulse(phase)} de la grilla de Rekordbox."


class Locator:
    """Maps a time to (bar, pulse) on a PQTZ grid."""

    def __init__(self, grid: list[dict]):
        beats = sorted(({"bib": int(b["beat_in_bar"]), "ms": int(b["time_ms"])} for b in grid or []), key=lambda b: b["ms"])
        self.times = [b["ms"] for b in beats]
        self.bib = [b["bib"] for b in beats]
        self.bar: list[int] = []
        n = 0
        for b in self.bib:
            n += b == 1
            self.bar.append(n)

    def nearest_index(self, ms: float) -> int | None:
        if not self.times:
            return None
        j = bisect.bisect_left(self.times, ms)
        cand = [k for k in (j - 1, j) if 0 <= k < len(self.times)]
        return min(cand, key=lambda k: (abs(self.times[k] - ms), k))

    def nearest_downbeat_index(self, ms: float) -> int | None:
        """Nearest-in-time index among ONLY the beats with beat_in_bar == 1 - unlike nearest_index(), which
        picks the closest beat of any phase and can land 1-3 pulses off a true downbeat. Any caller deriving an
        absolute bar-1 origin (e.g. track_plan_v1.resolve_cue_positions()) must use this, not nearest_index()."""
        downs = [i for i, b in enumerate(self.bib) if b == 1]
        if not downs:
            return None
        down_times = [self.times[i] for i in downs]
        j = bisect.bisect_left(down_times, ms)
        cand = [k for k in (j - 1, j) if 0 <= k < len(downs)]
        k = min(cand, key=lambda q: (abs(down_times[q] - ms), q))
        return downs[k]

    def locate(self, ms: float | None) -> dict | None:
        if ms is None:
            return None
        k = self.nearest_index(ms)
        if k is None:
            return None
        return {"beat_index": k, "bar": self.bar[k], "pulse": self.bib[k], "grid_ms": self.times[k], "offset_ms": round(ms - self.times[k], 1)}


def bar_pulse_label(bar: int | None, pulse: int | None) -> str:
    if bar is None or pulse is None:
        return "—"
    return f"Compás {bar} · pulso {pulse}" if bar >= 1 else f"Antes del compás 1 · pulso {pulse}"
