"""Pure review-flag engine for PHA Memory Cue plans (no I/O, no DB, no side effects).

Rekordbox decides where the beats are; the user decides where the bar starts
when there is doubt; this module only *raises doubts* with plain-Spanish
reasons. Severity:

* ``blocker`` - the track cannot be written (nothing to decide).
* ``review``  - the user must approve/correct before it can be written.

A track with no flags is auto-eligible (it still needs the user's approval to
be written). Inputs are plain data so the engine is trivially testable with a
synthetic PQTZ grid.
"""
from __future__ import annotations

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product"))
from texts_v1 import TXT  # noqa: E402
import grid_offset_words_v1 as gow  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "product"))


CUE_LIMIT = 10

BLOCKER, REVIEW, INFO, RETAINED = "blocker", "review", "info", "retained"
BLOCKER_CODES = ("NOT_IN_REKORDBOX", "NO_GRID")
# RETAINED: a general mechanism for "the system found an internal error it can't resolve and can't ask the
# user to resolve either" - distinct from BLOCKER (asks for an action: import the track, re-analyze it) and
# REVIEW (asks for a decision). A retained track never reaches Review's doubt list (not counted in
# summarize()'s blockers/reviews/doubt_score) but still can't be written (eligibility() refuses it exactly
# like a blocker) until the underlying bug is fixed elsewhere - never by patching around it here. Kept as a
# valid severity even though nothing currently emits it (2026-11-02, Paso b: SNAP_FAILED, its only real
# emitter, was removed along with the old resolve_cue_positions()/_fallback() mechanism it diagnosed - HARM
# cues come straight from cue_times_v1.derive_cue_times(), an exact grid index by construction, with no
# position-resolution step left to fail).
# 2026-11-02 (Paso b): PHASE_DISAGREEMENT, PHRASE_NO_ANCHOR, EMPTY_INTRO, PHRASE_UNCERTAIN, SHIFT_AMBIGUOUS,
# SNAP_FAILED, MELODY_CONFUSION, MELODY_BRIEF, KICK_FILTER_POSSIBLE, RHYTHM_EDGE, VOCAL_QUESTIONS_PENDING,
# MELODY_PENDING, RHYTHM_BANDS_PENDING, FEW_CUES, ARC_NONADJACENT_TIE, ARC_COMPRESSED,
# KICK_ANCHOR_UNCONFIRMED all removed entirely (not just stopped firing) - HARM is the only scheme the app
# computes; the H/V/R- and M/V/R-only evidence these read (melody_flags, rhythm_review_flags, the old
# phrase-rule/snap-position mechanism) no longer exists.
REVIEW_CODES = ("GRID_OFFSET", "OVER_LIMIT", "UNIFIED_PHASE", "VOCAL_ANSWER_CHANGED",
                "QUESTION_ANSWER_CHANGED", "CONTEXT_UNREADABLE", "ARC_LOW_CONFIDENCE", "ARC_LOW_BAND_FALLBACK")
# INFO severity is still a valid value of the three (BLOCKER, REVIEW, INFO above), kept for whatever future
# flag needs a visible-but-non-doubting chip - no current code path emits one.
ANSWER_KIND_ES = {"melody": "melodía", "rhythm": "ritmo"}


def _flag(code: str, severity: str, reason: str, **data) -> dict:
    return {"code": code, "severity": severity, "reason_es": reason, "data": data}


def _mm_ss(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60}:{s % 60:02d}"


def compute_flags(plan: dict, grid: list[dict] | None, *, in_rekordbox: bool = True,
                  first_audible_ms: float | None = None) -> list[dict]:
    """Flags for one track. ``plan`` = {cues:[{start_seconds, state_bits, ...}]}."""
    cues = plan.get("cues") or []
    n = len(cues)
    flags: list[dict] = []
    if plan.get("context_unreadable"):  # docs/PENDIENTES.md: never a silent fallback to frozen cues
        flags.append(_flag("CONTEXT_UNREADABLE", REVIEW,
                           TXT.review_flags.no_se_pudo_leer_el
                           + plan["context_unreadable"]))
    if not in_rekordbox:
        flags.append(_flag("NOT_IN_REKORDBOX", BLOCKER, TXT.review_flags.importa_el_tema_en_rekordbox))
    elif not grid:
        flags.append(_flag("NO_GRID", BLOCKER, TXT.review_flags.rekordbox_todavia_no_tiene_la))
    # NO_CUES removed entirely (2026-10-21, FRENTE 2): a track with empty quadratures never reaches Review any
    # more - the batch pipeline (analyze_new_library_track_v1.py) retries a genuine exception and otherwise fails
    # the whole per-track run before this row is ever published, logging the failure to that track's own
    # summary.json (never read by Review). Confirmed 0 real NO_CUES cases across the whole library before this
    # change. `n == 0` can still reach here defensively (e.g. a manually-edited plan with no cues at all); it
    # simply falls through to the `return flags` just below, same as any other empty/ungridded track.
    # STATE_BITS_INVALID removed (2026-12-07): it validated cues against the old H/V/R / M/V/R tables, so every cue without
    # `state_scheme` was judged by the wrong rules (39 healthy compressed plans were flagged AND, by returning early below,
    # lost their other doubts). The only plan validator is now build_harm_plan_v1.validate_harm_plan(), applied when the plan
    # is built: an invalid plan is a SYSTEM error (plan status FALLO), never a Review flag.
    if n > CUE_LIMIT:
        flags.append(_flag("OVER_LIMIT", REVIEW, TXT.review_flags.se_proponen_cues_y_rekordbox(n, CUE_LIMIT), cues=n))
    # FEW_CUES removed entirely (2026-10-21, user decision): it only ever duplicated `n` (already available for
    # OVER_LIMIT and anything else that needs a cue count) behind a flag object nothing read once it stopped
    # blocking approval. No dead "info" branch kept around for a hypothetical future use.
    if plan.get("vocal_changed") and plan.get("answer_kinds"):  # melody/rhythm answers took part (Preguntas)
        kinds = " y ".join(ANSWER_KIND_ES.get(k, k) for k in plan["answer_kinds"])
        flags.append(_flag("QUESTION_ANSWER_CHANGED", REVIEW, TXT.review_flags.cambio_por_tus_respuestas_de(kinds),
                           base_cues=len(plan.get("vocal_base_cues") or []), cues=n, kinds=plan["answer_kinds"]))
    elif plan.get("vocal_changed"):  # the cues were recomputed from the user's vocal answers (never written on their own)
        flags.append(_flag("VOCAL_ANSWER_CHANGED", REVIEW, TXT.review_flags.cambio_por_tu_respuesta_de,
                           base_cues=len(plan.get("vocal_base_cues") or []), cues=n))
    # Harmonic Compatibility's OWN doubts (2026-10-16) - built from the HPSS+chroma arc-fit confidence
    # (scripts/product/harmonic_compat_color_v1.py), only ever present when is_harm
    # (plan["harm_review_flags"]/["harm_compressed"] are only ever set for HARM-scheme tracks).
    harm = plan.get("harm_review_flags") or {}
    if harm.get("low_confidence"):
        where = ", ".join(_mm_ss(w["start_seconds"]) for w in harm["low_confidence"])
        flags.append(_flag("ARC_LOW_CONFIDENCE", REVIEW,
                           TXT.review_flags.confianza_baja_en_el_ajuste(where),
                           windows=harm["low_confidence"]))
    if harm.get("low_band_fallback"):
        where = ", ".join(_mm_ss(w["start_seconds"]) for w in harm["low_band_fallback"])
        flags.append(_flag("ARC_LOW_BAND_FALLBACK", REVIEW,
                           TXT.review_flags.color_decidido_por_la_banda(where),
                           windows=harm["low_band_fallback"]))
    if not (in_rekordbox and grid and n):
        return flags
    # LARGE_OFFSET: the REAL audio's kick onsets, during regular/non-fill groove runs, against Rekordbox's
    # grid - precomputed offline (scripts/product/grid_offset_review_v1.py) and attached as
    # plan["grid_offset_review"], same pattern as harm_review_flags.
    gor = plan.get("grid_offset_review")
    if gor and not gor.get("unmeasurable") and gor.get("flagged"):
        flags.append(_flag("GRID_OFFSET", REVIEW, gow.message(gor), kind=gor["kind"],
                           calibrated_offset_ms=gor["calibrated_ms"], mad_ms=gor["mad_ms"], n=gor["n"]))
    # UNIFIED_PHASE (2026-11-02, Paso b: HARM-only now - build_harm_plan() already builds every cue from
    # cue_times_v1.derive_cue_times(), an exact grid index by construction, so there is no separate
    # position-resolution/SHIFT_AMBIGUOUS/SNAP_FAILED step left to run here at all): the Decision from
    # scripts/product/unified_phase_v1.resolve() is precomputed offline and passed through
    # plan["unified_phase"] - same pattern harm_review_flags already uses for anything that needs real audio.
    # Only severity == "bloqueante" (real conflicto/insuficiente, nothing could be resolved) becomes a Review
    # flag - a track with "informativa" (bar_status == "autocorregido", a real but non-blocking
    # autocorrection) does not: the Review LIST is for doubts that need a decision, and an autocorrection
    # needs none. It stays fully visible (never silent, per unified_phase_v1's own U6 guarantee) in the
    # track's own preview instead.
    up = plan.get("unified_phase")
    # 2026-12-23: only an unresolved COMPÁS. A phrase the kicks disagree on is not a doubt any more: the section marks decide it,
    # and they are asked about only when they do not coincide (review_questions_v1.frase_question_state).
    if up and up["severity"] == "bloqueante" and up.get("bar_status") in ("conflicto", "insuficiente"):
        flags.append(_flag("UNIFIED_PHASE", REVIEW, up["message"],
                           bar_status=up["bar_status"], phrase_status=up["phrase_status"]))
    return flags


def summarize(flags: list[dict]) -> dict:
    """Blockers / review reasons, auto-eligibility and a 'how doubtful' score for sorting. An INFO-severity flag
    is shown like any other chip but never counts as a doubt - it doesn't block auto_eligible and doesn't add to
    doubt_score (no flag code is currently ever INFO through compute_flags() - UNIFIED_PHASE's non-blocking
    "informativa" case stopped emitting a flag at all on 2026-10-24; this stays as the general rule for whatever
    comes next). RETAINED (2026-10-26) is kept OUT of doubt_score/blockers/reviews on purpose - it is not a doubt
    the user can act on, so it must never show up as something Review is waiting on them for - but it DOES make
    auto_eligible False, since the track genuinely cannot be written yet (eligibility() in rekordbox_sync.py
    refuses it the same way it refuses a real blocker)."""
    blockers = [f["code"] for f in flags if f["severity"] == BLOCKER]
    reviews = [f["code"] for f in flags if f["severity"] == REVIEW]
    retained = [f["code"] for f in flags if f["severity"] == RETAINED]
    return {"blockers": blockers, "reviews": reviews, "retained": retained,
            "auto_eligible": not (blockers or reviews or retained),
            "doubt_score": 100 * len(blockers) + 10 * len(reviews)}
