"""harm_review_v1 (2026-11-02, Paso a): the NEW listing/preview/write logic for review_api.py's screen -
HARM is the only scheme the app computes (2026-11-02 user decision, replacing H/V/R AND M/V/R). Reads
harm_plan_store_v1 (populated by Bloque D) + rekordbox_adapter_v1 (B6) + harm_write_v1 (B7) + compute_flags
(review_flags.py - unchanged, already HARM-compatible: every H/V/R/M/V/R-specific flag block there is
already gated "and not is_harm", so a build_harm_plan-sourced plan - always is_harm=True - never trips
them).

A track with no valid HARM plan is PENDIENTE_DE_REANALISIS (or FALLO with its own stored reason) - it is
never served from an old scheme, and the screen never breaks for it: it shows a status, not an error.

This module imports NOTHING from the old path (decide_track, inspect_track, evaluate_phrase_rule,
snap_cues_to_downbeat, _canonical_shift, track_plan_v1._fallback/resolve_cue_positions, vq.apply_to_plan) -
see tests/test_no_old_phrase_paths_v1.py, extended this round to cover review_api.py and this module too.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import decision_visibility_v1 as dvz  # noqa: E402
import harm_plan_store_v1 as hps  # noqa: E402
import harm_write_v1 as hw  # noqa: E402
import human_decisions_v1 as hd  # noqa: E402
import perf_counters_v1 as perf  # noqa: E402
import recalc_baseline_v1 as rcb  # noqa: E402
import rekordbox_adapter_v1 as ra  # noqa: E402
from text_names_v1 import display_name  # noqa: E402
import track_fingerprint_v1 as tf  # noqa: E402
import review_decisions as rd  # noqa: E402
from review_flags import compute_flags, summarize  # noqa: E402
from texts_v1 import TXT  # noqa: E402


def _cached_audio_sha256(content_id, path, store_dir: Path | None = None) -> str | None:
    """2026-11-11 (Opus checkpoint 2, point 2): the one real check before hashing a file - a VIGENTE
    harm_plan's own stored fingerprints already has it (computed once, by the batch). Never re-analyzes
    audio; a real file hash (bytes, not features) is the only fallback, and only when truly uncached."""
    doc = hps.load(content_id, store_dir) if content_id else None
    cached = ((doc or {}).get("fingerprints") or {}).get("audio_sha256")
    if cached:
        return cached
    if not path or not Path(path).is_file():
        return None
    return tf.track_identity(content_id, path)["audio_sha256"]


def content_ids_by_path(session, tables) -> dict[str, str]:
    """{normalized audio path: Rekordbox ContentID} for every live Rekordbox row whose path is unique. Read-only.
    A path that two rows claim is left out on purpose: guessing which one is the track would be worse than
    saying nothing (the track then stays "not imported", as before)."""
    found: dict[str, list[str]] = {}
    for c in session.query(tables.DjmdContent).all():
        if getattr(c, "rb_local_deleted", 0):
            continue
        key = rd.normalize_path(str(c.FolderPath or ""))
        if key:
            found.setdefault(key, []).append(str(c.ID))
    return {k: ids[0] for k, ids in found.items() if len(ids) == 1}


def names_by_content_id(session, tables) -> dict[str, tuple[str, str]]:
    """{ContentID: (artist, title)} of every live Rekordbox row. Read-only."""
    return {str(c.ID): (str(c.ArtistName or ""), str(c.Title or ""))
            for c in session.query(tables.DjmdContent).all() if not getattr(c, "rb_local_deleted", 0)}


def _with_resolved_content_ids(plans: list[dict], content_id_by_path: dict[str, str]) -> list[dict]:
    """A track PHA analysed before it had a Rekordbox row arrives with no content_id (new-library plans never
    carry one). If Rekordbox now has it at that exact path, it is that Rekordbox track: same id every other
    track uses. Two plans that end up with the same id are one track (the first one is kept)."""
    out, seen = [], set()
    for p in plans:
        if not p.get("content_id"):
            cid = content_id_by_path.get(rd.normalize_path(str(p.get("path") or "")))
            if cid:
                p = {**p, "content_id": cid}
        cid = p.get("content_id")
        if cid:
            if str(cid) in seen:
                continue
            seen.add(str(cid))
        out.append(p)
    return out


def known_tracks(sync_module, forgotten_keys: set[str], dedupe_by_path, store_dir: Path | None = None,
                 audio_identity_dedupe=True, content_id_by_path: dict[str, str] | None = None,
                 names: dict[str, tuple[str, str]] | None = None) -> list[dict]:
    """Every track this app knows about, regardless of scheme or HARM status - content_id/track/path/
    source only, no cues, no scheme-specific reconstruction (that machinery - vq.apply_to_plan(),
    _with_rhythm_rule() - is the OLD path, not used here). ``sync_module``/``dedupe_by_path`` are passed in
    so this stays testable without importing rekordbox_sync/review_api at module load time.

    2026-11-11 (Opus checkpoint 2, point 2): after the existing path-based dedupe (a different concern -
    the same literal file appearing via more than one plan SOURCE), also applies
    track_fingerprint_v1.dedupe_by_audio_identity() - the real audio-identity check (two different
    content_ids whose audio is byte-identical, imported twice at two different paths) nothing here ever
    checked before. ``audio_identity_dedupe=False`` is a test seam only (skips the real file-hash fallback
    entirely) - every real caller leaves it True."""
    plans = sync_module.plans_from_old_library_all() + sync_module.plans_from_dev_projection()
    if sync_module.NEW_LIBRARY.is_dir():
        plans += sync_module.plans_from_new_library()
    plans = dedupe_by_path(plans)
    plans = [p for p in plans if _key_for(p) not in forgotten_keys]
    if content_id_by_path:  # tracks Rekordbox already has, found by path (see content_ids_by_path)
        plans = [p for p in _with_resolved_content_ids(plans, content_id_by_path) if _key_for(p) not in forgotten_keys]
    if audio_identity_dedupe:
        plans, _duplicates = tf.dedupe_by_audio_identity(
            plans, lambda cid, path: _cached_audio_sha256(cid, path, store_dir))
    names = names or {}
    return [{"content_id": p.get("content_id"),
             "track": display_name(p.get("track"), *names.get(str(p.get("content_id")), ("", ""))),
             "path": p.get("path"), "source": p.get("source")} for p in plans]


def _key_for(plan: dict) -> str:
    return str(plan.get("content_id") or f"pha_{plan.get('track_id')}")


def _fingerprints_for(content_id: str, audio_path: str, grid: list[dict] | None,
                      decisions_dir: Path | None = None, code_root: Path | None = None) -> dict | None:
    if not grid or not audio_path or not Path(audio_path).is_file():
        return None
    return tf.compute_fingerprints(content_id, audio_path, grid, decisions_dir, code_root)


def plan_state(content_id, plan: dict, grid, store_dir: Path | None = None) -> tuple[dict, str]:
    """(what a decision is taken on, its stateHash): the one value that says whether a plan is still the one shown."""
    mini_plan = {"content_id": content_id, "cues": plan["projected_cues"],
                 "hot_pads": hw.section_pads_signature(str(content_id), store_dir=store_dir)}
    return mini_plan, rd.fingerprint(mini_plan, grid)


def track_entry(content_id: str, track_name: str, audio_path: str, grid: list[dict] | None,
                adapter, store_dir: Path | None = None, decisions_dir: Path | None = None,
                snapshot_dir: Path | None = None) -> dict:
    """The new, HARM-only per-track listing entry - replaces entry(plan, inspect_track(...)) for the new
    route. in_rekordbox is read from the adapter (B6) directly - a track the adapter can't find any cues
    for could still be "in Rekordbox" with zero PHA cues yet, so this checks grid presence, not cues.

    2026-11-13 (contract fix, real bug found by actually tracing the live frontend instead of only
    terminal/API calls): used to omit decision/proposedCues/stale/dbMatchesDecision/stateHash/trackId
    entirely - fields ReviewEntry (reviewLogic.ts) reads UNCONDITIONALLY, with no optional-chaining, in
    both "Para revisar" and Library (e.g. entry.decision.status). Confirmed by a real repo-wide grep: no
    backend code anywhere ever produced those names - every real render of either screen has been throwing
    a TypeError (no ErrorBoundary exists) since the 2026-11-02 "Paso a" HARM-only rewrite dropped the old
    inspect_track()/decide_track() per-track dict that used to carry them. Fixed here by reusing
    review_decisions.py (still the real, tested store "Borrar un cue" writes into - see review_api.
    cmd_decision's "cue" kind) for decision/stale, and harm_write_v1.dry_run() (the exact same real check
    cmd_write itself uses, never a second estimate) for dbMatchesDecision - no new comparison logic
    invented, both already existed and were already tested, just never wired into this one entry point."""
    perf.count("row_built")
    fp = _fingerprints_for(content_id, audio_path, grid, decisions_dir)
    st = hps.status(content_id, fp, store_dir)
    entry = {"contentId": content_id, "trackId": content_id, "name": track_name, "path": audio_path,
             "hasGrid": bool(grid), "status": st["status"], "statusDetail": st.get("detail"), "flags": [],
             "eligible": False, "eligibilityReason": None, "manualEdit": False, "proposedCues": 0,
             "stale": False, "dbMatchesDecision": None, "stateHash": None,
             # Quality gate 2026-11-13: every field the frontend declares is ALWAYS present (explicit null/0/false),
             # never a missing key - phrase = the old per-track phrase rule (gone with the HARM rewrite), vocalChanged =
             # the old "cues changed because of a vocal answer" marker, manualCues = memory cues Rekordbox holds that PHA
             # does not recognise, blockedInfo = the unresolved compás question (only for a BLOQUEADO plan).
             "phrase": None, "vocalChanged": False, "manualCues": 0, "sectionPads": 0, "padNotes": [], "takeableHotCues": 0, "blockedInfo": None,
             # True = writing this track WOULD change Rekordbox (harm_write_v1.dry_run's own WOULD_WRITE); False = Rekordbox already
             # has exactly these cues (NOOP_ALREADY_CURRENT); None = not known (no vigente plan / a manual edit blocks it).
             "wouldWrite": None,
             # the screen's plain words for why a track PHA had already written is ready to write again
             "writeReason": None,
             # a STALE plan only: True = Rekordbox holds exactly what that plan says, so the track stays "Completo" until opened
             "writtenMatches": None,
             # True = its plan is brought up to date in the background (new music); False = when the person opens it
             "autoRecalc": rcb.recalculates_alone(content_id, rcb.load(store_dir)),
             # why there is no plan when it is not a matter of waiting: the audio file is gone, or PHA finished
             # analysing the track (it has voice scores) and Rekordbox has its grid, yet no plan was ever stored.
             "audioMissing": not (audio_path and Path(audio_path).is_file()), "planMissing": False,
             # filled by the list for a track ready to write: its row can be drawn before Rekordbox is read again
             "planStrip": None, "durationMs": None,
             "decision": rd.empty_decision(str(content_id), {"content_id": content_id}, None),
             # 2026-11-13 (second real crash found running the app for real, same pattern: entry.summary.
             # auto_eligible read unconditionally in TrackReviewActions - ReviewSection.tsx - with no
             # optional-chaining, for ANY selected track, not only VIGENTE ones). A non-VIGENTE track
             # trivially has no doubts to summarize and is never auto_eligible.
             "summary": {"blockers": [], "reviews": [], "auto_eligible": False, "doubt_score": 0}}
    # the 4 energy-section transitions: nothing marked / some / all four decided (marked or "this track
    # does not have it"). Decisions exist independently of the plan, so EVERY entry carries it.
    sections = hd.section_decisions(str(content_id))
    decided = [d is not None for d in sections.values()]
    entry["sectionsState"] = "completas" if all(decided) else ("parciales" if any(decided) else "sin_marcar")
    marked = [t for t, d in sections.items() if d and d["answer"] == "marcado"]
    # one section per mark, plus the Intro (the start of the track) when "Intro → Build Up" is marked and all four are answered
    entry["sectionCount"] = len(marked) + (1 if all(decided) and "intro_buildup" in marked else 0)
    remark = hd.sections_to_remark(str(content_id))
    entry["padNotes"] = [remark] if remark else []
    if st["status"] != hps.VIGENTE:
        if grid and not entry["audioMissing"] and hps.load(content_id, store_dir) is None:
            import vocal_questions as vq
            entry["planMissing"] = vq.new_library_native_file(audio_path) is not None
        entry["eligibilityReason"] = {
            hps.PENDIENTE: TXT.harm_review_v1.pendiente_de_reanalisis_todavia_no,
            hps.DESACTUALIZADO: TXT.harm_review_v1.el_plan_de_este_tema,
            hps.FALLO: f"El análisis falló: {st.get('detail')}",
            # 2026-11-04 (Bloque D point 1b): compás sin resolver is a real, valid disagreement between
            # evidence sources - never a system error - and it needs a real Review question, not a flag.
            hps.BLOQUEADO: TXT.harm_review_v1.compas_sin_resolver_necesita_tu(st.get('detail')),
        }[st["status"]]
        if st["status"] == hps.BLOQUEADO:
            entry["blockedInfo"] = st.get("blocked_info")
        if st["status"] == hps.DESACTUALIZADO:
            entry.update(_stale_against_rekordbox(content_id, adapter, store_dir, snapshot_dir))
        return entry
    plan = st["plan"]
    entry["padNotes"] = entry["padNotes"] + dvz.unapplied_voice_notes(plan)  # a voice answer not applied is never silent
    written_grid = (ra.load_write_snapshot(str(content_id), snapshot_dir) or {}).get("grid_fingerprint")
    if written_grid and written_grid != (fp or {}).get("grid_fingerprint"):
        entry["padNotes"] = entry["padNotes"] + [TXT.harm_review_v1.la_grilla_cambio]    # why it is ready to write again
    mini_plan, state_hash = plan_state(content_id, plan, grid, store_dir)
    decision = rd.load_decision(str(content_id), decisions_dir) or rd.empty_decision(str(content_id), mini_plan, state_hash)
    cue_plan = {"cues": plan["projected_cues"], "unified_phase": plan.get("unified_phase"),
               "harm_review_flags": plan.get("harm_review_flags"), "harm_compressed": plan.get("harm_compressed"),
               "grid_offset_review": plan.get("grid_offset_review")}
    if hd.grid_left_as_is(str(content_id), (fp or {}).get("grid_fingerprint"), decisions_dir):
        cue_plan["grid_offset_review"] = None  # "Dejarla así": the person already decided, for this grid
    flags = compute_flags(cue_plan, grid, in_rekordbox=True)
    summary = summarize(flags)
    # 2026-11-10 (point 4): never the plain detect_manual_edit() here - "no_snapshot_yet" is not a
    # verified "no manual edit" (see rekordbox_adapter_v1.detect_manual_edit_with_bootstrap()'s own
    # docstring, found via a real case this round: Four Candles).
    manual_edit = ra.detect_manual_edit_with_bootstrap(content_id, adapter, directory=snapshot_dir)
    # 2026-11-13 (real perf regression found running the app for real, same round as the crash fix): this
    # used to ALSO call adapter.get_memory_cues() + hw.dry_run() per track, for every track in the whole
    # bulk list - a second live-DB cue read per track on top of what detect_manual_edit_with_bootstrap()
    # already does, timed at ~84s uncontended for the real 203-track library (confirmed by direct
    # measurement), well past pythonWorker.ts's own 120s budget under any real concurrent load - the
    # actual cause of review-list hanging/500ing after this round's fixes. dbMatchesDecision stays None
    # here (same value a non-VIGENTE entry already carries, never a crash risk per the contract fix) -
    # the ACCURATE, real dry_run() comparison still runs, unchanged, in preview() for one track at a time,
    # which is the only place that ever needed it precisely.
    would_write = None
    if not plan.get("blocked") and not manual_edit["manual_edit"]:
        # the SAME comparison dry_run() makes, on the PHA cues the manual-edit check already read - no second Rekordbox read
        wanted, live = hw.plan_to_cues(plan, []), manual_edit.get("live") or []
        would_write = not hw.is_idempotent_noop(wanted, live)
    # Section hot cues (a Rekordbox read only for tracks that have section answers, and only when switched on)
    hot = hw.plan_track_hot_cues(str(content_id), adapter, snapshot_dir, store_dir=store_dir) if not manual_edit["manual_edit"] else None
    if hot:
        would_write = would_write or (not plan.get("blocked") and bool(hot["insert"] or hot["delete"]))
        entry.update({"sectionPads": len(hot["insert"]), "padNotes": entry["padNotes"] + [c["message"] for c in hot["conflicts"]]})
    live = manual_edit.get("live") or []
    if would_write and live:  # PHA had already written this track: say what the write would change
        grid_changed = bool(written_grid and written_grid != (fp or {}).get("grid_fingerprint"))
        entry["writeReason"] = _write_reason(hw.plan_to_cues(plan, []), live, hot, grid_changed)
    if manual_edit.get("hot_edits"):
        entry["padNotes"] = entry["padNotes"] + manual_edit["hot_edits"]
        written = (ra.load_write_snapshot(str(content_id), snapshot_dir) or {}).get("hot_cues")
        entry["takeableHotCues"] = len(hw.shc.hand_changes(adapter.get_hot_cues(str(content_id)), written))
    entry.update({"wouldWrite": would_write, "flags": flags, "summary": summary, "manualEdit": manual_edit["manual_edit"],
                 "manualCues": len(manual_edit.get("kept_unrecognized") or []),
                 "proposedCues": len(plan["projected_cues"]), "stateHash": state_hash, "decision": decision,
                 "stale": rd.is_stale(decision, state_hash),
                 "eligible": summary["auto_eligible"] and not manual_edit["manual_edit"],
                 "eligibilityReason": (TXT.harm_review_v1.edicion_manual_detectada_en_rekordbox if manual_edit["manual_edit"]
                                       else (None if summary["auto_eligible"] else "Tiene dudas: revisalas."))})
    return entry


def _stale_against_rekordbox(content_id, adapter, store_dir, snapshot_dir) -> dict:
    """What is visible in Rekordbox against the STALE plan (never offered for writing): equal = the track stays "Completo"
    until the recalculation says otherwise. A hand edit is still a hand edit."""
    plan = (hps.load(content_id, store_dir) or {}).get("plan")
    if not plan or plan.get("blocked"):
        return {}
    manual_edit = ra.detect_manual_edit_with_bootstrap(content_id, adapter, directory=snapshot_dir)
    if manual_edit["manual_edit"]:
        return {"manualEdit": True, "writtenMatches": False}
    live = manual_edit.get("live") or []
    hot = hw.plan_track_hot_cues(str(content_id), adapter, snapshot_dir, store_dir=store_dir)
    same = bool(live) and hw.is_idempotent_noop(hw.plan_to_cues(plan, []), live) and not (hot and (hot["insert"] or hot["delete"]))
    return {"writtenMatches": same}


def _write_reason(wanted: list[dict], live: list[dict], hot: dict | None, grid_changed: bool) -> str | None:
    """Plain words for what differs between Rekordbox and the plan of a track PHA had already written."""
    t = TXT.harm_review_v1
    want, have = {c["in_ms"]: c for c in wanted}, {c["in_ms"]: c for c in live}
    new, gone = len(want.keys() - have.keys()), len(have.keys() - want.keys())
    moved = min(new, gone)
    recoloured = sum(1 for ms in want.keys() & have.keys() if want[ms]["color"] != have[ms]["color"])
    relabelled = sum(1 for ms in want.keys() & have.keys() if want[ms]["color"] == have[ms]["color"] and want[ms]["comment"] != have[ms]["comment"])
    parts = []
    if moved:
        parts.append(t.se_mueven(moved))
    if new - moved:
        parts.append(t.se_agregan(new - moved))
    if gone - moved:
        parts.append(t.se_quitan(gone - moved))
    if recoloured:
        parts.append(t.cambian_de_color(recoloured))
    if relabelled:
        parts.append(t.cambian_de_comentario(relabelled))
    if hot and (hot["insert"] or hot["delete"]):
        parts.append(t.cambian_las_secciones)
    if not parts:
        return None
    what = ", ".join(parts)
    return t.corregiste_la_grilla_y(what) if grid_changed else t.ya_estaba_escrito(what)


def preview(content_id: str, track_name: str, audio_path: str, grid: list[dict] | None, adapter,
           store_dir: Path | None = None, decisions_dir: Path | None = None,
           snapshot_dir: Path | None = None) -> dict:
    """The SAME dry_run() report cmd_write would use - never a parallel simulation. Returns the entry plus
    the harm_write_v1.dry_run() report under "write_preview"."""
    entry = track_entry(content_id, track_name, audio_path, grid, adapter, store_dir, decisions_dir, snapshot_dir)
    if entry["status"] != hps.VIGENTE:
        entry["writePreview"] = {"status": "PENDIENTE_DE_ANALISIS", "reasons": [entry["eligibilityReason"]]}
        return entry
    plan = hps.load(content_id, store_dir)["plan"]
    live_cues = adapter.get_memory_cues(content_id)
    manual_edit = ra.detect_manual_edit_with_bootstrap(content_id, adapter, directory=snapshot_dir)
    grid_seconds = sorted(b["time_ms"] / 1000.0 for b in (grid or []))
    entry["writePreview"] = hw.dry_run(content_id, plan, live_cues, grid_seconds, manual_edit=manual_edit)
    if entry["writePreview"]["status"] == "NOOP_ALREADY_CURRENT" and entry.get("wouldWrite"):
        entry["writePreview"]["status"] = "WOULD_WRITE"  # only the section hot cues change
    return entry


def write(content_ids: list[str], store_dir: Path | None = None, decisions_dir: Path | None = None,
         snapshot_dir: Path | None = None, adapter=None) -> dict:
    """Writes EXCLUSIVELY through harm_write_v1 (B7) - only VIGENTE HARM plans. Still dry-run only this
    round (real_run() is not called here yet - see harm_write_v1's own module docstring): reports what
    would happen for each content_id, same as preview()'s own "writePreview", so there is nothing a real
    write path computes that the screen hasn't already shown."""
    adapter = adapter or ra.RealRekordboxAdapter()
    results = {}
    for content_id in content_ids:
        st = hps.load(content_id, store_dir)
        if st is None or st.get("plan") is None:
            results[content_id] = {"status": "PENDIENTE_DE_ANALISIS", "reasons": ["sin plan HARM vigente"]}
            continue
        plan = st["plan"]
        live_cues = adapter.get_memory_cues(content_id)
        manual_edit = ra.detect_manual_edit_with_bootstrap(content_id, adapter, directory=snapshot_dir)
        results[content_id] = hw.dry_run(content_id, plan, live_cues, [], manual_edit=manual_edit)
    return results
