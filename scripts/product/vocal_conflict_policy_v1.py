"""The two candidate policies for human voice answers that DISAGREE with the automatic voice - PREPARED, NOT APPLIED.

Nothing here is imported by the plan builder, the batch, Review or Dudas. It becomes live only after the person listens to the
5 stretches (prepare_voz_listening_v1.py) and says, for each, "voz sostenida" or "recorte corto". Whichever it is decides the
policy for every substantive / intermediate case, not just those 5:

  Policy A ("voz sostenida"): the human answer is INHERITED when it covers at least 75% of the new window (24 of 32 pulses);
      the intermediate cases (the answer touches the window by >= 1 s but less than 75%) become a normal voice question in
      Dudas, with the old answer shown as context ("el 28/9 dijiste «hay voz» en 2:10-2:26"). Whether the detector produces
      false negatives is investigated later (after the quality gate), not here.
  Policy B ("recorte corto"): those answers are marked "replaced by HARM's own definition" - kept on record and visible as
      retained, out of Review, never silently dropped (decision_visibility_v1 counts REPLACED as a visible destination).

A "roce" (< 1 s of overlap) is no conflict under either policy: it is filtered when the plan is built (build_harm_plan_v1).
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

# NOT imported from build_harm_plan_v1 (that module needs librosa; this one must run anywhere, e.g. under the Rekordbox venv):
# tests/test_vocal_conflict_policy_v1.py asserts this equals build_harm_plan_v1.MIN_CONFLICT_OVERLAP_SECONDS.
MIN_CONFLICT_OVERLAP_SECONDS = 1.0

ROCE, INTERMEDIO, SUSTANCIAL = "roce", "intermedio", "sustancial"
SUSTANCIAL_FRACTION = 0.75  # 24 of the window's 32 pulses
REPLACED_REASON = "criterio anterior a HARM; reemplazada según la muestra escuchada el 7/12"

# 2026-12-07 - THE OFFICIAL DEFINITION OF "VOZ" (decided by the person after listening to 5 stretches; 0 of 5 were sustained voice):
# "Voz" es algo cantado que chocaría con otra vocal en una mezcla. Los recortes cortos no cuentan.
VOICE_DEFINITION = "Voz es algo cantado que chocaría con otra vocal en una mezcla. Los recortes cortos no cuentan."
VOICE_QUESTION_TEXT = "¿Hay algo cantado que chocaría con otra voz? (Los recortes cortos no cuentan.)"

# THE FINAL POLICY, for every voice answer of the old Vocales era (decision source LEGACY_SOURCE), in conflict or not:
#   detector coverage < 0.30, old "hay voz"                         -> REPLACED: the plan uses the automatic voice
#   0.30 <= coverage <= 0.50 (= post_vocal_v2's 0.40 +- 0.10, the doubt zone Dudas already uses), old answer contradicts the
#   automatic voice, or coverage > 0.50 and the old answer ("no hay voz") contradicts it  -> a voice question in Dudas
#   the old answer coincides with the automatic voice                -> nothing to do
# Answers the person gives from now on (any other source) always win, unchanged.
LEGACY_SOURCE = "vocal_answers_migration_v1"
DOUBT_LOW, DOUBT_HIGH = 0.30, 0.50
REPLACE, ASK = "reemplazada", "pregunta"


def legacy_resolution(real_coverage, human_vocal, automatic_vocal) -> str | None:
    """REPLACE / ASK / None for one window the old answer says ``human_vocal`` (0/1) about, the automatic voice says
    ``automatic_vocal`` and the detector's real_coverage is ``real_coverage`` (None = no evidence: no policy, old behaviour)."""
    if real_coverage is None or human_vocal is None or human_vocal == automatic_vocal:
        return None
    if real_coverage < DOUBT_LOW - 1e-9:
        return REPLACE if human_vocal == 1 else None
    return ASK


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def classify_overlap(w_start: float, w_end: float, a_start: float, a_end: float) -> str:
    """How much a human answer says about a window: roce (< 1 s), intermedio (>= 1 s, < 75% of it), sustancial (>= 75%)."""
    seconds = _overlap(w_start, w_end, a_start, a_end)
    if seconds < MIN_CONFLICT_OVERLAP_SECONDS:
        return ROCE
    length = w_end - w_start
    return SUSTANCIAL if length > 0 and seconds / length >= SUSTANCIAL_FRACTION else INTERMEDIO


def mmss(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60}:{s % 60:02d}"


# ----------------------------------------------------------------------------------------------------- Policy A
def policy_a_inherited_vocal(w_start: float, w_end: float, answers: list[dict]) -> int | None:
    """0/1 when the SUBSTANTIVE answers (consistent verdict) together cover >= 75% of the window, else None (no inheritance)."""
    covering = [a for a in answers if classify_overlap(w_start, w_end, a["start"], a["end"]) != ROCE]
    if not covering or len({a["vocal"] for a in covering}) != 1:
        return None
    covered = sum(_overlap(w_start, w_end, a["start"], a["end"]) for a in covering)
    return covering[0]["vocal"] if (w_end - w_start) > 0 and covered / (w_end - w_start) >= SUSTANCIAL_FRACTION else None


def original_answer_dates(content_id: str, vocal_answers_dir: Path) -> dict:
    """{(start, end): iso date} of the person's ORIGINAL answers, from the legacy Vocales files (data/vocal_answers/<id>.json).
    The migrated decisions carry the migration's own date (2026-11-02), not when the person actually answered."""
    import json
    path = Path(vocal_answers_dir) / f"{content_id}.json"
    if not path.is_file():
        return {}
    out = {}
    for a in json.loads(path.read_text(encoding="utf-8")).get("answers") or []:
        c = a.get("cuadrante") or {}
        if "start_seconds" in c and "end_seconds" in c and a.get("answered_at"):
            out[(round(c["start_seconds"], 2), round(c["end_seconds"], 2))] = a["answered_at"]
    return out


def original_date_for(answer: dict, dates: dict) -> str | None:
    """The original answer date for a migrated answer span (matched on its rounded start/end, tolerance 0.02 s)."""
    for (s, e), iso in dates.items():
        if abs(s - answer["start"]) < 0.02 and abs(e - answer["end"]) < 0.02:
            return iso
    return None


def old_answer_context(answer: dict, answered_at: str | None) -> str:
    """"el 28/9 dijiste «hay voz» en 2:10–2:26" - what the person said back then, in their own terms."""
    when = ""
    if answered_at:
        d = datetime.fromisoformat(answered_at)
        when = f"el {d.day}/{d.month} "
    verdict = "hay voz" if answer["vocal"] else "no hay voz"
    return f"{when}dijiste «{verdict}» en {mmss(answer['start'])}–{mmss(answer['end'])}"


def policy_a_question(content_id: str, conflict: dict, decisions_by_span: dict) -> dict | None:
    """The Dudas voice question for an INTERMEDIATE conflict (None for roce / sustancial). Same shape the voice questions
    of Dudas already have, plus the old answer as context. ``decisions_by_span``: {(start, end): decision} of the track."""
    w0, w1 = conflict["start_seconds"], conflict["end_seconds"]
    shown = [a for a in conflict["touching_answers"] if classify_overlap(w0, w1, a["start"], a["end"]) == INTERMEDIO]
    if not shown or policy_a_inherited_vocal(w0, w1, conflict["touching_answers"]) is not None:
        return None
    context = "; ".join(old_answer_context(a, (decisions_by_span.get((a["start"], a["end"])) or {}).get("answered_at")) for a in shown)
    return {"content_id": content_id, "kind": "voz", "quadrature": conflict["quadrature"], "start_seconds": w0, "end_seconds": w1,
            "current_vocal": conflict["automatic_vocal"], "real_coverage": None, "context": context}


# ----------------------------------------------------------------------------------------------------- Policy B
def policy_b_replacement(decision: dict, reason: str = REPLACED_REASON, now: datetime | None = None) -> dict:
    """The decision as it would be kept under Policy B: unchanged, plus WHY it was set aside. A copy - never mutates its input."""
    return {**decision, "replaced_reason": reason, "replaced_at": (now or datetime.now()).isoformat(timespec="seconds")}
