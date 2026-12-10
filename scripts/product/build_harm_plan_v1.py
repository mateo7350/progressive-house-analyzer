"""build_harm_plan() - ONE entry point for both HARM migration (a track never built before) and recompute
(an already-migrated track whose phase needs correcting), so there is only ever one pipeline, never a second
parallel chaining (2026-10-30).

Refactored from the real migration script that built the current real HARM library (scratchpad
sistema_a_phase2_apply.py, 2026-10-22/23 - the 51 "Test Armonia" tracks, then Lane 8, Groovejet, Four
Candles, Falco, Sonicvibe, etc.) - same functions, same order, same combination logic
(harmonic_compat_color_v1.analyze_track/weighted_chroma_vector/_band_fit/decide_color,
phase_anchors_v1.find_kick_anchors/inicio_anchor, local_marker_v1.make_corroborator,
unified_phase_v1.resolve, src.memory_cue_projection.project_state_runs - every one imported, never
reimplemented). Two real fixes that script did NOT have, now folded into this one place:

  1. unified_phase_v1.resolve() is called with rb_bar_residue (2026-10-29 fix, read from the grid's own
     first beat_in_bar==1 - never assumed 0, never derived from o_cur). The old script called resolve()
     with its default (0), which is exactly the bug that gave Mago a false "insuficiente".
  2. Quadrature windows for color/voice come from the RESOLVED origin via cue_times_v1.derive_cue_times()
     (grid[origin + 32k] .. grid[origin + 32(k+1)]), never from whatever boundaries an earlier
     quadrature-detection stage happened to store. The old script analyzed color over the TRACK's own
     stored quadrature boundaries, unrelated to unified_phase's resolved origin - exactly the
     "ventanas corridas" class of problem (Sonicvibe/Nichols+Roark/Mago).
  3. Voice is post_vocal_v2 (real coverage over the SAME windows), never vocal_questions.effective_state's
     si/no/no_se bits - the old script used the latter, which is the H/V/R mechanism HARM must never read
     (see tests/test_retained_severity_v1.py::HarmNeverReadsVocalAnswersTests).

Never writes anywhere (no DB, no disk) - returns a plan dict for the caller to stamp and save as a
candidate, next to whatever is already there, never overwriting it.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import librosa

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

from bar_positions import Locator  # noqa: E402
from phase_anchors_v1 import inicio_anchor, find_kick_anchors, BAR  # noqa: E402
from kick_anchor_review_v1 import _kick_onsets  # noqa: E402
import local_marker_v1 as lm  # noqa: E402
import unified_phase_v1 as up  # noqa: E402
from cue_times_v1 import derive_cue_times, first_bar_index  # noqa: E402
import harmonic_compat_color_v1 as hc  # noqa: E402
from post_vocal_v2 import post_vocal_v2  # noqa: E402
from src.memory_cue_projection import project_state_runs  # noqa: E402
import cue_plan_adapter_v1 as cpa  # noqa: E402
import section_marks_v1 as sm  # noqa: E402
import human_decisions_v1 as hd  # noqa: E402
import vocal_conflict_policy_v1 as vcp  # noqa: E402 - the final policy for old-era voice answers

CUADRATURA = 32  # one quadrature = 32 pulses (matches cue_times_v1.CUADRATURA / track_plan_v1.CUADRATURA)
_LABEL_BY_INT = {0: "PINK", 1: "RED", 2: "ORANGE", 3: "YELLOW", 4: "GREEN", 5: "AQUAMARINE", 6: "BLUE", 7: "PURPLE"}
HARM_COLOR_INT = {"000": 4, "010": 0, "100": 1, "200": 2, "300": 3, "400": 5, "500": 6, "600": 7}
NEAR_TIE_FRACTION = 0.95
# Rekordbox's real memory-cue cap - duplicated from harm_write_v1.MAX_REKORDBOX_MEMORY_CUES on purpose
# (that module can't be imported here - it needs pyrekordbox, this one needs librosa, no venv has both -
# same reason HARM_COLOR_INT is already duplicated). test_build_harm_plan_v1.py's
# MaxRekordboxMemoryCuesStaysInSyncTests is the tripwire if they ever drift apart.
MAX_REKORDBOX_MEMORY_CUES = 10


def rb_bar_residue(grid: list[dict]) -> int:
    """The grid's own real compás-1 residue (mod 4) - never assumed 0 (2026-10-29 fix)."""
    return next(i for i, g in enumerate(grid) if g["beat_in_bar"] == 1) % 4


def _o_cur(cue0_ms: float, grid: list[dict], loc: "Locator", first_audible_ms: float | None) -> int:
    beats = np.array(loc.times) / 1000.0
    anchor = inicio_anchor(beats, grid, first_audible_ms)
    return anchor.beat if anchor is not None else loc.nearest_downbeat_index(cue0_ms)


def compute_anchors(path: str, grid: list[dict], cue0_ms: float, first_audible_ms: float | None):
    """2026-11-04 (Bloque D point 1d): the genuinely expensive, PURELY AUDIO-DEPENDENT half of what used
    to be resolve_phase()'s single body - kick onset detection, the HPSS-based corroborator, inicio/kick
    anchor finding. Depends only on the audio file, the grid and first_audible_ms - NEVER on any human
    decision, which is why it was safe to split out: a new closed "compas"/"frase" decision changes
    nothing this function would compute, only how unified_phase_v1.resolve() (resolve_phase()'s other,
    cheap half) uses the SAME anchors afterward. Extracted so a caller can cache this result by
    (audio content, grid, cue0_ms, first_audible_ms) and skip real audio work entirely when none of those
    changed - this module still never writes to disk itself (see NoWriteTests); caching is the caller's
    job (harm_library_batch_v1.py), this function stays a pure computation either way.
    Returns (anchors, o_cur, rb_bar_residue, grid_sorted)."""
    grid_sorted = sorted(grid, key=lambda r: r["time_ms"])
    loc = Locator(grid_sorted)
    beats = np.array(loc.times) / 1000.0
    sr = librosa.get_samplerate(path)
    kicks = _kick_onsets(path, sr)
    y, sr2 = librosa.load(path, sr=None, mono=True)
    corroborate = lm.make_corroborator(y, sr2, beats)
    kick_anchors = find_kick_anchors(beats, kicks, corroborate=corroborate)
    inicio = inicio_anchor(beats, grid_sorted, first_audible_ms)
    anchors = ([inicio] if inicio is not None else []) + list(kick_anchors)
    o_cur = _o_cur(cue0_ms, grid_sorted, loc, first_audible_ms)
    residue = rb_bar_residue(grid_sorted)
    return anchors, o_cur, residue, grid_sorted


def resolve_phase(path: str, grid: list[dict], cue0_ms: float, first_audible_ms: float | None,
                  human_bar_residue: int | None = None,
                  human_phrase_residue: int | None = None,
                  precomputed_anchors: tuple | None = None):
    """Step 1: real anchors (read from audio) + o_cur (data only, never from already-computed cues) +
    rb_bar_residue (data only, from the grid) -> unified_phase_v1.Decision. Returns (decision, anchors,
    o_cur, rb_bar_residue, grid_sorted) - the caller needs grid_sorted for step 2.

    2026-11-02 (plan A4, cierre): phrase_rule_ok removed entirely - a bloqueante frase severity now comes
    directly and unconditionally from unified_phase_v1's own phrase_status, no external gate.

    human_bar_residue / human_phrase_residue (2026-11-02, plan A3): a closed human_decisions_v1 decision,
    passed straight through to unified_phase_v1.resolve() as one more source - never a bypass of the
    resolver (build_harm_plan_v1.human_origin_override, removed this same round, was exactly that kind of
    parallel shortcut). The caller computes the residue from whatever absolute beat the human confirmed;
    this function never reads human_decisions_v1 itself, same dependency-injection pattern
    human_vocal_answers already uses.

    precomputed_anchors (2026-11-04, Bloque D point 1d): the caller's own cached compute_anchors() result
    (anchors, o_cur, rb_bar_residue, grid_sorted), when the audio/grid/cue0_ms/first_audible_ms it was
    computed from have not changed - skips the expensive audio work entirely. None (default) computes it
    fresh here, exactly as before this parameter existed."""
    anchors, o_cur, residue, grid_sorted = (precomputed_anchors if precomputed_anchors is not None
                                            else compute_anchors(path, grid, cue0_ms, first_audible_ms))
    decision = up.resolve(anchors, o_cur, rb_bar_residue=residue,
                          human_bar_residue=human_bar_residue, human_phrase_residue=human_phrase_residue)
    return decision, anchors, o_cur, residue, grid_sorted


def verify_cues_match_planned_indices(written_cues_ms: list[float], grid_sorted: list[dict], origin: int,
                                      section_starts: list[int], tol_ms: float = 1.0) -> list[dict]:
    """2026-10-30 (real bug: Laroz & Yuvee) - the post-write check used until now (every cue on beat_in_bar
    == 1) is NOT enough: a double-corrected phrase shift (e.g. +8+8=+16 pulses) still lands on a real
    beat_in_bar == 1, and would pass that check while being 8 pulses off from the actual plan. The real
    check is that each written cue's time matches grid[origin + 32*section_start] EXACTLY (within floating-
    point tolerance), never just "is on some downbeat". Returns a list of problems (empty = ok)."""
    grid_seconds = [r["time_ms"] / 1000.0 for r in grid_sorted]
    problems = []
    for ms, q in zip(written_cues_ms, section_starts):
        idx = origin + q * CUADRATURA
        if not (0 <= idx < len(grid_seconds)):
            problems.append({"section_start": q, "problem": "planned index out of grid range", "index": idx})
            continue
        expected_ms = grid_seconds[idx] * 1000.0
        if abs(ms - expected_ms) > tol_ms:
            problems.append({"section_start": q, "problem": "written time does not match origin + 32*k exactly",
                             "written_ms": ms, "expected_ms": expected_ms, "diff_ms": ms - expected_ms})
    return problems


def max_quadratures_fitting(grid_len: int, origin: int) -> int:
    """How many quadratures starting at ``origin`` have a real, valid START index inside the grid -
    calculated directly from the resolved origin and the real grid length, never guessed and never found
    by retrying a smaller count. Mirrors derive_cue_times()'s own per-quadrature validity check exactly
    (same T3 clamp for quadrature 0 via first_bar_index()) so the two can never silently disagree.

    2026-11-04 (Bloque D, point 1c): any caller's own count of "how many quadratures this track has" -
    the OLD H/V/R scheme's own quadrature detection, in particular - is NOT a promise about how many
    windows fit from HARM's own resolved origin to the end of THIS real grid; those are two independent
    numbers; the old one was never meant to match the new one. A caller passing in a generous upper bound
    (e.g. grid_len // CUADRATURA) and letting this function cap it to what is real is the direct
    calculation the old retry-based workaround (shrinking a guessed count by one at a time) was hiding
    instead of doing - removed this same round."""
    if grid_len <= 0:
        return 0
    n = 0
    q = 0
    while True:
        idx = origin + q * CUADRATURA
        if q == 0 and idx < 0:
            idx = first_bar_index(origin)
        if not (0 <= idx < grid_len):
            break
        n += 1
        q += 1
    return n


def quadrature_windows(grid_sorted: list[dict], origin: int, n_quadratures: int) -> list[dict]:
    """Step 2: window k occupies grid[origin + 32k] .. grid[origin + 32(k+1)] - T3-safe (derive_cue_times()
    puts quadrature 0's start at the first real bar if origin is negative), never raw time arithmetic. The
    last window's end is capped at the grid's own last point when origin + 32*n_quadratures runs past it
    (normal: the grid only spans the analyzed audio, not an exact multiple of 32 pulses past it).

    ``n_quadratures`` is itself capped here to max_quadratures_fitting() - a caller's own count can be a
    generous upper bound (or simply too large, from a stale or unrelated source); this is the one place
    that computes, directly, how many actually fit, and always returns that many windows, never raising
    for "too many requested" (2026-11-04, Bloque D point 1c)."""
    grid_seconds = [r["time_ms"] / 1000.0 for r in grid_sorted]
    n_quadratures = min(n_quadratures, max_quadratures_fitting(len(grid_seconds), origin))
    starts = derive_cue_times(grid_seconds, origin, list(range(n_quadratures)))
    windows = []
    for i, (idx, t) in enumerate(starts):
        if i + 1 < len(starts):
            end_t = starts[i + 1][1]
        else:
            end_idx = min(idx + CUADRATURA, len(grid_seconds) - 1)
            end_t = grid_seconds[end_idx]
        windows.append({"quadrature": i + 1, "start_seconds": t, "end_seconds": end_t})
    return windows


def _decisive_bands(reason: str, midhigh_empty: bool) -> list[str]:
    if reason == "midhigh_confident":
        return ["midhigh"]
    if reason == "midhigh_empty_low_confident":
        return ["low"]
    return ["midhigh", "low"] if midhigh_empty else ["midhigh"]


def _arc_distance(a: int, b: int) -> int:
    d = abs(a - b)
    return min(d, 6 - d)


def _tied_indices(arc_scores: list[float]) -> list[int]:
    best = max(arc_scores)
    return [i for i, s in enumerate(arc_scores) if s >= best * NEAR_TIE_FRACTION] if best > 0 else []


def _has_nonadjacent_tie(arc_scores: list[float]) -> bool:
    tied = _tied_indices(arc_scores)
    return any(_arc_distance(tied[i], tied[j]) > 1 for i in range(len(tied)) for j in range(i + 1, len(tied)))


def load_human_cue_decision(content_key: str, old_cues: list[dict], decisions_dir=None) -> dict:
    """2026-10-30: review_decisions/*.json (cue_overrides delete/move/pin, global_shift, phase_offset_beats)
    is a SECOND, separate format with real human decisions about cue STRUCTURE (not voice) - confirmed real:
    24 tracks in the library, including Mago, Behind The Wheel, Chris Cargo and Julian Millán from this very
    round. build_harm_plan() had zero awareness of it until now, same silent-override risk as vocal_answers.

    cue_overrides are keyed by cue INDEX in whatever plan existed when the human decided - never the same
    index in a newly rebuilt plan - so each override is translated here into the OLD plan's own REAL TIME
    (old_cues[index]["start_seconds"]), the same "locate by time, never by number" rule point 2 already
    established for voice. Returns {"deleted_times": [...], "moved": [{"time", "target_ms"}],
    "has_legacy_phase_override": bool} - a non-empty result means the caller must not auto-approve without
    checking human_cue_decision_conflicts() first."""
    import review_decisions as rd
    doc = rd.load_decision(content_key, decisions_dir)
    if not doc or not rd.has_edits(doc):
        return {"deleted_times": [], "moved": [], "has_legacy_phase_override": False}
    deleted_times, moved = [], []
    for idx_str, override in (doc.get("cue_overrides") or {}).items():
        idx = int(idx_str)
        if idx >= len(old_cues):
            continue
        old_time = float(old_cues[idx]["start_seconds"])
        action = override.get("action")
        if action == "delete":
            deleted_times.append(old_time)
        elif action in ("move", "pin"):
            moved.append({"time": old_time, "override": override})
    gs = doc.get("global_shift") or {}
    has_legacy_phase_override = bool(doc.get("phase_offset_beats") or gs.get("bars") or gs.get("beats"))
    return {"deleted_times": deleted_times, "moved": moved, "has_legacy_phase_override": has_legacy_phase_override}


def human_cue_decision_conflicts(new_cues: list[dict], human_cue_decision: dict, tol_seconds: float = 8.0) -> list[dict]:
    """Does the NEW automatic plan contradict a real human cue_overrides/global_shift decision? A "delete"
    override means the human explicitly wanted NO cue at that real time - if the new plan places one within
    tol_seconds (half a quadrature) of it anyway, that is a real conflict, never resolved silently. A "move"/
    "pin" override, or any legacy global_shift/phase_offset_beats, is reported as a conflict unconditionally
    (2026-10-30: no attempt yet to re-express an old bars/beats shift in the new origin-based coordinate
    system - safer to always ask than to guess)."""
    conflicts = []
    for t in human_cue_decision.get("deleted_times", []):
        for c in new_cues:
            if abs(float(c["start_seconds"]) - t) <= tol_seconds:
                conflicts.append({"kind": "delete_overridden", "human_time": t, "new_cue_time": c["start_seconds"]})
    for m in human_cue_decision.get("moved", []):
        conflicts.append({"kind": "move_or_pin_not_reconciled", "human_time": m["time"], "override": m["override"]})
    if human_cue_decision.get("has_legacy_phase_override"):
        conflicts.append({"kind": "legacy_phase_override_not_reconciled"})
    return conflicts


def _compress_if_over_limit(rows: list[dict], projected_cues: list[dict],
                            forced_starts: tuple = ()) -> tuple[list[dict], str | None, dict | None]:
    """2026-11-11: connects cue_plan_adapter_v1.compress_harm_quadratures() - written and tested earlier
    but never called from anywhere real (confirmed by a real search: no caller besides its own test file).
    Only ever called when ``projected_cues`` already exceeds Rekordbox's real cap - a track that already
    fits needs no compression and gets back the exact same projected_cues it always did (the 164 real
    tracks under the cap today must see byte-identical projected_cues after this change, never touched).

    cap is fixed at MAX_REKORDBOX_MEMORY_CUES here - this module has no idea how many of Rekordbox's 10
    slots a live write will need to reserve for the user's own kept_unrecognized cues; that adjustment
    (K dinámico) happens later, in harm_write_v1._plan_real_write(), by re-running compress_harm_quadratures
    against this same ``rows`` (persisted in the returned plan) with a smaller cap - never re-analyzing
    audio, never re-deriving rows from scratch.

    Returns (cues, status, detail): status is "comprimido" or "irresoluble" (matching
    compress_harm_quadratures's own vocabulary) or None when no compression was needed at all - ``cues`` is
    the compressed list (comprimido), the UNCHANGED projected_cues (irresoluble - never silently dropped,
    the caller surfaces detail for Review instead), or the original projected_cues (None). ``detail`` is
    cue_plan_v1.plan_cues()'s own raw plan - sections/cost/hidden (which quadratures got hidden, how far
    from what's shown, and which voice bridges covered what) for "comprimido" too, not just "irresoluble" -
    "lo comprimido se informa siempre, nunca en silencio" (point 2 of this round's own request)."""
    if len(projected_cues) <= MAX_REKORDBOX_MEMORY_CUES:
        return projected_cues, None, None
    plan = cpa.compress_harm_quadratures(rows, cap=MAX_REKORDBOX_MEMORY_CUES, forced_cuts=forced_starts)
    if plan["status"] == "irresoluble":
        # 2026-11-11 (Secciones de energía, point 3 - "nunca en silencio"): a forced section-boundary cut
        # is the one new thing that can turn an otherwise-resolvable track irresoluble - checked honestly
        # by re-running the SAME compression without the forced cuts, never guessed, so Review gets the
        # real reason (sections vs. voice) instead of one generic message for both.
        if forced_starts:
            without = cpa.compress_harm_quadratures(rows, cap=MAX_REKORDBOX_MEMORY_CUES)
            if without["status"] != "irresoluble":
                return projected_cues, "irresoluble_por_secciones", plan["plan"]
        return projected_cues, "irresoluble", plan["plan"]
    return plan["cues"], "comprimido", plan["plan"]


PHRASE = 4 * BAR  # 16 beats / 4 compases - the frase unit (matches CLAUDE.md's own "multiple of 16 pulses")
QUADRATURE_BEATS = 2 * PHRASE  # 32 beats / 8 compases - one full cuadratura


def section_phrase_vote(section_decisions: dict, grid: list[dict] | None = None) -> dict:
    """2026-12-10 (round "Secciones con hot cues", step 1): mate's by-ear section marks vote the phrase origin
    (section_marks_v1 holds the pure rules). Each "marcado" mark is carried ONLY to the nearest bar-1 of the real grid
    (from its ``seconds``) - never to the phrase grid the system already assumes, which would make the vote circular.
    ``grid`` is the track's real grid; without one (decisions recorded before a grid existed) the stored
    ``grid_beat_index`` is used as is. Needs at least 3 marks: fewer is "insufficient" (a track with no clear Build Up
    simply has less to vote with - not an error). Returns section_marks_v1.phrase_vote()'s dict plus ``marks`` and, on
    each dissenter, its ``tipo``/``seconds`` so a screen can say WHICH mark is the odd one. Never moves anything."""
    items = [(tipo, d) for tipo in hd.SECCION_TIPOS
             for d in [(section_decisions or {}).get(tipo)] if d is not None and d.get("answer") == "marcado"]
    insufficient = {"status": "insufficient", "residue": None, "dissenters": [], "marks": []}
    if len(items) < 3:
        return insufficient
    idxs = None
    if grid:
        loc = Locator(grid)
        idxs = [loc.nearest_downbeat_index(float(d.get("seconds", 0.0)) * 1000.0) for _t, d in items]
        if any(i is None for i in idxs):
            idxs = None
    if idxs is None:
        idxs = [int(d["grid_beat_index"]) for _t, d in items]
    vote = sm.phrase_vote(idxs)
    for dis in vote["dissenters"]:
        tipo, d = items[dis["index"]]
        dis["tipo"], dis["seconds"] = tipo, float(d.get("seconds", 0.0))
    vote["marks"] = [{"tipo": t, "seconds": float(d.get("seconds", 0.0)), "beat_index": i} for (t, d), i in zip(items, idxs)]
    return vote


def section_phrase_bonus_residue(section_decisions: dict, grid: list[dict] | None = None) -> int | None:
    """The phrase residue (mod PHRASE) the section marks vote for, or None when they decide nothing: all marks agree
    ("agree") or all but one do ("majority" - the odd mark is a QUESTION for mate, see section_phrase_vote, never
    moved silently). A candidate only: the caller feeds it through the SAME bar-vs-frase reconciliation every other
    frase residue goes through (harm_library_batch_v1.reconcile_frase_with_bar) and never over a real 'frase'
    decision. 2026-12-10: replaces the older "all 4 must agree mod 32 on any-phase pulses" rule."""
    vote = section_phrase_vote(section_decisions, grid)
    return vote["residue"] if vote["status"] in ("agree", "majority") else None


def map_section_boundaries(section_decisions: dict, windows: list[dict]) -> dict:
    """2026-11-11 (Secciones de energía, Fase 1, points 1/3): snaps each "marcado" section-boundary
    decision's real absolute ``seconds`` to the START of whichever cuadratura window it lands closest to -
    mate's own accepted margin ("se lleva al bloque de 8 compases más cercano"), reusing this module's own
    quadrature_windows() starts directly rather than inventing a second notion of where a boundary can
    land. A tipo that is None or answered "no_existe" contributes no forced cut - that transition simply
    does not apply to this track, not an error.

    Order is validated against SECCION_TIPOS's own fixed sequence (Intro<BuildUp<Main<BuildDown<Outro,
    i.e. intro_buildup<buildup_main<main_builddown<builddown_outro). A real disagreement there
    (``order_conflict``=True) means NONE of the marks are trusted as forced cuts this run - never half-
    applied, same "nunca en silencio" rule as every other human decision in this module; the caller
    surfaces the conflict for Review instead of guessing which mark is wrong."""
    boundaries = []
    for tipo in hd.SECCION_TIPOS:
        d = (section_decisions or {}).get(tipo)
        if d is None or d.get("answer") != "marcado" or not windows:
            continue
        seconds = float(d["seconds"])
        nearest = min(windows, key=lambda w: abs(w["start_seconds"] - seconds))
        boundaries.append({"tipo": tipo, "seconds": seconds, "quadrature": nearest["quadrature"],
                           "window_start_seconds": nearest["start_seconds"]})
    quadratures = [b["quadrature"] for b in boundaries]
    order_conflict = any(a >= b for a, b in zip(quadratures, quadratures[1:]))
    return {"boundaries": boundaries, "order_conflict": order_conflict,
            "forced_quadratures": [] if order_conflict else sorted(set(quadratures))}


def translate_global_shift(old_cue0_ms: float, grid_sorted: list[dict], shift_bars: int, shift_beats: int = 0) -> int:
    """2026-10-30, fixed again same day (real case: Julian Millan): beat_humano = nearest_downbeat(old cue
    0's own raw time) + shift_bars*BAR + shift_beats - NOT the nearest grid pulse of ANY phase. shift_bars
    is a count of whole COMPASES (confirmed real: Julian Millan +2, Behind The Wheel +3, Chris Cargo +1 -
    compases, not beats, not pulses), which can only ever express a correction that is a multiple of 4
    pulses. A 1-pulse disagreement (Julian Millan's own case) CANNOT have come from the human's global_shift
    decision at all - it means the OLD cue was already sitting up to a few pulses off the nearest real bar-1
    BEFORE the human's whole-compas correction was applied on top of that sub-bar offset. Locator's own
    nearest_downbeat_index() (bar_positions.py) snaps to the nearest beat_in_bar==1 pulse first, so that
    pre-existing sub-bar noise never leaks into the comparison - only then is shift_bars*BAR + shift_beats
    added. Returns the raw beat_humano (NOT reduced mod BAR): comparing mod BAR would make any whole-compas
    shift_bars cancel out trivially (shift_bars*BAR % BAR == 0 always, independent of N) and silently ignore
    the human's actual correction - the bug Opus found in the round before this one. The caller
    (reconcile_global_shift) compares this against the resolved origin at the frase (mod 16) and cuadratura
    (mod 32) granularities instead."""
    idx = Locator(grid_sorted).nearest_downbeat_index(old_cue0_ms)
    return idx + shift_bars * BAR + shift_beats


def reconcile_global_shift(old_cue0_ms: float, grid_sorted: list[dict], shift_bars: int, shift_beats: int,
                           resolved_origin: int) -> dict:
    """2026-10-30 fix: compares beat_humano against the resolved origin at frase granularity (mod 16 - 4
    compases) AND cuadratura granularity (mod 32 - 8 compases), never at compas-residue granularity (mod
    BAR), which made any whole-compas shift_bars invisible. "agrees" (the frase is confirmed, the listening
    item disappears) requires frase-level agreement (mod 16); agrees_cuadratura additionally reports whether
    the stronger, full-cuadratura alignment (mod 32) also holds. Disagreement at the frase level is a REAL
    conflict between the human's old correction and today's evidence - reported with the specific cause,
    never a generic doubt."""
    beat_humano = translate_global_shift(old_cue0_ms, grid_sorted, shift_bars, shift_beats)
    diff = beat_humano - resolved_origin
    agrees_frase = diff % PHRASE == 0
    agrees_cuadratura = diff % QUADRATURE_BEATS == 0
    return {"beat_humano": beat_humano, "resolved_origin": resolved_origin, "diff": diff,
            "agrees_frase": agrees_frase, "agrees_cuadratura": agrees_cuadratura, "agrees": agrees_frase,
            "message": None if agrees_frase else
            ("Conflicto real: tu corrección de compás guardada (global_shift) no coincide con la evidencia "
             "nueva - escuchá y confirmá.")}


def load_human_vocal_answers(content_key: str, answers_dir=None) -> list[dict]:
    """Real si/no human answers for this track, as [{"start", "end", "vocal": 0|1}] - "no_se" is excluded (it
    means "no real answer", same as vocal_questions.apply_answers() treats it). Caller passes the result into
    build_harm_plan()'s human_vocal_answers - this module never reads data/vocal_answers/ on its own, same
    pattern native_vocal already uses (loaded externally, passed in)."""
    import vocal_questions as vq
    directory = vq.answers_dir(answers_dir)
    path = directory / f"{content_key}.json"
    if not path.is_file():
        return []
    doc = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for a in doc.get("answers", []):
        if a.get("respuesta") not in ("si", "no"):
            continue
        c = a["cuadrante"]
        out.append({"start": float(c["start_seconds"]), "end": float(c["end_seconds"]),
                    "vocal": 1 if a["respuesta"] == "si" else 0})
    return out


def _overlap(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    return max(0.0, min(a_end, b_end) - max(a_start, b_start))


# 2026-12-07: a human answer that overlaps a window by LESS than this says nothing about that window - it is the sliver a
# 16 s answer given on the old quadrature grid leaves on its neighbour once the HARM origin moved the windows (138 of the
# 197 "voice conflicts" on the real library were exactly that). It still counts towards COVERAGE (human_vocal_for_window),
# but it can never make a CONFLICT.
MIN_CONFLICT_OVERLAP_SECONDS = 1.0


def substantive_answers(start: float, end: float, answers: list[dict]) -> list[dict]:
    """The human answers that really say something about the window [start, end]: overlap >= MIN_CONFLICT_OVERLAP_SECONDS."""
    return [a for a in answers if _overlap(start, end, a["start"], a["end"]) >= MIN_CONFLICT_OVERLAP_SECONDS]


def vocal_conflict(quadrature: int, start: float, end: float, automatic_vocal: int, touching: list[dict]) -> dict | None:
    """The conflict item for one window, or None. A conflict needs a SUBSTANTIVE human answer that the automatic voice
    contradicts. Used by color_and_vocal() and by the stored-plan migration (restamp_harm_plans_v1), so both give the same."""
    substantive = substantive_answers(start, end, touching)
    if substantive and any(a["vocal"] != automatic_vocal for a in substantive):
        return {"quadrature": quadrature, "start_seconds": start, "end_seconds": end,
                "automatic_vocal": automatic_vocal, "touching_answers": substantive}
    return None


def human_vocal_for_window(window: dict, human_answers: list[dict], tol: float = 0.05):
    """2026-10-30: a new window (its own real time span, after the origin fix - never its quadrature NUMBER,
    which no longer names the same stretch of audio once the origin moves) inherits a human si/no answer ONLY
    when its ENTIRE span is covered by consistent (same verdict) human answers. Partial coverage, a boundary
    between two different answers, or no answer at all -> no inheritance, compute automatically instead.
    Returns (inherited_vocal: 0|1|None, touching: the human answers overlapping this window AT ALL, even
    partially - used separately to detect when the automatic result CONTRADICTS one of them)."""
    start, end = float(window["start_seconds"]), float(window["end_seconds"])
    duration = end - start
    touching = [a for a in human_answers if _overlap(start, end, a["start"], a["end"]) > 0]
    if not touching or duration <= 0:
        return None, touching
    covered = sum(_overlap(start, end, a["start"], a["end"]) for a in touching)
    verdicts = {a["vocal"] for a in touching}
    if len(verdicts) == 1 and covered >= duration - tol:
        return touching[0]["vocal"], touching
    return None, touching


def color_and_vocal(path: str, windows: list[dict], native_vocal: list[dict],
                    human_vocal_answers: list[dict] = (), precomputed_track=None) -> dict:
    """Step 3 (color) + step 4 (voice): same per-quadrature decision as the real migration, now over the
    windows from step 2, voice from post_vocal_v2 (real coverage) instead of si/no/no_se bits - UNLESS a real
    human si/no answer fully covers this window's own time span (human_vocal_for_window), which always wins
    (2026-10-30: never let the automatic result silently overrule a real human answer). When the automatic
    result would have CONTRADICTED an answer that only partially touches the window (no full-coverage
    inheritance, so the automatic bit stands), that window is returned in "human_vocal_conflicts" for Review -
    never resolved silently either way.

    precomputed_track (2026-11-04, Bloque D point 1d): the caller's own cached harmonic_compat_color_v1.
    analyze_track(path) result (HPSS + per-band chroma over the WHOLE track - the expensive, purely
    audio-dependent part of this step, unrelated to windows/native_vocal/human answers), when the audio
    file has not changed. None (default) computes it fresh here, exactly as before this parameter
    existed - this module still never writes to disk itself, caching is the caller's job."""
    track = precomputed_track if precomputed_track is not None else hc.analyze_track(path)
    vocal_bits, vocal_meta = post_vocal_v2(native_vocal, windows)
    rows, nonadj, low_fb, human_conflicts, replaced, asked = [], [], [], [], [], []
    new_answers = [a for a in human_vocal_answers if not a.get("legacy")]
    old_answers = [a for a in human_vocal_answers if a.get("legacy")]
    for q, vbit, vmeta in zip(windows, vocal_bits, vocal_meta):
        # an answer the person gave AFTER the old Vocales era always wins, unchanged; the old-era answers (flag "legacy")
        # only count where no newer answer touches the window, and then under the final policy (vocal_conflict_policy_v1)
        inherited, touching = human_vocal_for_window(q, new_answers)
        legacy = not touching and bool(old_answers)
        if legacy:
            inherited, touching = human_vocal_for_window(q, old_answers)
        if legacy and touching:
            substantive = substantive_answers(q["start_seconds"], q["end_seconds"], touching)
            human = inherited if inherited is not None else next((a["vocal"] for a in substantive if a["vocal"] != vbit), None)
            what = vcp.legacy_resolution(vmeta.get("real_coverage"), human, vbit)
            record = {"quadrature": q["quadrature"], "start_seconds": q["start_seconds"], "end_seconds": q["end_seconds"],
                      "automatic_vocal": vbit, "real_coverage": vmeta.get("real_coverage"),
                      "answers": [{"start": a["start"], "end": a["end"], "vocal": a["vocal"]}
                                  for a in (touching if inherited is not None else substantive)]}
            if what == vcp.REPLACE:
                is_vocal = bool(vbit)
                replaced.append({**record, "reason": vcp.REPLACED_REASON})
            elif what == vcp.ASK:
                is_vocal = bool(inherited) if inherited is not None else bool(vbit)  # stays as it was until the person answers
                asked.append(record)
            elif inherited is not None:
                is_vocal = bool(inherited)
            else:
                is_vocal = bool(vbit)
                conflict = vocal_conflict(q["quadrature"], q["start_seconds"], q["end_seconds"], vbit, touching)
                if conflict is not None:
                    human_conflicts.append(conflict)
        elif inherited is not None:
            is_vocal = bool(inherited)
        else:
            is_vocal = bool(vbit)
            conflict = vocal_conflict(q["quadrature"], q["start_seconds"], q["end_seconds"], vbit, touching)
            if conflict is not None:
                human_conflicts.append(conflict)
        mid_chroma, mid_w = hc.weighted_chroma_vector(track, "midhigh", q["start_seconds"], q["end_seconds"])
        low_chroma, low_w = hc.weighted_chroma_vector(track, "low", q["start_seconds"], q["end_seconds"])
        mid_fit = hc._band_fit(mid_chroma)
        low_fit = hc._band_fit(low_chroma)
        midhigh_empty = mid_w <= 1e-9
        digit, _arc_name, reason = hc.decide_color(mid_fit, low_fit, midhigh_empty)
        color_digit = "0" if is_vocal else digit
        state_bits = f"{color_digit}{1 if is_vocal else 0}0"
        rows.append({"quadrature": q["quadrature"], "start_seconds": q["start_seconds"],
                     "end_seconds": q["end_seconds"], "state_bits": state_bits})
        if is_vocal:
            continue
        window = {"start_seconds": q["start_seconds"], "end_seconds": q["end_seconds"], "quadratures": [q["quadrature"]]}
        if reason == "midhigh_empty_low_confident":
            low_fb.append(window)
        for bandname, fit in (("midhigh", mid_fit), ("low", low_fit)):
            if bandname in _decisive_bands(reason, midhigh_empty) and fit.near_ties >= 2 and _has_nonadjacent_tie(fit.arc_scores):
                nonadj.append(window)
                break
    return {"rows": rows, "vocal_meta": vocal_meta, "nonadjacent_tie": nonadj, "low_band_fallback": low_fb,
            "human_vocal_conflicts": human_conflicts, "human_vocal_replaced": replaced, "human_vocal_questions": asked}


HARM_SCHEME = "HARM"


def tag_harm_cues(cues: list[dict]) -> list[dict]:
    """The ONE place a cue gets its ``state_scheme`` - called on the final output of build_harm_plan(), whatever path
    produced the cues (plain, compressed by cue_plan_adapter_v1, or the unresolvable list). 2026-12-07: the compressed
    path used to hand back cues WITHOUT the tag and Review's old H/V/R validator then called 39 healthy plans "estado
    inválido" (and, by returning early, hid their other doubts)."""
    return [{**c, "state_scheme": HARM_SCHEME} for c in cues]


def validate_harm_plan(plan: dict) -> list[str]:
    """The ONLY plan validator: HARM. Returns the problems found (empty = valid). A plan that fails this never reaches
    Review - the batch records it as a system error (harm_library_batch_v1.process_track: error_real, plan status FALLO)."""
    if plan.get("blocked"):
        return []  # an unresolved compás has no cues to validate: it is a question, not a plan
    problems = []
    for i, c in enumerate(plan.get("projected_cues") or []):
        if c.get("state_scheme") != HARM_SCHEME:
            problems.append(f"cue {i}: state_scheme {c.get('state_scheme')!r}, expected {HARM_SCHEME!r}")
        if c.get("state_bits") not in HARM_COLOR_INT:
            problems.append(f"cue {i}: state_bits {c.get('state_bits')!r} is not a HARM state")
        if c.get("start_seconds") is None:
            problems.append(f"cue {i}: no start_seconds")
    return problems


def plan_from_rows(rows: list[dict], forced_starts: tuple = ()) -> tuple[list[dict], int]:
    """Step 5: rows (one per quadrature, already colored) -> compressed runs -> project_state_runs() ->
    projected cues. Returns (projected_cues, n_removed_by_compression).

    forced_starts (2026-11-11, Secciones de energía): real quadrature NUMBERS (rows[i]["quadrature"]) where
    a human-marked section boundary must start its own run, even when the color on both sides is identical
    - that run is marked "protected" so project_state_runs()'s own excursion-removal compression can never
    delete it silently."""
    forced = set(forced_starts)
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
    removed, cues = project_state_runs(runs, protect_vocal_transitions=True)
    projected_cues = []
    for c in cues:
        color_label = _LABEL_BY_INT[HARM_COLOR_INT[c["state_bits"]]]
        entry = {"start_seconds": c["start_seconds"], "quadrature": c["quadrature"], "state_bits": c["state_bits"],
                 "color": color_label, "source_runs": c["source_runs"]}
        if c.get("is_first_section"):
            entry["is_first_section"] = True
        projected_cues.append(entry)
    return projected_cues, len(removed)


def build_harm_plan(path: str, grid: list[dict], cue0_ms: float, n_quadratures: int,
                    native_vocal: list[dict], first_audible_ms: float | None = None,
                    human_vocal_answers: list[dict] = (),
                    human_bar_residue: int | None = None, human_phrase_residue: int | None = None,
                    precomputed_anchors: tuple | None = None, precomputed_track=None,
                    human_section_decisions: dict | None = None) -> dict:
    """The one entry point. Returns a plan dict - never writes anywhere.

    {"blocked": bool, "unified_phase": {...}, "windows": [...] | None, "projected_cues": [...] | None,
     "harm_review_flags": {...} | None, "harm_compressed": bool | None, "vocal_meta": [...] | None,
     "human_vocal_conflicts": [...] | None, "rows": [...] | None, "cue_plan_status": str | None,
     "cue_plan_detail": dict | None}

    2026-11-11: ``rows`` (the real per-quadrature sequence color_and_vocal() computed - human voice
    answers already applied, before any run-merging) is now always carried through, persisted alongside
    the plan, so a later real write can re-run compression with a smaller cap (K dinámico - reserving
    slots for the user's own kept cues) without ever re-analyzing audio. ``cue_plan_status`` is None when
    projected_cues already fit under MAX_REKORDBOX_MEMORY_CUES (unchanged from before this round - the
    164 real tracks already fitting today keep an identical ``projected_cues``), "comprimido" when
    cue_plan_adapter_v1.compress_harm_quadratures() found a fit, or "irresoluble" when it could not without
    hiding voice or a >=2-step color jump - in that case ``projected_cues`` is the UNCOMPRESSED list
    (same as before this round). ``cue_plan_detail`` carries cue_plan_v1's own raw plan (sections, cost,
    hidden quadratures with their distance from what's shown, voice bridges and what they covered) for
    EITHER non-None status, not just "irresoluble" - "lo comprimido se informa siempre, nunca en
    silencio," never a silent compression nobody can see.

    2026-11-02 (plan A4, cierre): phrase_rule_ok removed entirely - bloqueante frase severity now comes
    unconditionally from unified_phase_v1's own phrase_status (see resolve_phase()'s docstring).

    ``blocked`` is True only when the COMPÁS itself is unresolved (bar_status "insuficiente"/"conflicto",
    U5) - there is no validated origin to build windows from at all. A bloqueante FRASE doubt with an
    already-confirmado/autocorregido compás does NOT block building the plan: windows only depend on the
    resolved origin (compás), never on frase grouping - the frase doubt stays visible in the returned
    unified_phase dict (severity "bloqueante") for the caller to show as its own "escuchá y confirmá", same
    as today's UNIFIED_PHASE flag, never silently dropped (real case: Mago - bar_status confirmado, frase
    bloqueante - a real candidate plan IS built, with the frase doubt carried through, not blocked).

    ``unified_phase["delta"]`` is the HISTORICAL correction unified_phase_v1.resolve() computed relative to
    o_cur - informational only, for display/audit. ``unified_phase["production_delta"]`` is ALWAYS 0 and is
    the one any caller persisting this plan for rekordbox_sync/track_plan_v1 to read MUST use: this plan's
    cue times are already built directly from ``origin`` (quadrature_windows/derive_cue_times), so from
    track_plan_v1._o_cur()'s perspective (which re-derives o_cur fresh from cue 0's own stored time) o_cur
    will already equal origin - adding the historical delta on top again would double-apply the same
    correction (2026-10-30 real bug: Laroz & Yuvee, delta=+8 stored verbatim, SNAP_FAILED "offset -8" on
    write - the guard correctly caught the double-correction, which is exactly what it is for).

    ``human_bar_residue`` / ``human_phrase_residue`` (2026-11-02, plan A3 - replaces the 2026-10-31
    ``human_origin_override``, real cases Julian Millan/Behind The Wheel): a closed human_decisions_v1
    decision, passed straight through to ``resolve_phase()`` -> ``unified_phase_v1.resolve()`` as one more
    SOURCE, never a bypass of the resolver - the previous ``human_origin_override`` shortcut was exactly
    the kind of second, parallel decision path this whole session has been eliminating one by one. A human
    bar vote resolves bar_status to "confirmado" and un-blocks "insuficiente"/"conflicto" from inside the
    resolver itself; a human phrase vote resolves phrase_status the same way at its own level, without
    touching the bar residue (U3). The caller (never this module) is responsible for reading
    human_decisions_v1 and translating a stored decision into these residues - same dependency-injection
    pattern human_vocal_answers already uses, so this module still never reads any file on its own.

    precomputed_anchors / precomputed_track (2026-11-04, Bloque D point 1d): pass-through to
    resolve_phase()/color_and_vocal() - the caller's own cached results for the two genuinely expensive,
    purely audio-dependent steps (compute_anchors()/harmonic_compat_color_v1.analyze_track()), when
    nothing those depend on has changed. None (default, for both) computes everything fresh, exactly as
    before these parameters existed - this module still never writes to disk itself.

    human_section_decisions (2026-11-11, Secciones de energía, Fase 1): human_decisions_v1.
    section_decisions()'s own output (dict tipo -> latest closed 'seccion' decision, or None) - mapped
    here, once the real origin/windows are known, into forced cuadratura cuts (map_section_boundaries())
    that plan_from_rows()/_compress_if_over_limit() must never merge across. The result is carried back as
    ``section_plan`` (``{"boundaries", "order_conflict", "forced_quadratures"}``) so the caller can mark
    consumption and Review can show exactly which marks landed where - never silently."""
    decision, anchors, o_cur, residue, grid_sorted = resolve_phase(
        path, grid, cue0_ms, first_audible_ms,
        human_bar_residue=human_bar_residue, human_phrase_residue=human_phrase_residue,
        precomputed_anchors=precomputed_anchors)
    origin = decision.origin
    up_dict = {"origin": origin, "delta": decision.delta, "production_delta": 0,
               "bar_status": decision.bar_status, "phrase_status": decision.phrase_status,
               "severity": decision.severity, "message": decision.message, "support": decision.support,
               "rb_bar_residue": residue, "o_cur": o_cur, "n_anchors": len(anchors),
               "origin_source": "resolver" if human_bar_residue is None else "human_confirmed"}
    if decision.bar_status in ("insuficiente", "conflicto"):
        return {"blocked": True, "unified_phase": up_dict, "windows": None, "projected_cues": None,
                "harm_review_flags": None, "harm_compressed": None, "vocal_meta": None, "human_vocal_conflicts": None,
                "rows": None, "cue_plan_status": None, "cue_plan_detail": None, "section_plan": None}
    windows = quadrature_windows(grid_sorted, origin, n_quadratures)
    section_plan = (map_section_boundaries(human_section_decisions, windows) if human_section_decisions
                    else {"boundaries": [], "order_conflict": False, "forced_quadratures": []})
    forced = tuple(section_plan["forced_quadratures"])
    cv = color_and_vocal(path, windows, native_vocal, human_vocal_answers, precomputed_track=precomputed_track)
    projected_cues, n_removed = plan_from_rows(cv["rows"], forced_starts=forced)
    projected_cues, cue_plan_status, cue_plan_detail = _compress_if_over_limit(cv["rows"], projected_cues, forced_starts=forced)
    projected_cues = tag_harm_cues(projected_cues)  # the one place the scheme is set (see tag_harm_cues)
    harm_review_flags = {}
    if cv["nonadjacent_tie"]:
        harm_review_flags["nonadjacent_tie"] = cv["nonadjacent_tie"]
    if cv["low_band_fallback"]:
        harm_review_flags["low_band_fallback"] = cv["low_band_fallback"]
    return {"blocked": False, "unified_phase": up_dict, "windows": windows, "projected_cues": projected_cues,
            "harm_review_flags": harm_review_flags, "harm_compressed": n_removed > 0, "vocal_meta": cv["vocal_meta"],
            "human_vocal_replaced": cv.get("human_vocal_replaced", []), "human_vocal_questions": cv.get("human_vocal_questions", []),
            "rows": cv["rows"], "cue_plan_status": cue_plan_status, "cue_plan_detail": cue_plan_detail,
            "human_vocal_conflicts": cv["human_vocal_conflicts"], "section_plan": section_plan}
