"""review_questions_v1 (2026-11-10, Bloque C8). The real compás-question generator and answer-writer -
ONE source, meant to be reused as a thin layer by both the screen (review_api.py) and any terminal
command, per the project's own standing rule: neither may grow its own decision logic.

Never generates a question without a real, already-tested consumer behind it: a track's own
harm_plan_store_v1 BLOQUEADO status IS build_harm_plan()'s blocking condition for bar_status
"insuficiente"/"conflicto" - answering is exactly what un-blocks it (human_bar_residue ->
unified_phase_v1.resolve() -> bar_status "confirmado", HumanBarPhraseResidueTests), the next time D9
recomputes this track (triggered automatically: answering changes the decisions_fingerprint, which B5
already marks DESACTUALIZADO on its own).

FRASE QUESTIONS, REACTIVATED (2026-11-11, Opus checkpoint point 1/6). Were deliberately not generated
here for a while (2026-11-10 status) pending real, live, end-to-end confirmation that the already-built
consumer (harm_library_batch_v1.human_residues()/build_harm_plan_v1's human_phrase_residue,
unified_phase_v1.resolve()) actually worked on real data, not just a fake modeled on the 3 real cases
(Julian Millán, Behind The Wheel, Chris Cargo - genuine frase-level corrections A1 originally migrated as
kind="compas" with the shift itself silently dropped, fixed by fix_frase_migration_v1.py). That
confirmation happened 2026-11-11: all 3 real decisions recomputed and now mark "respetada", never
"unconsumed" (tests/test_harm_library_batch_v1.py's own real-number test). The only thing that was ever
actually missing is THIS - a Review-facing question for unified_phase.phrase_status == "conflicto"
(open_frase_questions()/answer_frase_question(), below) - build_harm_plan_v1 was never blocking on this by
design (a frase doubt never blocks building the plan, only compás does; see that module's own docstring),
so there was simply nothing to show a user for it before now.

Candidates (2026-11-10, Opus correction): built from the REAL bar_votes + Rekordbox's own vote - never
just bar_candidate_anchor alone, which is None in a genuine "conflicto" (the anchors disagree with EACH
OTHER, not only with Rekordbox - the real cases this round, Four Candles/Deepmind). Using only
bar_candidate_anchor there would silently collapse to a single candidate and hide the real disagreement.
"""
from __future__ import annotations

import json
import subprocess
import time
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import harm_plan_store_v1 as hps  # noqa: E402
import human_decisions_v1 as hd  # noqa: E402
import unified_phase_v1 as up  # noqa: E402
import vocal_conflict_policy_v1 as vcp  # noqa: E402
import bar_positions as bp  # noqa: E402

GRID_CACHE_DIR = ROOT / "data" / "harm_grid_cache"
DEFAULT_VENV_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
DEFAULT_BATCH_SCRIPT = ROOT / "scripts" / "product" / "harm_library_batch_v1.py"


BATCH_BUSY_RETRY_SECONDS = 2.0


def recompute_one_track(content_id: str, python_exe: Path | None = None, script: Path | None = None,
                        store_dir: Path | None = None, decisions_dir: Path | None = None,
                        timeout: float = 600.0) -> dict:
    """2026-11-10 (Bloque C8, "corregí la grilla" path): the one legitimate way to cross the venv
    boundary from review_api.py (pyrekordbox side, no librosa) to actually RECOMPUTE a track (librosa
    side, .venv) in a single command - spawns harm_library_batch_v1.py as a subprocess, same bridge
    pattern this file already uses for ffmpeg. Returns {"ok": bool, "returncode": int, "stdout": str,
    "stderr": str, "timed_out": bool} - never raises for a subprocess failure, the caller decides what to
    tell the user (this function's own job ends at "did the subprocess run and exit cleanly")."""
    cmd = [str(python_exe or DEFAULT_VENV_PYTHON), str(script or DEFAULT_BATCH_SCRIPT),
          "--content-id", str(content_id), "--json"]
    if store_dir is not None:
        cmd += ["--store-dir", str(store_dir)]
    if decisions_dir is not None:
        cmd += ["--decisions-dir", str(decisions_dir)]
    # 2026-12-13: only one batch runs at a time (its lock), and the app plans new tracks in the background: an answer given
    # meanwhile waits for its turn instead of being left without recalculating
    deadline = time.monotonic() + timeout
    while True:
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            return {"ok": False, "returncode": None, "stdout": exc.stdout or "", "stderr": exc.stderr or "",
                   "timed_out": True}
        busy = proc.returncode != 0 and "AnotherRunInProgress" in (proc.stderr or "")
        if not busy or time.monotonic() >= deadline:
            return {"ok": proc.returncode == 0, "returncode": proc.returncode, "stdout": proc.stdout,
                   "stderr": proc.stderr, "timed_out": False}
        time.sleep(BATCH_BUSY_RETRY_SECONDS)


def _load_grid(content_id: str, grid_cache_dir: Path | None = None) -> list[dict] | None:
    path = (grid_cache_dir or GRID_CACHE_DIR) / f"{content_id}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))["grid"]


def _grid_seconds(content_id: str, grid_cache_dir: Path | None = None) -> list[float] | None:
    grid = _load_grid(content_id, grid_cache_dir)
    if grid is None:
        return None
    return [b["time_ms"] / 1000.0 for b in sorted(grid, key=lambda r: r["time_ms"])]


def _mmss(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    m, s = divmod(int(round(seconds)), 60)
    return f"{m}:{s:02d}"


def _label(residue: int, rb, votes: list, anchor) -> str:
    """2026-11-10 (Opus): say WHERE each candidate comes from, not just its number - "Rekordbox + 1
    ancla" vs "1 ancla" lets the user know which evidence backs each option before listening."""
    n_anchor_votes = votes.count(residue)
    parts = []
    if residue == rb:
        parts.append("Rekordbox")
    if n_anchor_votes:
        parts.append(f"{n_anchor_votes} ancla" + ("" if n_anchor_votes == 1 else "s"))
    return " + ".join(parts) if parts else "candidato"


def candidates_for_blocked(blocked_info: dict, content_id: str, grid_cache_dir: Path | None = None) -> list[dict]:
    """Every distinct real residue in play - Rekordbox's own vote, every individual anchor vote (even
    when they disagree with each other), and the single-anchor candidate when one exists (bar_status
    "insuficiente") - deduplicated, in the order a user would want to see them (Rekordbox first). Each
    candidate carries its own absolute ``origin_beat`` (nearest real beat to o_cur with that residue,
    reusing unified_phase_v1._nearest() - never re-derived), a human ``label`` saying where it comes from
    (2026-11-10, Opus: "Rekordbox + 1 ancla" vs "1 ancla", never a bare number) and, when the track's grid
    is cached, the real ``seconds``/``mmss`` to jump to and listen before deciding."""
    support = blocked_info.get("support") or {}
    o_cur = blocked_info.get("o_cur", blocked_info.get("origin", 0))
    rb = support.get("bar_candidate_rb")
    votes = list(support.get("bar_votes") or [])
    anchor = support.get("bar_candidate_anchor")
    residues = []
    for v in ([rb] if rb is not None else []) + votes + ([anchor] if anchor is not None else []):
        if v is not None and v not in residues:
            residues.append(v)
    grid_seconds = _grid_seconds(content_id, grid_cache_dir)
    out = []
    for residue in residues:
        origin = up._nearest(o_cur, residue, up.BAR)
        entry = {"bar_residue": residue, "origin_beat": origin, "is_rekordbox": residue == rb,
                "is_anchor": anchor is not None and residue == anchor,
                "label": _label(residue, rb, votes, anchor)}
        if grid_seconds is not None and 0 <= origin < len(grid_seconds):
            entry["seconds"] = grid_seconds[origin]
            entry["mmss"] = _mmss(entry["seconds"])
            entry["label"] = f"{entry['label']} (en {entry['mmss']})"
        out.append(entry)
    return out


FIX_GRID_EXPLANATION = (
    "Un conflicto entre anclas en distintas partes del tema suele significar que la grilla está corrida "
    "en una sección: revisá el compás 1 en cada candidato de abajo (fijate en los tiempos indicados); si "
    "en uno cae bien y en otro no, lo real es corregir la grilla en Rekordbox, no elegir un candidato - "
    "ningún candidato sería correcto para todo el tema. Corregir la grilla cambia su huella; el track se "
    "recalcula solo en la próxima corrida y esta pregunta se cierra sin que hagas nada más acá."
)


def open_compas_questions(store_dir: Path | None = None, grid_cache_dir: Path | None = None) -> list[dict]:
    """Every track whose CURRENT stored HARM plan is BLOQUEADO - the plan's own status already IS "this
    needs a compás answer"; there is no separate pending/open bookkeeping to go stale. A track that was
    BLOQUEADO yesterday and already answered no longer shows up here once D9 recomputes it (the answer
    changed decisions_fingerprint, which B5 already marks DESACTUALIZADO on its own - next recompute uses
    the human_bar_residue and, per unified_phase_v1.resolve()'s own design, a human vote always resolves
    bar_status to "confirmado")."""
    directory = hps.store_dir(store_dir)
    out = []
    for path in sorted(directory.glob("*.json")):
        if ".bak." in path.name:
            continue
        content_id = path.stem
        doc = hps.load(content_id, store_dir)
        if not doc or not doc.get("blocked_info"):
            continue
        blocked_info = doc["blocked_info"]
        # 2026-11-10 (Opus): "corregí la grilla" goes FIRST, with the explanation - a conflict between
        # anchors often means the grid itself drifted in one section, which no single candidate below can
        # fix for the whole track. This is never written to human_decisions_v1 - the user just fixes the
        # grid in Rekordbox directly; the track's own grid_fingerprint changing is what reopens/closes
        # this question automatically on the next D9 run, same as any other staleness trigger.
        out.append({"content_id": content_id, "kind": "compas", "bar_status": blocked_info["bar_status"],
                   "message": blocked_info.get("message"), "o_cur": blocked_info.get("o_cur"),
                   "fix_grid_option": {"label": "Corregí la grilla en Rekordbox",
                                       "explanation": FIX_GRID_EXPLANATION},
                   "candidates": candidates_for_blocked(blocked_info, content_id, grid_cache_dir)})
    return out


def answer_compas_question(content_id: str, chosen_bar_residue: int, candidates: list[dict],
                           store_dir: Path | None = None, decisions_dir: Path | None = None) -> dict:
    """The ONE writer for a compás answer - human_decisions_v1.record(), never anything else (this is
    what makes review_api.py's cmd_decision a thin layer rather than its own decision path). The chosen
    candidate's own ``origin_beat`` IS the absolute grid_beat_index to store - already real, already the
    nearest beat to o_cur with that residue; nothing here re-derives or guesses a position.

    ``answer`` is "si" when the chosen candidate is Rekordbox's own vote, "no" otherwise - bookkeeping/
    audit label only (same convention review_cli_v1.py's own compás items already use); the resolver
    itself never reads "si"/"no", only grid_beat_index (see unified_phase_v1.resolve()'s human_bar_residue)."""
    chosen = next((c for c in candidates if c["bar_residue"] == chosen_bar_residue), None)
    if chosen is None:
        raise ValueError(f"bar_residue {chosen_bar_residue!r} no es uno de los candidatos reales ofrecidos")
    doc = hps.load(content_id, store_dir)
    blocked_info = (doc or {}).get("blocked_info") or {}
    fp = (doc or {}).get("fingerprints") or {}
    answer = "si" if chosen.get("is_rekordbox") else "no"
    return hd.record(content_id, "compas", grid_beat_index=chosen["origin_beat"],
                     seconds=chosen.get("seconds", 0.0),
                     plan_origin=blocked_info.get("o_cur", blocked_info.get("origin", 0)),
                     question=f"Compás sin resolver ({blocked_info.get('bar_status', '?')}) - "
                              "confirmado por el usuario (C8)",
                     answer=answer, grid_fingerprint_value=fp.get("grid_fingerprint"), directory=decisions_dir)


def candidates_for_phrase_conflict(unified_phase: dict, content_id: str,
                                   grid_cache_dir: Path | None = None) -> list[dict]:
    """2026-11-11 (Opus checkpoint, points 1/6 - the missing review-facing half of a mechanism that
    already consumes real frase decisions, see tests/test_harm_library_batch_v1.py and the 3 real cases
    fix_frase_migration_v1.py corrected). Every distinct real phrase-level vote among kicks
    (unified_phase_v1.resolve()'s own support["phrase_votes"], added this same round for exactly this) -
    deduplicated, each mapped to its real absolute origin_beat (nearest to the already-confirmed
    bar_origin with that residue mod PHRASE, same _nearest() unified_phase_v1 itself uses - never
    re-derived elsewhere, same "no parallel logic" rule candidates_for_blocked() already follows). No
    Rekordbox-vote concept at phrase level (Rekordbox's own grid has no opinion on where a 4-bar phrase
    starts) - every candidate here is anchor-backed."""
    support = unified_phase.get("support") or {}
    votes = list(support.get("phrase_votes") or [])
    bar_origin = unified_phase.get("origin", 0)
    residues = []
    for v in votes:
        if v not in residues:
            residues.append(v)
    grid_seconds = _grid_seconds(content_id, grid_cache_dir)
    out = []
    for residue in residues:
        origin = up._nearest(bar_origin, residue, up.PHRASE)
        n_votes = votes.count(residue)
        entry = {"phrase_residue": residue, "origin_beat": origin,
                "label": f"{n_votes} ancla" + ("" if n_votes == 1 else "s")}
        if grid_seconds is not None and 0 <= origin < len(grid_seconds):
            entry["seconds"] = grid_seconds[origin]
            entry["mmss"] = _mmss(entry["seconds"])
            entry["label"] = f"{entry['label']} (en {entry['mmss']})"
        out.append(entry)
    return out


def candidates_for_section_vote(vote: dict, content_id: str, grid_cache_dir: Path | None = None) -> list[dict]:
    """2026-12-10 (Secciones con hot cues, step 1): the two answers to "¿la frase arranca acá?" when ONE section mark disagrees
    with the others about where the phrase starts: where the OTHER marks put it, or where this odd mark puts it. Each is a normal
    frase candidate (phrase_residue / origin_beat / seconds), so answering goes through the SAME frase decision as any other
    frase question - no new decision kind, no new consumer. Built only from the plan's own ``section_phrase_vote``."""
    from harm_preview_panel_v1 import SECTION_TRANSITION_LABEL
    grid_seconds = _grid_seconds(content_id, grid_cache_dir)
    residue = vote["residue"]
    marks = vote.get("marks") or []
    agreeing = [m for m in marks if m["beat_index"] % up.PHRASE == residue]
    out = []

    def entry(residue_, beat, fallback_seconds, label):
        e = {"phrase_residue": residue_, "origin_beat": beat, "label": label}
        sec = grid_seconds[beat] if grid_seconds is not None and 0 <= beat < len(grid_seconds) else fallback_seconds
        if sec is not None:
            e["seconds"], e["mmss"] = sec, _mmss(sec)
            e["label"] = f"{label} (en {e['mmss']})"
        return e

    if agreeing:
        out.append(entry(residue, agreeing[0]["beat_index"], agreeing[0]["seconds"],
                         f"Donde la ponen las otras {len(agreeing)} marcas"))
    for dis in vote.get("dissenters") or []:
        out.append(entry(dis["beat_index"] % up.PHRASE, dis["beat_index"], dis.get("seconds"),
                         f"Acá, en la marca «{SECTION_TRANSITION_LABEL.get(dis.get('tipo'), 'sección')}»"))
    return out


def frase_question_state(content_id: str, store_dir: Path | None = None, decisions_dir: Path | None = None,
                         grid_cache_dir: Path | None = None) -> dict | None:
    """THE one place that says whether a track has an open frase question and what it offers: ``{"source", "message",
    "candidates", "origin"}`` or None. Two sources, never both at once (a real conflict wins):
      * "conflicto": unified_phase.phrase_status == "conflicto" (kick votes disagree) - the original question;
      * "marcas": the section marks voted the phrase with ONE odd mark (plan["section_phrase_vote"], 2026-12-10) and the
        person has not answered 'frase' yet - the odd mark is asked about, never moved. A real closed 'frase' decision
        (this answer, or any earlier one) closes it; Deshacer revokes it and the question comes back."""
    doc = hps.load(content_id, store_dir)
    if not doc or not doc.get("plan"):
        return None
    plan = doc["plan"]
    unified_phase = plan.get("unified_phase") or {}
    if unified_phase.get("phrase_status") == "conflicto":
        return {"source": "conflicto", "message": unified_phase.get("message"), "origin": unified_phase.get("origin"),
                "candidates": candidates_for_phrase_conflict(unified_phase, content_id, grid_cache_dir)}
    vote = plan.get("section_phrase_vote") or {}
    if vote.get("status") == "majority" and vote.get("dissenters"):
        if any(d["kind"] == "frase" and d["closes"] for d in hd.load(content_id, decisions_dir)):
            return None
        candidates = candidates_for_section_vote(vote, content_id, grid_cache_dir)
        if len(candidates) >= 2:
            from harm_preview_panel_v1 import SECTION_TRANSITION_LABEL
            dis = vote["dissenters"][0]
            n = int(dis.get("bars_from_phrase_start") or 0)
            context = (f"La marca «{SECTION_TRANSITION_LABEL.get(dis.get('tipo'), 'sección')}» ({_mmss(dis['seconds'])}) está a {n} "
                       f"{'compás' if n == 1 else 'compases'} de un inicio de frase, según las otras marcas. ¿La frase arranca acá?")
            return {"source": "marcas", "message": dis["question"], "context": context, "origin": unified_phase.get("origin"),
                    "candidates": candidates}
    return None


def open_frase_questions(store_dir: Path | None = None, grid_cache_dir: Path | None = None,
                         decisions_dir: Path | None = None) -> list[dict]:
    """2026-11-11 (Opus checkpoint, points 1/6): every track whose CURRENT stored HARM plan is VIGENTE
    (never BLOQUEADO - a frase "conflicto" does NOT block building the plan, see build_harm_plan_v1's own
    docstring: windows only depend on the already-resolved compás, never on frase grouping) but whose
    unified_phase.phrase_status is "conflicto" - unified_phase_v1.resolve()'s own severity=BLOCK for this
    case was always meant to surface as a real question (see that module's U6/U3 docstring), it just never
    had a Review-facing counterpart to open_compas_questions() before this round."""
    directory = hps.store_dir(store_dir)
    out = []
    for path in sorted(directory.glob("*.json")):
        if ".bak." in path.name:
            continue
        content_id = path.stem
        state = frase_question_state(content_id, store_dir, decisions_dir, grid_cache_dir)
        if state is None:
            continue
        out.append({"content_id": content_id, "kind": "frase", "message": state["message"], "origin": state["origin"],
                   "candidates": state["candidates"], "source": state["source"],
                   "context": state.get("context")})
    return out


def answer_compas_unknown(content_id: str, store_dir: Path | None = None, decisions_dir: Path | None = None,
                          grid_cache_dir: Path | None = None) -> dict:
    """"No se puede saber" for a compás question: a real closing answer whose conservative default is the origin the
    track already has in Rekordbox (the candidate marked ``is_rekordbox``, else the plan's own o_cur) - same
    semantics the terminal command gives its "x" (review_cli_v1: conservative_default="resolver_origin"). The ONE
    writer, like every other answer."""
    doc = hps.load(content_id, store_dir)
    blocked_info = (doc or {}).get("blocked_info") or {}
    candidates = candidates_for_blocked(blocked_info, content_id, grid_cache_dir) if blocked_info else []
    default = next((c for c in candidates if c.get("is_rekordbox")), None)
    origin = default["origin_beat"] if default else blocked_info.get("o_cur", blocked_info.get("origin", 0))
    fp = (doc or {}).get("fingerprints") or {}
    return hd.record(content_id, "compas", grid_beat_index=origin, seconds=(default or {}).get("seconds", 0.0),
                     plan_origin=blocked_info.get("o_cur", blocked_info.get("origin", 0)),
                     question=f"Compás sin resolver ({blocked_info.get('bar_status', '?')}) - no se puede saber",
                     answer="no_se_puede", conservative_default="resolver_origin",
                     grid_fingerprint_value=fp.get("grid_fingerprint"), directory=decisions_dir)


def answer_frase_unknown(content_id: str, store_dir: Path | None = None, decisions_dir: Path | None = None) -> dict:
    """"No se puede saber" for a frase question: closes it keeping the plan's CURRENT origin (so the resolver's phrase
    residue is exactly what it already is - nothing moves). The terminal command's generic "x" wrote
    grid_beat_index=0 for frase, which the resolver would read as "residue 0" - a real answer nobody gave."""
    doc = hps.load(content_id, store_dir)
    unified_phase = ((doc or {}).get("plan") or {}).get("unified_phase") or {}
    if frase_question_state(content_id, store_dir, decisions_dir) is None:
        raise ValueError("este track no tiene una pregunta de frase abierta")
    fp = (doc or {}).get("fingerprints") or {}
    origin = int(unified_phase.get("origin", 0))
    return hd.record(content_id, "frase", grid_beat_index=origin, seconds=0.0, plan_origin=origin,
                     question="Frase sin resolver - no se puede saber", answer="no_se_puede",
                     conservative_default="origen_actual", grid_fingerprint_value=fp.get("grid_fingerprint"),
                     directory=decisions_dir)


def answer_frase_question(content_id: str, chosen_phrase_residue: int, candidates: list[dict],
                          store_dir: Path | None = None, decisions_dir: Path | None = None) -> dict:
    """Mirrors answer_compas_question() exactly - the ONE writer is human_decisions_v1.record(). ``answer``
    is always "no": there is no Rekordbox-vote concept at phrase level to ever agree with, unlike compás."""
    chosen = next((c for c in candidates if c["phrase_residue"] == chosen_phrase_residue), None)
    if chosen is None:
        raise ValueError(f"phrase_residue {chosen_phrase_residue!r} no es uno de los candidatos reales ofrecidos")
    doc = hps.load(content_id, store_dir)
    unified_phase = ((doc or {}).get("plan") or {}).get("unified_phase") or {}
    fp = (doc or {}).get("fingerprints") or {}
    return hd.record(content_id, "frase", grid_beat_index=chosen["origin_beat"],
                     seconds=chosen.get("seconds", 0.0),
                     plan_origin=unified_phase.get("origin", 0),
                     question="Frase sin resolver (conflicto) - confirmado por el usuario (C8)",
                     answer="no", grid_fingerprint_value=fp.get("grid_fingerprint"), directory=decisions_dir)


# a memory cue colour (Rekordbox's own number) as the person calls it
_COLOR_ES = ("rosa", "rojo", "naranja", "amarillo", "verde", "aguamarina", "azul", "violeta")


def cue_conflict_text(conflict: dict) -> str:
    """The delete question with what the person needs to answer it: when they deleted, over which colour system, and what
    colour today's plan puts there. A conflict stored without those fields keeps the plain sentence."""
    from src.rekordbox_memorycue_colors import state_color
    when = str(conflict.get("deleted_on") or "")[:10]
    color = state_color(conflict.get("today_state_bits"), "HARM") if conflict.get("today_state_bits") else None
    if not when or color is None:
        return _CUE_CONFLICT_LABEL["delete_overridden"]
    old = " (sobre el sistema de colores anterior)" if conflict.get("old_system") else ""
    return (f"Borraste este cue el {int(when[8:10])}/{int(when[5:7])}{old}. El plan de hoy pone ahí un cue "
            f"{_COLOR_ES[int(color)]}. Mientras no contestes, se respeta tu borrado.")


_CUE_CONFLICT_LABEL = {
    "delete_overridden": "El plan nuevo pone un cue donde habías borrado uno antes",
    "move_or_pin_not_reconciled": "Habías movido/fijado un cue a mano - todavía no reconciliado con el plan nuevo",
    "legacy_phase_override_not_reconciled": "Había un corrimiento de fase manual (versión vieja) todavía no reconciliado",
}


def askable_cue_conflict(conflict: dict) -> bool:
    """2026-12-12: a delete conflict is asked only when it comes from a delete recorded by position (it carries ``deleted_on``).
    A plan stored before that lists conflicts built by the old reader, whose positions are wrong and whose answer nothing
    would apply: never asked, never answered."""
    return conflict.get("kind") == "delete_overridden" and bool(conflict.get("deleted_on"))


def open_cue_conflict_questions(store_dir: Path | None = None) -> list[dict]:
    """2026-11-11 (Opus checkpoint, point 2 - real gap found: harm_library_batch_v1._cue_consumption()
    found real conflicts for Behind The Wheel/108424102 among others, but only ever flipped a decision's
    own consumed_status to "conflicto" - invisible bookkeeping nobody but hd.load() ever read. That round
    now persists the real conflicts list onto the plan itself (plan["human_cue_decision_conflicts"], same
    role human_vocal_conflicts already plays) - this is the Review-facing surface for it: every VIGENTE
    track with a non-empty list, informational only (no candidates to choose between, unlike compás/
    frase - a cue_overrides decision has no multi-way resolution, the user listens and fixes the cue in
    Rekordbox directly if they disagree with the new plan, same "corregí la grilla" pattern as compás's
    fix_grid_option)."""
    directory = hps.store_dir(store_dir)
    out = []
    for path in sorted(directory.glob("*.json")):
        if ".bak." in path.name:
            continue
        content_id = path.stem
        doc = hps.load(content_id, store_dir)
        if not doc or not doc.get("plan"):
            continue
        # 2026-12-09: only a DELETE can be answered (keep my delete / accept the new cue). A hand-moved cue or an old phase
        # shift is a note in plan["human_cue_replaced"], never a question.
        conflicts = [c for c in (doc["plan"].get("human_cue_decision_conflicts") or []) if askable_cue_conflict(c)]
        if not conflicts:
            continue
        out.append({"content_id": content_id, "kind": "cue_conflict",
                   "conflicts": [{**c, "label": cue_conflict_text(c)} for c in conflicts]})
    return out


def answer_cue_conflict(content_id: str, human_time: float, choice: str,
                        store_dir: Path | None = None, decisions_dir: Path | None = None) -> dict:
    """Answers "the new plan puts a cue where you had deleted one": ``choice`` = "mantener_borrado" | "aceptar_nuevo".
    The ONE writer is human_decisions_v1.record(); the next recompute of the track reads it (harm_library_batch_v1.
    _cue_consumption). ``human_time`` must be one of the track's real open delete conflicts."""
    if choice not in hd.CUE_CONFLICT_ANSWERS:
        raise ValueError(f"respuesta {choice!r} no es una de {hd.CUE_CONFLICT_ANSWERS}")
    doc = hps.load(content_id, store_dir)
    plan = (doc or {}).get("plan") or {}
    open_ = [c for c in (plan.get("human_cue_decision_conflicts") or []) if askable_cue_conflict(c)]
    chosen = next((c for c in open_ if abs(float(c["human_time"]) - float(human_time)) <= 1.0), None)
    if chosen is None:
        raise ValueError("ese conflicto de cue ya no está abierto")
    fp = (doc or {}).get("fingerprints") or {}
    return hd.record(content_id, "cue", grid_beat_index=0, seconds=float(chosen["human_time"]),
                     plan_origin=((plan.get("unified_phase") or {}).get("origin", 0)), tipo=hd.CUE_CONFLICT_TIPO,
                     question="El plan nuevo pone un cue donde habías borrado uno antes", answer=choice,
                     grid_fingerprint_value=fp.get("grid_fingerprint"), directory=decisions_dir)


VOCAL_UNCERTAIN_MARGIN = 0.10  # around post_vocal_v2's own 0.40 real-coverage threshold


def _overlap_times(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    return max(0.0, min(a_end, b_end) - max(a_start, b_start))


def open_vocal_questions(store_dir: Path | None = None, decisions_dir: Path | None = None,
                         margin: float = VOCAL_UNCERTAIN_MARGIN) -> list[dict]:
    """2026-11-11 (Opus checkpoint, point 6 - mate's decision: sí, agregar la pregunta). With the old
    Vocales screen discontinued (2026-11-02, see review_api.py's cmd_vocal_list docstring - its whole
    H-V-R/M-V-R reconstruction machinery was deleted), there was no way left to correct the automatic
    vocal detection (post_vocal_v2's own real-coverage rule, threshold 0.40). A small question here reuses
    the SAME consumer human_voz_answers() already reads - old migrated answers already respected, this
    only enables adding new ones. Only genuinely uncertain quadratures are asked about - real_coverage
    within ``margin`` of the rule's own 0.40 threshold, same spirit as the old screen never asking about
    an obvious case. A quadrature already covered by a closed "voz" decision (same content_id, overlapping
    time) is never asked again."""
    directory = hps.store_dir(store_dir)
    out = []
    for path in sorted(directory.glob("*.json")):
        if ".bak." in path.name:
            continue
        content_id = path.stem
        doc = hps.load(content_id, store_dir)
        if not doc or not doc.get("plan"):
            continue
        windows = {w["quadrature"]: w for w in (doc["plan"].get("windows") or [])}
        vocal_meta = doc["plan"].get("vocal_meta") or []
        already = [d for d in hd.load(content_id, decisions_dir) if d["kind"] == "voz" and d["closes"]
                  and d.get("end_seconds") is not None]
        # 2026-12-07 final voice policy: an OLD-era answer (source vocal_answers_migration_v1) that contradicts the automatic voice
        # in the doubt zone (or the inverse direction) is a question of its own - the plan lists it (human_vocal_questions) with
        # the old answer as context. It stays open until a NEWER answer closes the window. An old answer that merely coincides
        # with the automatic voice never asks anything, and a replaced one (coverage < 0.30) is not a question at all.
        newer = [d for d in already if d.get("source") != vcp.LEGACY_SOURCE]
        bits = {r["quadrature"]: r["state_bits"][1] for r in doc["plan"].get("rows") or []}
        dates = None
        for entry in doc["plan"].get("human_vocal_questions") or []:
            if any(_overlap_times(entry["start_seconds"], entry["end_seconds"], d["seconds"], d["end_seconds"]) > 0 for d in newer):
                continue
            if dates is None:
                import vocal_questions as vq  # noqa: WPS433 - only needed here
                dates = vcp.original_answer_dates(content_id, vq.answers_dir())
            context = "; ".join(vcp.old_answer_context(a, vcp.original_date_for(a, dates)) for a in entry["answers"])
            out.append({"content_id": content_id, "kind": "voz", "quadrature": entry["quadrature"],
                        "start_seconds": entry["start_seconds"], "end_seconds": entry["end_seconds"],
                        "current_vocal": int(bits[entry["quadrature"]]) if entry["quadrature"] in bits else entry["automatic_vocal"],
                        "real_coverage": entry.get("real_coverage"), "context": context})
        for vm in vocal_meta:
            coverage = vm.get("real_coverage")
            if coverage is None or abs(coverage - 0.40) > margin:
                continue
            w = windows.get(vm["quadrature"])
            if w is None:
                continue
            start, end = w["start_seconds"], w["end_seconds"]
            if any(_overlap_times(start, end, d["seconds"], d["end_seconds"]) > 0 for d in already):
                continue
            out.append({"content_id": content_id, "kind": "voz", "quadrature": vm["quadrature"],
                       "start_seconds": start, "end_seconds": end, "current_vocal": vm.get("vocal"),
                       "real_coverage": coverage})
    return out


def answer_vocal_question(content_id: str, start_seconds: float, end_seconds: float, answer: str,
                          decisions_dir: Path | None = None) -> dict:
    """The ONE writer, same pattern as compás/frase - human_decisions_v1.record(), kind="voz" (the exact
    kind human_voz_answers() already consumes)."""
    if answer not in ("si", "no", "no_se_puede"):
        raise ValueError(f"answer debe ser 'si', 'no' o 'no_se_puede', no {answer!r}")
    return hd.record(content_id, "voz", grid_beat_index=0, seconds=start_seconds, end_seconds=end_seconds,
                     plan_origin=0, question="¿Hay voz en este tramo? - confirmado por el usuario (C8)",
                     answer=answer, conservative_default="deteccion_automatica" if answer == "no_se_puede" else None,
                     directory=decisions_dir)


def open_section_questions(store_dir: Path | None = None, decisions_dir: Path | None = None) -> list[dict]:
    """2026-11-11 (Secciones de energía, Fase 1, point 2): one entry per VIGENTE track that still has at
    least one of mate's 4 section-boundary tipos unanswered - deliberately NOT a "something is wrong" alarm
    like compás/frase/cue_conflict above; this is the opt-in enrichment screen mate asked for ("puedo ir
    marcando a medida que descarga música nueva, no de una sola vez sobre toda la librería"). A track with
    all 4 tipos already answered (any mix of "marcado"/"no_existe") never shows up here again.

    Each slot answered "marcado" also carries the bar-1 the plan put it on (``section_plan.boundaries``).
    ``order_conflict`` means this track's marks are out of order and none of them is being used."""
    directory = hps.store_dir(store_dir)
    out = []
    for path in sorted(directory.glob("*.json")):
        if ".bak." in path.name:
            continue
        content_id = path.stem
        doc = hps.load(content_id, store_dir)
        if not doc or not doc.get("plan") or doc["plan"].get("blocked"):
            continue
        decisions = hd.section_decisions(content_id, decisions_dir)
        if all(decisions.get(tipo) is not None for tipo in hd.SECCION_TIPOS):
            continue
        by_tipo = {b["tipo"]: b for b in (doc["plan"].get("section_plan") or {}).get("boundaries", [])}
        slots = []
        for tipo in hd.SECCION_TIPOS:
            d = decisions.get(tipo)
            if d is None:
                slots.append({"tipo": tipo, "status": "sin_responder"})
                continue
            if d["answer"] == "no_existe":
                slots.append({"tipo": tipo, "status": "no_existe"})
                continue
            slot = {"tipo": tipo, "status": "marcado", "seconds": d["seconds"], "mmss": _mmss(d["seconds"])}
            b = by_tipo.get(tipo)
            if b is not None and b.get("bar_seconds") is not None:
                slot.update({"snapped_seconds": b["bar_seconds"], "snapped_mmss": _mmss(b["bar_seconds"])})
            slots.append(slot)
        out.append({"content_id": content_id, "kind": "seccion", "slots": slots,
                   "order_conflict": bool((doc["plan"].get("section_plan") or {}).get("order_conflict"))})
    return out


def answer_section_question(content_id: str, tipo: str, answer: str, seconds: float | None = None,
                            grid: list[dict] | None = None, decisions_dir: Path | None = None) -> dict:
    """The ONE writer, same pattern as compás/frase/voz - human_decisions_v1.record(), kind="seccion".
    ``answer`` is "marcado" (needs ``seconds`` - the real absolute position mate is looking at; this
    function never guesses one) or "no_existe" (this track has no such transition - ``seconds`` is
    ignored). ``grid`` (optional, the real cached grid): when given, ``grid_beat_index`` is the real
    nearest beat to ``seconds`` (NOT necessarily a bar-1 downbeat - a section boundary has no such
    requirement) and the decision's own ``grid_fingerprint`` is stored too, same staleness-safety
    convention every other kind here already uses. Without a grid, ``grid_beat_index`` stays 0
    (informational only - map_section_boundaries() locates everything by ``seconds``, same "locate by
    time, never by number" rule every other kind already follows)."""
    if tipo not in hd.SECCION_TIPOS:
        raise ValueError(f"tipo {tipo!r} no es uno de los 4 límites reales ({hd.SECCION_TIPOS})")
    if answer not in hd.SECCION_ANSWERS:
        raise ValueError(f"answer debe ser 'marcado' o 'no_existe', no {answer!r}")
    if answer == "marcado" and seconds is None:
        raise ValueError("falta 'seconds' para una marca 'marcado'")
    real_seconds = float(seconds) if answer == "marcado" else 0.0
    grid_beat_index, fp = 0, None
    if answer == "marcado" and grid:
        times = [r["time_ms"] / 1000.0 for r in sorted(grid, key=lambda r: r["time_ms"])]
        grid_beat_index = min(range(len(times)), key=lambda i: abs(times[i] - real_seconds))
        fp = hd.grid_fingerprint(grid)
    return hd.record(content_id, "seccion", grid_beat_index=grid_beat_index, seconds=real_seconds,
                     plan_origin=0, tipo=tipo,
                     question=f"Límite de sección ({tipo}) - marcado por el usuario",
                     answer=answer, grid_fingerprint_value=fp, directory=decisions_dir)


# ---------------------------------------------------------------------------------------------------------
# "Dudas" (2026-11-13, contrato único): ONE schema for every question the Review screen can show, mixed by
# time, across the 4 kinds that actually have a real consumer today - compás/frase/voz/conflictos de cues.
# "seccion" is deliberately NOT included here yet - mate hasn't tested the new Secciones de energía marks
# in a real session; the backend functions for it stay ready (open_section_questions/answer_section_
# question above) for whatever screen v1.1 turns out to need, never silently folded into this one.
#
# melody/rhythm (the old H/V/R "Preguntas" kinds) are GONE, on purpose - confirmed by a real inventory this
# round that cmd_question_list had already stopped returning anything melody/rhythm-shaped since Bloque C8
# (2026-11-10), and that the one real caller (useVocalState('melody'/'rhythm') at AppShell mount) silently
# absorbed the mismatch because every malformed object happened to fail isPending()/mixedDoubts()'s own
# strict-equality filters - never a crash, but never real data either. The fix is not "restore the old
# shape", it's dropping the now-closed H/V/R scheme from this contract entirely and making an old/unknown
# kind a LOUD, explicit error (cmd_question_list in review_api.py) instead of a silently-wrong shape.
QUESTION_KINDS = ("compas", "frase", "voz", "cue_conflict", "revisar")

# 2026-12-07: what a person can DO with each kind of question - the single source of truth the screen draws its buttons
# from and the browser walk's coverage check derives its required clicks from (a new option here makes that walk fail
# until it has a case). "candidate" = pick one of the offered candidates (compás/frase: >= 2 of them);
# "no_se_puede" = "no se puede saber": a real closing answer that adopts the conservative default (see
# human_decisions_v1); "fix_grid" = "Corregí la grilla" (compás only: re-export the grid + recompute);
# "shown" = display-only (nothing to click). "no_se_por_ahora" is deliberately NOT an option: moving on to the next
# question already covers it.
QUESTION_OPTIONS: dict[str, tuple[str, ...]] = {
    "compas": ("candidate", "fix_grid", "no_se_puede"),
    "frase": ("candidate", "no_se_puede"),
    "voz": ("si", "no", "no_se_puede"),
    "cue_conflict": ("mantener_borrado", "aceptar_nuevo"),
    "revisar": ("revisado",),
}

# 2026-12-09: the words the screen shows for each question and for the button that closes it WITHOUT choosing - ONE place, never
# retyped in the frontend. Compás and frase are different questions: compás is "where does beat 1 fall", frase is "where does a
# 4-bar block start". The voice text is vocal_conflict_policy_v1's own (the official definition of "voz").
QUESTION_PROMPT = {
    "compas": "¿En cuál de estos puntos cae el primer tiempo fuerte?",
    "frase": "¿Dónde arranca un bloque de 4 compases?",
    "voz": vcp.VOICE_QUESTION_TEXT,
}
# What "close it without choosing" does, said as its consequence (never a bare "No sé"). cue_conflict has no such button.
QUESTION_CLOSE_LABEL = {
    "compas": "Usá la grilla de Rekordbox",
    "frase": "Dejá las frases como están",
    "voz": "Que decida PHA",
}

# The one envelope every question, of any kind, must carry - validate_dudas_question() is the single
# place both a test and cmd_question_list itself check a real response against, so a field rename/removal
# breaks a test (or the request itself), never just the screen silently going blank.
_ENVELOPE_FIELDS: dict[str, tuple] = {
    "id": (str,), "kind": (str,), "contentId": (str,), "seconds": (float, int, type(None)),
    "bar": (int, type(None)), "pulse": (int, type(None)), "barLabel": (str,), "message": (str,),
    "closeLabel": (str, type(None)),
}


def _bar_position(content_id: str, seconds: float | None, grid_cache_dir: Path | None = None) -> dict:
    """Real segundos + número de compás (never a cuadratura index - that reintroduces the exact "ventanas
    corridas" problem a shifted origin used to cause). ``seconds`` is the only input a caller can rely on
    staying meaningful across a recompute (the same "locate by time, never by number" rule every human
    decision in this codebase already follows) - bar_positions.Locator.locate() does the real lookup
    against this track's current real grid, never a cached/stale one."""
    if seconds is None:
        return {"bar": None, "pulse": None, "barLabel": "—"}
    grid = _load_grid(content_id, grid_cache_dir)
    loc = bp.Locator(grid).locate(seconds * 1000.0) if grid else None
    if loc is None:
        return {"bar": None, "pulse": None, "barLabel": "—"}
    return {"bar": loc["bar"], "pulse": loc["pulse"], "barLabel": bp.bar_pulse_label(loc["bar"], loc["pulse"])}


def _envelope(kind: str, content_id: str, seconds: float | None, message: str,
             grid_cache_dir: Path | None, **extra) -> dict:
    return {"kind": kind, "contentId": str(content_id), "seconds": seconds, "message": message,
           "closeLabel": QUESTION_CLOSE_LABEL.get(kind),
           **_bar_position(content_id, seconds, grid_cache_dir), **extra}


def open_listen_questions(store_dir: Path | None = None, decisions_dir: Path | None = None) -> list[dict]:
    """Tracks with cue deletes that cannot be reconstructed: the person listens and says when it is done."""
    out = []
    for path in sorted(hps.store_dir(store_dir).glob("*.json")):
        if ".bak." in path.name or not (hps.load(path.stem, store_dir) or {}).get("plan"):
            continue
        marker = hd.pending_listen(path.stem, decisions_dir)
        if marker:
            n = int(marker.get("n_deletes") or 1)
            what = "un cue" if n == 1 else f"{n} cues"
            out.append({"content_id": path.stem, "kind": "revisar",
                        "message": f"Habías quitado {what} de este tema en «Para revisar» y no se puede saber cuál{'es' if n > 1 else ''}. "
                                   "Escuchalo y, si sobra alguno, sacalo con «Quitar»."})
    return out


def answer_listen(content_id: str, store_dir: Path | None = None, decisions_dir: Path | None = None) -> dict:
    """"Ya lo revisé": closes the track's open "listen to it" card."""
    marker = hd.pending_listen(content_id, decisions_dir)
    if marker is None:
        raise ValueError("ese tema ya no está pendiente de revisar")
    fp = (hps.load(content_id, store_dir) or {}).get("fingerprints") or {}
    return hd.record(content_id, "cue", grid_beat_index=0, seconds=0.0, plan_origin=0, tipo=hd.CUE_LISTENED_TIPO,
                     question="Revisá este tema escuchando", answer="si",
                     grid_fingerprint_value=fp.get("grid_fingerprint"), directory=decisions_dir)


def validate_dudas_question(q: dict) -> None:
    """The ONE contract check - a test (test_review_questions_v1.py) and cmd_question_list itself (every
    real response, before it ever reaches the frontend) both call this, never two separate notions of
    "is this shaped right". Raises ValueError with a message naming the exact field - never a silent pass."""
    for field, types in _ENVELOPE_FIELDS.items():
        if field not in q:
            raise ValueError(f"falta el campo {field!r} en una pregunta de Dudas: {q!r}")
        if not isinstance(q[field], types):
            raise ValueError(f"{field!r} tiene tipo {type(q[field]).__name__}, esperado uno de {types}: {q!r}")
    if q["kind"] not in QUESTION_KINDS:
        raise ValueError(f"kind desconocido: {q['kind']!r} (esperado uno de {QUESTION_KINDS})")


def open_dudas_questions(store_dir: Path | None = None, decisions_dir: Path | None = None,
                         grid_cache_dir: Path | None = None, kind: str | None = None) -> list[dict]:
    """compás + frase + voz + conflictos de cues, mixed by (contentId, seconds) - the one real "Dudas"
    list. ``kind`` (optional): filters to just that kind - an unknown value raises ValueError (the caller,
    review_api.cmd_question_list, turns that into a clear 400, never a silent empty list)."""
    if kind is not None and kind not in QUESTION_KINDS:
        raise ValueError(f"kind desconocido: {kind!r} (esperado uno de {QUESTION_KINDS} o None)")
    out = []
    for q in open_compas_questions(store_dir, grid_cache_dir):
        candidates = q.get("candidates") or []
        seconds = candidates[0].get("seconds") if candidates else None
        out.append(_envelope("compas", q["content_id"], seconds, QUESTION_PROMPT["compas"], grid_cache_dir,
                             id=f"compas:{q['content_id']}", barStatus=q.get("bar_status"), detail=q.get("message"),
                             candidates=candidates, fixGridOption=q.get("fix_grid_option")))
    for q in open_frase_questions(store_dir, grid_cache_dir, decisions_dir):
        candidates = q.get("candidates") or []
        seconds = candidates[0].get("seconds") if candidates else None
        extra = {"context": q["context"]} if q.get("context") else {}  # the odd section mark, said in plain words
        out.append(_envelope("frase", q["content_id"], seconds, QUESTION_PROMPT["frase"], grid_cache_dir,
                             id=f"frase:{q['content_id']}", candidates=candidates, detail=q.get("message"), **extra))
    for q in open_vocal_questions(store_dir, decisions_dir):
        extra = {"context": q["context"]} if q.get("context") else {}
        out.append(_envelope("voz", q["content_id"], q["start_seconds"], QUESTION_PROMPT["voz"],
                             grid_cache_dir, id=f"voz:{q['content_id']}:{q['quadrature']}",
                             endSeconds=q["end_seconds"], quadrature=q["quadrature"],
                             currentVocal=q.get("current_vocal"), realCoverage=q.get("real_coverage"), **extra))
    for q in open_cue_conflict_questions(store_dir):
        for i, c in enumerate(q["conflicts"]):
            seconds = c.get("human_time", c.get("new_cue_time"))
            out.append(_envelope("cue_conflict", q["content_id"], seconds, c.get("label") or c["kind"],
                                 grid_cache_dir, id=f"cue_conflict:{q['content_id']}:{i}",
                                 conflictKind=c["kind"], humanTime=float(c["human_time"]),
                                 newCueSeconds=float(c["new_cue_time"])))
    for q in open_listen_questions(store_dir, decisions_dir):
        out.append(_envelope("revisar", q["content_id"], None, q["message"], grid_cache_dir, id=f"revisar:{q['content_id']}"))
    if kind is not None:
        out = [q for q in out if q["kind"] == kind]
    out.sort(key=lambda q: (q["contentId"], q["seconds"] if q["seconds"] is not None else -1.0))
    return out
