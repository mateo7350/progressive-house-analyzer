"""Adapter between HARM (Sistema A) per-quadrature state (arc digit '0'-'6' + vocal bit) and cue_plan_v1's
compression API (circle-of-fifths ring 0-5 + NEUTRAL + VOICE labels). This is the real OVER_LIMIT fallback for
Sistema A cue building: the normal path (<=cap real runs) is always project_state_runs() unchanged; cue_plan_v1
only ever gets called when that plain, lossless run count exceeds the cap. project_state_runs() never merges two
different state values (only 1-quadrature A->B->A excursions), so its own "still over limit" output is always a
faithful expansion of the real per-quadrature sequence - no re-analysis of audio is needed to call cue_plan_v1.

cue_plan_v1's own DP/cost logic and project_state_runs()'s own excursion logic are never re-implemented here -
this module only translates state_bits <-> cue_plan_v1 labels and reshapes cue_plan_v1's sections back into the
same cue dict shape project_state_runs() already produces, so callers don't need to know which one ran.
"""
from __future__ import annotations

from cue_plan_v1 import K_DEFAULT, plan_cues
from cue_budget_v1 import NEUTRAL, VOICE
from src.memory_cue_projection import project_state_runs

ARC_INDEX_BY_DIGIT = {"1": 5, "2": 0, "3": 1, "4": 2, "5": 3, "6": 4}
ARC_DIGIT_BY_INDEX = {v: k for k, v in ARC_INDEX_BY_DIGIT.items()}
_LABEL_BY_INT = {0: "PINK", 1: "RED", 2: "ORANGE", 3: "YELLOW", 4: "GREEN", 5: "AQUAMARINE", 6: "BLUE", 7: "PURPLE"}
HARM_COLOR_INT = {"000": 4, "010": 0, "100": 1, "200": 2, "300": 3, "400": 5, "500": 6, "600": 7}


def _label_of(state_bits: str):
    digit, vocal = state_bits[0], state_bits[1]
    if vocal == "1":
        return VOICE
    if digit == "0":
        return NEUTRAL
    return ARC_INDEX_BY_DIGIT[digit]


def _state_bits_of(label) -> str:
    if label == VOICE:
        return "010"
    if label == NEUTRAL:
        return "000"
    return f"{ARC_DIGIT_BY_INDEX[label]}00"


def _group_runs(rows: list[dict], forced_cuts: tuple = ()) -> list[dict]:
    """Same grouping project_state_runs() expects: consecutive same-state_bits quadratures into one run.

    forced_cuts (2026-11-11, Secciones de energía): real quadrature NUMBERS (rows[i]["quadrature"], 1-based
    - never a list index, so this never assumes rows has no gaps) where a human-marked section boundary
    must start a new run, even when the color on both sides is identical - that run is marked "protected"
    so project_state_runs()'s own single-quadrature excursion removal (over-cap compression) can never
    delete it silently (2026-11-11: "un límite de sección marcado NUNCA se descarta en silencio")."""
    forced = set(forced_cuts)
    runs, i = [], 0
    while i < len(rows):
        j = i + 1
        while j < len(rows) and rows[j]["state_bits"] == rows[i]["state_bits"] and rows[j]["quadrature"] not in forced:
            j += 1
        runs.append({"run": len(runs) + 1, "start_quadrature": rows[i]["quadrature"], "end_quadrature": rows[j - 1]["quadrature"],
                     "start_seconds": rows[i]["start_seconds"], "end_seconds": rows[j - 1]["end_seconds"],
                     "state_bits": rows[i]["state_bits"], "color": None, "quadrature_count": j - i,
                     "protected": rows[i]["quadrature"] in forced})
        i = j
    return runs


def compress_harm_quadratures(rows: list[dict], cap: int = K_DEFAULT, weights: list[float] | None = None,
                               protect_vocal_transitions: bool = True, forced_cuts: tuple = ()) -> dict:
    """rows: one dict per quadrature, in order: {"quadrature", "start_seconds", "end_seconds", "state_bits"}.

    forced_cuts (2026-11-11, Secciones de energía): real quadrature NUMBERS (matching rows[i]["quadrature"])
    where a human-marked section boundary must become its own cue. Passed straight into _group_runs() for
    the plain (under-cap) path, and translated into cue_plan_v1's own 0-based row-INDEX space (the only
    place that conversion happens) when the DP compression path runs.

    Returns {"status": "bajo_limite" | "comprimido" | "irresoluble", "cues": [...] | None (None only for
    "irresoluble", where the caller keeps the plain project_state_runs() cues and surfaces plan/message for
    review), "removed": project_state_runs()'s own removed-excursions report, "plan": the raw cue_plan_v1
    result (only set when cue_plan_v1 actually ran, i.e. "comprimido" or "irresoluble")}.
    """
    runs = _group_runs(rows, forced_cuts)
    removed, plain_cues = project_state_runs(runs, protect_vocal_transitions=protect_vocal_transitions)
    if len(plain_cues) <= cap:
        return {"status": "bajo_limite", "cues": plain_cues, "removed": removed, "plan": None}

    seq = [_label_of(r["state_bits"]) for r in rows]
    forced_indices = {i for i, r in enumerate(rows) if r["quadrature"] in set(forced_cuts)}
    plan = plan_cues(seq, cap, weights, forced_cuts=forced_indices)
    if plan["status"] == "irresoluble":
        return {"status": "irresoluble", "cues": None, "removed": removed, "plan": plan}

    new_cues = []
    run_number_by_quadrature_index = {}
    for run in runs:
        for q in range(run["start_quadrature"], run["end_quadrature"] + 1):
            run_number_by_quadrature_index[q] = run["run"]

    for section_i, (i, j, label) in enumerate(plan["sections"]):
        state_bits = _state_bits_of(label)
        source_runs = sorted({run_number_by_quadrature_index[rows[t]["quadrature"]] for t in range(i, j)})
        entry = {"start_seconds": rows[i]["start_seconds"], "quadrature": rows[i]["quadrature"],
                  "state_bits": state_bits, "color": _LABEL_BY_INT[HARM_COLOR_INT[state_bits]], "source_runs": source_runs}
        if section_i == 0:
            entry["is_first_section"] = True
        new_cues.append(entry)

    return {"status": "comprimido", "cues": new_cues, "removed": removed, "plan": plan}
