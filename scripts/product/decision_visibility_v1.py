"""Invariant (2026-12-07): the automatic calculation never overrides a human answer IN SILENCE.

Every human decision the Bloque D consumed as "conflicto" - the plan did not follow it - must have a VISIBLE destination:

  - "question"  : an open question in Review/Dudas that asks about it again;
  - "retained"  : a note that the answer was kept aside (not used), with its reason;
  - "replaced"  : a record that it was replaced by HARM's own definition, with its reason (``replaced_reason`` on the decision).

A conflict with none of the three is a MUTE conflict: a final state nobody can see. ``silent_conflicts()`` finds them,
``sweep()`` runs it over the whole store, and tests/test_decision_visibility_v1.py checks the rule for EVERY decision kind
(a new kind in human_decisions_v1.KINDS fails the test until it has a handler here).

What each kind's destination is TODAY:
  cue     -> retained for a delete (it always wins; "Qué decidió PHA" lists it with "Volver a poner el cue"); replaced
             (``human_cue_replaced``, with reason) for a hand-moved/pinned cue or an old phase shift.
  compas  -> question while the track still has a blocked compás question.
  frase   -> replaced, with its reason, when the new plan could not follow it.
  seccion -> question while the plan reports ``section_plan.order_conflict`` (the section screen shows it).
  voz     -> replaced (``human_vocal_replaced``) or question (``human_vocal_questions``) for an old Vocales-era answer;
             retained for an answer the plan could not apply to a block (``human_vocal_conflicts``: the windows moved and
             it only covers part of one) - the track carries a note naming it (``unapplied_voice_notes``).
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import human_decisions_v1 as hd  # noqa: E402
from texts_v1 import TXT  # noqa: E402

QUESTION, RETAINED, REPLACED = "question", "retained", "replaced"

# Kinds whose mute conflicts are a KNOWN, REPORTED gap waiting on a decision (see the module docstring): the batch counts and
# prints them but does not fail the run for them. Any OTHER kind with a mute conflict is a system error. Empty this set the
# moment a voice policy is applied (the expectedFailure test in tests/test_decision_visibility_v1.py will force it).
KNOWN_UNRESOLVED_KINDS: frozenset = frozenset()  # 2026-12-07: the voice policy was applied - no kind is a known gap any more


def _names(answer_entries: list, decision: dict) -> bool:
    return any(abs(a["start"] - decision.get("seconds", -1)) < 1e-6 and abs(a["end"] - (decision.get("end_seconds") or -1)) < 1e-6
               for e in answer_entries for a in e.get("answers") or [])


def unapplied_voice_answers(plan: dict | None) -> list[dict]:
    """The human voice answers that say the OPPOSITE of what a block of this plan ended up with. One item per answer:
    {"start", "end", "vocal", "windows": [(start, end), ...]}. An answer that agrees with the block was not lost."""
    out: dict[tuple, dict] = {}
    for c in (plan or {}).get("human_vocal_conflicts") or []:
        for a in c.get("touching_answers") or []:
            if a.get("vocal") == c.get("automatic_vocal"):
                continue
            item = out.setdefault((a["start"], a["end"], a.get("vocal")),
                                  {"start": a["start"], "end": a["end"], "vocal": a.get("vocal"), "windows": []})
            item["windows"].append((c["start_seconds"], c["end_seconds"]))
    return sorted(out.values(), key=lambda i: i["start"])


def _span(start: float, end: float) -> str:
    return "–".join(f"{int(round(s)) // 60}:{int(round(s)) % 60:02d}" for s in (start, end))


def unapplied_voice_notes(plan: dict | None) -> list[str]:
    """What the track screen says, one line per answer that was not applied."""
    said = {1: ("hay voz", "sin voz"), 0: ("no hay voz", "con voz")}
    return [TXT.decision_visibility_v1.tu_respuesta_no_se_aplico(said[a['vocal']][0], _span(a['start'], a['end']), ', '.join((_span(*w) for w in a['windows'])), said[a['vocal']][1])
            for a in unapplied_voice_answers(plan)]


def _voz_destination(decision: dict, plan: dict, doc: dict) -> str | None:
    """2026-12-07 final voice policy: an old answer the plan replaced is kept on record in plan["human_vocal_replaced"] (with
    its reason); one that became a Dudas question is in plan["human_vocal_questions"]. Anything else in conflict is mute."""
    if decision.get("replaced_reason") or _names(plan.get("human_vocal_replaced") or [], decision):
        return REPLACED
    if _names(plan.get("human_vocal_questions") or [], decision):
        return QUESTION
    if _names([{"answers": unapplied_voice_answers(plan)}], decision):
        return RETAINED
    return None


def _cue_destination(decision: dict, plan: dict, doc: dict) -> str | None:
    if decision.get("source") == "review_decisions_migration_v1":
        return RETAINED  # a migrated (wrong) position: never applied, the track screen says so ("migracion_anulada")
    conflicts = plan.get("human_cue_decision_conflicts") or []
    if any(c.get("kind") == "delete_overridden" for c in conflicts):
        return RETAINED  # the delete is honoured: the track says so and offers to put the cue back
    # a hand-moved/pinned cue or an old phase shift: replaced by the new plan, with its reason on the plan (a plan stored
    # before 2026-12-09 only lists them as conflicts: they are shown as replaced too, never asked)
    return REPLACED if (plan.get("human_cue_replaced") or conflicts) else None


def _phase_replaced(kind: str, plan: dict) -> bool:
    """2026-12-09: a compás/frase answer the new plan could not follow is kept on the plan (human_phase_replaced) with its reason."""
    return any(r.get("kind") == kind for r in plan.get("human_phase_replaced") or [])


def _compas_destination(decision: dict, plan: dict, doc: dict) -> str | None:
    if doc.get("blocked_info"):
        return QUESTION
    return REPLACED if _phase_replaced("compas", plan) else None


def _frase_destination(decision: dict, plan: dict, doc: dict) -> str | None:
    return REPLACED if _phase_replaced("frase", plan) else None


def _grilla_destination(decision: dict, plan: dict, doc: dict) -> str | None:
    return RETAINED  # nothing in the plan consumes it, so it is never in conflict


def _seccion_destination(decision: dict, plan: dict, doc: dict) -> str | None:
    return QUESTION if (plan.get("section_plan") or {}).get("order_conflict") else None


# One handler per decision kind. A kind without a handler is a TEST failure (see the test), never a silent default.
DESTINATIONS: dict[str, Callable[[dict, dict, dict], str | None]] = {
    "voz": _voz_destination,
    "cue": _cue_destination,
    "compas": _compas_destination,
    "frase": _frase_destination,
    "seccion": _seccion_destination,
    "grilla": _grilla_destination,
}


def destination_of(decision: dict, doc: dict) -> str | None:
    """Where the person can SEE this conflict, or None (mute). ``doc`` = the track's stored plan document (harm_plan_store_v1)."""
    plan = (doc or {}).get("plan") or {}
    return DESTINATIONS[decision["kind"]](decision, plan, doc or {})


def silent_conflicts(content_id: str, doc: dict | None, decisions: list[dict]) -> list[dict]:
    """The closed decisions of this track that were consumed as "conflicto" and have no visible destination."""
    return [d for d in decisions
            if d.get("closes") and d.get("consumed_status") == "conflicto" and destination_of(d, doc or {}) is None]


def sweep(plan_store_dir: Path | None = None, decisions_dir: Path | None = None) -> dict:
    """Runs the invariant over every track with decisions. {"conflicts": n, "visible": {...by destination}, "silent": [...]}"""
    import harm_plan_store_v1 as hps
    directory = decisions_dir or hd.store_dir()
    report = {"conflicts": 0, "visible": {}, "silent": [], "silent_by_kind": {}}
    for path in sorted(Path(directory).glob("*.json")):
        if ".bak" in path.name:
            continue
        cid = path.stem
        doc = hps.load(cid, plan_store_dir)
        for d in hd.load(cid, decisions_dir):
            if not d.get("closes") or d.get("consumed_status") != "conflicto":
                continue
            report["conflicts"] += 1
            dest = destination_of(d, doc or {})
            if dest is None:
                report["silent"].append({"content_id": cid, "kind": d["kind"], "decision_id": d["decision_id"],
                                         "answered_at": d.get("answered_at"), "seconds": d.get("seconds"), "end_seconds": d.get("end_seconds")})
                report["silent_by_kind"][d["kind"]] = report["silent_by_kind"].get(d["kind"], 0) + 1
            else:
                report["visible"][(d["kind"], dest)] = report["visible"].get((d["kind"], dest), 0) + 1
    return report


def main() -> int:
    r = sweep()
    print(f"human decisions consumed as 'conflicto': {r['conflicts']}")
    for (kind, dest), n in sorted(r["visible"].items()):
        print(f"  visible  {kind:8s} -> {dest}: {n}")
    for kind, n in sorted(r["silent_by_kind"].items()):
        print(f"  MUTE     {kind:8s}: {n}")
    return 1 if r["silent"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
