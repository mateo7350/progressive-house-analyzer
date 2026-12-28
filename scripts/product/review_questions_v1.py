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
import perf_counters_v1 as perf  # noqa: E402
import track_fingerprint_v1 as tf  # noqa: E402
import unified_phase_v1 as up  # noqa: E402
import vocal_conflict_policy_v1 as vcp  # noqa: E402
import bar_positions as bp  # noqa: E402
from texts_v1 import TXT  # noqa: E402
import grid_offset_words_v1 as gow  # noqa: E402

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
    perf.count("track_recalculated")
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
    TXT.review_questions_v1.un_conflicto_entre_anclas_en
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
                   "fix_grid_option": {"label": TXT.review_questions_v1.corregi_la_grilla_en_rekordbox,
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
        raise ValueError(TXT.review_questions_v1.bar_residue_no_es_uno(chosen_bar_residue))
    doc = hps.load(content_id, store_dir)
    blocked_info = (doc or {}).get("blocked_info") or {}
    fp = (doc or {}).get("fingerprints") or {}
    answer = "si" if chosen.get("is_rekordbox") else "no"
    return hd.record(content_id, "compas", grid_beat_index=chosen["origin_beat"],
                     seconds=chosen.get("seconds", 0.0),
                     plan_origin=blocked_info.get("o_cur", blocked_info.get("origin", 0)),
                     question=TXT.review_questions_v1.compas_sin_resolver_confirmado_por(blocked_info.get('bar_status', '?')),
                     answer=answer, grid_fingerprint_value=fp.get("grid_fingerprint"), directory=decisions_dir)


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

    if vote.get("status") == "inconclusive":
        by_residue: dict[int, list] = {}
        for m in marks:
            by_residue.setdefault(m["beat_index"] % up.PHRASE, []).append(m)
        return [entry(r, ms[0]["beat_index"], ms[0]["seconds"],
                      TXT.review_questions_v1.como_en_las_marcas(", ".join(SECTION_TRANSITION_LABEL.get(m["tipo"], "sección") for m in ms)))
                for r, ms in by_residue.items()]
    if agreeing:
        out.append(entry(residue, agreeing[0]["beat_index"], agreeing[0]["seconds"],
                         TXT.review_questions_v1.donde_la_ponen_las_otras(len(agreeing))))
    for dis in vote.get("dissenters") or []:
        out.append(entry(dis["beat_index"] % up.PHRASE, dis["beat_index"], dis.get("seconds"),
                         TXT.review_questions_v1.aca_en_la_marca(SECTION_TRANSITION_LABEL.get(dis.get('tipo'), 'sección'))))
    return out


def frase_question_state(content_id: str, store_dir: Path | None = None, decisions_dir: Path | None = None,
                         grid_cache_dir: Path | None = None) -> dict | None:
    """THE one place that says whether a track has an open frase question and what it offers: ``{"source", "message",
    "candidates", "origin", ...}`` or None. 2026-12-23 (mate): asked only AFTER the four sections are answered, and only when
    the marks do not coincide about where the phrase starts. The kick-vote conflict is no longer asked (the plan keeps the
    resolver's origin). A closed 'frase' decision closes it; Deshacer revokes it and the question comes back."""
    doc = hps.load(content_id, store_dir)
    if not doc or not doc.get("plan"):
        return None
    plan = doc["plan"]
    vote = plan.get("section_phrase_vote") or {}
    if vote.get("status") not in ("majority", "inconclusive"):
        return None
    if any(d is None for d in hd.section_decisions(content_id, decisions_dir).values()):
        return None
    if any(d["kind"] == "frase" and d["closes"] for d in hd.load(content_id, decisions_dir)):
        return None
    origin = (plan.get("unified_phase") or {}).get("origin")
    candidates = candidates_for_section_vote(vote, content_id, grid_cache_dir)
    if len(candidates) < 2:
        return None
    if vote["status"] == "inconclusive":
        return {"source": "marcas", "message": TXT.review_questions_v1.tus_marcas_no_coinciden, "context": None,
                "origin": origin, "candidates": candidates, "dissent": None}
    from harm_preview_panel_v1 import SECTION_TRANSITION_LABEL
    dis = vote["dissenters"][0]
    n = int(dis.get("bars_from_phrase_start") or 0)
    label = SECTION_TRANSITION_LABEL.get(dis.get("tipo"), "sección")
    dissent = _dissent(vote, dis, label.split(" → ")[-1], content_id, grid_cache_dir)
    side = TXT.review_questions_v1.antes if (vote["residue"] - dis["beat_index"]) % up.PHRASE <= up.PHRASE // 2 else TXT.review_questions_v1.despues
    context = TXT.review_questions_v1.la_marca_esta_a_de(n, side)
    return {"source": "marcas", "message": TXT.review_questions_v1.empieza_donde_lo_marcaste(dissent["section"]),
            "context": context, "origin": origin, "candidates": candidates,
            "dissent": dissent}


def _dissent(vote: dict, dis: dict, section: str, content_id: str, grid_cache_dir: Path | None = None) -> dict:
    """The odd mark and where it would go to agree with the others: the nearest phrase start of theirs (forward on a tie)."""
    delta = (vote["residue"] - dis["beat_index"]) % up.PHRASE
    if delta > up.PHRASE // 2:
        delta -= up.PHRASE
    grid_seconds = _grid_seconds(content_id, grid_cache_dir)
    beat = dis["beat_index"] + delta
    move = grid_seconds[beat] if grid_seconds is not None and 0 <= beat < len(grid_seconds) else None
    return {"tipo": dis.get("tipo"), "section": section, "seconds": dis["seconds"], "moveToSeconds": move,
            "bars": int(dis.get("bars_from_phrase_start") or 0)}


def open_frase_questions(store_dir: Path | None = None, grid_cache_dir: Path | None = None,
                         decisions_dir: Path | None = None) -> list[dict]:
    """Every track with an open frase question (frase_question_state)."""
    directory = hps.store_dir(store_dir)
    out = []
    for path in sorted(directory.glob("*.json")):
        if ".bak." in path.name:
            continue
        content_id = path.stem
        state = frase_question_state(content_id, store_dir, decisions_dir, grid_cache_dir)
        if state is None:
            continue
        out.append({"content_id": content_id, "kind": "frase", **state})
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
                     question=TXT.review_questions_v1.compas_sin_resolver_no_se(blocked_info.get('bar_status', '?')),
                     answer="no_se_puede", conservative_default="resolver_origin",
                     grid_fingerprint_value=fp.get("grid_fingerprint"), directory=decisions_dir)


def answer_frase_unknown(content_id: str, store_dir: Path | None = None, decisions_dir: Path | None = None) -> dict:
    """"No se puede saber" for a frase question: closes it keeping the plan's CURRENT origin (so the resolver's phrase
    residue is exactly what it already is - nothing moves). The terminal command's generic "x" wrote
    grid_beat_index=0 for frase, which the resolver would read as "residue 0" - a real answer nobody gave."""
    doc = hps.load(content_id, store_dir)
    unified_phase = ((doc or {}).get("plan") or {}).get("unified_phase") or {}
    if frase_question_state(content_id, store_dir, decisions_dir) is None:
        raise ValueError(TXT.review_questions_v1.este_tema_no_tiene_una)
    fp = (doc or {}).get("fingerprints") or {}
    origin = int(unified_phase.get("origin", 0))
    return hd.record(content_id, "frase", grid_beat_index=origin, seconds=0.0, plan_origin=origin,
                     question=TXT.review_questions_v1.frase_sin_resolver_no_se, answer="no_se_puede",
                     conservative_default="origen_actual", grid_fingerprint_value=fp.get("grid_fingerprint"),
                     directory=decisions_dir)


def answer_frase_question(content_id: str, chosen_phrase_residue: int, candidates: list[dict],
                          store_dir: Path | None = None, decisions_dir: Path | None = None) -> dict:
    """Mirrors answer_compas_question() exactly - the ONE writer is human_decisions_v1.record(). ``answer``
    is always "no": there is no Rekordbox-vote concept at phrase level to ever agree with, unlike compás."""
    chosen = next((c for c in candidates if c["phrase_residue"] == chosen_phrase_residue), None)
    if chosen is None:
        raise ValueError(TXT.review_questions_v1.phrase_residue_no_es_uno(chosen_phrase_residue))
    doc = hps.load(content_id, store_dir)
    unified_phase = ((doc or {}).get("plan") or {}).get("unified_phase") or {}
    fp = (doc or {}).get("fingerprints") or {}
    return hd.record(content_id, "frase", grid_beat_index=chosen["origin_beat"],
                     seconds=chosen.get("seconds", 0.0),
                     plan_origin=unified_phase.get("origin", 0),
                     question=TXT.review_questions_v1.frase_sin_resolver_conflicto_confirmado,
                     answer="no", grid_fingerprint_value=fp.get("grid_fingerprint"), directory=decisions_dir)


# a memory cue colour (Rekordbox's own number) as the person calls it
_COLOR_ES = ("rosa", "rojo", "naranja", "amarillo", "verde", "celeste", "azul", "violeta")


def voice_effects(plan: dict, quadrature: int) -> dict | None:
    """What each voice answer would leave at this stretch of THIS track: ``{answer: {"color", "cue"}}``; ``cue`` is False
    when the colour that was already running just goes on. None for a plan stored without its rows."""
    from src.rekordbox_memorycue_colors import state_color
    rows = plan.get("rows") or []
    index = next((i for i, r in enumerate(rows) if r.get("quadrature") == quadrature), None)
    if index is None:
        return None
    row = rows[index]
    bits = row["state_bits"]
    digit = row.get("voice_arc") or (bits[0] if bits[1] == "0" else "0")
    before = rows[index - 1]["state_bits"] if index else None
    out = {}
    for answer, new in (("si", "010"), ("no", f"{digit}00"), ("no_se_puede", bits)):
        out[answer] = {"color": _COLOR_ES[int(state_color(new, "HARM"))], "cue": new != before}
    return out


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
        raise ValueError(TXT.review_questions_v1.answer_debe_ser_si_no(answer))
    return hd.record(content_id, "voz", grid_beat_index=0, seconds=start_seconds, end_seconds=end_seconds,
                     plan_origin=0, question=TXT.review_questions_v1.hay_voz_en_este_tramo,
                     answer=answer, conservative_default="deteccion_automatica" if answer == "no_se_puede" else None,
                     directory=decisions_dir)


def answer_section_question(content_id: str, tipo: str, answer: str, seconds: float | None = None,
                            grid: list[dict] | None = None, decisions_dir: Path | None = None,
                            from_question: bool = False) -> dict:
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
        raise ValueError(TXT.review_questions_v1.tipo_no_es_uno_de(tipo, hd.SECCION_TIPOS))
    if answer not in hd.SECCION_ANSWERS:
        raise ValueError(TXT.review_questions_v1.answer_debe_ser_marcado_o(answer))
    if answer == "marcado" and seconds is None:
        raise ValueError(TXT.review_questions_v1.falta_seconds_para_una_marca)
    real_seconds = float(seconds) if answer == "marcado" else 0.0
    grid_beat_index, fp = 0, None
    if answer == "marcado" and grid is None:
        grid = _load_grid(content_id)  # the grid the mark is made on: a later correction is noticed against it
    if answer == "marcado" and grid:
        times = [r["time_ms"] / 1000.0 for r in sorted(grid, key=lambda r: r["time_ms"])]
        grid_beat_index = min(range(len(times)), key=lambda i: abs(times[i] - real_seconds))
        fp = hd.grid_fingerprint(grid)
    return hd.record(content_id, "seccion", grid_beat_index=grid_beat_index, seconds=real_seconds,
                     plan_origin=0, tipo=tipo,
                     question=TXT.review_questions_v1.limite_de_seccion_marcado_por(tipo),
                     answer=answer, grid_fingerprint_value=fp, directory=decisions_dir,
                     extra={"from_question": True} if from_question else None)  # so «Deshacer» can take it back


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
QUESTION_KINDS = ("compas", "frase", "voz", "grilla")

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
    "grilla": ("fix_grid", "dejar_asi"),  # fix it in Rekordbox and come back (PHA measures again), or leave the grid as it is
}

# 2026-12-09: the words the screen shows for each question and for the button that closes it WITHOUT choosing - ONE place, never
# retyped in the frontend. Compás and frase are different questions: compás is "where does beat 1 fall", frase is "where does a
# 4-bar block start". The voice text is vocal_conflict_policy_v1's own (the official definition of "voz").
QUESTION_PROMPT = {
    "compas": TXT.review_questions_v1.en_cual_de_estos_puntos,
    "frase": TXT.review_questions_v1.tus_marcas_no_coinciden,
    "voz": vcp.VOICE_QUESTION_TEXT,
}
# What "close it without choosing" does, said as its consequence (never a bare "No sé"). grilla has no such button.
QUESTION_CLOSE_LABEL = {
    "compas": TXT.review_questions_v1.usa_la_grilla_de_rekordbox,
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


def answer_grid_leave(content_id: str, store_dir: Path | None = None, decisions_dir: Path | None = None) -> dict:
    """"Dejarla así": the cues go on the grid as it is. Remembered for THIS grid only: if the grid changes, it is asked again."""
    doc = hps.load(content_id, store_dir)
    if not gow.message(((doc or {}).get("plan") or {}).get("grid_offset_review")):
        raise ValueError(TXT.review_questions_v1.este_track_no_tiene_la_grilla_corrida)
    entry = hd.record(content_id, "grilla", grid_beat_index=0, seconds=0.0, plan_origin=0,
                      question=TXT.review_questions_v1.la_grilla_esta_corrida, answer=hd.GRID_LEAVE,
                      grid_fingerprint_value=(doc.get("fingerprints") or {}).get("grid_fingerprint"), directory=decisions_dir)
    hd.mark_consumption(content_id, entry["decision_id"], "respetada", decisions_dir)  # nothing in the plan reads it
    return entry


def open_grid_questions(store_dir: Path | None = None, decisions_dir: Path | None = None) -> list[dict]:
    """Tracks whose real kicks do not fall on the Rekordbox grid (grid_offset_review_v1, stored in the plan). Not a decision
    inside PHA: the person fixes the grid in Rekordbox and comes back; the question closes by itself when the plan, recomputed
    with the new grid, no longer shows the offset."""
    out = []
    for path in sorted(hps.store_dir(store_dir).glob("*.json")):
        if ".bak." in path.name:
            continue
        doc = hps.load(path.stem, store_dir) or {}
        review = (doc.get("plan") or {}).get("grid_offset_review")
        message = gow.message(review)
        if message and not hd.grid_left_as_is(path.stem, (doc.get("fingerprints") or {}).get("grid_fingerprint"), decisions_dir):
            out.append({"content_id": path.stem, "kind": "grilla", "message": message, "review": review})
    return out


# ---------------------------------------------------------------------------------------------------------
# An answer that only confirms what the plan already applies is saved and nothing is calculated (mate, 2026-12-28).
# What can be confirmed: a voice answer that says what the blocks already are (or «Que decida PHA»), the phrase start the plan
# already uses (or «Dejá las frases como están»), «Dejarla así» for a grid, and section marks saved as they were. A compás
# question never: there is no plan until it is answered.
def voice_keeps(plan: dict, start: float, end: float, answer: str) -> bool:
    if answer == "no_se_puede":
        return True
    bit = {"si": "1", "no": "0"}.get(answer)
    touched = [r for r in plan.get("rows") or [] if _overlap_times(start, end, r["start_seconds"], r["end_seconds"]) > 0.001]
    return bool(bit and touched) and all(
        r["state_bits"][1] == bit and start - 0.05 <= r["start_seconds"] and r["end_seconds"] <= end + 0.05 for r in touched)


def phrase_keeps(plan: dict, origin_beat: int | None) -> bool:
    """``origin_beat``: the chosen candidate's; None = «no se puede saber», which keeps the plan's own origin."""
    unified = plan.get("unified_phase") or {}
    origin = unified.get("origin")
    if origin is None or abs(int(unified.get("offset") or 0)) >= up.PHRASE // 2 - up.BAR:  # far off Rekordbox: calculate
        return False
    return origin_beat is None or int(origin_beat) % up.PHRASE == int(origin) % up.PHRASE


def sections_unchanged(content_id: str, items: list[dict], decisions_dir: Path | None = None) -> bool:
    """The four marks being saved are the four already saved: nothing to record."""
    current = hd.section_decisions(content_id, decisions_dir)
    for it in items:
        d = current.get(it.get("tipo"))
        if d is None or d.get("answer") != it.get("answer"):
            return False
        if it.get("answer") == "marcado" and (it.get("seconds") is None or abs(float(it["seconds"]) - d["seconds"]) > 0.001):
            return False
    return len({it.get("tipo") for it in items}) == len(hd.SECCION_TIPOS)


def plan_is_current(content_id: str, store_dir: Path | None = None, decisions_dir: Path | None = None) -> bool:
    """The stored plan is today's code's and was calculated with today's answers."""
    doc = hps.load(content_id, store_dir) or {}
    stamped = doc.get("fingerprints") or {}
    return bool(doc.get("plan")) and stamped.get("code_fingerprint") == tf.code_fingerprint() \
        and stamped.get("decisions_fingerprint") == tf.decisions_fingerprint(content_id, decisions_dir)


def _restamp(content_id: str, kept: list[str], store_dir: Path | None, decisions_dir: Path | None) -> None:
    doc = hps.load(content_id, store_dir)
    doc["fingerprints"] = {**doc["fingerprints"], "decisions_fingerprint": tf.decisions_fingerprint(content_id, decisions_dir)}
    doc["kept_by_answer"] = kept  # gone with the next calculation: only these can be taken back without calculating
    hps._write(content_id, doc, store_dir)


def keep_plan(content_id: str, entries: list[dict], store_dir: Path | None = None, decisions_dir: Path | None = None) -> None:
    """The plan already is what these answers ask for: it stays as it is, marked as calculated with them. The plan itself is
    not touched. Only call when plan_is_current() was True before they were recorded."""
    for e in entries:
        hd.mark_consumption(content_id, e["decision_id"], "respetada", decisions_dir)
    kept = set((hps.load(content_id, store_dir) or {}).get("kept_by_answer") or [])
    _restamp(content_id, sorted(kept | {e["decision_id"] for e in entries}), store_dir, decisions_dir)


def was_kept(content_id: str, decision_ids: list[str], store_dir: Path | None = None) -> bool:
    return set(decision_ids) <= set((hps.load(content_id, store_dir) or {}).get("kept_by_answer") or [])


def unkeep_plan(content_id: str, decision_ids: list[str], store_dir: Path | None = None, decisions_dir: Path | None = None) -> None:
    """Answers that changed nothing were taken back: the plan is again the one calculated without them."""
    kept = set((hps.load(content_id, store_dir) or {}).get("kept_by_answer") or [])
    _restamp(content_id, sorted(kept - set(decision_ids)), store_dir, decisions_dir)


def validate_dudas_question(q: dict) -> None:
    """The ONE contract check - a test (test_review_questions_v1.py) and cmd_question_list itself (every
    real response, before it ever reaches the frontend) both call this, never two separate notions of
    "is this shaped right". Raises ValueError with a message naming the exact field - never a silent pass."""
    for field, types in _ENVELOPE_FIELDS.items():
        if field not in q:
            raise ValueError(TXT.review_questions_v1.falta_el_campo_en_una(field, q))
        if not isinstance(q[field], types):
            raise ValueError(f"{field!r} tiene tipo {type(q[field]).__name__}, esperado uno de {types}: {q!r}")
    if q["kind"] not in QUESTION_KINDS:
        raise ValueError(f"kind desconocido: {q['kind']!r} (esperado uno de {QUESTION_KINDS})")


def open_dudas_questions(store_dir: Path | None = None, decisions_dir: Path | None = None,
                         grid_cache_dir: Path | None = None, kind: str | None = None) -> list[dict]:
    """compás + frase + voz + grilla, mixed by (contentId, seconds) - the one real "Dudas"
    list. ``kind`` (optional): filters to just that kind - an unknown value raises ValueError (the caller,
    review_api.cmd_question_list, turns that into a clear 400, never a silent empty list)."""
    if kind is not None and kind not in QUESTION_KINDS:
        raise ValueError(TXT.review_questions_v1.kind_desconocido_esperado_uno_de(kind, QUESTION_KINDS))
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
        if plan_is_current(q["content_id"], store_dir, decisions_dir):
            plan = hps.load(q["content_id"], store_dir)["plan"]
            extra["keeps"] = [f"candidate-{i}" for i, c in enumerate(candidates) if phrase_keeps(plan, c["origin_beat"])]
            extra["keeps"] += ["no_se_puede"] if phrase_keeps(plan, None) else []
        if q.get("dissent"):
            extra["dissent"], seconds = q["dissent"], q["dissent"]["seconds"]
        out.append(_envelope("frase", q["content_id"], seconds, q["message"], grid_cache_dir,
                             id=f"frase:{q['content_id']}", candidates=candidates, **extra))
    for q in open_vocal_questions(store_dir, decisions_dir):
        extra = {"context": q["context"]} if q.get("context") else {}
        plan = (hps.load(q["content_id"], store_dir) or {}).get("plan") or {}
        effects = voice_effects(plan, q["quadrature"])
        if effects:
            extra["effects"] = effects
        if plan_is_current(q["content_id"], store_dir, decisions_dir):
            extra["keeps"] = [a for a in ("si", "no", "no_se_puede") if voice_keeps(plan, q["start_seconds"], q["end_seconds"], a)]
        out.append(_envelope("voz", q["content_id"], q["start_seconds"], QUESTION_PROMPT["voz"],
                             grid_cache_dir, id=f"voz:{q['content_id']}:{q['quadrature']}",
                             endSeconds=q["end_seconds"], quadrature=q["quadrature"],
                             currentVocal=q.get("current_vocal"), realCoverage=q.get("real_coverage"), **extra))
    for q in open_grid_questions(store_dir, decisions_dir):
        r = q["review"]
        seconds = r["proposed_first_beat_ms"] / 1000.0 if r.get("proposed_first_beat_ms") is not None else None
        out.append(_envelope("grilla", q["content_id"], seconds, q["message"], grid_cache_dir, id=f"grilla:{q['content_id']}",
                             gridKind=r["kind"], calibratedMs=r["calibrated_ms"], firstBeatMs=r.get("first_beat_ms"),
                             proposedFirstBeatMs=r.get("proposed_first_beat_ms"),
                             proposedLabel=gow.mmssmmm(r["proposed_first_beat_ms"]) if r.get("proposed_first_beat_ms") is not None else None,
                             fixGridOption={"label": TXT.grid_offset_review_v1.opcion_corregi,
                                            "explanation": TXT.grid_offset_review_v1.explicacion}))
    if kind is not None:
        out = [q for q in out if q["kind"] == kind]
    out.sort(key=lambda q: (q["contentId"], q["seconds"] if q["seconds"] is not None else -1.0))
    return out
