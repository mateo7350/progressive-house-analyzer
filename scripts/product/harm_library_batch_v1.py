"""harm_library_batch_v1 (2026-11-04, Bloque D: D9-D12). The real library-processing command - populates
harm_plan_store_v1 by running build_harm_plan() against every real track, from the real audio + the real
Rekordbox grid. Run under .venv (librosa) - never touches pyrekordbox/master.db itself; the real grid and
the earliest live PHA cue come from data/harm_grid_cache/ (written by harm_grid_export_v1.py, the
pyrekordbox side of the bridge - run that first, or this reports every track PENDIENTE for lack of a grid).

D9 (discover by fingerprint, build, store): for every known track with a real, exported grid,
track_fingerprint_v1.compute_fingerprints() + harm_plan_store_v1.status() says whether a stored plan is
still VIGENTE - a VIGENTE plan is never recomputed at all.

D10 (real feature cache, 2026-11-04 correction): the plan-level skip above only helps when NOTHING
changed - the common real case (one new Review answer, or a code change elsewhere) still needs a fresh
build_harm_plan() call, which is exactly when D10 matters: harm_feature_cache_v1 caches the two genuinely
expensive, purely audio-dependent steps (build_harm_plan_v1.compute_anchors(), harmonic_compat_color_v1.
analyze_track() via build_harm_plan_v1's own precomputed_anchors/precomputed_track parameters) by audio
content (+ grid/cue0/first_audible_ms for anchors) - neither depends on windows, native_vocal or any
human decision, so neither needs recomputing just because one of those changed. The first version of this
module called this "D10" for the plan-level skip alone, which was NOT the real feature cache 1d asked
for - fixed this round.

D11 (resumable, fault-isolated): each track is wrapped in its own try/except and its result (success or
failure) is saved to the store IMMEDIATELY, never held in memory - an interrupted run loses nothing already
done, and a re-run just continues from whatever is not VIGENTE yet. One track's exception never stops the
batch.

D12 (separate logs): data/harm_batch_logs/<run_id>_status.jsonl is the normal per-track outcome record
(vigente_sin_cambios / calculado / pendiente / fallo_esperado - none of these are bugs). data/
harm_batch_logs/<run_id>_errors.log is ONLY real unexpected exceptions (full traceback) - something broken
that needs fixing, never mixed with the hundreds of ordinary "pendiente" lines.

Correction (2026-11-04, same day): the first version of this module deferred human_bar_residue/
human_phrase_residue to F18, reasoning that "translating a closed decision into a residue" was still-undone
work. That was wrong - A3 already built and tested exactly that translation (build_harm_plan_v1's own
human_bar_residue/human_phrase_residue parameters, resolved through unified_phase_v1.resolve(); see
tests/test_build_harm_plan_v1.py::HumanBarPhraseResidueTests, which already existed before this round). A
closed "compas"/"frase" decision's own ``grid_beat_index`` IS the residue (resolve() reduces it mod BAR/
PHRASE itself) - there was nothing left to translate; POINT 5's real unresolved part (review_decisions'
RELATIVE global_shift/phase_offset_beats) was itself already resolved by A1's migration into
human_decisions_v1's ABSOLUTE grid_beat_index. Not wiring this in made every "vigente" plan for a track
with a real compas/frase/voz/cue decision a LIE about what "vigente" means - it was computed ignoring the
user, while B5's own fingerprint says it accounts for decisions. Fixed this round: every closed decision
(compas, frase, voz; cue at track-level granularity - see _cue_consumption()'s own docstring for why)
is now read from human_decisions_v1 and passed into build_harm_plan(), and A2 consumption is marked
immediately after ("respetada"/"conflicto") - see _mark_bar_phrase_consumption()/_mark_voz_consumption()/
_cue_consumption().

Usage:
    .venv/Scripts/python.exe scripts/product/harm_library_batch_v1.py [--limit N] [--content-id ID ...]
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import rekordbox_sync as sync  # noqa: E402
import harm_plan_store_v1 as hps  # noqa: E402
import decision_visibility_v1 as dvz  # noqa: E402
import vocal_conflict_policy_v1 as vcp  # noqa: E402
import track_fingerprint_v1 as tf  # noqa: E402
import build_harm_plan_v1 as bhp  # noqa: E402
import vocal_questions as vq  # noqa: E402
import audio_load_v1 as audio  # noqa: E402
import audio_probe as ap  # noqa: E402
import plan_stages_v1 as stages  # noqa: E402
import human_decisions_v1 as hd  # noqa: E402
import review_decisions as rd  # noqa: E402
import harm_feature_cache_v1 as hfc  # noqa: E402
import harmonic_compat_color_v1 as hc  # noqa: E402
import unified_phase_v1 as up  # noqa: E402
from plan_texts_v1 import PTXT  # noqa: E402

GRID_CACHE_DIR = ROOT / "data" / "harm_grid_cache"
LOG_DIR = ROOT / "data" / "harm_batch_logs"


def _load_grid_index() -> list[dict]:
    path = GRID_CACHE_DIR / "index.json"
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8"))["tracks"]


def _load_cached_grid(content_id: str) -> dict | None:
    path = GRID_CACHE_DIR / f"{content_id}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _old_library_rows() -> dict[str, dict]:
    """content_id -> the raw row (never the _old_plan()-transformed dict) - this script needs
    audio_sha256/len(quadratures), which _old_plan() doesn't carry through."""
    if not sync.OLD_LIBRARY.is_file():
        return {}
    rows = json.loads(sync.OLD_LIBRARY.read_text(encoding="utf-8"))["tracks"]
    return {str(r["content_id"]): r for r in rows}


def _cue0_ms(cached: dict, old_row: dict | None, grid: list[dict]) -> float:
    if cached.get("first_pha_cue_ms") is not None:
        return float(cached["first_pha_cue_ms"])
    if old_row and old_row.get("quadratures"):
        return float(old_row["quadratures"][0]["start_seconds"]) * 1000.0
    return float(grid[0]["time_ms"])


def _n_quadratures_upper_bound(grid: list[dict]) -> int:
    """2026-11-04 (Bloque D, point 1c): NEVER the OLD H/V/R scheme's own quadrature count - confirmed with
    real data (two real tracks this round, Christian Hornbostel origin=127 and Simos Tagias origin=288,
    both bar_status "confirmado"/"sin_verificar", neither a conflict or a stale field) that the old count
    is simply a different number, computed under a different scheme's own logic, with no promise of
    matching how many 32-beat windows fit from HARM's resolved origin to this real grid's end. This is
    only an UPPER bound (deliberately generous: grid length alone, ignoring where the origin will land) -
    build_harm_plan_v1.quadrature_windows()'s own max_quadratures_fitting() is the one place that computes
    the real, exact count, directly, once the origin is known; no retry, no guessing, here or there."""
    return max(0, len(grid) // 32)


def _native_vocal(old_row: dict | None, audio_path: str | None = None) -> list[dict] | None:
    return vq.native_scores((old_row or {}).get("audio_sha256"), audio_path)


def _overlap(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    return max(0.0, min(a_end, b_end) - max(a_start, b_start))


def _latest_closed(content_id: str, kind: str, directory: Path | None = None) -> dict | None:
    """Among this track's closed decisions of ``kind``, the one highest in answered_at order (oldest-
    first list) - i.e. the most recently answered. Picks up BOTH a real review_cli_v1 answer (tipo
    "respuesta"/"confirmacion") and an A1-migrated legacy one (tipo "*_legacy_unverified") the same way -
    the user's own instruction this round is "pasá TODAS las decisiones cerradas", not just the trusted
    ones; a real, fresher answer naturally supersedes an older migrated guess simply by being later."""
    decisions = [d for d in hd.load(content_id, directory) if d["kind"] == kind and d["closes"]]
    return decisions[-1] if decisions else None


def human_residues(content_id: str, grid: list[dict], directory: Path | None = None) -> dict:
    """compas/frase: a closed decision's own grid_beat_index IS the residue build_harm_plan() needs
    (resolve() reduces it mod BAR/PHRASE itself - nothing to translate, see this module's own docstring).
    Staleness check: if the grid changed since the decision was asked (its stored grid_fingerprint no
    longer matches today's), it is NOT passed to the resolver blindly - marked "conflicto" instead of
    being trusted as if nothing happened (Bloque C's future "corregí la grilla" path is exactly this
    case). A decision with no stored fingerprint at all (none of today's real ones lack it, but a future
    format could) is trusted as before - fingerprint is a safety check, never a required field."""
    fp = hd.grid_fingerprint(grid)
    out = {}
    for kind in ("compas", "frase"):
        d = _latest_closed(content_id, kind, directory)
        if d is None:
            out[kind] = {"decision": None, "residue": None, "stale": False}
            continue
        stale = bool(d.get("grid_fingerprint")) and d["grid_fingerprint"] != fp
        out[kind] = {"decision": d, "residue": None if stale else int(d["grid_beat_index"]), "stale": stale}
    return out


def reconcile_frase_with_bar(residues: dict, anchors_result: tuple) -> dict:
    """2026-11-10 (Bloque C8 point 3, real structural gap found and fixed): unified_phase_v1.resolve()'s
    frase branch does ``_nearest(bar_origin, human_phrase_residue % PHRASE, PHRASE)`` - this finds the
    value nearest to bar_origin with that residue mod PHRASE, which is NOT the same guarantee as "moves
    bar_origin only in multiples of PHRASE" (its own module docstring's claim, confirmed wrong by a test
    this round: PHRASE=4*BAR means a value's residue mod PHRASE DETERMINES its residue mod BAR too, so a
    human_phrase_residue whose own mod-BAR component disagrees with bar_origin's SILENTLY overrides the
    already-confirmed compás, exactly the thing U3 says can never happen). Not a bug in any of the 3 real
    cases fixed this round (all 3 verified consistent against the real resolver), but a real gap for any
    future one - checked here, BEFORE calling build_harm_plan() (which would otherwise bake the wrong
    origin into the plan), by running the SAME real resolve() once, cheaply (pure Python, no audio, reuses
    the already-computed anchors - never re-reads or reimplements anything) to learn today's real
    bar_origin, without resolve()'s own logic ever being touched. A genuine disagreement is treated as a
    real conflict - the frase residue is NOT passed to the real build_harm_plan() call, and is reported
    for consumption-marking as "conflicto" (never silently dropped, never silently trusted)."""
    frase = residues.get("frase") or {}
    if frase.get("residue") is None:
        return residues
    anchors, o_cur, rb_bar_residue, _grid_sorted = anchors_result
    preview = up.resolve(anchors, o_cur, rb_bar_residue=rb_bar_residue,
                         human_bar_residue=residues["compas"]["residue"])
    if preview.bar_status in ("insuficiente", "conflicto"):
        return residues  # compás itself unresolved - frase cannot be checked against it yet either way
    if frase["residue"] % up.BAR != preview.origin % up.BAR:
        residues = {**residues, "frase": {**frase, "residue": None, "bar_conflict": True}}
    return residues


def human_voz_answers(content_id: str, directory: Path | None = None) -> tuple[list[dict], list[dict]]:
    """Closed 'voz' decisions from human_decisions_v1 - NOT the legacy vocal_answers/*.json files
    build_harm_plan_v1.load_human_vocal_answers() reads (A1 already migrated those here in absolute
    terms; reading the legacy file again would be reading the same information from its pre-migration,
    less trustworthy source). Returns (answers for build_harm_plan()'s human_vocal_answers parameter,
    the raw decisions for consumption-marking afterward)."""
    closed = [d for d in hd.load(content_id, directory) if d["kind"] == "voz" and d["closes"]
             and d["answer"] in ("si", "no") and d.get("end_seconds") is not None]
    answers = [{"start": d["seconds"], "end": d["end_seconds"], "vocal": 1 if d["answer"] == "si" else 0,
                "legacy": d.get("source") == vcp.LEGACY_SOURCE}  # old Vocales-era answers go through the final policy
              for d in closed]
    return answers, closed


def _mark_bar_phrase_consumption(content_id: str, residues: dict, directory: Path | None = None) -> dict:
    report = {}
    for kind in ("compas", "frase"):
        d, stale = residues[kind]["decision"], residues[kind]["stale"]
        if d is None:
            continue
        status = "conflicto" if (stale or residues[kind].get("bar_conflict")) else "respetada"
        hd.mark_consumption(content_id, d["decision_id"], status, directory)
        report[kind] = status
    return report


PHASE_REPLACED_REASON = hd.PHASE_REPLACED_REASON


def phase_replaced_notes(residues: dict) -> list[dict]:
    """A compás/frase answer the plan could not follow (it was given against a phase that has since changed, or it disagrees with
    the compás now resolved) is REPLACED by the new plan - kept on the plan with its reason, so it is never a mute conflict."""
    out = []
    for kind in ("compas", "frase"):
        d = residues[kind]["decision"]
        if d is not None and (residues[kind]["stale"] or residues[kind].get("bar_conflict")):
            out.append({"kind": kind, "answered_at": d.get("answered_at"),
                        "reason": PHASE_REPLACED_REASON["bar_conflict" if residues[kind].get("bar_conflict") else "stale"][kind]})
    return out


def _mark_section_consumption(content_id: str, section_decisions: dict, plan: dict,
                              directory: Path | None = None) -> dict:
    """2026-11-11 (Secciones de energía, Fase 1): each closed 'seccion' decision (whether "marcado" or
    "no_existe") was consulted by build_harm_plan_v1.map_section_boundaries() either way - "respetada"
    unless the plan's own section_plan.order_conflict says the 4 marks disagreed on their fixed order, in
    which case none of them were trusted this run ("conflicto", never silently accepted)."""
    section_plan = plan.get("section_plan") or {}
    order_conflict = bool(section_plan.get("order_conflict"))
    report = {"respetada": 0, "conflicto": 0}
    for d in (section_decisions or {}).values():
        if d is None or not d["closes"]:
            continue
        status = "conflicto" if order_conflict else "respetada"
        hd.mark_consumption(content_id, d["decision_id"], status, directory)
        report[status] += 1
    return report


def _mark_conservative_voz_consumption(content_id: str, directory: Path | None = None) -> int:
    """2026-12-07: a closed voz decision answered "no se puede saber" ("no_se_puede") adopts the conservative default -
    the automatic vocal detection stays as it is - so it can neither change the plan nor conflict with it. It used to be
    read by nobody (human_voz_answers() only takes si/no), which left it "unconsumed" forever: the A2 alarm reported it
    as a real system error on every run. Marked "respetada" here, BEFORE the vigente early-return (it never changes the
    plan fingerprint, so the track is usually vigente_sin_cambios and would never reach the marking below)."""
    n = 0
    for d in hd.load(content_id, directory):
        if d["kind"] == "voz" and d["closes"] and d["answer"] == "no_se_puede" and d["consumed_status"] == "unconsumed":
            hd.mark_consumption(content_id, d["decision_id"], "respetada", directory)
            n += 1
    return n


def _mark_voz_consumption(content_id: str, voz_decisions: list[dict], plan: dict,
                          directory: Path | None = None) -> dict:
    conflicts = plan.get("human_vocal_conflicts") or []
    # 2026-12-07 final voice policy: an old answer the plan REPLACED (detector coverage < 0.30) or turned into a Dudas QUESTION is
    # "conflicto" too - and visible (decision_visibility_v1: REPLACED / QUESTION), never mute
    for key in ("human_vocal_replaced", "human_vocal_questions"):
        conflicts = conflicts + [{"start_seconds": e["start_seconds"], "end_seconds": e["end_seconds"], "touching_answers": e["answers"]}
                                 for e in plan.get(key) or []]
    report = {"respetada": 0, "conflicto": 0}
    for d in voz_decisions:
        # 2026-12-07: "in conflict" = this very answer is one of the SUBSTANTIVE answers a conflict is about - not merely
        # "overlaps a conflict window by any amount" (a sliver on a neighbour window is not a conflict of this answer)
        in_conflict = any(
            any(abs(a["start"] - d["seconds"]) < 1e-6 and abs(a["end"] - d["end_seconds"]) < 1e-6
                # an answer that AGREES with what the block got was followed, even if another answer there was not
                and (a.get("vocal") is None or a["vocal"] != c.get("automatic_vocal")) for a in c["touching_answers"])
            if c.get("touching_answers") is not None  # every real conflict names the answers it is about
            else _overlap(d["seconds"], d["end_seconds"], c["start_seconds"], c["end_seconds"]) > 0  # a bare window (older shape)
            for c in conflicts)
        status = "conflicto" if in_conflict else "respetada"
        hd.mark_consumption(content_id, d["decision_id"], status, directory)
        report[status] += 1
    return report


CUE_REPLACED_REASON = hd.CUE_REPLACED_REASON


def drop_cue_near(projected_cues: list[dict], human_time: float, tol_seconds: float = 8.0) -> float | None:
    """Honours "Mantener mi borrado": removes IN PLACE the cue closest to ``human_time`` (within tol, the same window the
    conflict was detected with) and returns its time, or None when nothing could be removed. The track's first cue (the
    implicit first run) is never removed: without it the track would have no starting point. Lives here, not in
    build_harm_plan_v1, on purpose: that file is part of the plan's code fingerprint (a change there would mark every
    stored plan stale)."""
    best = None
    for c in projected_cues:
        d = abs(float(c["start_seconds"]) - human_time)
        if d <= tol_seconds and not c.get("is_first_section") and (best is None or d < best[0]):
            best = (d, c)
    if best is None:
        return None
    projected_cues.remove(best[1])
    return float(best[1]["start_seconds"])


def _mark_cue_resolutions(content_id: str, resolutions: list[dict], directory: Path | None = None) -> None:
    """The person's answers to "you deleted a cue here" (tipo conflicto_borrado) are consumed the moment the batch runs."""
    for d in resolutions:
        if d["consumed_status"] == "unconsumed":
            hd.mark_consumption(content_id, d["decision_id"], "respetada", directory)


def _cue_consumption(content_id: str, plan: dict, hd_directory: Path | None = None) -> dict:
    """2026-12-12: applies the person's cue deletes (human_decisions_v1, tipo "borrado") to the plan, by POSITION - the one path
    for every track, old or from Discover. A delete removes the plan's cue at that time; with no cue there it is simply
    fulfilled. The delete is ALWAYS honoured while unanswered; when the plan now puts a different colour there than the one that
    was deleted, or the delete still has to be confirmed (``needs_confirmation``), it is also asked: "Mantener mi borrado /
    Aceptar el cue nuevo". The track's first cue is never removed. Positions migrated on 2026-11-02 are NOT read."""
    resolutions = hd.cue_conflict_resolutions(content_id, hd_directory)
    deletes = hd.cue_deletes(content_id, hd_directory)
    applied = {d["decision_id"] for d in deletes}
    kept, conflicts, replaced = [], [], []
    for d in deletes:
        t = float(d["seconds"])
        # the colour is read before dropping: it is what the question compares with
        near = [c for c in plan["projected_cues"] if abs(float(c["start_seconds"]) - t) <= 8.0 and not c.get("is_first_section")]
        today = min(near, key=lambda c: abs(float(c["start_seconds"]) - t))["state_bits"] if near else None
        removed = drop_cue_near(plan["projected_cues"], t)
        if removed is None and any(c.get("is_first_section") and abs(float(c["start_seconds"]) - t) <= 8.0 for c in plan["projected_cues"]):
            replaced.append({"kind": "delete_first_cue", "human_time": t, "reason": CUE_REPLACED_REASON["delete_first_cue"]})
        kept.append({"decision_id": d["decision_id"], "human_time": t, "removed_cue_time": removed, "state_bits": d.get("state_bits")})
        answered = hd.resolution_for(resolutions, t) is not None
        changed = today is not None and d.get("state_bits") not in (None, today)
        if removed is not None and not answered and (changed or d.get("needs_confirmation")):
            conflicts.append({"kind": "delete_overridden", "human_time": t, "new_cue_time": removed, "today_state_bits": today,
                              "deleted_on": d.get("deleted_on") or d["answered_at"], "old_system": bool(d.get("needs_confirmation"))})
    # a delete overruled by "Aceptar el cue nuevo" is still a decision somebody used
    for d in hd.load(content_id, hd_directory):
        if d["kind"] == "cue" and d["tipo"] in (hd.CUE_DELETE_TIPO, hd.CUE_LISTENED_TIPO) and d["closes"]:
            hd.mark_consumption(content_id, d["decision_id"], "respetada", hd_directory)
    _mark_cue_resolutions(content_id, resolutions, hd_directory)
    if any(d["kind"] == "cue" and d["tipo"] == "movido_legacy_unverified" for d in hd.load(content_id, hd_directory, include_revoked=True)):
        replaced.append({"kind": "move_or_pin_not_reconciled", "reason": CUE_REPLACED_REASON["move_or_pin_not_reconciled"]})
    return {"n": len(applied), "respetada": len(applied), "conflicts": conflicts, "replaced": replaced, "kept": kept}


def warm_features(entry: dict, old_rows: dict[str, dict]) -> bool:
    """The audio half of a track's calculation on its own: each result is stored in the feature cache as soon as it is
    ready, so nothing done is lost and the plan that follows reads it back. Writes nothing else and takes no batch lock,
    so several tracks can run this at once. The keys and functions are process_track()'s own. False = nothing to do."""
    content_id, path = entry.get("content_id"), entry.get("path")
    cached = _load_cached_grid(content_id) if content_id else None
    grid = (cached or {}).get("grid")
    if not grid or not path or not Path(path).is_file() or _n_quadratures_upper_bound(grid) <= 0:
        return False
    old_row = old_rows.get(content_id)
    if _native_vocal(old_row, path) is None:
        return False
    fp = tf.compute_fingerprints(content_id, path, grid)
    sha, cue0_ms = fp["audio_sha256"], _cue0_ms(cached, old_row, grid)
    first_audible_ms = ap.first_audible_ms(path)
    track_key, kicks_key = hfc.track_key(sha), hfc.kicks_key(sha)
    anchors_key = hfc.anchors_key(sha, fp["grid_fingerprint"], cue0_ms, first_audible_ms)
    with stages.stage(content_id, "leer"):
        if not (hfc.has("track", track_key) and hfc.has("kicks", kicks_key) and hfc.has("anchors", anchors_key)):
            audio.load(path)
    with stages.stage(content_id, "colores"):
        hfc.get_or_compute("track", track_key, lambda: hc.analyze_track(path))
    with stages.stage(content_id, "grilla"):
        kicks, _ = hfc.get_or_compute("kicks", kicks_key, lambda: bhp.kick_onsets(path))
        hfc.get_or_compute("anchors", anchors_key,
                           lambda: bhp.compute_anchors(path, grid, cue0_ms, first_audible_ms, kicks=kicks))
    return True


def process_track(entry: dict, old_rows: dict[str, dict], store_dir: Path | None = None,
                  decisions_dir: Path | None = None) -> dict:
    """One track, fully isolated (D11): returns {"content_id", "track", "result", "detail"}. ``result`` is
    one of vigente_sin_cambios / calculado / pendiente / fallo_esperado / error_real - only error_real is a
    code bug (D12).

    ``decisions_dir`` (2026-11-10, real bug found and fixed this round): every human_decisions_v1 call
    below was hardcoded to the real default store, with no way to point this function at a sandbox - a
    round-trip test on a COPY (answer -> recompute -> verify) silently read/wrote the REAL store instead,
    which looked like "nothing happened" because the fake answer in the copy was never seen. None
    (default) keeps today's real-store behavior exactly as before this parameter existed."""
    content_id, track, path, source = entry["content_id"], entry["track"], entry["path"], entry["source"]
    base = {"content_id": content_id, "track": track, "source": source}
    if not content_id:
        # 2026-11-04 (Bloque D point 1b): this is NOT "pendiente_de_reanalisis" - the track has never been
        # imported into Rekordbox at all, there is nothing to analyze or reanalyze yet. The real action
        # for the user is to import+analyze it in Rekordbox first, never a Review question.
        return {**base, "result": "no_importado_a_rekordbox", "detail": "no está importado a Rekordbox"}
    cached = _load_cached_grid(content_id)
    if cached is None:
        return {**base, "result": "pendiente", "detail": "sin grilla exportada - correr harm_grid_export_v1.py"}
    grid = cached["grid"]
    if not grid or not path or not Path(path).is_file():
        return {**base, "result": "fallo_esperado", "detail": PTXT.harm_library_batch_v1.audio_no_encontrado_en_disco}
    fp = tf.compute_fingerprints(content_id, path, grid)
    status = hps.status(content_id, fp, store_dir)
    _mark_conservative_voz_consumption(content_id, decisions_dir)
    if status["status"] == hps.VIGENTE:
        return {**base, "result": "vigente_sin_cambios", "detail": None}
    old_row = old_rows.get(content_id)
    consumption = {}
    try:
        native_vocal = _native_vocal(old_row, path)
        if native_vocal is None:
            hps.save_failure(content_id, PTXT.harm_library_batch_v1.sin_evidencia_de_voz_native, fp, store_dir)
            return {**base, "result": "fallo_esperado", "detail": PTXT.harm_library_batch_v1.sin_evidencia_de_voz_native_2}
        n_quadratures = _n_quadratures_upper_bound(grid)
        if n_quadratures <= 0:
            hps.save_failure(content_id, "grilla real demasiado corta para ninguna cuadratura completa", fp, store_dir)
            return {**base, "result": "fallo_esperado", "detail": "grilla demasiado corta"}
        cue0_ms = _cue0_ms(cached, old_row, grid)
        first_audible_ms = ap.first_audible_ms(path)
        residues = human_residues(content_id, grid, decisions_dir)
        previous = (hps.load(content_id, store_dir) or {}).get("fingerprints") or {}
        hd.flag_marks_moved_by_grid(content_id, grid, previous.get("grid_fingerprint") not in (None, fp["grid_fingerprint"]),
                                    decisions_dir)
        section_decisions = hd.section_decisions(content_id, decisions_dir)
        if residues["frase"]["residue"] is None and residues["frase"]["decision"] is None:
            # 2026-11-11 (Secciones de energía, point 4 - "resolver frase gratis"): only ever a FALLBACK,
            # never overrides a real 'frase' decision - fed through the exact same reconcile_frase_with_bar
            # check below as any other frase residue, so the already-fixed bar-vs-frase silent-override
            # guard (point 3, 2026-11-10) applies to this source too, no new bypass.
            bonus = bhp.section_phrase_bonus_residue(section_decisions, grid)
            if bonus is not None:
                residues = {**residues, "frase": {"decision": None, "residue": bonus, "stale": False,
                                                   "from_section_bonus": True}}
        voz_answers, voz_decisions = human_voz_answers(content_id, decisions_dir)
        # D10 (point 1d): neither of these two depends on windows/native_vocal/human answers - only on
        # the audio itself (+ grid/cue0/first_audible_ms for anchors) - caching them here is what lets a
        # new Review answer or an unrelated code change skip the real audio work entirely, not just a
        # fully-unchanged track (that case was already covered by the VIGENTE check above).
        # where the kicks are depends on the audio alone: found once, then compared with whatever grid the track has
        kicks_result, kicks_cached = hfc.get_or_compute(
            "kicks", hfc.kicks_key(fp["audio_sha256"]), lambda: bhp.kick_onsets(path))
        anchors_result, anchors_cached = hfc.get_or_compute(
            "anchors", hfc.anchors_key(fp["audio_sha256"], fp["grid_fingerprint"], cue0_ms, first_audible_ms),
            lambda: bhp.compute_anchors(path, grid, cue0_ms, first_audible_ms, kicks=kicks_result))
        track_result, track_cached = hfc.get_or_compute(
            "track", hfc.track_key(fp["audio_sha256"]), lambda: hc.analyze_track(path))
        # point 3 (2026-11-10): never trust a frase residue that disagrees with today's real compás -
        # checked BEFORE build_harm_plan() bakes a possibly-wrong origin into the plan.
        residues = reconcile_frase_with_bar(residues, anchors_result)
        plan = bhp.build_harm_plan(path, grid, cue0_ms, n_quadratures, native_vocal,
                                   first_audible_ms=first_audible_ms, human_vocal_answers=voz_answers,
                                   human_bar_residue=residues["compas"]["residue"],
                                   human_phrase_residue=residues["frase"]["residue"],
                                   precomputed_anchors=anchors_result, precomputed_track=track_result,
                                   human_section_decisions=section_decisions)
        plan["grid_offset_review"] = bhp.grid_offset_review(path, kicks_result, grid)
        problems = bhp.validate_harm_plan(plan)
        if problems:  # never published as a plan: it becomes a system error (D12), not something Review would show
            raise ValueError("plan HARM inválido: " + "; ".join(problems[:5]))
    except Exception as exc:  # noqa: BLE001 - D12: a real bug, logged with its traceback, never silent
        tb = traceback.format_exc()
        hps.save_failure(content_id, f"{type(exc).__name__}: {exc}", fp, store_dir)
        return {**base, "result": "error_real", "detail": f"{type(exc).__name__}: {exc}", "traceback": tb}
    consumption["bar_phrase"] = _mark_bar_phrase_consumption(content_id, residues, decisions_dir)
    if any(d is not None for d in section_decisions.values()):
        consumption["seccion"] = _mark_section_consumption(content_id, section_decisions, plan, decisions_dir)
    if voz_decisions:
        consumption["voz"] = _mark_voz_consumption(content_id, voz_decisions, plan, decisions_dir)
    cue_result = _cue_consumption(content_id, plan, hd_directory=decisions_dir)
    if cue_result["n"]:
        consumption["cue"] = {k: v for k, v in cue_result.items() if k not in ("conflicts", "replaced", "kept")}
    # 2026-11-11 (Opus checkpoint, point 2): a non-empty conflicts list used to only ever flip a
    # decision's own consumed_status to "conflicto" (invisible bookkeeping, hd.load() only) - persisted
    # here as a real plan field (same role human_vocal_conflicts already plays) so Review can actually
    # show "the new plan wants a cue where you deleted one" instead of resolving it in silence.
    plan["human_cue_decision_conflicts"] = cue_result.get("conflicts", [])
    plan["human_cue_replaced"] = cue_result.get("replaced", [])      # moved/pinned cue, old phase shift: note, not a question
    plan["human_cue_deletes_kept"] = cue_result.get("kept", [])      # "Mantener mi borrado": the cue the plan dropped
    plan["human_phase_replaced"] = phase_replaced_notes(residues)    # compás/frase answers the new plan could not follow: note with reason
    sec_vote = bhp.section_phrase_vote(section_decisions, grid)      # 2026-12-10: how the section marks voted the phrase (info + dissenting marks)
    if sec_vote["status"] != "insufficient":
        plan["section_phrase_vote"] = sec_vote
    if plan.get("blocked"):
        # 2026-11-04 (Bloque D point 1b): a real, valid resolver outcome - anchors disagreeing with each
        # other or with Rekordbox's own grid - is NOT a system error. Saved WITH fingerprints (unlike a
        # real failure) so a later grid fix or a closed "compas" answer correctly moves it out of
        # BLOQUEADO next run, and WITH the real candidates (bar_candidate_rb/bar_candidate_anchor/
        # bar_votes, added to unified_phase_v1.resolve()'s own support dict this same round) so Review has
        # a real question to ask, never just a blocked status with no way forward.
        reason = plan["unified_phase"]["bar_status"]
        hps.save_blocked(content_id, plan["unified_phase"], fp, store_dir)
        return {**base, "result": "bloqueado", "detail": f"compás sin resolver ({reason})",
               "consumption": consumption, "feature_cache": {"anchors": anchors_cached, "track": track_cached}}
    hps.save_plan(content_id, plan, fp, store_dir)
    return {**base, "result": "calculado", "detail": None, "consumption": consumption,
           "feature_cache": {"anchors": anchors_cached, "track": track_cached}}


def run_batch(limit: int | None = None, only_content_ids: list[str] | None = None,
             store_dir: Path | None = None, log_dir: Path | None = None,
             decisions_dir: Path | None = None, lock_path: Path | None = None) -> dict:
    """2026-11-11 (Opus checkpoint, point 7f - real gap found: this round's own concurrent-recompute
    incident, two run_batch()-style processes writing data/harm_plans/ at the same time with no lock at
    all between them, confirmed by grep before this fix - only harm_write_v1.real_run() had a lock, for a
    different concern, the real Rekordbox write). Reuses harm_write_v1.acquire_lock()/release_lock() (same
    stale-lock-clearing logic, never a second copy) with its own HARM_BATCH_LOCK_PATH - refuses to start a
    second concurrent batch run rather than risk the exact corruption this round hit and had to recover
    from by hand. ``lock_path`` (default pdp.HARM_BATCH_LOCK_PATH) is a test seam only."""
    import harm_write_v1 as hw
    import pha_data_paths_v1 as pdp
    hw.acquire_lock(lock_path or pdp.HARM_BATCH_LOCK_PATH)
    try:
        return _run_batch_locked(limit, only_content_ids, store_dir, log_dir, decisions_dir)
    finally:
        hw.release_lock(lock_path or pdp.HARM_BATCH_LOCK_PATH)


def _cached_audio_sha256(content_id, path, store_dir: Path | None = None) -> str | None:
    """Same role as harm_review_v1's own helper of the same name - a VIGENTE plan's stored fingerprints
    already has this; a real file hash is only ever the fallback, never re-analysis."""
    doc = hps.load(content_id, store_dir) if content_id else None
    cached = ((doc or {}).get("fingerprints") or {}).get("audio_sha256")
    if cached:
        return cached
    if not path or not Path(path).is_file():
        return None
    return tf.track_identity(content_id, path)["audio_sha256"]


def _canonical_index(store_dir: Path | None = None) -> list[dict]:
    """2026-11-11 (Opus checkpoint 2, point 2): the batch's own universe used to be every entry in
    index.json verbatim, no dedupe at all - the real gap this round found (203 vs Review's 202). Now
    applies the SAME canonical identity grouping Review's known_tracks() uses
    (track_fingerprint_v1.dedupe_by_audio_identity()) - never a second, parallel notion of "which tracks
    exist"."""
    index = _load_grid_index()
    canonical, _duplicates = tf.dedupe_by_audio_identity(
        index, lambda cid, path: _cached_audio_sha256(cid, path, store_dir))
    return canonical


def _run_batch_locked(limit: int | None, only_content_ids: list[str] | None, store_dir: Path | None,
                      log_dir: Path | None, decisions_dir: Path | None) -> dict:
    index = _canonical_index(store_dir)
    if only_content_ids:
        wanted = set(only_content_ids)
        index = [t for t in index if t["content_id"] in wanted]
    # index.json's own order is already review_api.py's known_tracks()/dedupe order - kept as-is, never
    # re-sorted by source (that would bias --limit toward whichever source a reordering favored).
    if limit is not None:
        index = index[:limit]
    old_rows = _old_library_rows()

    log_dir = log_dir or LOG_DIR
    log_dir.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    status_path = log_dir / f"{run_id}_status.jsonl"
    errors_path = log_dir / f"{run_id}_errors.log"

    counts: dict[str, int] = {}
    errors = []
    decision_totals: dict[str, dict[str, int]] = {}  # 1a report: kind -> {"respetada": n, "conflicto": n}
    cache_totals = {"anchors_hit": 0, "anchors_miss": 0, "track_hit": 0, "track_miss": 0}  # 1d report
    with status_path.open("w", encoding="utf-8") as status_f:
        for entry in index:
            result = process_track(entry, old_rows, store_dir, decisions_dir)
            counts[result["result"]] = counts.get(result["result"], 0) + 1
            status_f.write(json.dumps({k: v for k, v in result.items() if k != "traceback"},
                                      ensure_ascii=False) + "\n")
            if result["result"] == "error_real":
                errors.append(result)
            for kind, outcome in (result.get("consumption") or {}).items():
                if kind == "bar_phrase":  # {"compas": "respetada"|"conflicto", "frase": ...} - no bucket of its own
                    for sub_kind, status in outcome.items():
                        decision_totals.setdefault(sub_kind, {"respetada": 0, "conflicto": 0})[status] += 1
                else:
                    bucket = decision_totals.setdefault(kind, {"respetada": 0, "conflicto": 0})
                    for status in ("respetada", "conflicto"):
                        bucket[status] += outcome.get(status, 0)
            fc = result.get("feature_cache")
            if fc:
                cache_totals["anchors_hit" if fc["anchors"] else "anchors_miss"] += 1
                cache_totals["track_hit" if fc["track"] else "track_miss"] += 1

    if errors:
        with errors_path.open("w", encoding="utf-8") as err_f:
            for e in errors:
                err_f.write(f"{e['track']} ({e['content_id']})\n{e['traceback']}\n{'-' * 80}\n")

    # 2026-11-10: A2's own alarm (hd.unconsumed_decisions()) existed since plan A1/A2 but nothing in the
    # real pipeline ever called it outside its own unit test - it was dormant, not active, which is the
    # real reason it never flagged the hundreds of decisions 1a's fix found genuinely unconsumed before
    # this round. Wired here, for every track this run actually touched (never the whole library on every
    # run - a track process_track() never reached, e.g. one still PENDIENTE for lack of a grid, has
    # nothing new to report and is not re-checked). A non-empty result here is a REAL system error (D12):
    # something marked a decision "closed" without anything ever consuming it - written to its own file,
    # never mixed into the normal per-track status log.
    unconsumed = []
    for entry in index:
        content_id = entry.get("content_id")
        if not content_id:
            continue
        for d in hd.unconsumed_decisions(content_id, directory=decisions_dir, min_age_seconds=60.0):
            unconsumed.append({**d, "content_id": content_id})
    if unconsumed:
        unconsumed_path = log_dir / f"{run_id}_unconsumed_decisions.log"
        unconsumed_path.write_text(
            "\n".join(f"{d['decision_id']} content_id={d['content_id']} kind={d['kind']} "
                     f"tipo={d['tipo']} answered_at={d['answered_at']}" for d in unconsumed),
            encoding="utf-8")
    else:
        unconsumed_path = None

    # 2026-12-07: the invariant "a human decision the plan did not follow always has a VISIBLE destination" (see
    # decision_visibility_v1). A mute conflict of a kind with no pending policy is a real system error, like an unconsumed
    # decision; the known voice gap is counted and printed but does not fail the run.
    silent = []
    for entry in index:
        content_id = entry.get("content_id")
        if content_id:
            doc = hps.load(content_id, store_dir)
            silent += [{**d, "content_id": content_id}
                       for d in dvz.silent_conflicts(content_id, doc, hd.load(content_id, decisions_dir))]
    silent_errors = [d for d in silent if d["kind"] not in dvz.KNOWN_UNRESOLVED_KINDS]

    return {"run_id": run_id, "total": len(index), "counts": counts, "n_errors": len(errors),
           "status_path": str(status_path), "errors_path": str(errors_path) if errors else None,
           "decision_totals": decision_totals, "cache_totals": cache_totals,
           "n_unconsumed": len(unconsumed), "unconsumed_path": str(unconsumed_path) if unconsumed_path else None,
           "n_silent_conflicts": len(silent), "n_silent_conflict_errors": len(silent_errors),
           "silent_conflicts_by_kind": {k: sum(1 for d in silent if d["kind"] == k) for k in sorted({d["kind"] for d in silent})}}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--content-id", action="append", default=None)
    parser.add_argument("--store-dir", type=Path, default=None,
                        help="harm_plan_store_v1 override (testing/sandbox only)")
    parser.add_argument("--decisions-dir", type=Path, default=None,
                        help="human_decisions_v1 override (testing/sandbox only)")
    parser.add_argument("--warm", action="store_true",
                        help="only the audio half, into the feature cache (no plan, no batch lock): see warm_features()")
    parser.add_argument("--json", action="store_true",
                        help="also print the final result as one JSON line, for a caller to parse "
                             "(review_questions_v1.recompute_one_track's own subprocess bridge)")
    args = parser.parse_args()

    if args.warm:
        old_rows = _old_library_rows()
        wanted = set(args.content_id or [])
        for entry in _load_grid_index():
            if entry.get("content_id") in wanted:
                warm_features(entry, old_rows)
        return 0
    result = run_batch(limit=args.limit, only_content_ids=args.content_id,
                       store_dir=args.store_dir, decisions_dir=args.decisions_dir)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    print(f"Run {result['run_id']}: {result['total']} tracks procesados")
    for k, v in sorted(result["counts"].items()):
        print(f"  {k}: {v}")
    print(f"Log de estado: {result['status_path']}")
    if result["decision_totals"]:
        print("\nDecisiones humanas cerradas - consumo real (1a):")
        for kind, outcome in sorted(result["decision_totals"].items()):
            print(f"  {kind}: respetada={outcome['respetada']} conflicto={outcome['conflicto']}")
    ct = result["cache_totals"]
    if ct["anchors_hit"] + ct["anchors_miss"]:
        print(f"\nCaché de features (1d): anclas hit={ct['anchors_hit']} miss={ct['anchors_miss']} | "
              f"track/chroma hit={ct['track_hit']} miss={ct['track_miss']}")
    if result["n_unconsumed"]:
        print(f"\n{result['n_unconsumed']} DECISIONES CERRADAS SIN CONSUMIR (A2, error real) - "
              f"ver {result['unconsumed_path']}")
    if result["n_silent_conflicts"]:
        label = "ERROR REAL" if result["n_silent_conflict_errors"] else PTXT.harm_library_batch_v1.brecha_conocida_a_la_espera
        print(f"\n{result['n_silent_conflicts']} CONFLICTOS MUDOS (decisión humana que el plan no siguió y no se ve en ningún lado; "
              f"{label}): {result['silent_conflicts_by_kind']}")
    if result["n_errors"]:
        print(f"\n{result['n_errors']} ERRORES REALES - ver {result['errors_path']}")
    return 1 if (result["n_errors"] or result["n_unconsumed"] or result["n_silent_conflict_errors"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
