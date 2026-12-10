"""section_marks_v1 (2026-12-10, round "Secciones con hot cues", step 1): pure rules

*** NOT CONNECTED to the real pipeline (2026-12-10). Nothing imports this module. The forced section cuts in cue_plan
*** (build_harm_plan_v1.map_section_boundaries / section_phrase_bonus_residue / cue_plan forced_cuts) stay ACTIVE and
*** unchanged. Do not wire this in before the hot-cue writer exists: the switch is ONE change (remove the forced cuts
*** from cue_plan AND write the section hot cues at the same moment). See CLAUDE.md "Secciones = hot cues".

Pure rules for turning mate's by-ear
section marks into (a) positions and (b) evidence about where the phrase starts. No audio, no Rekordbox, no I/O -
the caller injects the grid lookup, same dependency-injection rule as the rest of build_harm_plan_v1.

Rules (Opus + mate, 2026-12-09/10):
  * A mark is carried ONLY to the nearest bar-1 (beat_in_bar == 1) pulse - NEVER to the current phrase grid. Snapping
    to the phrase the system already assumes would make the "phrase vote" circular (the marks would just confirm it).
  * The marks vote the phrase origin modulo PHRASE (16 pulses = 4 compases). If every mark agrees, that residue is
    the best evidence available (mate marks phrase starts by ear). If all marks but one agree, the vote stands AND the
    odd one is NEVER moved silently: it becomes a question ("this mark is N compases from a phrase start, does the
    phrase start here?"). With no clear majority the vote is inconclusive - nothing is decided.
  * Nothing here writes or moves anything; it only reports."""
from __future__ import annotations

from typing import Callable

BAR = 4  # pulses per compas
PHRASE = 4 * BAR  # 16 pulses - the frase unit


def snap_marks_to_bar1(marks_seconds: list[float], nearest_downbeat_index: Callable[[float], int]) -> list[int]:
    """Each mark (absolute seconds) -> the grid pulse index of the nearest bar-1. ``nearest_downbeat_index`` is the
    Locator method of the same name (injected so this module stays pure)."""
    return [int(nearest_downbeat_index(float(s))) for s in marks_seconds]


def phrase_vote(beat_indices: list[int]) -> dict:
    """Vote on the phrase residue (mod PHRASE) from bar-1-snapped mark positions.

    Returns {"status": "agree"|"majority"|"inconclusive"|"insufficient", "residue": int|None, "dissenters": [...]}.
    A dissenter is {"index": position in the input, "beat_index": int, "bars_from_phrase_start": 1..3,
    "question": "..."} - a question for mate, never an automatic move."""
    n = len(beat_indices)
    if n < 2:
        return {"status": "insufficient", "residue": None, "dissenters": []}
    residues = [b % PHRASE for b in beat_indices]
    counts: dict[int, int] = {}
    for r in residues:
        counts[r] = counts.get(r, 0) + 1
    top, top_n = max(counts.items(), key=lambda kv: (kv[1], -kv[0]))
    if top_n == n:
        return {"status": "agree", "residue": top, "dissenters": []}
    # "the other marks agree": exactly one mark differs from the shared residue of all the others (needs >= 3 marks)
    if n >= 3 and top_n == n - 1:
        dissenters = []
        for i, r in enumerate(residues):
            if r != top:
                bars = min((r - top) % PHRASE, (top - r) % PHRASE) // BAR
                dissenters.append({
                    "index": i, "beat_index": beat_indices[i], "bars_from_phrase_start": int(bars),
                    "question": f"Esta marca está a {bars} {'compás' if bars == 1 else 'compases'} de un inicio de frase, ¿la frase arranca acá?"})
        return {"status": "majority", "residue": top, "dissenters": dissenters}
    return {"status": "inconclusive", "residue": None, "dissenters": []}
