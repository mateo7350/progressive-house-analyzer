"""Melody bit (M) V1 - the ONE implementation of the frozen melody rule (user decisions 2026-10-01), shared by the
evidence builder (melody_segnet_v1.py) and the app (vocal_questions.cues_from_bits).

Input per quadrature (stored in output/melody_bars_v1/<key>.json by melody_segnet_v1.py): the fraction of Melodic
SegNet melody frames in each of its 8 bars, the median melody pitch and the share of melody frames on one note.

Frozen rule (validated blind on 26 tracks of the «Prueba Melodía» library, no parameter changed afterwards):
  - a BAR has melody when >= 10 % of its frames do;
  - gaps of 1-2 bars without melody between melodic bars are filled (also across quadrature edges);
  - a QUADRATURE is M=1 when >= 4 of its 8 bars have melody after that fill;
  - a HOLE (one quadrature M=0 between two M=1) is filled, unless Rhythm or Voice changes entering or leaving it
    (then it is kept as a possible real break). Harmony does not count;
  - an ISLAND (one quadrature M=1 between two M=0, never the first/last quadrature) is KEPT, flagged
    "Evidencia breve", and the flag window also covers the neighbouring quadratures with 1-3 own melodic bars.
    Quadratures in that window are protected from Memory Cue compression (like Voice changes);
  - "Posible confusión de melodía" on a quadrature with M=1: median pitch < 180 Hz (grave), >= 70 % of the melody
    frames on one note +-1 semitone (nota fija), or fewer than 4 own melodic bars (débil) - except a filled hole,
    which is continuity, not own evidence.
A track without stored melody evidence has no M: it keeps the Harmony bit (H) exactly as before.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MELODY_BARS_DIR = ROOT / "output" / "melody_bars_v1"
MELODY_BARS_SCHEMA = "pha_melody_bars_v1"
MELODY_RULE = "melody_v1"

BARS_PER_QUADRATURE = 8
BAR_MIN_MELODY_SHARE = 0.10
BAR_GAP_FILL_MAX = 2
QUADRATURE_MIN_BARS = 4
LOW_PITCH_HZ = 180.0
ONE_NOTE_MIN_SHARE = 0.70
BRIEF_NEIGHBOUR_BARS = (1, 3)


def load_melody_bars(key: str, quadratures: list[dict]) -> dict | None:
    """Stored melody evidence for this exact quadrature grid, or None (missing, other grid, unreadable)."""
    p = MELODY_BARS_DIR / f"{key}.json"
    if not p.is_file():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    starts = [round(float(q["start_seconds"]), 3) for q in quadratures]
    rows = d.get("quadratures") or []
    if d.get("schema") != MELODY_BARS_SCHEMA or d.get("quadrature_starts") != starts or len(rows) != len(starts):
        return None
    if any(len(r.get("bars") or []) != BARS_PER_QUADRATURE for r in rows):
        return None
    return d


def _fill_bar_gaps(flags: list[bool]) -> list[bool]:
    out = list(flags)
    i, n = 0, len(out)
    while i < n:
        if out[i]:
            i += 1
            continue
        j = i
        while j < n and not out[j]:
            j += 1
        if i > 0 and j < n and j - i <= BAR_GAP_FILL_MAX:
            out[i:j] = [True] * (j - i)
        i = j
    return out


def melody_state(evidence: dict, vocal: list[int], rhythm: list[int]) -> dict:
    """The M bit per quadrature plus everything the review flags need. ``vocal``/``rhythm`` = the final V/R bits."""
    rows = evidence["quadratures"]
    n = len(rows)
    own = [[float(b) >= BAR_MIN_MELODY_SHARE for b in r["bars"]] for r in rows]
    filled = _fill_bar_gaps([b for row in own for b in row])
    own_bars = [sum(row) for row in own]
    filled_bars = [sum(filled[i * BARS_PER_QUADRATURE:(i + 1) * BARS_PER_QUADRATURE]) for i in range(n)]
    raw = [int(c >= QUADRATURE_MIN_BARS) for c in filled_bars]
    m = list(raw)
    holes_filled, holes_kept = [], []
    for i in range(1, n - 1):
        if raw[i] == 0 and raw[i - 1] == 1 and raw[i + 1] == 1:
            steady = vocal[i - 1] == vocal[i] == vocal[i + 1] and rhythm[i - 1] == rhythm[i] == rhythm[i + 1]
            (holes_filled if steady else holes_kept).append(i)
            if steady:
                m[i] = 1
    islands = [i for i in range(1, n - 1) if m[i] == 1 and m[i - 1] == 0 and m[i + 1] == 0]
    brief = set(islands)
    lo, hi = BRIEF_NEIGHBOUR_BARS
    for i in islands:
        for j in (i - 1, i + 1):
            if m[j] == 0 and lo <= own_bars[j] <= hi:
                brief.add(j)
    confusion = {}
    for i, r in enumerate(rows):
        if not m[i]:
            continue
        why = []
        if r.get("f0_median_hz") is not None and float(r["f0_median_hz"]) < LOW_PITCH_HZ:
            why.append("grave")
        if r.get("one_note_share") is not None and float(r["one_note_share"]) >= ONE_NOTE_MIN_SHARE:
            why.append("nota_fija")
        if i not in holes_filled and own_bars[i] < QUADRATURE_MIN_BARS:
            why.append("debil")
        if why:
            confusion[i] = why
    return {"m": m, "own_bars": own_bars, "filled_bars": filled_bars, "holes_filled": holes_filled, "holes_kept": holes_kept,
            "islands": islands, "brief": sorted(brief), "confusion": confusion}


def _windows(indices: list[int]) -> list[tuple[int, int]]:
    out = []
    for i in sorted(indices):
        if out and i == out[-1][1] + 1:
            out[-1] = (out[-1][0], i)
        else:
            out.append((i, i))
    return out


def review_flags(state: dict, quadratures: list[dict]) -> dict:
    """{"confusion": [{start, end, quadratures, reasons}], "brief": [{start, end, quadratures}]} in seconds."""
    def span(a: int, b: int) -> dict:
        return {"start_seconds": float(quadratures[a]["start_seconds"]), "end_seconds": float(quadratures[b]["end_seconds"]),
                "quadratures": [int(quadratures[k]["quadrature"]) for k in range(a, b + 1)]}
    confusion = [{**span(i, i), "reasons": state["confusion"][i]} for i in sorted(state["confusion"])]
    brief = [span(a, b) for a, b in _windows(state["brief"])]
    return {"rule": MELODY_RULE, "confusion": confusion, "brief": brief}
