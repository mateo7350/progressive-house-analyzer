"""review_questions_v1 (2026-11-10, Bloque C8). The real compás-question generator and answer-writer -
ONE source, meant to be reused as a thin layer by both the screen (review_api.py) and any terminal
command, per the project's own standing rule: neither may grow its own decision logic.

Never generates a question without a real, already-tested consumer behind it: a track's own
harm_plan_store_v1 BLOQUEADO status IS build_harm_plan()'s blocking condition for bar_status
"insuficiente"/"conflicto" - answering is exactly what un-blocks it (human_bar_residue ->
unified_phase_v1.resolve() -> bar_status "confirmado", HumanBarPhraseResidueTests), the next time D9
recomputes this track (triggered automatically: answering changes the decisions_fingerprint, which B5
already marks DESACTUALIZADO on its own).

FRASE QUESTIONS ARE DELIBERATELY NOT GENERATED HERE YET (2026-11-10, status updated same day). Not
because "no real case exists" any more - it was discovered this round that 3 real decisions (Julian
Millán, Behind The Wheel, Chris Cargo) are genuine frase-level corrections, migrated by A1 as kind="compas"
with the shift itself silently dropped (fix_frase_migration_v1.py, 2026-11-10 - the migration's own
formula only computed nearest_downbeat_index(old_cue0_ms), never added bars*BAR+beats; harmless at compás
granularity since a whole-bar shift never changes a mod-BAR residue, which is exactly why it went
unnoticed, but wrong at frase granularity where it does). The consumer (harm_library_batch_v1.
human_residues()/build_harm_plan_v1's human_phrase_residue, unified_phase_v1.resolve()) already exists -
it treats "frase" exactly like "compas", verified with a fake modeled on these 3 real cases
(tests/test_harm_library_batch_v1.py). What is still missing is the real, live, end-to-end confirmation:
recomputing these exact 3 tracks with the fix in place and seeing build_harm_plan() actually consume the
corrected residue - deferred until the full 215-track background run (2026-11-10) finishes, to avoid two
processes writing the same harm_plan_store_v1 files at once. Re-enable frase questions here only after
that real recompute confirms all 3 mark "respetada"/"conflicto" (never "unconsumed") - same bar "compas"
already cleared.

Candidates (2026-11-10, Opus correction): built from the REAL bar_votes + Rekordbox's own vote - never
just bar_candidate_anchor alone, which is None in a genuine "conflicto" (the anchors disagree with EACH
OTHER, not only with Rekordbox - the real cases this round, Four Candles/Deepmind). Using only
bar_candidate_anchor there would silently collapse to a single candidate and hide the real disagreement.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import harm_plan_store_v1 as hps  # noqa: E402
import human_decisions_v1 as hd  # noqa: E402
import unified_phase_v1 as up  # noqa: E402

GRID_CACHE_DIR = ROOT / "data" / "harm_grid_cache"
DEFAULT_VENV_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
DEFAULT_BATCH_SCRIPT = ROOT / "scripts" / "product" / "harm_library_batch_v1.py"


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
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return {"ok": proc.returncode == 0, "returncode": proc.returncode, "stdout": proc.stdout,
               "stderr": proc.stderr, "timed_out": False}
    except subprocess.TimeoutExpired as exc:
        return {"ok": False, "returncode": None, "stdout": exc.stdout or "", "stderr": exc.stderr or "",
               "timed_out": True}


def _grid_seconds(content_id: str, grid_cache_dir: Path | None = None) -> list[float] | None:
    path = (grid_cache_dir or GRID_CACHE_DIR) / f"{content_id}.json"
    if not path.is_file():
        return None
    grid = json.loads(path.read_text(encoding="utf-8"))["grid"]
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
