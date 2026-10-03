"""Read-only view of every quadrature of one track on the Rekordbox grid, for Review's "Editar cuadraturas" mode.

Pure (no I/O): where each quadrature starts/ends on the PQTZ grid and which state/colour it has right now. Nothing
here decides anything: the state comes from vocal_questions.quadrature_states() (current rules + answers) and the
position follows the track's own decided cues, so a block always starts where its section's cue is.
"""
from __future__ import annotations

from bar_positions import Locator

KIND_OF_BIT = {"HVR": (None, "vocal", "rhythm"), "MVR": ("melody", "vocal", "rhythm")}


def cue_shifts(cues: list[dict], loc: Locator, overrides: dict | None = None) -> list[tuple[float, int]]:
    """(analyzer_ms, pulses the cue was moved from its nearest grid pulse) of every placed, non-pinned cue, in time
    order. A per-cue "move" override is taken out: the blocks follow the track-wide placement only."""
    out = []
    for c in cues:
        if c.get("pinned") or c.get("pqtz_ms") is None or c.get("simple_ms") is None:
            continue
        ov = (overrides or {}).get(str(c.get("source_index"))) or {}
        own = 4 * int(ov.get("bars", 0)) if ov.get("action") == "move" else 0
        out.append((float(c["analyzer_ms"]), loc.nearest_index(c["pqtz_ms"]) - loc.nearest_index(c["simple_ms"]) - own))
    return sorted(out)


def place_quadratures(rows: list[dict], cues: list[dict], loc: Locator, overrides: dict | None = None, label=None) -> list[dict]:
    """One entry per quadrature: ``startMs``/``endMs`` on the grid, ``absolutePulse`` (1-indexed pulse of the start,
    like the cues' own), ``stateBits`` and ``colorLabel``. Each quadrature is moved by the same number of pulses as the
    last cue at or before it (the first cue for the ones before it; nothing without cues)."""
    if not loc.times or not rows:
        return []
    shifts = cue_shifts(cues, loc, overrides)
    last = len(loc.times) - 1
    starts, lengths = [], []
    for r in rows:
        s_ms, e_ms = float(r["start_seconds"]) * 1000.0, float(r["end_seconds"]) * 1000.0
        before = [sh for at, sh in shifts if at <= s_ms + 1.0]
        shift = before[-1] if before else (shifts[0][1] if shifts else 0)
        base = loc.nearest_index(s_ms)
        starts.append(max(0, min(last, base + shift)))
        lengths.append(max(1, loc.nearest_index(e_ms) - base))
    out = []
    for i, r in enumerate(rows):
        end = starts[i + 1] if i + 1 < len(rows) else min(last, starts[i] + lengths[i])
        end = max(end, starts[i])
        scheme = r.get("state_scheme") or "HVR"
        out.append({"quadrature": int(r["quadrature"]), "startMs": loc.times[starts[i]], "endMs": loc.times[end],
                    "absolutePulse": starts[i] + 1, "endPulse": end + 1, "stateBits": r["state_bits"],
                    "colorLabel": label(r["state_bits"], scheme) if label else None,
                    "analyzerStartMs": round(float(r["start_seconds"]) * 1000.0, 1), "analyzerEndMs": round(float(r["end_seconds"]) * 1000.0, 1)})
    return out


def palette(scheme: str, label) -> list[dict]:
    """The 8 states of ``scheme`` with their colour, in bit order."""
    return [{"bits": f"{n:03b}", "colorLabel": label(f"{n:03b}", scheme)} for n in range(8)]
