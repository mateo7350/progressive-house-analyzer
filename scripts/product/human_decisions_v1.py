"""human_decisions_v1 (2026-10-30, extended 2026-11-02 - plan block A1/A2): ONE store, one reader, one
writer for every human decision the Review command collects - the format build_harm_plan() reads in place
of re-deriving "did the human answer this" from ad-hoc per-feature files.

Why a new store instead of extending vocal_answers/review_decisions: both of those record decisions as
relative to a PLAN THAT NO LONGER EXISTS once the track is recomputed - vocal_answers by quadrature NUMBER,
review_decisions.global_shift as a +N bars offset relative to an old mechanism. Translating a RELATIVE
decision into a new coordinate system is exactly where the global_shift bug came from (2026-10-30: comparing
at the wrong granularity made a real correction look like a no-op). This store records every decision in
ABSOLUTE terms instead - a real grid beat index and a real second, the grid's own fingerprint (so a change in
the grid itself is detectable, never silently assumed unchanged), which plan/origin it was asked against,
the specific "tipo" within its level, and when - so there is nothing to "translate" except locating that same
absolute position in a new plan (always possible, never ambiguous, never silently wrong).

Fields (2026-11-02, plan A1):
  kind: nivel - one of KINDS (voz, frase, compas, cue).
  tipo: the specific decision within that level - free text, kind-specific (e.g. "respuesta" for voz,
    "confirmacion" for compas/frase, "eliminado"/"movido"/"fijado" for cue). Never validated against a fixed
    set here - this module stores decisions, it does not own the vocabulary of every feature that writes
    them; a consumer that cares about a specific tipo filters for it itself.
  grid_beat_index / seconds / end_seconds: absolute position(s), never relative.
  grid_fingerprint: hash of the grid this decision was asked against (see grid_fingerprint() below) - a
    consumer comparing this against today's grid's own fingerprint can tell whether the grid changed since
    the question was asked, without re-deriving anything about WHAT changed.
  asked_against_origin: the plan's resolved origin at ask time - informational, same role as before.
  decision_id: unique id for this entry, used by A2's consumption tracking (mark_consumption()/
    unconsumed_decisions()) - a decision nobody marks as used is a system error, not a review flag.
  consumed_status: "unconsumed" (default) | "respetada" | "conflicto" - set by mark_consumption(), never by
    record() itself (the writer does not know yet who, if anyone, will use this decision).

Two closing answers, explicitly different:
  - "no_se_puede" ("no se puede saber"): a real, final answer - the conservative default is adopted and the
    question never needs asking again (never re-opened unless there is a real contradiction later).
  - "no_se_por_ahora" ("no sé por ahora"): explicitly NOT an answer - stays pending, stays in the listening
    list, is asked again next time the command runs.

Never writes to Rekordbox. Writes only this module's own JSON store, atomically (tmp file + os.replace) with
a timestamped backup of whatever was there before.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
from pha_data_paths_v1 import HUMAN_DECISIONS_DIR as DEFAULT_STORE_DIR  # noqa: E402
import decision_origin_v1 as dor  # noqa: E402

KINDS = ("voz", "frase", "compas", "cue", "seccion")
CLOSING_ANSWERS = ("no_se_puede",)  # closes the question, adopts the conservative default, leaves Review
PENDING_ANSWERS = ("no_se_por_ahora",)  # explicitly not an answer - stays pending, stays in the list
CONSUMED_STATUSES = ("unconsumed", "respetada", "conflicto")

# 2026-11-11 (Secciones de energía, Fase 1): the 4 transitions between mate's 5 fixed energy sections
# (Intro -> Build Up -> Main -> Build Down -> Outro, no repetition, no separate "start of Intro" marker -
# that is the track's own start). Each tipo's answer is "marcado" (a real absolute position, same fields as
# every other kind) or "no_existe" (this track has no such transition, e.g. no clear Build Up) - both close
# the question, same as "si"/"no" elsewhere; "no_se_por_ahora" still stays pending.
SECCION_TIPOS = ("intro_buildup", "buildup_main", "main_builddown", "builddown_outro")
SECCION_ANSWERS = ("marcado", "no_existe")

# 2026-12-09: a person's answer to "the new plan puts a cue where you had deleted one" (tipo CUE_CONFLICT_TIPO, kind "cue").
# "mantener_borrado": the plan drops that cue (their delete is honoured); "aceptar_nuevo": their old delete is revoked
# (the legacy review_decisions document is NOT edited - this newer decision is what overrides it, and it is append-only).
CUE_CONFLICT_TIPO = "conflicto_borrado"
CUE_CONFLICT_ANSWERS = ("mantener_borrado", "aceptar_nuevo")
# 2026-12-12: "Quitar" on a cue in Review. A delete is a decision about a POSITION (seconds + grid beat + grid fingerprint + the
# colour the deleted cue had), never a number in a list: the plan is rebuilt and the list changes under it.
CUE_DELETE_TIPO = "borrado"
# Why a hand-moved/pinned cue or an old phase shift is REPLACED by the new plan (shown in "Qué decidió PHA", never asked). The real reason:
# HARM does not admit cues pinned by hand - it derives every cue from the track's structure, so there is nothing for a hand-placed cue to attach to.
# a compás/frase answer the new plan could not follow: said once, with its reason (shown in "Qué decidió PHA", and what makes the
# conflict VISIBLE for the no-silent-conflicts invariant)
PHASE_REPLACED_REASON = {
    "stale": {
        "compas": "Tu respuesta de compás es de antes de que cambiara la grilla o el análisis, así que ya no aplica: PHA usó el compás que calcula ahora.",
        "frase": "Tu respuesta de frase es de antes de que cambiara la grilla, el análisis o el compás, así que ya no aplica: PHA usó la frase que calcula ahora.",
    },
    "bar_conflict": {
        "compas": "Tu respuesta de compás contradice la grilla actual: PHA usó el compás que calcula ahora.",
        "frase": "Tu respuesta de frase no es compatible con el compás que quedó resuelto: PHA usó la frase que calcula ahora.",
    },
}

CUE_REPLACED_REASON = {
    "move_or_pin_not_reconciled": "Un cue que moviste o fijaste a mano se reemplazó: HARM no admite cues fijados a mano, calcula cada cue desde la estructura del tema.",
    "delete_first_cue": "Habías borrado el primer cue del tema: PHA no lo quita, es el punto de partida (sin él el tema no tendría dónde empezar).",
    "legacy_phase_override_not_reconciled": "Un corrimiento de fase manual de la versión vieja no se usa: HARM no admite correcciones fijadas a mano, la fase la decide con los puntos de apoyo del audio.",
}


def store_dir(override: Path | None = None) -> Path:
    d = override or DEFAULT_STORE_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def _path(content_id: str, directory: Path | None = None) -> Path:
    return store_dir(directory) / f"{content_id}.json"


def grid_fingerprint(grid: list[dict]) -> str:
    """Hash of the grid's own (time_ms, beat_in_bar) sequence, sorted by time - two grids with this same
    fingerprint are, for every purpose a decision cares about, the same grid. Used so a stored decision
    can be checked against today's grid without re-deriving what changed, only whether anything did."""
    rows = sorted((int(b["time_ms"]), int(b["beat_in_bar"])) for b in grid)
    return hashlib.sha256(json.dumps(rows).encode("utf-8")).hexdigest()


def _write(content_id: str, decisions: list[dict], directory: Path | None) -> None:
    path = _path(content_id, directory)
    if path.is_file():
        backup = path.with_name(f"{path.stem}.{datetime.now():%Y%m%d_%H%M%S}.bak{path.suffix}")
        shutil.copy2(path, backup)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps({"content_id": content_id, "decisions": decisions}, indent=2, ensure_ascii=False),
                    encoding="utf-8")
    tmp.replace(path)


def _load_raw(content_id: str, directory: Path | None = None) -> list[dict]:
    path = _path(content_id, directory)
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("decisions", [])


def load(content_id: str, directory: Path | None = None, include_revoked: bool = False) -> list[dict]:
    """All decisions ever recorded for this track, oldest first. Never discarded on recompute - callers
    locate the ones that still apply by TIME against whatever plan they are looking at now.
    2026-12-09: a decision the person UNDID ("Deshacer") stays in the file with ``revoked_at`` (history is never erased) but
    is invisible here - every consumer goes through this one function, so an undone answer simply does not exist for the plan.
    ``include_revoked=True`` is for audit only."""
    decisions = _load_raw(content_id, directory)
    return decisions if include_revoked else [d for d in decisions if not d.get("revoked_at")]


# an answer given in one gesture ("voz_grupo", a Secciones save) is several decisions written within a moment of each other
UNDO_WINDOW_SECONDS = 2.0


def revoke_last(content_id: str, directory: Path | None = None) -> list[dict]:
    """Undoes the person's LAST answer on this track: every live decision recorded directly by the screen (``source`` is None -
    migrated/legacy ones are never touched) within UNDO_WINDOW_SECONDS of the latest one gets ``revoked_at``. Returns what was
    revoked (empty = nothing to undo). Append-only history: nothing is deleted."""
    dor.check(directory or DEFAULT_STORE_DIR)
    decisions = _load_raw(content_id, directory)
    # Secciones marks have their own draft/save flow: "Deshacer" is for answers to QUESTIONS only
    live = [d for d in decisions if not d.get("revoked_at") and d.get("source") is None and d.get("answered_at") and d["kind"] != "seccion"]
    if not live:
        return []
    latest = max(datetime.fromisoformat(d["answered_at"]) for d in live)
    now = datetime.now().isoformat(timespec="seconds")
    revoked = []
    for d in live:
        if (latest - datetime.fromisoformat(d["answered_at"])).total_seconds() <= UNDO_WINDOW_SECONDS:
            d["revoked_at"] = now
            revoked.append(d)
    _write(content_id, decisions, directory)
    return revoked


def record(content_id: str, kind: str, grid_beat_index: int, seconds: float, plan_origin: int,
          question: str, answer: str, conservative_default=None, directory: Path | None = None,
          end_seconds: float | None = None, tipo: str = "respuesta",
          grid_fingerprint_value: str | None = None, source: str | None = None, extra: dict | None = None) -> dict:
    """Appends one decision in absolute terms. Never overwrites a previous decision - a track's full
    history is kept, oldest first; the caller (the Review command) is the one that decides whether a new
    answer at the same position supersedes an old one, this module just stores what happened and when.
    ``source`` (optional): where this decision originally came from (e.g. "vocal_answers_migration_v1",
    "review_decisions_migration_v1") - set by the one-time migration (plan A1), left None for anything
    recorded directly through this module's own writer going forward.
    Atomic write: build the new content fully in memory, back up whatever file exists, then os.replace()
    the real path from a temp file in the same directory (same filesystem, so the replace is atomic)."""
    origin = dor.check(directory or DEFAULT_STORE_DIR)  # before anything touches the store (decision_origin_v1)
    if kind not in KINDS:
        raise ValueError(f"unknown decision kind: {kind!r} (expected one of {KINDS})")
    if (answer not in CLOSING_ANSWERS and answer not in PENDING_ANSWERS
            and answer not in ("si", "no") and answer not in SECCION_ANSWERS and answer not in CUE_CONFLICT_ANSWERS):
        raise ValueError(f"unknown answer: {answer!r}")
    decisions = _load_raw(content_id, directory)
    entry = {"decision_id": uuid.uuid4().hex, "kind": kind, "tipo": tipo,
              "grid_beat_index": int(grid_beat_index), "seconds": float(seconds),
              "end_seconds": float(end_seconds) if end_seconds is not None else None,
              "grid_fingerprint": grid_fingerprint_value,
              "asked_against_origin": int(plan_origin), "question": question, "answer": answer,
              "closes": answer in CLOSING_ANSWERS or answer in ("si", "no") or answer in SECCION_ANSWERS
              or answer in CUE_CONFLICT_ANSWERS,
              "conservative_default": conservative_default, "consumed_status": "unconsumed",
              "source": source, "origin": origin, "answered_at": datetime.now().isoformat(timespec="seconds")}
    entry = {**(extra or {}), **entry}  # ``extra`` adds feature-specific fields, never overrides a base one
    decisions.append(entry)
    _write(content_id, decisions, directory)
    return entry


def mark_consumption(content_id: str, decision_id: str, status: str, directory: Path | None = None) -> dict:
    """A2: whoever USES a decision in a real calculation marks it 'respetada' (the computed result matches
    what the decision implied) or 'conflicto' (it doesn't - the new evidence disagrees with a closed human
    decision, which is itself something that must surface, never be silently overridden). A decision nobody
    ever marks stays 'unconsumed' - see unconsumed_decisions(), the system-error alarm this status feeds."""
    if status not in ("respetada", "conflicto"):
        raise ValueError(f"unknown consumption status: {status!r} (expected 'respetada' or 'conflicto')")
    decisions = _load_raw(content_id, directory)
    for d in decisions:
        if d["decision_id"] == decision_id:
            d["consumed_status"] = status
            _write(content_id, decisions, directory)
            return d
    raise KeyError(f"no decision {decision_id!r} for content_id {content_id!r}")


def unconsumed_decisions(content_id: str, directory: Path | None = None, min_age_seconds: float = 0.0) -> list[dict]:
    """A2's system-error alarm: closed decisions ('closes'=True) nobody has marked as consumed, older than
    min_age_seconds (so a decision recorded moments ago in the same session, before its consumer has had a
    chance to run, is not falsely flagged). Never returns pending ('no_se_por_ahora') decisions - those are
    SUPPOSED to sit unconsumed until answered; only a closed decision with no consumer is an error."""
    now = datetime.now()
    out = []
    for d in load(content_id, directory):
        if not d["closes"] or d["consumed_status"] != "unconsumed":
            continue
        age = (now - datetime.fromisoformat(d["answered_at"])).total_seconds()
        if age >= min_age_seconds:
            out.append(d)
    return out


def pending(content_id: str, directory: Path | None = None) -> list[dict]:
    """Decisions still open ("no_se_por_ahora") - the Review command re-asks these."""
    return [d for d in load(content_id, directory) if not d["closes"]]


def _overlap(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    return max(0.0, min(a_end, b_end) - max(a_start, b_start))


def section_decisions(content_id: str, directory: Path | None = None) -> dict:
    """2026-11-11 (Secciones de energía, Fase 1): the latest closed 'seccion' decision per SECCION_TIPOS
    tipo (or None) - "latest closed wins" is the same rule harm_library_batch_v1._latest_closed() already
    uses for compas/frase, so a fresher real answer naturally supersedes an older one just by being later
    in the oldest-first list. Never filters by answer value - a caller distinguishes "marcado" from
    "no_existe" itself (see build_harm_plan_v1.map_section_boundaries/section_phrase_bonus_residue)."""
    decisions = [d for d in load(content_id, directory) if d["kind"] == "seccion" and d["closes"]]
    out = {}
    for tipo in SECCION_TIPOS:
        matching = [d for d in decisions if d["tipo"] == tipo]
        out[tipo] = matching[-1] if matching else None
    return out


def request_section_remark(content_id: str, reason: str, directory: Path | None = None) -> int:
    """Section marks whose real position was lost (saved snapped to the 8-bar block): they stay in the file as history,
    stop existing for every consumer, and the track says why until they are marked again. Returns how many."""
    decisions = _load_raw(content_id, directory)
    live = [d for d in decisions if d["kind"] == "seccion" and not d.get("revoked_at")]
    for d in live:
        d["revoked_at"] = datetime.now().isoformat(timespec="seconds")
        d["needs_remark"] = reason
    if live:
        _write(content_id, decisions, directory)
    return len(live)


def sections_to_remark(content_id: str, directory: Path | None = None) -> str | None:
    """The reason, while some transition flagged for re-marking has no newer answer."""
    answered = section_decisions(content_id, directory)
    for d in load(content_id, directory, include_revoked=True):
        if d["kind"] == "seccion" and d.get("needs_remark") and answered.get(d["tipo"]) is None:
            return d["needs_remark"]
    return None


# 2026-12-12: a track whose old cue deletes cannot be reconstructed: "listen to it" stays open until the person says they did.
CUE_LISTEN_TIPO = "revisar_escuchando"   # the open marker (does not close)
CUE_LISTENED_TIPO = "revisado"           # the person's "Ya lo revisé"


def pending_listen(content_id: str, directory: Path | None = None) -> dict | None:
    """The open "listen to this track" marker, or None (never recorded, or already answered)."""
    decisions = load(content_id, directory)
    if any(d["kind"] == "cue" and d["tipo"] == CUE_LISTENED_TIPO for d in decisions):
        return None
    return next((d for d in decisions if d["kind"] == "cue" and d["tipo"] == CUE_LISTEN_TIPO), None)


def record_cue_delete(content_id: str, seconds: float, grid_beat_index: int, state_bits: str, grid_fingerprint_value: str | None,
                      plan_origin: int = 0, directory: Path | None = None) -> dict:
    return record(content_id, "cue", grid_beat_index=grid_beat_index, seconds=seconds, plan_origin=plan_origin,
                  question="Quitaste este cue en Review", answer="si", tipo=CUE_DELETE_TIPO,
                  grid_fingerprint_value=grid_fingerprint_value, directory=directory, extra={"state_bits": state_bits})


def cue_deletes(content_id: str, directory: Path | None = None) -> list[dict]:
    """The deletes that currently apply, oldest first: not undone, and not overruled by a later "Aceptar el cue nuevo"."""
    decisions = load(content_id, directory)
    out = []
    for i, d in enumerate(decisions):
        if d["kind"] != "cue" or d["tipo"] != CUE_DELETE_TIPO or not d["closes"]:
            continue
        # "later" is the order in the file (answered_at only has whole seconds): a delete made after "aceptar" applies again
        later = [r for r in decisions[i + 1:] if r["kind"] == "cue" and r["tipo"] == CUE_CONFLICT_TIPO and r["closes"]]
        r = resolution_for(later, d["seconds"])
        if r is None or r["answer"] != "aceptar_nuevo":
            out.append(d)
    return out


def revoke(content_id: str, decision_id: str, reason: str, directory: Path | None = None) -> dict:
    """Takes ONE decision out of use, keeping it in the file with when and why (history is never erased)."""
    dor.check(directory or DEFAULT_STORE_DIR)
    decisions = _load_raw(content_id, directory)
    for d in decisions:
        if d["decision_id"] == decision_id and not d.get("revoked_at"):
            d["revoked_at"] = datetime.now().isoformat(timespec="seconds")
            d["revoked_reason"] = reason
            _write(content_id, decisions, directory)
            return d
    raise KeyError(f"no live decision {decision_id!r} for content_id {content_id!r}")


def cue_conflict_resolutions(content_id: str, directory: Path | None = None) -> list[dict]:
    """Closed answers to cue conflicts, oldest first (the latest one per position wins - see resolution_for())."""
    return [d for d in load(content_id, directory)
            if d["kind"] == "cue" and d["tipo"] == CUE_CONFLICT_TIPO and d["closes"]]


def resolution_for(resolutions: list[dict], human_time: float, tol: float = 1.0) -> dict | None:
    """The latest answer given for the delete the person made at ``human_time`` (matched by TIME, never by number)."""
    match = [r for r in resolutions if abs(float(r["seconds"]) - float(human_time)) <= tol]
    return match[-1] if match else None


def resolved_voice_for_window(content_id: str, window: dict, directory: Path | None = None,
                              tol: float = 0.05):
    """Locates closed 'voz' decisions covering this window's time span, by TIME - union-of-consecutive-
    answers rule: the window inherits a verdict when the FULL span is covered by consistent (same-answer)
    'voz' decisions, one or several together - never when only one decision is required to cover it alone.
    'si'/'no' answers only; 'no_se_puede' records its own conservative default separately and is not itself
    a vocal verdict here."""
    start, end = float(window["start_seconds"]), float(window["end_seconds"])
    duration = end - start
    if duration <= 0:
        return None
    touching = [d for d in load(content_id, directory)
                if d["kind"] == "voz" and d["closes"] and d["answer"] in ("si", "no")
                and d["end_seconds"] is not None and _overlap(start, end, d["seconds"], d["end_seconds"]) > 0]
    if not touching:
        return None
    covered = sum(_overlap(start, end, d["seconds"], d["end_seconds"]) for d in touching)
    verdicts = {d["answer"] for d in touching}
    if len(verdicts) == 1 and covered >= duration - tol:
        return 1 if touching[0]["answer"] == "si" else 0
    return None
