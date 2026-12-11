"""section_hotcues_v1 (2026-12-10, "Secciones = hot cues"): pure rules for the 5 section hot cues. No audio, no
Rekordbox, no I/O.

Fixed pads on every track: A=Intro, B=Build Up, C=Main, D=Build Down, E=Outro. PHA only ever looks at these five;
a hot cue on F or beyond is invisible to it.

Whose hot cue is it: decided by row ID + UUID as saved in PHA's own write snapshot, never by comment text. Anything
that is not exactly what PHA wrote is mate's, and is never overwritten.

Colour (2026-12-11): a section hot cue takes the colour of the quadrature its position falls in, the same rule a memory
cue follows - the section is told by the pad letter and the comment, not by the colour."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.rekordbox_memorycue_colors import state_color  # noqa: E402

PADS = ("A", "B", "C", "D", "E")
# DjmdCue.Kind per pad letter (reconstructed from mate's own 16 test hot cues, 2026-12-10: Kind 4 is skipped).
PAD_KIND = {"A": 1, "B": 2, "C": 3, "D": 5, "E": 6}
PAD_SECTION = {"A": "Intro", "B": "Build Up", "C": "Main", "D": "Build Down", "E": "Outro"}
# Memory cue colour (DjmdCue.Color: 0 pink, 1 red, 2 orange, 3 yellow, 4 green, 5 aqua, 6 blue, 7 purple) -> the closest
# of the 16 hot cue colours (DjmdCue.ColorTableIndex; Color stays -1 on a hot cue row). RGB of the indices as listed by
# Beat Link's findRekordboxColor; the 8 pairs were confirmed by mate on the test track, in Rekordbox and on the XDJ-AZ
# (2026-12-11, scripts/dev/hot_color_test_track_v1.py).
HOT_COLOR_BY_MEMORY_COLOR = {0: 45, 1: 42, 2: 38, 3: 32, 4: 22, 5: 9, 6: 1, 7: 56}
HOT_COLORS_CONFIRMED = True  # while False no section hot cue is written or changed (harm_write_v1)
BOUNDARY_TOLERANCE_MS = 50  # a cue ON the start of a quadrature belongs to the one starting there (ms rounding)

LIBRE = "libre"              # empty pad, PHA never wrote it
PHA = "pha"                  # exactly the hot cue PHA wrote
PHA_EDITADO = "pha_editado"  # PHA's row, but mate moved / recoloured / renamed it
PHA_BORRADO = "pha_borrado"  # PHA wrote this pad and it is empty now
AJENO = "ajeno"              # a hot cue PHA did not write

_COMPARED = ("in_ms", "color_table_index", "comment")

# The 4 section decisions in order; transition i goes from PAD_SECTION[PADS[i]] to PAD_SECTION[PADS[i + 1]].
TRANSITIONS = ("intro_buildup", "buildup_main", "main_builddown", "builddown_outro")


def memory_color_at(rows: list[dict], ms: int) -> int:
    """The DjmdCue.Color of the quadrature ``ms`` falls in (``rows``: the plan's quadratures, "start_seconds" and
    "state_bits"). Before the first one: the first one."""
    ordered = sorted(rows, key=lambda r: r["start_seconds"])
    inside = [r for r in ordered if round(float(r["start_seconds"]) * 1000.0) <= ms + BOUNDARY_TOLERANCE_MS]
    return state_color((inside[-1] if inside else ordered[0])["state_bits"], "HARM")


def plan_pads(decisions: dict, nearest_downbeat_ms: Callable[[float], int], track_start_ms: int,
              rows: list[dict]) -> dict:
    """The hot cues mate's section marks ask for: {"status": "ok"|"sin_marcas"|"orden_inconsistente", "pads":
    {pad: {"kind","section","in_ms","color_table_index","comment"}}}.

    ``decisions``: human_decisions_v1.section_decisions() ({tipo: latest decision or None}). A mark opens the
    section on its right, at the nearest bar-1 of where mate put it (never the phrase grid). A section mate did not
    mark gets no hot cue. The Intro is the one that starts with the track (``track_start_ms``, its first bar): once all
    4 transitions are answered and "Intro -> Build Up" is marked, the start of the track counts as the Intro's mark.
    ``rows``: the plan's quadratures, which give each hot cue its colour (memory_color_at).
    Marks out of order: no pads at all, never half of them."""
    marks = []
    for i, tipo in enumerate(TRANSITIONS):
        d = (decisions or {}).get(tipo)
        if d is not None and d.get("answer") == "marcado":
            marks.append((i, int(nearest_downbeat_ms(float(d["seconds"]) * 1000.0))))
    if not marks:
        return {"status": "sin_marcas", "pads": {}}
    if any(a[1] >= b[1] for a, b in zip(marks, marks[1:])):
        return {"status": "orden_inconsistente", "pads": {}}
    starts = {i + 1: ms for i, ms in marks}
    first, first_ms = marks[0]
    all_answered = all((decisions or {}).get(t) is not None for t in TRANSITIONS)
    if all_answered and first == 0 and track_start_ms < first_ms:
        starts[0] = int(track_start_ms)
    pads = {}
    for k in sorted(starts):
        pad, ms = PADS[k], starts[k]
        section = PAD_SECTION[pad]
        pads[pad] = {"kind": PAD_KIND[pad], "section": section, "in_ms": ms,
                     "color_table_index": HOT_COLOR_BY_MEMORY_COLOR[memory_color_at(rows, ms)], "comment": section}
    return {"status": "ok", "pads": pads}


def plan_pads_on_grid(decisions: dict, grid: list[dict], rows: list[dict]) -> dict:
    """plan_pads() on a real PQTZ grid (rows of {"beat_in_bar","time_ms"})."""
    from bar_positions import Locator  # scripts/rekordbox_writers, on the caller's path
    loc = Locator(grid)
    if 1 not in loc.bib:
        return {"status": "sin_grilla", "pads": {}}
    return plan_pads(decisions, lambda ms: loc.times[loc.nearest_downbeat_index(ms)], loc.times[loc.bib.index(1)], rows)


def classify_pads(live_hot_cues: list[dict], snapshot_hot_cues: list[dict] | None) -> dict:
    """{pad: {"state", "live", "expected"}} for A-E. ``live_hot_cues``: adapter.get_hot_cues(); ``snapshot_hot_cues``:
    the "hot_cues" list of PHA's last write snapshot (None/[] = PHA never wrote a hot cue on this track)."""
    out = {}
    for pad in PADS:
        kind = PAD_KIND[pad]
        live = [c for c in live_hot_cues if c["kind"] == kind]
        expected = next((c for c in (snapshot_hot_cues or []) if c["kind"] == kind), None)
        if not live:
            state, row = (PHA_BORRADO if expected else LIBRE), None
        else:
            row = live[0]
            same_row = (len(live) == 1 and expected is not None and str(row["id"]) == str(expected["id"])
                        and row["uuid"] == expected["uuid"])
            if not same_row:
                state = AJENO
            else:
                state = PHA if all(row[k] == expected[k] for k in _COMPARED) else PHA_EDITADO
        out[pad] = {"state": state, "live": row, "expected": expected}
    return out


_CONFLICT_TEXT = {
    AJENO: "El pad {pad} tiene un hot cue tuyo: PHA no lo toca, así que la marca de «{section}» no se escribe. "
           "Si la querés ahí, borrá ese hot cue en Rekordbox y volvé a escribir.",
    PHA_EDITADO: "Cambiaste en Rekordbox el hot cue de «{section}» (pad {pad}).",
    PHA_BORRADO: "Borraste en Rekordbox el hot cue de «{section}» (pad {pad}).",
}


def manual_edits(live_hot_cues: list[dict], snapshot_hot_cues: list[dict] | None) -> list[str]:
    """What mate did to hot cues PHA had written: moved, recoloured, renamed, replaced or deleted. Same weight as a
    manual edit of a PHA memory cue (rekordbox_adapter_v1.detect_manual_edit): the track is not written. A hot cue on
    a pad PHA never wrote is not an edit."""
    out = []
    for pad, st in classify_pads(live_hot_cues, snapshot_hot_cues).items():
        if st["expected"] is None or st["state"] == PHA:
            continue
        state = PHA_BORRADO if st["state"] == PHA_BORRADO else PHA_EDITADO
        out.append(_CONFLICT_TEXT[state].format(pad=pad, section=PAD_SECTION[pad]))
    return out


def hand_changes(live_hot_cues: list[dict], snapshot_hot_cues: list[dict] | None) -> list[dict]:
    """PHA's hot cues that mate moved, re-set or edited in Rekordbox and that are still on their pad (a deleted one is
    not listed): [{"pad", "live", "expected", "moved"}]. ``moved`` = it is somewhere else now."""
    return [{"pad": pad, "live": st["live"], "expected": st["expected"],
             "moved": abs(st["live"]["in_ms"] - st["expected"]["in_ms"]) > BOUNDARY_TOLERANCE_MS}
            for pad, st in classify_pads(live_hot_cues, snapshot_hot_cues).items()
            if st["expected"] is not None and st["live"] is not None and st["state"] != PHA]


def pad_actions(pads: dict, live_hot_cues: list[dict], snapshot_hot_cues: list[dict] | None) -> dict:
    """What a write does to pads A-E: {"insert": [planned], "delete": [live rows PHA owns], "keep": [ownership
    entries that survive the write], "conflicts": [{"pad","state","message"}]}.

    ``pads``: plan_pads()["pads"]. A pad is only ever written when it is empty and PHA never had it taken from it,
    or holds exactly PHA's own hot cue. A hot cue mate deleted is never put back."""
    out = {"insert": [], "delete": [], "keep": [], "conflicts": []}
    for pad, st in classify_pads(live_hot_cues, snapshot_hot_cues).items():
        want, state, live, expected = pads.get(pad), st["state"], st["live"], st["expected"]
        if state in (PHA_EDITADO, PHA_BORRADO):
            out["keep"].append(expected)
        if want is None:
            if state == PHA:
                out["delete"].append(live)
        elif state == LIBRE:
            out["insert"].append(dict(want))
        elif state == PHA:
            if all(want[k] == live[k] for k in _COMPARED):
                out["keep"].append(expected)
            else:
                out["delete"].append(live)
                out["insert"].append(dict(want))
        else:
            out["conflicts"].append({"pad": pad, "state": state,
                                     "message": _CONFLICT_TEXT[state].format(pad=pad, section=PAD_SECTION[pad])})
    return out
