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

import bisect
import statistics
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from src.rekordbox_memorycue_colors import PRODUCT_STATE_COLOR_BY_BITS
from src.rekordbox_pqtz import snap_cues_to_downbeat, snap_cues_to_pqtz
from bar_positions import Locator, bar_pulse_label
from cue_times_v1 import derive_cue_times  # noqa: E402

LARGE_OFFSET_MS = 50.0
CUE_LIMIT = 10
TIE_MS = 20.0  # two downbeats equally near (difference below this) = ambiguous

BLOCKER, REVIEW, INFO = "blocker", "review", "info"
BLOCKER_CODES = ("NOT_IN_REKORDBOX", "NO_GRID", "NO_CUES", "SNAP_FAILED", "STATE_BITS_INVALID")
# FEW_CUES removed entirely (2026-10-21, user decision - see compute_flags()): it only ever duplicated `n`
# (already available for OVER_LIMIT and anything else that needs a cue count) behind a flag object nothing read
# once it stopped blocking approval. No dead branch kept around for a hypothetical future use. PHASE_DISAGREEMENT,
# PHRASE_NO_ANCHOR, EMPTY_INTRO and PHRASE_UNCERTAIN (2026-10-21, FRENTE 2) are replaced entirely by UNIFIED_PHASE
# - see scripts/product/unified_phase_v1.py and compute_flags()'s own comment at the call site.
REVIEW_CODES = ("SHIFT_AMBIGUOUS", "LARGE_OFFSET", "OVER_LIMIT", "UNIFIED_PHASE", "VOCAL_ANSWER_CHANGED", "VOCAL_QUESTIONS_PENDING",
                "MELODY_CONFUSION", "MELODY_BRIEF", "QUESTION_ANSWER_CHANGED", "KICK_FILTER_POSSIBLE", "RHYTHM_EDGE", "CONTEXT_UNREADABLE", "MELODY_PENDING", "RHYTHM_BANDS_PENDING")
# INFO severity remains possible (UNIFIED_PHASE downgrades to it for a visible-but-non-blocking autocorrection -
# see compute_flags()) - there is just no flag code whose severity is ALWAYS info any more.
ANSWER_KIND_ES = {"melody": "melodía", "rhythm": "ritmo"}
MELODY_REASON_ES = {"grave": "grave", "nota_fija": "nota fija", "debil": "débil"}

# ---- phrase rule ---------------------------------------------------------------------------------
PHRASE_BARS = 8  # a phrase = 8 bars = 32 pulses (the analyzer's quadrature)
MAX_PHRASE_SHIFT_BEATS = 3  # the rule never moves a cue further than this from the beat it snapped to
ANCHOR_TOLERANCE_MS = 60.0  # the first audible sound must sit this close to a Rekordbox bar start


def evaluate_phrase_rule(cue_ms_list: list[float], grid: list[dict] | None, first_audible_ms: float | None) -> dict:
    """Phrase rule: align every cue to a bar start (beat_in_bar == 1) whose bar number is congruent, mod 8,
    to the bar where the FIRST AUDIBLE SOUND falls (the anchor), using ONE constant shift in pulses.

    The analyzer's beat 1 can sit in an empty intro, so all its cues land the same number of pulses away from a
    Rekordbox bar start (dreams: 24.3, 40.3 ... -> 25.1, 41.1 ...). The nearest-downbeat snap then falls into the
    +-2 tie. The rule only decides phase/ties: it never moves a cue more than MAX_PHRASE_SHIFT_BEATS from the beat
    it snapped to, never touches colours or the number of cues.

    status: ALIGNED (one clear shift, applied automatically, high confidence) | UNCERTAIN (anchor ok but no single
    consistent shift: not moved) | NO_ANCHOR (no readable audio, or the first sound is not on a bar start: rule not
    applied) | NO_DATA (nothing to align).
    """
    res = {"status": "NO_DATA", "reason": "", "anchor_bar": None, "shift_beats": None, "confidence": None, "cues": []}
    if not cue_ms_list or not grid:
        res["reason"] = "No hay cues o no hay grilla."
        return res
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            simple = snap_cues_to_pqtz(cue_ms_list, grid)
    except ValueError as exc:
        res["reason"] = f"Los cues no se alinean con la grilla ({exc})."
        return res
    if first_audible_ms is None:
        res.update(status="NO_ANCHOR", reason="No pude leer el audio para encontrar el primer sonido.")
        return res
    loc = Locator(grid)
    k = loc.nearest_index(first_audible_ms)
    offset = first_audible_ms - loc.times[k]
    if loc.bib[k] != 1 or abs(offset) > ANCHOR_TOLERANCE_MS:
        res.update(status="NO_ANCHOR", reason=f"El primer sonido no cae en un inicio de compás de Rekordbox (cae en {bar_pulse_label(loc.bar[k], loc.bib[k]).lower()}).")
        return res
    anchor = loc.bar[k]
    res["anchor_bar"] = anchor
    positions = [loc.nearest_index(x["pqtz_ms"]) for x in simple]
    good = []
    for shift in range(-MAX_PHRASE_SHIFT_BEATS, MAX_PHRASE_SHIFT_BEATS + 1):
        targets = [p + shift for p in positions]
        if all(0 <= q < len(loc.times) and loc.bib[q] == 1 and (loc.bar[q] - anchor) % PHRASE_BARS == 0 for q in targets) and len(set(targets)) == len(targets):
            good.append(shift)
    if len(good) != 1:
        res.update(status="UNCERTAIN", reason=("Ningún corrimiento único deja todos los cues al inicio de una frase "
                                                f"(compás {anchor} + múltiplos de {PHRASE_BARS}).") if not good else "Hay más de un corrimiento posible.")
        return res
    shift = good[0]
    res.update(status="ALIGNED", shift_beats=shift, confidence="high",
               reason=f"Alineado a la frase (ancla: compás {anchor}, primer sonido): los cues se corren {shift:+d} pulsos.")
    for i, (x, p) in enumerate(zip(simple, positions)):
        q = p + shift
        res["cues"].append({"index": i, "input_ms": x["input_ms"], "simple_ms": x["pqtz_ms"], "pqtz_ms": loc.times[q], "beat_in_bar": 1,
                            "bar": loc.bar[q], "shift_beats": shift, "offset_ms": x["offset_ms"]})
    return res


def _flag(code: str, severity: str, reason: str, **data) -> dict:
    return {"code": code, "severity": severity, "reason_es": reason, "data": data}


def _mm_ss(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60}:{s % 60:02d}"


def _tie(cue_ms_list: list[float], grid: list[dict]) -> bool:
    """True if any cue is (almost) equally close to two consecutive downbeats."""
    times = sorted(int(b["time_ms"]) for b in grid if int(b["beat_in_bar"]) == 1)
    for ms in cue_ms_list:
        j = bisect.bisect_left(times, ms)
        if 0 < j < len(times) and abs((ms - times[j - 1]) - (times[j] - ms)) < TIE_MS:
            return True
    return False


def compute_flags(plan: dict, grid: list[dict] | None, *, in_rekordbox: bool = True,
                  first_audible_ms: float | None = None) -> list[dict]:
    """Flags for one track. ``plan`` = {cues:[{start_seconds, state_bits, ...}]}."""
    cues = plan.get("cues") or []
    n = len(cues)
    flags: list[dict] = []
    if plan.get("context_unreadable"):  # docs/PENDIENTES.md: never a silent fallback to frozen cues
        flags.append(_flag("CONTEXT_UNREADABLE", REVIEW,
                           "No se pudo leer el análisis de este tema: se muestran cues guardadas, sin tus respuestas ni la regla actual. "
                           + plan["context_unreadable"]))
    # Auto-pipeline diagnostic (2026-10-05): the chained Melody / other-bands stages of analyze_new_library_track_v1.py
    # failed for this track's own analysis run - never confused with "este tema no tiene melodía" (that case has no
    # flag at all, by design: see docs/MELODY_V1.md). Never a blocker, never part of the decision fingerprint.
    if plan.get("melody_pending"):
        flags.append(_flag("MELODY_PENDING", REVIEW, "El análisis automático de Melodía falló para este tema: todavía no se pudo calcular. Podés reintentar re-analizando el tema."))
    if plan.get("rhythm_bands_pending"):
        flags.append(_flag("RHYTHM_BANDS_PENDING", REVIEW, "El análisis automático de las otras bandas de percusión falló para este tema: sin esto no se puede detectar «Posible filtro de kick». Podés reintentar re-analizando el tema."))
    if not in_rekordbox:
        flags.append(_flag("NOT_IN_REKORDBOX", BLOCKER, "Importá el track en Rekordbox y esperá a que analice."))
    elif not grid:
        flags.append(_flag("NO_GRID", BLOCKER, "Rekordbox todavía no tiene la grilla de beats de este track: esperá a que termine de analizar."))
    if n == 0:
        flags.append(_flag("NO_CUES", BLOCKER, "El análisis no propone ningún cue para este track."))
    if any(c.get("state_bits") not in PRODUCT_STATE_COLOR_BY_BITS for c in cues):
        flags.append(_flag("STATE_BITS_INVALID", BLOCKER, "Hay cues con un estado inválido: hay que re-analizar el track."))
    if n > CUE_LIMIT:
        flags.append(_flag("OVER_LIMIT", REVIEW, f"Se proponen {n} cues y Rekordbox admite {CUE_LIMIT}: elegí cuáles quitar.", cues=n))
    if plan.get("vocal_changed") and plan.get("answer_kinds"):  # melody/rhythm answers took part (Preguntas)
        kinds = " y ".join(ANSWER_KIND_ES.get(k, k) for k in plan["answer_kinds"])
        flags.append(_flag("QUESTION_ANSWER_CHANGED", REVIEW, f"Cambió por tus respuestas de {kinds}: mirá la vista previa (antes y después) y aprobalo de nuevo.",
                           base_cues=len(plan.get("vocal_base_cues") or []), cues=n, kinds=plan["answer_kinds"]))
    elif plan.get("vocal_changed"):  # the cues were recomputed from the user's vocal answers (never written on their own)
        flags.append(_flag("VOCAL_ANSWER_CHANGED", REVIEW, "Cambió por tu respuesta de voz: mirá la vista previa (antes y después) y aprobalo de nuevo.",
                           base_cues=len(plan.get("vocal_base_cues") or []), cues=n))
    if plan.get("vocal_pending"):  # has doubtful vocal quadratures with no current answer - separate from vocal_changed above
        flags.append(_flag("VOCAL_QUESTIONS_PENDING", REVIEW, "Tiene preguntas de voz sin responder en «Vocales»: contestalas antes de aprobar sin dudas."))
    melody = plan.get("melody_flags") or {}  # Melody V1 review windows (melody_rule_v1.review_flags), only on melody tracks
    if melody.get("confusion"):
        where = ", ".join(f"{_mm_ss(w['start_seconds'])} ({', '.join(MELODY_REASON_ES.get(r, r) for r in w['reasons'])})" for w in melody["confusion"])
        flags.append(_flag("MELODY_CONFUSION", REVIEW, f"Posible confusión de melodía en {where}: confirmá por oído que es una melodía.",
                           windows=melody["confusion"]))
    if melody.get("brief"):
        where = ", ".join(f"{_mm_ss(w['start_seconds'])}–{_mm_ss(w['end_seconds'])}" for w in melody["brief"])
        flags.append(_flag("MELODY_BRIEF", REVIEW, f"Evidencia breve de melodía en {where}: escuchá la ventana completa para confirmarla.",
                           windows=melody["brief"]))
    # "Human ear" rhythm flags (docs/REVIEW_FLAGS_HUMAN_EAR_V1.md) - never a blocker, never part of the fingerprint.
    rhythm = plan.get("rhythm_review_flags") or {}
    if rhythm.get("kick_filter"):
        where = ", ".join(_mm_ss(w["start_seconds"]) for w in rhythm["kick_filter"])
        flags.append(_flag("KICK_FILTER_POSSIBLE", REVIEW,
                           f"Posible filtro de kick en {where}: el kick baja de a poco pero hats y shakers siguen: escuchá si es un filtro.",
                           windows=rhythm["kick_filter"]))
    if rhythm.get("edge"):
        where = ", ".join(_mm_ss(w["start_seconds"]) for w in rhythm["edge"])
        flags.append(_flag("RHYTHM_EDGE", REVIEW, f"El ritmo cambia por muy poco en {where}: escuchá si el cambio es real.",
                           windows=rhythm["edge"]))
    if not (in_rekordbox and grid and n) or any(f["code"] == "STATE_BITS_INVALID" for f in flags):
        return flags
    cue_ms = [float(c["start_seconds"]) * 1000.0 for c in cues]
    # Negative-origin guard (2026-10-21): quadrature 1's start_seconds comes from Anchor V2's own raw beat_times[0],
    # which can be a negative extrapolated leading beat (confirmed on Franky Wah & Hernan Cattaneo - Groovejet) -
    # pure time arithmetic on the analyzer's own clock, never validated against Rekordbox's real grid. This never
    # touches build_quadratures()/the analyzer clock (frozen, "no tunees Beat-1"): it only replaces the HANDFUL of
    # already-negative cue_ms values, here at the snap site, by deriving them from the Rekordbox grid directly
    # (grid[origin + quadrature*CUADRATURA], scripts/product/cue_times_v1.derive_cue_times - index-based, so it
    # cannot produce a negative/off-grid time). Gated on bar_status in ("confirmado", "autocorregido") so a track
    # with no real confirming anchor (e.g. Sadra - Sumatra, zero anchors, bar_status "sin_verificar") is NEVER
    # silently patched this way - it still falls through to the ordinary SNAP_FAILED block below.
    up_for_origin = plan.get("unified_phase")
    if up_for_origin and up_for_origin.get("bar_status") in ("confirmado", "autocorregido") and any(ms < 0 for ms in cue_ms):
        grid_seconds = [float(r["time_ms"]) / 1000.0 for r in sorted(grid, key=lambda r: r["time_ms"])]
        section_starts = [c.get("quadrature") - 1 if c.get("quadrature") else None for c in cues]
        if all(s is not None for s in section_starts):
            try:
                derived = derive_cue_times(grid_seconds, up_for_origin["origin"], section_starts)
                cue_ms = [t * 1000.0 if cue_ms[i] < 0 else cue_ms[i] for i, (_, t) in enumerate(derived)]
            except IndexError:
                pass  # leave cue_ms as-is; the ordinary SNAP_FAILED path below still catches it
    try:
        res = snap_cues_to_downbeat(cue_ms, grid)
    except ValueError as exc:
        flags.append(_flag("SNAP_FAILED", BLOCKER, f"Los cues no se pueden alinear con la grilla de Rekordbox ({exc}).", error=str(exc)))
        return flags
    offset = statistics.median(c["offset_ms"] for c in res["cues"])
    shifts = res["shifts"]
    if abs(offset) > LARGE_OFFSET_MS:
        flags.append(_flag("LARGE_OFFSET", REVIEW,
                           f"Los cues quedan a {abs(offset):.0f} ms del beat de Rekordbox (más de {LARGE_OFFSET_MS:.0f} ms).",
                           median_offset_ms=round(offset, 1)))
    if any(abs(s) == 2 for s in shifts) or not res["phase_consistent"] or _tie(cue_ms, grid):
        flags.append(_flag("SHIFT_AMBIGUOUS", REVIEW,
                           "No está claro a qué compás pertenece el cue (queda a 2 pulsos de dos inicios de compás, o los cues no coinciden entre sí).",
                           shifts=shifts))
    # UNIFIED_PHASE (2026-10-21, FRENTE 2): replaces PHASE_DISAGREEMENT, PHRASE_NO_ANCHOR, EMPTY_INTRO and
    # PHRASE_UNCERTAIN with ONE decision from scripts/product/unified_phase_v1.resolve() - two strict levels
    # (compás mod 4, then frase mod 16, only once compás is resolved), >=2 independent anchors required to ever
    # move anything, every correction visible (never silent). compute_flags() is pure/audio-free, so the Decision
    # itself (never raw anchors) is precomputed offline and passed through plan["unified_phase"] - same pattern
    # harm_review_flags/phrase_kick_support already use for anything that needs real audio.
    up = plan.get("unified_phase")
    if up and up["severity"] != "ninguna":
        flags.append(_flag("UNIFIED_PHASE", REVIEW if up["severity"] == "bloqueante" else INFO, up["message"],
                           bar_status=up["bar_status"], phrase_status=up["phrase_status"]))
    return flags


def summarize(flags: list[dict]) -> dict:
    """Blockers / review reasons, auto-eligibility and a 'how doubtful' score for sorting. An INFO-severity flag
    (e.g. UNIFIED_PHASE for a visible but non-blocking autocorrection) is shown like any other chip but never
    counts as a doubt - it doesn't block auto_eligible and doesn't add to doubt_score."""
    blockers = [f["code"] for f in flags if f["severity"] == BLOCKER]
    reviews = [f["code"] for f in flags if f["severity"] == REVIEW]
    return {"blockers": blockers, "reviews": reviews, "auto_eligible": not (blockers or reviews),
            "doubt_score": 100 * len(blockers) + 10 * len(reviews)}
