"""review_cli_v1 (2026-10-30/31): terminal command for the user's own listening/answering sessions - never
a Rekordbox write (that stays a separate, later, explicit protocol).

2026-10-31 fix (point 1, same-day audit): every item shown here must have a REAL consumer - a place where
the stored answer actually changes what build_harm_plan() computes, proven by a test in
tests/test_human_decisions_v1.py. Two kinds pass that bar today:
  - "voz": human_decisions_v1.resolved_voice_for_window() -> human_vocal_answers -> build_harm_plan()'s
    own color_and_vocal() step (same union-of-consecutive-answers rule as the legacy vocal_answers format).
  - "compas": build_harm_plan(human_bar_residue=...) (2026-11-02, plan A3 - replaces the earlier
    human_origin_override shortcut: the human vote now enters unified_phase_v1.resolve() itself as a
    source, never a bypass) - added so a closed "compas" decision is not just stored and ignored (exactly
    how the 101 deleted vocal_answers files went unnoticed for rounds). Confirming "si" re-asserts the
    resolver's own origin; "no" reverts to the human's historical global_shift correction, re-expressed in
    today's coordinate system (translate_global_shift, snapped to the nearest real downbeat - see
    build_harm_plan_v1.py).
Any item that had no such consumer (several "pendiente"/color-mystery items from the previous round - Henry
Saiz, Gai Barone/Anzoo, Four Candles, Groovejet, Deepmind, and the Nichols+Roark/Matan Caspi color-mystery
items) was REMOVED from this list, per explicit instruction - they remain open questions for the user's
own listening, just not something this command can act on yet. They are not lost: still named in this
round's own report.

Scope, stated plainly (unchanged from the previous round): item data (today_origin/human_alt_origin
seconds, question text) comes from this round's own real computation over the cached candidate batch, not
from a live re-run of resolve_phase() on every invocation - no single venv in this repo has both librosa
and pyrekordbox, so a true "recompute from raw audio and the live grid on every invocation" version needs
its own environment work, named here rather than faked.

Ordering (point 3, 2026-10-31): a "compas" (or, in the future, a "frase") answer changes the origin, which
changes windows, voice inheritance and color for the WHOLE track - so if a track has an open compas/frase
item, this command shows ONLY that item for that track this run, never also its voz items in the same
run. The voz items reappear once the compas answer is recorded and the track has been recomputed with the
new origin (point 5 below documents that recompute step - not implemented yet, this command does not do it
itself).

Usage:
    python scripts/product/review_cli_v1.py            # list open items
    python scripts/product/review_cli_v1.py --answer   # interactive answer session

----------------------------------------------------------------------------------------------------------
POINT 5 (documented, not implemented): what happens after the user finishes answering.

1. Recompute, for every track that received an answer this session, using the FULL real analysis
   (resolve_phase() over the real audio + the real live grid) - never the cached candidate batch this
   round used. The cached batch is for THIS investigation only; it must never be the source of a write.
2. Report per answer: "respetada" (the new plan matches what the answer implied), "en conflicto" (the new
   plan contradicts it - needs a fresh question), or "sin efecto" (the new plan is IDENTICAL with or
   without the answer applied) - "sin efecto" is itself an alarm: it means the answer has no real consumer
   for that specific case even though its kind generally does (e.g. a 'voz' answer whose window ended up
   fully re-covered by a differently-shaped window after the origin moved) - surfaced, never silently
   dropped, exactly the failure mode point 1 exists to catch ahead of time.
3. Per-track diff against what is CURRENTLY in Rekordbox: color per quadrature, cue times, and the specific
   reason for each change (which answer, which recomputed value) - never an unexplained list of deltas.
4. Checks before any write is even proposed: verify_cues_match_planned_indices() (every cue lands exactly
   on origin + 32k); human_cue_decision_conflicts()/resolved_voice_for_window() show no unresolved
   contradiction; and the live Rekordbox cues for that track still match the last thing PHA actually wrote
   (the color-vs-own-comment self-consistency audit built this round) - i.e. nobody hand-edited the track
   in Rekordbox since the last PHA write, which would mean a write now silently overwrites a real human
   edit never recorded anywhere in PHA's own stores.
5. The user approves per GROUP (not one giant all-or-nothing batch) - backup, then an all-or-nothing write
   per approved group, then the fresh-process readback verification rekordbox_sync.py already has.
6. Regenerate this very list from scratch afterward - a track's recompute can surface NEW open items
   (e.g. a moved origin exposes a nonadjacent-tie quadrature that was previously hidden inside a different
   window shape).

HARD RULE: a write is never sourced from this round's cached candidate batch - always from a fresh full
recompute, no exception, even for a track this round's investigation already analyzed.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import decision_origin_v1 as dor  # noqa: E402 - imports nothing of ours, so it can come first

# 2026-11-10 (safeguards round, point 4): this is one of the two real entry points allowed to touch the
# real data/ directories (the other is review_api.py) - set BEFORE any import that reads
# pha_data_paths_v1's defaults, so this process never falls back to the no-real-access temp guard.
dor.opt_in_real_data()

import argparse

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import human_decisions_v1 as hd  # noqa: E402


def _mmss(seconds: float) -> str:
    seconds = max(0.0, seconds)
    m, s = divmod(int(round(seconds)), 60)
    return f"{m}:{s:02d}"


# ---------------------------------------------------------------------------
# Only items with a real, tested consumer (see module docstring). Each "compas" item carries the two real
# candidate origins (today_origin: what the resolver computed; human_alt_origin: the human's historical
# global_shift correction, re-expressed in today's grid via build_harm_plan_v1.translate_global_shift,
# snapped to the nearest real downbeat) and their real grid times, computed this round from the real audio
# + grid (see build_harm_plan_v1.reconcile_global_shift's own output for the numbers).
ITEMS = [
    {"content_id": "107218331", "track": "Julian Millán – Cutting Grapes", "kind": "compas",
     "today_origin": 7, "today_seconds": 3.526, "human_alt_origin": 11, "human_alt_seconds": 5.462,
     "question": ("Tu corrección guardada (global_shift +2 compases) no coincide con la frase que las "
                  "anclas de hoy resuelven, ni siquiera llevando el cue viejo al compás 1 más cercano "
                  "antes de aplicar la corrección (diff=4 pulsos, no múltiplo de 16). Escuchá los dos "
                  "candidatos: HOY dice que el compás 1 cae en {today}, tu corrección vieja decía {alt}. "
                  "¿Cuál es el real?")},
    {"content_id": "108424102", "track": "2AA.-Depeche Mode – Behind The Wheel (Soundexile Tribute remix)",
     "kind": "compas", "today_origin": 4, "today_seconds": 2.006, "human_alt_origin": 12,
     "human_alt_seconds": 5.877,
     "question": ("Tu corrección guardada (global_shift +3 compases) tampoco coincide con la frase de hoy "
                  "(diff=8 pulsos, no múltiplo de 16) - con la fórmula vieja parecía coincidir, era un "
                  "falso OK. Escuchá los dos candidatos: HOY dice que el compás 1 cae en {today}, tu "
                  "corrección vieja decía {alt}. ¿Cuál es el real?")},
    {"content_id": "125590215", "track": "Laroz & Yuvee – Rhythm In Motion (Edit)", "kind": "voz",
     "seconds": 0.016,
     "question": "Quedan 5 ventanas con conflicto automático-vs-humano en voz. Revisar antes de escribir."},
]


def _format_question(item: dict) -> str:
    if item["kind"] == "compas":
        return item["question"].format(today=_mmss(item["today_seconds"]), alt=_mmss(item["human_alt_seconds"]))
    return item["question"]


def is_open(item: dict) -> bool:
    """Fresh every run: closed only if human_decisions_v1 already has a 'closes'=True entry of this kind
    for this track. Never reads a cached "was this open last time" flag."""
    decisions = hd.load(item["content_id"])
    return not any(d["kind"] == item["kind"] and d["closes"] for d in decisions)


def list_open_items() -> list[dict]:
    """Point 3 ordering: if a track has an open 'compas' (or, in the future, 'frase') item, only that one
    is shown for that track this run - any other open item for the SAME track waits for the next run,
    after the compas/frase answer is recorded and the track recomputed (point 5)."""
    open_items = [item for item in ITEMS if is_open(item)]
    by_track: dict[str, list[dict]] = {}
    for item in open_items:
        by_track.setdefault(item["content_id"], []).append(item)
    result = []
    for content_id, items in by_track.items():
        origin_shifting = [i for i in items if i["kind"] in ("compas", "frase")]
        result.extend(origin_shifting if origin_shifting else items)
    return result


def print_list(items: list[dict]) -> None:
    if not items:
        print("Nada pendiente - no hay items abiertos.")
        return
    for i, item in enumerate(items, 1):
        print(f"\n[{i}] {item['track']}  (content_id={item['content_id']})")
        if item["kind"] == "compas":
            print(f"    Candidato HOY: {_mmss(item['today_seconds'])}  |  "
                  f"Candidato de tu corrección vieja: {_mmss(item['human_alt_seconds'])}")
        else:
            print(f"    Abrí el tema en Rekordbox, andá a {_mmss(item['seconds'])}")
        print(f"    Pregunta: {_format_question(item)}")


_COMPAS_PROMPT = ("Respuesta [h=HOY es correcto / v=tu corrección VIEJA era correcta / "
                  "x=no se puede saber (default conservador, cierra) / p=no sé por ahora]: ")
_GENERIC_PROMPT = ("Respuesta [s=si / n=no / x=no se puede saber (cierra con el default conservador) / "
                   "p=no sé por ahora (queda pendiente) / enter=saltar]: ")
_GENERIC_ANSWER_MAP = {"s": "si", "n": "no", "x": "no_se_puede", "p": "no_se_por_ahora"}


def _answer_compas_item(item: dict) -> dict | None:
    raw = input(_COMPAS_PROMPT).strip().lower()
    if raw == "h":
        grid_beat_index, seconds, answer = item["today_origin"], item["today_seconds"], "si"
    elif raw == "v":
        grid_beat_index, seconds, answer = item["human_alt_origin"], item["human_alt_seconds"], "no"
    elif raw == "x":
        grid_beat_index, seconds, answer = item["today_origin"], item["today_seconds"], "no_se_puede"
    elif raw == "p":
        grid_beat_index, seconds, answer = 0, 0.0, "no_se_por_ahora"
    else:
        print("  (saltado)")
        return None
    entry = hd.record(item["content_id"], "compas", grid_beat_index=grid_beat_index, seconds=seconds,
                      plan_origin=item["today_origin"], question=_format_question(item), answer=answer,
                      conservative_default="resolver_origin" if answer == "no_se_puede" else None)
    return entry


def _answer_generic_item(item: dict) -> dict | None:
    raw = input(_GENERIC_PROMPT).strip().lower()
    if raw not in _GENERIC_ANSWER_MAP:
        print("  (saltado)")
        return None
    answer = _GENERIC_ANSWER_MAP[raw]
    return hd.record(item["content_id"], item["kind"], grid_beat_index=0, seconds=item.get("seconds", 0.0),
                     plan_origin=0, question=_format_question(item), answer=answer,
                     conservative_default="autocorregido" if answer == "no_se_puede" else None)


def run_answer_session(items: list[dict]) -> list[dict]:
    """Interactive: asks each open item, records through human_decisions_v1 (the ONE writer) IMMEDIATELY
    after each answer - never batched to the end of the session, so the user can stop at any point without
    losing anything already answered."""
    changed = []
    for item in items:
        print(f"\n{item['track']}")
        print(_format_question(item))
        entry = _answer_compas_item(item) if item["kind"] == "compas" else _answer_generic_item(item)
        if entry is not None:
            changed.append({"track": item["track"], "answer": entry["answer"], "closes": entry["closes"]})
    return changed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--answer", action="store_true", help="interactive answer session")
    args = parser.parse_args(argv)

    open_items = list_open_items()
    print_list(open_items)
    if not args.answer or not open_items:
        return 0

    changed = run_answer_session(open_items)
    print("\n--- Cambios de esta sesión ---")
    if not changed:
        print("Ninguno.")
    for c in changed:
        status = "CERRADA" if c["closes"] else "sigue pendiente"
        print(f"  {c['track']}: {c['answer']} ({status})")
    print("\nRecordá: estas respuestas todavía no recalcularon ni escribieron nada - ver POINT 5 en el "
          "docstring de este módulo para el flujo que falta construir.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
