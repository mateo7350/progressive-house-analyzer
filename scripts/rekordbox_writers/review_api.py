"""JSON CLI used by the Prepare dev server (frontend/devserver/rekordboxReviewPlugin.ts).

    python review_api.py <status|review-list|preview|decision|write> < request.json > response.json

Everything is read-only against master.db EXCEPT ``write`` (which delegates to harm_write_v2.write():
backup with a self-describing name, one all-or-nothing transaction, same-session + post-commit readback,
rest-of-DB untouched proof - see that module's own docstring). Responses are always one JSON object:
{"ok": true, ...} or {"ok": false, "error": CODE, "message": <Spanish>}.

2026-11-10 (safeguards for the first real write ever): cmd_write() needs ``confirm``; the FIRST real write
additionally requires
``literalConfirmation: "escribir"``, ``confirmedRekordboxBackup: true``, and at most one track per call -
see cmd_write()'s own docstring and cmd_confirm_write_reviewed()."""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product"))
import decision_origin_v1 as dor  # noqa: E402 - imports nothing of ours, so it can come first

# 2026-11-10 (safeguards round, point 4): this is one of the two real entry points allowed to touch the
# real data/ directories - set BEFORE any import that reads
# pha_data_paths_v1's defaults, so this process never falls back to the no-real-access temp guard.
dor.opt_in_real_data()
os.environ.setdefault("PHA_DECISION_ORIGIN", "pantalla")  # decision_origin_v1: answers given here come from the app

import json
from datetime import datetime

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rekordbox_sync as sync  # noqa: E402
import review_decisions as rd  # noqa: E402
import perf_counters_v1 as perf  # noqa: E402
import playlists_readonly as pl  # noqa: E402
import unanalyzed_tracks as ut  # noqa: E402
import delete_track_v1 as dt  # noqa: E402
import playlist_edit_v1 as ple  # noqa: E402
import playlist_folders_v1 as pfo  # noqa: E402
import loop_playlists_api_v1 as lpa  # noqa: E402
import loop_playlists_decisions_v1 as lpd  # noqa: E402
import loop_playlists_write_v1 as lpw  # noqa: E402
import start_over_v1 as sov  # noqa: E402
import forgotten_tracks as ft  # noqa: E402
from bar_positions import Locator  # noqa: E402
from review_flags import compute_flags  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product"))
import code_provenance_v1 as cpv  # noqa: E402
import harm_review_v1 as hrv  # noqa: E402
import review_rows_v1 as rrw  # noqa: E402
import harm_plan_store_v1 as hps  # noqa: E402
import track_fingerprint_v1 as tf  # noqa: E402
import harm_write_v1 as hw  # noqa: E402
import harm_write_v2 as hw2  # noqa: E402
import review_questions_v1 as rqv  # noqa: E402
import rekordbox_adapter_v1 as radapt  # noqa: E402
import harm_grid_export_v1 as hgx  # noqa: E402
import harm_preview_panel_v1 as hpp  # noqa: E402
import write_screen_v1 as wsv  # noqa: E402
import harmonic_comment_v1 as hc  # noqa: E402
import section_hotcues_v1 as shc  # noqa: E402 - also puts the repo root on sys.path
import text_names_v1 as text_names  # noqa: E402
from src.rekordbox_memorycue_colors import state_color  # noqa: E402
from src.track_registry import TrackRegistry  # noqa: E402

# Real 3-band waveform (PWV6/PWV7 from ANLZ .2EX) - reuses the SAME extraction Mix Trainer's own data export
# already uses (never reimplemented here), see cmd_waveform_3band below.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rekordbox_readers"))
import export_rekordbox_waveform_for_trainer_v1 as waveform_export  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product"))
from texts_v1 import TXT  # noqa: E402

ROOT = sync.ROOT
DB = sync.DB
FIRST_WRITE_REVIEWED_FLAG = ROOT / "data" / ".harm_write_first_review_confirmed.json"

_GRID_OFFSET_INDEX: dict | None = None


class ApiError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def _pasa_a_bloque_c(route: str) -> dict:
    """A request for something the old scheme did is refused VISIBLY, never accepted and dropped. Every human
    decision is written through human_decisions_v1 only."""
    raise ApiError("PASA_A_BLOQUE_C", TXT.review_api.no_esta_disponible_todavia_se(route))


_PLANS_CACHE: tuple[tuple, list[dict]] | None = None  # (inputs signature, plans)


_SOURCE_PRIORITY = {"new": 0, "dev": 1, "old": 2}
DEDUPE_LOG: list[dict] = []  # cleared and refilled on every _dedupe_by_path() call - see log_dedupe_choice()


def _is_harm_plan(plan: dict) -> bool:
    return any(c.get("state_scheme") == "HARM" for c in (plan.get("cues") or []))


def _harm_analysis_is_current(plan: dict) -> bool:
    """2026-10-24: there is no real code-hash/provenance field anywhere in the data (confirmed by grep across
    scripts/ and the real summary.json - genuinely absent, not just unused here) - this is the best available
    substitute: phrase_kick_support and unified_phase are always non-empty/truthy once a track has been through
    the complete, current Sistema A + kick-anchor pipeline (confirmed: present on all 203 real HARM rows today,
    2026-10-24 read-only audit). harm_review_flags is NOT used for this check - it is legitimately {} (falsy) for
    any HARM track with no review doubts, so it never survives _old_plan()'s `if r.get(...)` truthy copy onto the
    plan dict, which would make a perfectly current track look stale. A HARM plan that fails this check is
    treated as not-yet-ready: it loses the dedupe to whatever else exists for that path (even 'new'), logged
    either way via log_dedupe_choice() - never silently preferred over a real, complete analysis."""
    return bool(plan.get("phrase_kick_support")) and bool(plan.get("unified_phase"))


def _analysis_mtime(plan: dict) -> float:
    """Recency proxy for a same-scheme (HARM-vs-HARM) tie-break. 2026-10-26: prefers the real generation
    timestamp code_provenance_v1.stamp() embeds INSIDE plan["unified_phase"] ("generated_at") when present - a
    file's mtime changes on copy/sync/restore without the analysis itself changing, so it was never a safe
    per-track signal; the real one has to live inside the data. Falls back to file mtime only when no such
    timestamp exists yet (every real analysis today - this mechanism is new, nothing has been stamped yet):
    'new' reads the track's own memory_cue_projection.json (one file per track); 'old' reads the shared
    summary.json's own mtime (one file for all 249 rows - coarser, but the only real fallback signal there)."""
    up = plan.get("unified_phase") or {}
    if up.get("generated_at"):
        try:
            return datetime.fromisoformat(up["generated_at"]).timestamp()
        except ValueError:
            pass
    try:
        if plan.get("source") == "new" and plan.get("track_id"):
            return (sync.NEW_LIBRARY / plan["track_id"] / "memory_cue_projection.json").stat().st_mtime
        if plan.get("source") == "old":
            return sync.OLD_LIBRARY.stat().st_mtime
    except OSError:
        pass
    return 0.0


def log_dedupe_choice(path: str, chosen: dict, discarded: list[dict]) -> None:
    """Rule 3 (2026-10-24, never silent): every time a path has more than one candidate plan, record which one
    won and which lost, with enough to audit the decision later - track name, source, whether it's HARM, and the
    recency proxy used. Appended to DEDUPE_LOG (module-level, cleared per _dedupe_by_path() call) and printed, so
    this is visible in the real app's own logs, not just discoverable by reading code."""
    entry = {
        "path": path,
        "chosen": {"track": chosen.get("track"), "source": chosen.get("source"), "is_harm": _is_harm_plan(chosen),
                   "mtime": _analysis_mtime(chosen)},
        "discarded": [{"track": d.get("track"), "source": d.get("source"), "is_harm": _is_harm_plan(d),
                       "mtime": _analysis_mtime(d)} for d in discarded],
    }
    DEDUPE_LOG.append(entry)
    # 2026-11-13 (real root cause found running the app for real, confirmed with a direct CLI invocation):
    # this module's own stdout IS the command protocol - main() prints exactly one JSON line there, and
    # both the persistent worker (pythonWorker.ts) and the execFile fallback (rekordboxReviewPlugin.ts's
    # JSON.parse(stdout)) depend on that being the ONLY thing stdout ever carries. A real multi-candidate
    # path (every real review-list/preview call against mate's real library hits several) printed straight
    # to stdout here since 2026-10-24, pre-dating today's round - silently tolerated by the worker's own
    # leniency most of the time, but a GUARANTEED JSON.parse SyntaxError (-> 500) the moment anything falls
    # back to a direct spawn (worker busy/recycling, or PHA_PYTHON_WORKERS off). stderr is captured and
    # logged exactly the same way, never dropped - only the channel changes.
    print(f"[dedupe] {path}: kept {entry['chosen']['source']}/{'HARM' if entry['chosen']['is_harm'] else 'other'} "
          f"({chosen.get('track')!r}), discarded {[(d['source'], d['track']) for d in entry['discarded']]}",
          file=sys.stderr)


def _better_candidate(a: dict, b: dict) -> dict:
    """Which of two same-path plans should win. Rule 1: a current HARM analysis beats any non-HARM (or
    stale-HARM) plan, unconditionally - never the reverse (see _harm_analysis_is_current). Rule 2: between two
    CURRENT HARM plans (the one real same-scheme case this rule is about - re-running Sistema A on an
    already-HARM track), the more recent one wins by _analysis_mtime(). Every other combination (neither is a
    current HARM analysis - two non-HARM plans, or a stale HARM against a non-HARM one) keeps the original,
    already-validated source priority (new > dev > old) unchanged: _analysis_mtime()'s 'old' reading is the
    shared summary.json's own mtime, which gets bumped by ANY edit to ANY of the 249 rows (this session's own
    batch runs included) - real per-track recency for that source, not a usable one, so it must never be used to
    override 'new' for a plain non-HARM collision (confirmed as a real bug during this fix's own testing: 8 of
    the real library's non-HARM collisions flipped to 'old' purely because the shared file had just been saved,
    with nothing about those specific tracks actually more recent)."""
    a_harm_ok = _is_harm_plan(a) and _harm_analysis_is_current(a)
    b_harm_ok = _is_harm_plan(b) and _harm_analysis_is_current(b)
    if a_harm_ok != b_harm_ok:
        return a if a_harm_ok else b
    if a_harm_ok and b_harm_ok:
        a_t, b_t = _analysis_mtime(a), _analysis_mtime(b)
        if a_t != b_t:
            return a if a_t > b_t else b
    return a if _SOURCE_PRIORITY.get(a.get("source"), 9) <= _SOURCE_PRIORITY.get(b.get("source"), 9) else b


def _dedupe_by_path(plans: list[dict]) -> list[dict]:
    """When the same audio path shows up in more than one plan source - e.g. an old-library track that came back
    with 0 cues (NO_CUES), re-analyzed via the modern per-track pipeline (analyze_new_library_track_v1.py --force)
    - exactly one plan is kept per path (see _better_candidate() for the real rule: a current HARM analysis
    always wins over any other scheme; otherwise the most recently analysed plan wins). Concatenating the three
    sources never deduped by path before; without this, a re-analyzed track would show up TWICE in "Para
    revisar". Plans with no path (nothing to compare) are always kept as-is, never collapsed into each other.
    Preserves the original relative order of _base_plans()'s concatenation. Every real multi-candidate path is
    logged (rule 3, never silent) - see log_dedupe_choice()."""
    global DEDUPE_LOG
    DEDUPE_LOG = []
    best_by_path: dict[str, dict] = {}
    discarded_by_path: dict[str, list[dict]] = {}
    order: list[dict] = []
    for p in plans:
        key = pl.normalize_path(p.get("path"))
        if not key:
            order.append(p)
            continue
        current = best_by_path.get(key)
        if current is None:
            best_by_path[key] = p
            order.append(p)
            continue
        winner = _better_candidate(current, p)
        loser = p if winner is current else current
        discarded_by_path.setdefault(key, []).append(loser)
        if winner is not current:
            order[order.index(current)] = winner
            best_by_path[key] = winner
    for key, losers in discarded_by_path.items():
        log_dedupe_choice(key, best_by_path[key], losers)
    return order


def _reset_plans_cache() -> None:
    global _PLANS_CACHE
    _PLANS_CACHE = None


def _open_db():
    Db, tables, pid = sync._db_modules()
    if not DB.is_file():
        raise ApiError("NO_DB", TXT.review_api.no_encuentro_la_base_de)
    db = Db(path=DB, db_dir=DB.parent)
    db.session.autoflush = False
    return db, tables, pid


def _close(db) -> None:
    """Close the session AND dispose the engine: a leaked pooled connection keeps the WAL from being consolidated."""
    sync._release_db(db)


def _need_closed_for_write(pid):
    if pid():  # rekordbox.exe OR its background Agent (rekordboxAgent.exe)
        raise ApiError("REKORDBOX_OPEN", TXT.review_api.cerra_rekordbox_para_escribir_tambien)


def _group_tracks(entries: list[dict]) -> list[dict]:
    return [{"key": e["key"], "content_id": e["contentId"], "path": e["path"], "in_rekordbox": e["inRekordbox"]} for e in entries]


def _read_groups(db, tables, pid, tracks: list[dict]):
    """Playlist groups. Reading them is safe with Rekordbox open (only writing needs it closed)."""
    rb = pl.read_rekordbox_playlists(db.session, tables)
    return (*pl.assign_groups(tracks, rb, pl.read_m3u8_playlists(),
                              pl.read_registry_playlist_names()), True)


def _harm_key(content_id, path: str | None) -> str:
    return str(content_id) if content_id else (path or "")


def cmd_review_list(req: dict) -> dict:
    """2026-11-02 (Paso a): HARM-only - every track's status comes from harm_plan_store_v1 (B5 fingerprints)
    via harm_review_v1, never from inspect_track()/decide_track() (old path, deleted in Paso b). A track
    with no vigente HARM plan shows its status (pendiente_de_reanalisis/desactualizado/fallo), never a
    crash and never a guess from an old scheme."""
    perf.count("list_built")
    hw2.finish_interrupted_write(DB)
    sha_before = sync.sha256(DB)
    db, tables, pid = _open_db()
    out = []
    try:
        forgotten = ft.forgotten_keys()
        tracks = hrv.known_tracks(sync, forgotten, _dedupe_by_path, content_id_by_path=hrv.content_ids_by_path(db.session, tables),
                                  names=hrv.names_by_content_id(db.session, tables))
        adapter = radapt.RealRekordboxAdapter(DB)
        adapter.prefetch_memory_cues(t.get("content_id") for t in tracks)  # one query, not one connection per track
        adapter.prefetch_hot_cues(t.get("content_id") for t in tracks)
        rows = rrw.Rows(adapter)  # a row nothing has touched is not built again
        for t in tracks:
            content_id = t.get("content_id")
            grid = None
            in_rekordbox = False
            if content_id:
                tr, _err = sync._find_track(db.session, tables, t)
                in_rekordbox = tr is not None
                if tr is not None:
                    grid, _gerr = sync.load_grid(tr)
            if content_id:
                e = rows.get(str(content_id), t.get("track"), t.get("path"), grid)
            else:
                # 2026-11-04 (Bloque D point 1b): NOT pendiente_de_reanalisis - there is nothing to
                # (re)analyze yet, the track has never been imported into Rekordbox. A distinct status so
                # the screen/the user never confuses this with the normal reanalysis backlog.
                #
                # 2026-11-13 (real crash found running the app for real, same round as the track_entry()
                # fix): this dict builds itself instead of going through hrv.track_entry() - confirmed real
                # bug, a second place missing decision/proposedCues/stale/dbMatchesDecision/stateHash/
                # trackId, the exact fields LibraryView.tsx's StatusPill reads unconditionally
                # (entry.decision.status). A not-yet-imported track has no real content_id to key a
                # review_decisions.py entry by (there is nothing to analyze or decide yet) - a plain,
                # static "nothing decided" shape is the honest answer, never review_decisions.empty_decision
                # (which needs a real key).
                e = {"contentId": None, "trackId": None, "name": t.get("track"), "path": t.get("path"), "hasGrid": False,
                     "status": hps.NO_IMPORTADO, "statusDetail": "no está importado a Rekordbox", "flags": [],
                     "eligible": False, "eligibilityReason": TXT.review_api.importa_y_analiza_el_tema, "manualEdit": False,
                     "proposedCues": 0, "stale": False, "dbMatchesDecision": None, "stateHash": None,
                     "phrase": None, "vocalChanged": False, "manualCues": 0, "sectionPads": 0, "padNotes": [], "takeableHotCues": 0, "blockedInfo": None,
                     "sectionsState": "sin_marcar", "wouldWrite": None,
                     "decision": {"status": "pending", "phase_offset_beats": 0, "global_shift": {"bars": 0, "beats": 0},
                                 "cue_overrides": {}, "decided_at": None},
                     "summary": {"blockers": [], "reviews": [], "auto_eligible": False, "doubt_score": 0}}
            e["key"] = _harm_key(content_id, t.get("path"))
            e["source"] = t.get("source")
            e["inRekordbox"] = in_rekordbox
            # «Listos para escribir» draws a ready track's row from its saved plan, before Rekordbox is read again
            e["planStrip"] = _planned_cues(str(content_id)) if in_rekordbox and e.get("wouldWrite") else None
            e["durationMs"] = None if e["planStrip"] is None else int(getattr(tr, "Length", 0) or 0) * 1000
            out.append(e)
        rows.save()
        groups, membership, available = _read_groups(db, tables, pid, _group_tracks(out))
    finally:
        _close(db)
    for e in out:
        e["groups"] = membership.get(e["key"], ["none"])
    for g in groups:  # the per-playlist question counters belonged to the retired Vocales screen: explicit null, never absent
        g.setdefault("questions", None)
        g.setdefault("pending", None)
        g.setdefault("keys", None)  # only a Rekordbox playlist has an order and a length of its own
        g.setdefault("rekordboxTotal", None)
    out.sort(key=lambda e: (0 if e["status"] == hps.VIGENTE else 1, e.get("name") or ""))
    status_counts = {}
    for e in out:
        status_counts[e["status"]] = status_counts.get(e["status"], 0) + 1
    return {"ok": True, "rekordboxOpen": bool(pid()), "generatedAt": datetime.now().isoformat(), "tracks": out,
            "groups": groups, "playlistsAvailable": available, "masterDbUnchanged": sync.sha256(DB) == sha_before,
            "statusCounts": status_counts}


def _planned_cues(content_id: str) -> list[dict] | None:
    """[{ms, color}] of the memory cues the stored HARM plan asks for, or None without a writable plan."""
    plan = (hps.load(content_id) or {}).get("plan")
    if not plan or plan.get("blocked"):
        return None
    try:
        return [{"ms": c["in_ms"], "color": pl.CUE_COLOR_NAMES[c["color"]]} for c in hw.plan_to_cues(plan, [])]
    except (hw.NotAHarmPlan, KeyError, IndexError):
        return None


def _colour_legend() -> list[dict]:
    """[{color, text}]: what each cue colour means, from the same tables the cues are written with."""
    arcs = {a["digit"]: a["text"] for a in hc.legend(hc.current_notation())}
    out = [{"color": pl.CUE_COLOR_NAMES[state_color(f"{d}00", "HARM")], "text": t} for d, t in arcs.items()]
    return out + [{"color": pl.CUE_COLOR_NAMES[state_color("000", "HARM")], "text": "Neutro"},
                  {"color": pl.CUE_COLOR_NAMES[state_color("010", "HARM")], "text": "Voz"}]


def cmd_playlist_view(req: dict) -> dict:
    """Rekordbox's playlist tree and collection for the playlist screen. Read-only, also with Rekordbox open."""
    db, tables, pid = _open_db()
    try:
        view = pl.read_playlist_view(db.session, tables, text_names.fix_mojibake)
    finally:
        _close(db)
    for content_id, track in view["tracks"].items():
        track["planned"] = _planned_cues(content_id)
    loops = lpw.load_state()
    return {"ok": True, **view, "legend": _colour_legend(),
            "loopsFolderId": loops.get("folder_id"), "loopPlaylistIds": [str(i) for i in (loops.get("playlists") or {}).values()],
            "pads": [{"pad": p, "name": shc.PAD_SECTION[p]} for p in shc.PADS]}


def cmd_unanalyzed_tracks(req: dict) -> dict:
    """Rekordbox tracks with no PHA analysis at all yet (old/dev/new library plans don't know their path) -
    read-only, so Rekordbox may be open."""
    db, tables, pid = _open_db()
    try:
        known_paths = {pl.normalize_path(p.get("path")) for p in hrv.known_tracks(sync, ft.forgotten_keys(), _dedupe_by_path)}
        tracks = ut.find_unanalyzed_tracks(db.session, tables, known_paths)
    finally:
        _close(db)
    return {"ok": True, "rekordboxOpen": bool(pid()), "available": True, "tracks": tracks}


def _resolve_many(db, tables, keys: list[str]) -> dict[str, dict]:
    """{key: track} for every key, reading the known tracks once (harm_review_v1.known_tracks()). A track that lives in
    Rekordbox is addressed by ContentID. UNKNOWN_TRACK as soon as one key is not known."""
    tracks = hrv.known_tracks(sync, ft.forgotten_keys(), _dedupe_by_path, content_id_by_path=hrv.content_ids_by_path(db.session, tables),
                              names=hrv.names_by_content_id(db.session, tables))
    by_id: dict[str, dict] = {}
    for t in tracks:
        if t.get("content_id"):
            by_id.setdefault(str(t["content_id"]), t)
    found = {k: by_id[k] for k in keys if k in by_id}
    if any(k not in found for k in keys):
        for t in tracks:  # new/dev tracks that already live in Rekordbox
            if not t.get("content_id"):
                tr, err = sync._find_track(db.session, tables, t)
                if tr is not None and str(tr.ID) in keys:
                    found.setdefault(str(tr.ID), t)
    if any(k not in found for k in keys):
        raise ApiError("UNKNOWN_TRACK", "No conozco ese track.")
    return found


def _resolve(db, tables, key: str):
    return _resolve_many(db, tables, [key])[key]


def cmd_preview(req: dict) -> dict:
    """2026-11-02 (Paso a): HARM-only, via harm_review_v1.preview() - the exact same harm_write_v1.dry_run()
    report cmd_write uses, never a parallel simulation. A track with no vigente plan shows
    PENDIENTE_DE_ANALISIS, never a crash."""
    key = str(req.get("key") or "")
    db, tables, pid = _open_db()
    try:
        t = _resolve(db, tables, key)
        content_id = t.get("content_id")
        if not content_id:
            return {"ok": True, "key": key, "name": t.get("track"), "status": hps.PENDIENTE, "path": t.get("path"),  # the player needs it
                    "eligibilityReason": TXT.review_api.importa_el_tema_en_rekordbox,
                    "rekordboxOpen": bool(pid())}
        tr, _err = sync._find_track(db.session, tables, t)
        grid, _gerr = sync.load_grid(tr) if tr is not None else (None, None)
        adapter = radapt.RealRekordboxAdapter(DB)
        e = hrv.preview(str(content_id), t.get("track"), t.get("path"), grid, adapter)
        e["key"] = key
        e["source"] = t.get("source")
        e["inRekordbox"] = tr is not None
        e["rekordboxOpen"] = bool(pid())
        # Quality gate 2026-11-13: ONE translation of the HARM plan into what "Corregir cues" draws (see
        # harm_preview_panel_v1). afterStatus is a relabeling of the write dry-run, never a second opinion.
        plan = (hps.load(str(content_id)) or {}).get("plan") if e["status"] == hps.VIGENTE else None
        e.update(hpp.build_panel(content_id=str(content_id), plan=plan, grid=grid,
                                 live_cues=adapter.get_memory_cues(str(content_id)), write_report=e.get("writePreview"),
                                 written_cues=(radapt.load_write_snapshot(str(content_id)) or {}).get("cues")))
        return {"ok": True, **e}
    finally:
        _close(db)


def _cue_edit_context(key: str) -> tuple[str, dict, list[dict]]:
    """(content_id, current HARM plan, real grid) of the track whose cue is being removed or given back."""
    db, tables, pid = _open_db()
    try:
        t = _resolve(db, tables, key)
        content_id = t.get("content_id")
        if not content_id:
            raise ApiError("NOT_IN_REKORDBOX", TXT.review_api.este_tema_no_esta_en_2)
        doc = hps.load(str(content_id))
        if not doc or not doc.get("plan"):
            raise ApiError("NOT_VIGENTE", TXT.review_api.este_tema_no_tiene_un)
        tr, _err = sync._find_track(db.session, tables, t)
        grid, _gerr = sync.load_grid(tr) if tr is not None else (None, None)
    finally:
        _close(db)
    if not grid:
        raise ApiError("NO_GRID", TXT.review_api.este_tema_no_tiene_grilla)
    return str(content_id), doc["plan"], grid


def _delete_cue(key: str, seconds: float) -> tuple[str, dict]:
    """"Quitar": records the delete at the cue's POSITION (seconds, grid beat, grid fingerprint, colour) - never its number."""
    content_id, plan, grid = _cue_edit_context(key)
    cue = min(plan["projected_cues"], key=lambda c: abs(float(c["start_seconds"]) - seconds), default=None)
    if cue is None or abs(float(cue["start_seconds"]) - seconds) > 0.5:
        raise ApiError("BAD_REQUEST", TXT.review_api.ese_cue_ya_no_esta)
    if cue.get("is_first_section"):
        raise ApiError("FIRST_CUE", TXT.review_api.el_primer_cue_del_tema)
    at = float(cue["start_seconds"])
    index = Locator(grid).nearest_index(round(at * 1000))
    entry = rqv.hd.record_cue_delete(content_id, at, index or 0, cue["state_bits"], rqv.hd.grid_fingerprint(grid),
                                     plan_origin=(plan.get("unified_phase") or {}).get("origin") or 0)
    return content_id, entry


def _recompute_after_answer(content_id: str) -> dict:
    """2026-12-07: answering a question used to only RECORD the decision and wait for "la próxima corrida del Bloque D",
    leaving the track "desactualizado" with nothing on screen to show the answer had been used. Now the same track is
    recomputed right away with the existing Bloque D function (rqv.recompute_one_track = harm_library_batch_v1 for ONE
    content id; ~1 s with a warm feature cache, minutes the very first time a track's features are computed) and the
    resulting status is reported in the same response. A failure never loses the answer (it is already recorded) - it is
    reported, never hidden."""
    import time
    t0 = time.perf_counter()
    res = rqv.recompute_one_track(content_id)
    out = {"attempted": True, "ok": bool(res["ok"]), "seconds": round(time.perf_counter() - t0, 1),
           "status": None, "proposedCues": None, "error": None}
    if not res["ok"]:
        out["error"] = ((res.get("stderr") or "")[-400:] or f"código {res.get('returncode')}")
        return out
    db, tables, _pid = _open_db()
    try:
        t = _resolve(db, tables, content_id)
        tr, _err = sync._find_track(db.session, tables, t)
        grid, _gerr = sync.load_grid(tr) if tr is not None else (None, None)
        entry = hrv.track_entry(content_id, t.get("track"), t.get("path"), grid, radapt.RealRekordboxAdapter(DB))
    finally:
        _close(db)
    out["status"], out["proposedCues"] = entry["status"], entry["proposedCues"]
    return out


# the internal plan states in words a person reads (never "vigente" / "desactualizado" on screen)
STATUS_WORDS = {"vigente": "al día", "bloqueado": TXT.review_api.bloqueado_falta_resolver_el_compas, "desactualizado": "recalculándose",
                "pendiente_de_reanalisis": "pendiente de análisis", "no_importado_a_rekordbox": "sin importar a Rekordbox", "fallo": TXT.review_api.con_un_error}


def status_words(status) -> str:
    return STATUS_WORDS.get(str(status), "actualizado")


def _plan_is_current_code(content_id: str) -> bool:
    stored = hps.load(content_id) or {}
    return (stored.get("fingerprints") or {}).get("code_fingerprint") == tf.code_fingerprint()


def _with_recompute(req: dict, content_id: str, response: dict) -> dict:
    if not req.get("recompute"):
        return response
    r = _recompute_after_answer(content_id)
    response["recompute"] = r
    if r["ok"]:
        response["message"] = TXT.review_api.guardado_y_recalculado_el_tema(status_words(r['status']))
    else:
        response["message"] = TXT.review_api.guardado_pero_no_se_pudo(r['error'])
    return response


def _answered(req: dict, content_id: str, keeps, record) -> dict:
    """``record()`` writes the person's answer(s) and returns them. ``keeps()`` says whether they only confirm what the plan
    already applies: then nothing is calculated."""
    kept = bool(req.get("recompute")) and rqv.plan_is_current(content_id) and keeps((hps.load(content_id) or {})["plan"])
    entries = record()
    ids = [e["decision_id"] for e in entries]
    response = {"ok": True, "decisionId": ids[0], "decisionIds": ids, "answer": entries[0]["answer"],
                "message": TXT.review_api.guardado_se_recalcula_con_tu}
    if not kept:
        return _with_recompute(req, content_id, response)
    rqv.keep_plan(content_id, entries)
    return {**response, "kept": True, "message": TXT.review_api.guardado_ya_estaba_asi}


def cmd_decision(req: dict) -> dict:
    with dor.screen_request(req.get("automated") is True):
        return _cmd_decision(req)


def _cmd_decision(req: dict) -> dict:
    """2026-11-10 (Bloque C8): thin layer over review_questions_v1.answer_compas_question() - the ONE
    writer (human_decisions_v1.record()), never its own decision logic.

    2026-11-11 (Opus checkpoint point 1/6): "frase" reactivated the same way, thin layer over
    answer_frase_question() - voz/cue are still not Review's job here."""
    kind = req.get("kind")
    if kind == "compas":
        content_id = str(req.get("contentId") or "")
        bar_residue = req.get("barResidue")
        unknown = req.get("answer") == "no_se_puede"
        if not content_id or (bar_residue is None and not unknown):
            raise ApiError("BAD_REQUEST", "Falta contentId o barResidue.")
        doc = hps.load(content_id)
        if not doc or not doc.get("blocked_info"):
            raise ApiError("NOT_BLOCKED", TXT.review_api.este_tema_no_tiene_una)
        if unknown:
            entry = rqv.answer_compas_unknown(content_id)
        else:
            candidates = rqv.candidates_for_blocked(doc["blocked_info"], content_id)
            try:
                entry = rqv.answer_compas_question(content_id, int(bar_residue), candidates)
            except ValueError as exc:
                raise ApiError("BAD_CANDIDATE", str(exc))
        return _with_recompute(req, content_id, {"ok": True, "decisionId": entry["decision_id"], "answer": entry["answer"],
               "message": TXT.review_api.guardado_se_recalcula_con_tu})
    if kind == "frase":
        content_id = str(req.get("contentId") or "")
        phrase_residue = req.get("phraseResidue")
        unknown = req.get("answer") == "no_se_puede"
        if not content_id or (phrase_residue is None and not unknown):
            raise ApiError("BAD_REQUEST", "Falta contentId o phraseResidue.")
        state = rqv.frase_question_state(content_id)  # a real phrase conflict OR the section marks' odd-mark question
        if state is None:
            raise ApiError("NOT_BLOCKED", TXT.review_api.este_tema_no_tiene_una_2)
        candidates = state["candidates"]
        chosen = None if unknown else next((c for c in candidates if c["phrase_residue"] == int(phrase_residue)), None)

        def record():
            if unknown:
                return [rqv.answer_frase_unknown(content_id)]
            try:
                return [rqv.answer_frase_question(content_id, int(phrase_residue), candidates)]
            except ValueError as exc:
                raise ApiError("BAD_CANDIDATE", str(exc))
        return _answered(req, content_id, lambda plan: (unknown or chosen is not None) and rqv.phrase_keeps(
            plan, chosen["origin_beat"] if chosen else None), record)
    if kind == "voz":
        content_id = str(req.get("contentId") or "")
        start_seconds, end_seconds, answer = req.get("startSeconds"), req.get("endSeconds"), req.get("answer")
        if not content_id or start_seconds is None or end_seconds is None or answer not in ("si", "no", "no_se_puede"):
            raise ApiError("BAD_REQUEST", "Falta contentId, startSeconds, endSeconds o answer ('si'/'no'/'no_se_puede').")
        def record():
            try:
                return [rqv.answer_vocal_question(content_id, float(start_seconds), float(end_seconds), answer)]
            except ValueError as exc:
                raise ApiError("BAD_REQUEST", str(exc))
        return _answered(req, content_id, lambda plan: rqv.voice_keeps(plan, float(start_seconds), float(end_seconds), answer), record)
    if kind == "deshacer":
        # "Deshacer la última respuesta": revokes the person's latest answer on this track (history kept), recalculates, and says
        # what it was so the screen can show that question again.
        content_id = str(req.get("contentId") or "")
        if not content_id:
            raise ApiError("BAD_REQUEST", "Falta contentId.")
        # the screen says which answers were its last one: answers given in a row are taken back one by one
        ids = [str(i) for i in req.get("decisionIds") or []]
        kept = bool(ids) and rqv.plan_is_current(content_id) and rqv.was_kept(content_id, ids)
        if ids:
            mine = {d["decision_id"] for d in rqv.hd.load(content_id) if d.get("source") is None}
            if not set(ids) <= mine:
                raise ApiError("NOTHING_TO_UNDO", TXT.review_api.no_hay_ninguna_respuesta_tuya)
            revoked = [rqv.hd.revoke(content_id, i, TXT.review_api.deshiciste_la_respuesta) for i in ids]
        else:
            revoked = rqv.hd.revoke_last(content_id)
        if not revoked:
            raise ApiError("NOTHING_TO_UNDO", TXT.review_api.no_hay_ninguna_respuesta_tuya)
        response = {"ok": True, "undone": [{"kind": d["kind"], "tipo": d["tipo"], "answer": d["answer"],
               "seconds": d.get("seconds"), "endSeconds": d.get("end_seconds")} for d in revoked],
               "message": TXT.review_api.deshecho_tu_ultima_respuesta_se}
        if kept:  # they had changed nothing: nothing to calculate
            rqv.unkeep_plan(content_id, ids)
            return {**response, "kept": True, "message": TXT.review_api.deshecho}
        out = _with_recompute(req, content_id, response)
        out["message"] = out["message"].replace("Guardado y recalculado", "Deshecho y recalculado").replace("Guardado, pero", "Deshecho, pero")
        return out
    if kind == "voz_grupo":
        # several adjacent voice stretches answered the same way, recorded one by one and recalculated ONCE
        content_id = str(req.get("contentId") or "")
        spans, answer = req.get("spans"), req.get("answer")
        if not content_id or not isinstance(spans, list) or not spans or answer not in ("si", "no", "no_se_puede"):
            raise ApiError("BAD_REQUEST", TXT.review_api.falta_contentid_spans_tramos_o)
        try:
            times = [(float(sp["startSeconds"]), float(sp["endSeconds"])) for sp in spans]
        except (ValueError, TypeError, KeyError) as exc:
            raise ApiError("BAD_REQUEST", str(exc))
        return _answered(req, content_id, lambda plan: all(rqv.voice_keeps(plan, s, e, answer) for s, e in times),
                         lambda: [rqv.answer_vocal_question(content_id, s, e, answer) for s, e in times])
    if kind == "grilla":
        content_id = str(req.get("contentId") or "")
        if not content_id or req.get("answer") != rqv.hd.GRID_LEAVE:
            raise ApiError("BAD_REQUEST", "Falta contentId o answer ('dejar_asi').")
        def record():
            try:
                return [rqv.answer_grid_leave(content_id)]
            except ValueError as exc:
                raise ApiError("BAD_REQUEST", str(exc))
        return _answered(req, content_id, lambda _plan: True, record)  # nothing in the plan reads it
    if kind == "cue_delete":
        key, seconds = str(req.get("key") or ""), req.get("seconds")
        if not key or seconds is None:
            raise ApiError("BAD_REQUEST", "Falta key o seconds.")
        content_id, entry = _delete_cue(key, float(seconds))
        return _with_recompute(req, content_id, {"ok": True, "decisionId": entry["decision_id"], "message": "Cue quitado."})
    if kind == "cue_undelete":
        content_id, decision_id = str(req.get("contentId") or ""), str(req.get("decisionId") or "")
        if not content_id or not decision_id:
            raise ApiError("BAD_REQUEST", "Falta contentId o decisionId.")
        try:
            rqv.hd.revoke(content_id, decision_id, TXT.review_api.devolviste_el_cue_en_review)
        except KeyError:
            raise ApiError("BAD_REQUEST", TXT.review_api.ese_borrado_ya_no_esta)
        return _with_recompute(req, content_id, {"ok": True, "decisionId": decision_id, "message": "Cue devuelto."})
    if kind == "tomar_hotcue":
        content_id = str(req.get("contentId") or "")
        if not content_id:
            raise ApiError("BAD_REQUEST", "Falta contentId.")
        try:
            taken = hw.take_hot_cue_changes(content_id, radapt.RealRekordboxAdapter(DB))
        except ValueError as exc:
            raise ApiError("NOTHING_TO_TAKE", str(exc))
        said = []
        if taken["marked"]:
            said.append(f"Quedó como tu nueva marca: {', '.join(taken['marked'])}.")
        if taken["released"]:
            said.append(TXT.review_api.pasa_a_ser_un_hot(', '.join(taken['released'])))
        out = _with_recompute(req, content_id, {"ok": True, "message": " ".join(said)})
        if req.get("recompute"):  # the recalculation line must not replace WHICH marks were taken and which hot cues are now yours
            out["message"] = " ".join([*said, out["message"]])
        return out
    if kind == "secciones":
        # the 4 transitions of one track, saved TOGETHER and recalculated ONCE (a track's sections only make sense as a set)
        content_id = str(req.get("contentId") or "")
        items = req.get("items")
        if not content_id or not isinstance(items, list) or len(items) != len(rqv.hd.SECCION_TIPOS):
            raise ApiError("BAD_REQUEST", "Falta contentId o las 4 transiciones.")
        if req.get("recompute") and all(isinstance(it, dict) for it in items) and rqv.sections_unchanged(content_id, items):
            return {"ok": True, "decisionIds": [], "kept": True, "message": TXT.review_api.guardado_ya_estaba_asi}
        ids = []
        try:
            for it in items:
                e = rqv.answer_section_question(content_id, it.get("tipo"), it.get("answer"),
                                                seconds=float(it["seconds"]) if it.get("seconds") is not None else None)
                ids.append(e["decision_id"])
        except (ValueError, TypeError) as exc:
            raise ApiError("BAD_REQUEST", str(exc))
        def _phrase_open() -> bool:
            doc = hps.load(content_id)
            return ((((doc or {}).get("plan") or {}).get("unified_phase") or {}).get("phrase_status")) == "conflicto"
        had_phrase_question = _phrase_open()
        if not _plan_is_current_code(content_id):
            # no plan yet, or one from other code: calculating it here would keep the person waiting for the whole audio.
            # The queue calculates it (the marks are saved and part of what makes it out of date).
            return {"ok": True, "decisionIds": ids, "deferred": True, "message": TXT.review_api.guardado_se_calcula_solo}
        out = _with_recompute(req, content_id, {"ok": True, "decisionIds": ids,
               "message": TXT.review_api.guardado_se_recalcula_con_tu})
        if had_phrase_question and out.get("recompute", {}).get("ok") and not _phrase_open():
            out["message"] += TXT.review_api.la_pregunta_de_frase_de
            out["phraseResolvedBySections"] = True
        return out
    if kind == "seccion":
        content_id = str(req.get("contentId") or "")
        tipo, answer = req.get("tipo"), req.get("answer")
        seconds = req.get("seconds")
        if not content_id or tipo not in rqv.hd.SECCION_TIPOS or answer not in rqv.hd.SECCION_ANSWERS:
            raise ApiError("BAD_REQUEST", TXT.review_api.falta_contentid_tipo_uno_de)
        try:
            entry = rqv.answer_section_question(content_id, tipo, answer,
                                                seconds=float(seconds) if seconds is not None else None,
                                                from_question=bool(req.get("fromQuestion")))
        except ValueError as exc:
            raise ApiError("BAD_REQUEST", str(exc))
        return _with_recompute(req, content_id, {"ok": True, "decisionId": entry["decision_id"], "answer": entry["answer"],
               "message": TXT.review_api.guardado_se_recalcula_con_tu})
    return _pasa_a_bloque_c("decision")


def _grid_offset_after_fix(content_id: str) -> dict:
    """What the recomputed plan says about the kick offset right after "Corregí la grilla": closed (measured, no longer flagged),
    still (flagged again, with how much), or unknown (could not be measured: the person is not told it is fine)."""
    review = ((hps.load(content_id) or {}).get("plan") or {}).get("grid_offset_review")
    t = TXT.grid_offset_review_v1
    if not review or review.get("unmeasurable"):
        return {"state": "unknown", "message": t.cerrar_sin_medir}
    if review.get("flagged"):
        return {"state": "still", "message": t.sigue_corrida(abs(review["calibrated_ms"]))}
    return {"state": "closed", "message": t.quedo_bien}


def cmd_fix_grid(req: dict) -> dict:
    """2026-11-10 (Bloque C8): the "corregí la grilla" path, end to end - re-exports THIS track's real
    PQTZ grid (pyrekordbox side, this venv's own DB session, reusing harm_grid_export_v1.export_one() -
    never a second copy of that logic) then crosses the venv boundary via review_questions_v1.
    recompute_one_track() (spawns harm_library_batch_v1.py, librosa side) to actually recompute it with
    the fresh grid. Never writes to Rekordbox: this only reads the grid and recomputes, same as any
    other D9 run - the user's own edit in Rekordbox is the only thing that changed."""
    content_id = str(req.get("contentId") or "")
    if not content_id:
        raise ApiError("BAD_REQUEST", "Falta contentId.")
    db, tables, pid = _open_db()
    try:
        rekordbox_open = bool(pid())
        export_result = hgx.export_one(content_id, db, tables, radapt.RealRekordboxAdapter(DB))
    finally:
        _close(db)
    if not export_result["hasGrid"]:
        raise ApiError("NO_GRID", TXT.review_api.no_se_pudo_leer_la(export_result['reason']))
    recompute = rqv.recompute_one_track(content_id)
    if not recompute["ok"]:
        detail = recompute["stderr"][-500:] if recompute["stderr"] else f"código {recompute['returncode']}"
        raise ApiError("RECOMPUTE_FAILED", f"La recomputación falló: {detail}")
    db, tables, pid = _open_db()
    try:
        t = _resolve(db, tables, content_id)
        tr, _err = sync._find_track(db.session, tables, t)
        grid, _gerr = sync.load_grid(tr) if tr is not None else (None, None)
        entry = hrv.track_entry(content_id, t.get("track"), t.get("path"), grid, radapt.RealRekordboxAdapter(DB))
    finally:
        _close(db)
    offset = _grid_offset_after_fix(content_id)
    return {"ok": True, "rekordboxOpen": rekordbox_open,
           "warning": (TXT.review_api.si_acabas_de_corregir_la),
           "status": entry["status"], "eligible": entry["eligible"],
           "eligibilityReason": entry["eligibilityReason"], "gridOffset": offset["state"], "gridOffsetMessage": offset["message"],
           "message": TXT.review_api.grilla_re_exportada_y_tema(status_words(entry['status']))}




def _first_real_write_reviewed() -> bool:
    return FIRST_WRITE_REVIEWED_FLAG.is_file()


def cmd_confirm_write_reviewed(req: dict) -> dict:
    """Point 3's one-time gate release: mate confirmed (outside this API - in Rekordbox itself, by eye)
    that a real write looked right. Until this is called once, cmd_write()'s ``confirm`` path stays
    limited to one track per call and requires the literal "escribir" + an explicit Rekordbox-backup
    confirmation every time. Never called automatically by anything - only a human action sets this."""
    FIRST_WRITE_REVIEWED_FLAG.parent.mkdir(parents=True, exist_ok=True)
    FIRST_WRITE_REVIEWED_FLAG.write_text(
        json.dumps({"confirmed_at": datetime.now().isoformat(timespec="seconds"),
                   "note": req.get("note") or ""}, ensure_ascii=False), encoding="utf-8")
    return {"ok": True}


def _check_plan_fingerprint(db, tables, adapter, key: str, t: dict, shown: str) -> None:
    """Refuses when the plan's CURRENT stateHash is not the one the preview showed (recompute, new decision, new grid)."""
    tr, _err = sync._find_track(db.session, tables, t)
    grid, _gerr = sync.load_grid(tr) if tr is not None else (None, None)
    now = hrv.track_entry(str(t["content_id"]), t.get("track"), t.get("path"), grid, adapter).get("stateHash")
    if now != shown:
        raise ApiError("PLAN_CHANGED", TXT.review_api.el_plan_de_cambio_desde(t.get('track') or key))


def _require_fingerprints(keys: list[str], fingerprints: dict) -> None:
    missing = [k for k in keys if not fingerprints.get(k)]
    if missing:
        raise ApiError("FINGERPRINT_REQUIRED", TXT.review_api.falta_la_huella_del_plan)


PROGRESS_PREFIX = "PHA_PROGRESS "


def _report_progress(phase: str, content_id: str | None = None) -> None:
    """One line on stderr per real step of a write (stdout carries the answer); the dev server keeps the last state."""
    print(PROGRESS_PREFIX + json.dumps({"phase": phase, "contentId": content_id}), file=sys.stderr, flush=True)


def cmd_write(req: dict) -> dict:
    """Writes the VIGENTE HARM plans of these keys through harm_write_v2, with ``confirm: true``. The refusals come first:
    Rekordbox open, a plan that is not the one shown (``planFingerprints``), cues other than the ones shown
    (``shownCues``), and - until mate has checked a real write once (cmd_confirm_write_reviewed) - the literal word
    "escribir", an independent Rekordbox backup and one track at a time. What was shown is checked on the locked
    database, so nothing can change between the check and the write."""
    keys = [str(k) for k in req.get("keys") or []]
    if not keys:
        raise ApiError("NOTHING_TO_WRITE", TXT.review_api.no_hay_temas_para_escribir)
    if req.get("confirm") is not True:
        raise ApiError("CONFIRM_REQUIRED", TXT.review_api.falta_la_confirmacion_explicita_no)
    fingerprints = {str(k): v for k, v in (req.get("planFingerprints") or {}).items()}
    db, tables, pid = _open_db()
    try:
        _need_closed_for_write(pid)
        tracks = _resolve_many(db, tables, keys)
    finally:
        _close(db)
    ids = {k: str(t["content_id"]) for k, t in tracks.items() if t.get("content_id")}
    content_ids = [ids[k] for k in keys if k in ids]
    if not _first_real_write_reviewed():
        if str(req.get("literalConfirmation") or "").strip().lower() != "escribir":
            raise ApiError("LITERAL_CONFIRMATION_REQUIRED", TXT.review_api.para_la_primera_escritura_real)
        if not req.get("confirmedRekordboxBackup"):
            raise ApiError("REKORDBOX_BACKUP_REQUIRED", TXT.review_api.confirma_que_hiciste_un_backup)
        if len(content_ids) > 1:
            raise ApiError("SINGLE_TRACK_LIMIT", TXT.review_api.hasta_confirmar_que_revisaste_el)
    _require_fingerprints(keys, fingerprints)
    for t in tracks.values():  # as before: the audio of each chosen track is read whole before writing
        if t.get("content_id") and t.get("path") and Path(t["path"]).is_file():
            sync.aid.identity(t["path"], reread=True)

    def check(db, tables, adapter) -> None:
        for k in keys:
            t = tracks[k]
            tr = sync._find_track(db.session, tables, t)[0] if k in ids else None
            grid = sync.load_grid(tr)[0] if tr is not None else None
            entry = (hrv.track_entry(ids[k], t.get("track"), t.get("path"), grid, adapter) if k in ids
                     else {"eligible": False, "eligibilityReason": TXT.review_api.no_esta_en_rekordbox})
            if k in ids and fingerprints.get(k) and entry.get("stateHash") != fingerprints[k]:
                raise ApiError("PLAN_CHANGED", TXT.review_api.el_plan_de_cambio_desde(t.get("track") or k))
            if not entry["eligible"]:
                raise ApiError("PLAN_CHANGED", f"{t.get('track') or k}: {entry['eligibilityReason']}")

    reached: list[str] = []

    def progress(phase: str, content_id: str | None = None) -> None:
        reached.append(phase)
        _report_progress(phase, content_id)

    shown = {ids[k]: v for k, v in (req.get("shownCues") or {}).items() if k in ids}
    try:
        results = hw2.write(content_ids, shown=shown, check=check, progress=progress)
    except ApiError:
        raise
    except hw2.ShownCuesChanged as exc:
        changed = next((tracks[k].get("track") or k for k, cid in ids.items() if cid in exc.content_ids), "")
        raise ApiError("PLAN_CHANGED", TXT.review_api.el_plan_de_cambio_desde(changed)) from None
    except Exception as exc:
        return {"ok": False, "error": "WRITE_FAILED", "message": str(exc)[:400],
                "unchanged": getattr(exc, "pha_unchanged", "write" not in reached)}
    return _write_answer(results)


def _write_answer(results: dict) -> dict:
    written = {k: v for k, v in results.items() if v["status"] == "WRITTEN"}
    pendientes = {k: v for k, v in results.items() if v["status"] != "WRITTEN"}
    return {"ok": True, "dryRun": False, "results": results, "writtenCount": len(written),
            "pendingCount": len(pendientes),
            "message": (TXT.review_api.se_escribio_tema_s_en(len(written)) if written else
                        TXT.review_api.nada_se_escribio_ningun_tema)}


def _colour_name(color) -> str | None:
    """DjmdCue.Color -> its name; None for a cue without one (a person's own cue can have none)."""
    return pl.CUE_COLOR_NAMES[color] if isinstance(color, int) and 0 <= color < len(pl.CUE_COLOR_NAMES) else None


def cmd_write_screen(req: dict) -> dict:
    """What "Listos para escribir" draws, read-only: for each track, its cues today, how they will be after the write
    and what changes. All of it comes out of ONE harm_write_v1 planning, the same one the write runs."""
    keys = [str(k) for k in req.get("keys") or []]
    hw2.finish_interrupted_write(DB)
    db, tables, pid = _open_db()
    try:
        chosen, lengths, hashes = {}, {}, {}
        for k, t in _resolve_many(db, tables, keys).items():
            if t.get("content_id"):
                cid = str(t["content_id"])
                chosen[cid] = (k, t.get("track"))
                tr, _err = sync._find_track(db.session, tables, t)
                lengths[cid] = int(getattr(tr, "Length", 0) or 0) * 1000
                if tr is not None:  # the value the write is checked against: of what is shown now
                    plan = (hps.load(cid) or {}).get("plan")
                    if plan and not plan.get("blocked"):
                        hashes[cid] = hrv.plan_state(cid, plan, sync.load_grid(tr)[0])[1]
    finally:
        _close(db)
    adapter = radapt.RealRekordboxAdapter(DB)
    adapter.prefetch_memory_cues(chosen)  # one query each for all the tracks, never one connection per track
    adapter.prefetch_hot_cues(chosen)
    results = hw.preview_real_write(list(chosen), adapter=adapter, db_path=DB)
    out = []
    for cid, (key, name) in chosen.items():
        result = results[cid]
        plan = result.get("write_plan") or {}
        memory, hot = adapter.get_memory_cues(cid), adapter.get_hot_cues(cid)
        snapshot = radapt.load_write_snapshot(cid) or {}
        written_before = bool(plan.get("delete") or (plan.get("hot") or {}).get("delete")
                              or snapshot.get("cues") or snapshot.get("hot_cues"))
        out.append({"key": key, "contentId": cid, "name": name, "status": result["status"],
                    "reasons": result.get("reasons", []), "durationMs": lengths.get(cid, 0),
                    "shown": hw2.shown_signature(result), **({"stateHash": hashes[cid]} if cid in hashes else {}),
                    **wsv.track_view(memory, hot, plan, written_before, _colour_name, snapshot.get("hot_cues") or [])})
    return {"ok": True, "tracks": out, "rekordboxOpen": bool(pid())}


def cmd_rekordbox_open(req: dict) -> dict:
    """Only whether Rekordbox is running: the write screen asks every few seconds."""
    return {"ok": True, "rekordboxOpen": bool(sync._db_modules()[2]())}


def _strips_of(content_ids: list[str]) -> dict[str, dict]:
    """{content_id: {name, durationMs, strip}} of tracks as they are in Rekordbox now (read-only)."""
    if not content_ids:
        return {}
    adapter = radapt.RealRekordboxAdapter(DB)
    adapter.prefetch_memory_cues(content_ids)
    db, tables, _ = _open_db()
    try:
        rows = {c: db.session.query(tables.DjmdContent).filter_by(ID=c).first() for c in content_ids}
        heads = {c: (r.Title if r is not None and r.Title else c, int(getattr(r, "Length", 0) or 0) * 1000)
                 for c, r in rows.items()}
    finally:
        _close(db)
    return {c: {"name": text_names.fix_mojibake(n), "durationMs": ms, "strip": wsv.strip(adapter.get_memory_cues(c), _colour_name)}
            for c, (n, ms) in heads.items()}


def _track_names(content_ids: list[str]) -> dict[str, str]:
    db, tables, _ = _open_db()
    try:
        rows = {str(c): db.session.query(tables.DjmdContent).filter_by(ID=str(c)).first() for c in content_ids}
        return {c: (r.Title if r is not None and r.Title else c) for c, r in rows.items()}
    finally:
        _close(db)


def cmd_last_write(req: dict) -> dict:
    """Read-only: what "Deshacer la última escritura" would undo (null = nothing)."""
    record = hw.last_write_info(DB)
    if record is None:
        return {"ok": True, "lastWrite": None}
    names = _track_names(record["content_ids"])
    return {"ok": True, "lastWrite": {"writtenAt": record["written_at"],
                                      "tracks": [{"contentId": c, "name": names[c]} for c in record["content_ids"]]}}


def cmd_undo_write(req: dict) -> dict:
    """Undoes the last write (harm_write_v2.undo): only PHA's own cues and section hot cues, only on
    the tracks that write touched. Needs ``confirm: true`` and the ``writtenAt`` the person was shown."""
    if req.get("confirm") is not True:
        raise ApiError("CONFIRM_REQUIRED", TXT.review_api.falta_la_confirmacion_explicita_no)
    db, tables, pid = _open_db()
    try:
        _need_closed_for_write(pid)
    finally:
        _close(db)
    result = hw2.undo(DB, str(req.get("writtenAt") or ""))
    if result.get("reason") == "BLOCKED_REKORDBOX_OPEN":
        raise ApiError("REKORDBOX_OPEN", TXT.review_api.cerra_rekordbox_para_deshacer)
    if result.get("reason") == "NOTHING_TO_UNDO":
        raise ApiError("NOTHING_TO_UNDO", TXT.review_api.no_hay_ninguna_escritura_para)
    if result.get("reason") == "LAST_WRITE_CHANGED":
        raise ApiError("PLAN_CHANGED", TXT.review_api.hubo_otra_escritura_desde_que)
    names = _track_names(result["skipped"])
    left = (TXT.review_api.sin_tocar_porque_cambiaste_sus(', '.join(names.values()))
            if result["skipped"] else "")
    done = len(result["restored_tracks"])
    return {"ok": True, "restoredCount": done, "skippedCount": len(result["skipped"]),
            "message": (TXT.review_api.se_deshizo_la_escritura_en(done) if done else "No se deshizo nada.") + left}


def cmd_health(req: dict) -> dict:
    """Read-only health check for the Settings screen (never deletes or repairs anything)."""
    import health_check
    return {"ok": True, "health": health_check.run_checks()}




_RETIRED_QUESTION_KINDS = ("vocal", "melody", "rhythm")  # the old H/V/R "Preguntas" scheme - CLOSED


def cmd_question_list(req: dict) -> dict:
    """2026-11-13 (contrato único, "Dudas"): ONE schema (review_questions_v1.open_dudas_questions() +
    validate_dudas_question()) for compás/frase/voz/conflictos de cues, mixed by (contentId, seconds) real
    position - never a cuadratura index. Every real response is validated against the same schema a test
    checks, right here, before it ever reaches the frontend - a field rename/removal breaks loudly, never
    silently.

    ``kind`` (optional, req): filters to one of QUESTION_KINDS. A STALE or RETIRED value
    ('vocal'/'melody'/'rhythm' - the old H/V/R "Preguntas" scheme, confirmed closed this round: the
    screen's only real caller, useVocalState('melody'/'rhythm') at AppShell mount, was silently getting a
    shape mismatch, never a crash and never real data either) is REJECTED outright with a clear error -
    never silently ignored or treated as "no filter", which is exactly what let the mismatch go unnoticed."""
    requested_kind = req.get("kind")
    if requested_kind in _RETIRED_QUESTION_KINDS:
        raise ApiError("RETIRED_KIND", TXT.review_api.ya_no_existe_el_esquema(requested_kind))
    try:
        questions = rqv.open_dudas_questions(kind=requested_kind)
    except ValueError as exc:
        raise ApiError("BAD_REQUEST", str(exc))
    # 2026-11-14: a track the user "olvidó" is out of Review for good (known_tracks() drops it), so its still-open
    # questions are ORPHANS: nobody can reach them from any screen, yet they were counted as pending (found with
    # the 2 compás questions of "Deepmind" and "Sparkling (Dub Mix)"). Never listed as open again.
    forgotten = ft.forgotten_keys()
    questions = [q for q in questions if str(q["contentId"]) not in forgotten]
    for q in questions:
        rqv.validate_dudas_question(q)
    return {"ok": True, "questions": questions,
            "optionsByKind": {k: list(v) for k, v in rqv.QUESTION_OPTIONS.items()}}












def _resolve_content_id(db, tables, key: str) -> tuple[dict, str]:
    """(plan, contentId) for ``key`` - raises NOT_IN_REKORDBOX if the track isn't imported (nothing to delete there)."""
    plan = _resolve(db, tables, key)
    tr, err = sync._find_track(db.session, tables, plan)
    if tr is None:
        raise ApiError("NOT_IN_REKORDBOX", TXT.review_api.este_tema_no_esta_en)
    return plan, str(tr.ID)


def _load_forget_state(key: str, plan: dict) -> tuple[dict | None, dict | None]:
    """(decision, vocal_doc) for `plan`, to archive via ft.forget_track() AFTER a real delete - must be READ before
    dt.delete_track() runs, since that call's own cleanup_sidecars() wipes review_decisions/vocal_answers for this
    track as part of the delete, so nothing would be left to read afterward.

    2026-11-10: vocal_doc is always None now - _vocal_contexts() (the H/V/R-era context lookup this used to
    read a live vocal-answers doc through) was deleted whole in Paso b along with the rest of the old
    Vocales machinery (2026-11-02); this call site was missed then (dead code - NameError if ever actually
    invoked, found and fixed this round). review_decisions is still archived (rd.load_decision), unrelated
    to Vocales and still a real, live store."""
    return rd.load_decision(key), None


def _forget_siblings_by_path(path: str | None, already_forgotten_key: str) -> None:
    """Archives every OTHER raw plan (old-library/dev/new-library, BEFORE _dedupe_by_path picks a single winner)
    that points at the SAME audio path as one already just forgotten - e.g. a track re-analyzed via the modern
    per-track pipeline gets a second, separate "new"-source plan for the exact same file (_dedupe_by_path's own
    docstring). Forgetting only the ONE key the user clicked/deleted left its "losing" duplicate lingering as its
    own NOT_IN_REKORDBOX ghost, which looks exactly like "the track I deleted/forgot came back" even though it
    never really did. Best-effort: never raises - called after the primary forget already succeeded, so a
    sibling not being found here is not itself a failure worth surfacing."""
    try:
        target_path = pl.normalize_path(path)
        if not target_path:
            return
        raw = sync.plans_from_old_library_all() + sync.plans_from_dev_projection()
        raw += sync.plans_from_new_library() if sync.NEW_LIBRARY.is_dir() else []
        for other in raw:
            if pl.normalize_path(other.get("path")) != target_path:
                continue
            other_key = rd.decision_key(other)
            if other_key == already_forgotten_key:
                continue
            ft.forget_track(other_key, other, None, None)
    except Exception:  # noqa: BLE001 - best-effort cleanup on top of an already-successful forget, never fatal
        pass


def _forget_after_delete(key: str, plan: dict, decision: dict | None, vocal_doc: dict | None) -> None:
    """Archives the plan the same way forgetting does (forgotten_tracks.py), right after a real delete succeeds -
    without this, the track's ORIGINAL source (old-library/new-library/dev file) still points at it, so it
    reappears on the very next all_plans() call flagged NOT_IN_REKORDBOX, needing a second manual step
    for something that's already gone. Also forgets any sibling plan sharing the same audio path
    (_forget_siblings_by_path) - see that function's own docstring for why. Best-effort throughout: a failure
    here never un-deletes the track (already committed to Rekordbox and disk) - worst case it leaves one or more
    ghost entries to take out by hand."""
    try:
        ft.forget_track(key, plan, decision, vocal_doc)
    except Exception:  # noqa: BLE001 - archiving is a convenience on top of an already-successful delete, never fatal
        pass
    _forget_siblings_by_path(plan.get("path"), key)


def cmd_forget_track(req: dict) -> dict:
    """Forgetting: removes a track from PHA's own review list - never touches Rekordbox (archives its
    plan/decision/vocal-answers into forgotten_tracks.py's list first, see its module docstring, then
    filters it out of known_tracks()) nor the track's original analysis source. By default refuses a
    track that IS still in Rekordbox - cmd_delete_batch is the path meant for actually
    deleting it there, with its own stricter double confirmation.

    ``confirmStillInRekordbox`` (2026-11-10): an explicit, deliberate exception for the test library's own
    standing rule - a track with a real problem that does NOT reveal a real app bug (a per-track data
    oddity, never investigated further) is removed from PHA's own tracking, Rekordbox left completely
    untouched, pending the test library's full replacement. Confirmed safe: known_tracks()'s own
    forgotten_keys filter works purely by key, independent of whether the track is still in Rekordbox -
    harm_grid_export_v1.export_all() and harm_library_batch_v1.py's own index both already route through
    known_tracks(), so a forgotten track is excluded from the whole D9 pipeline from the next run on, with
    zero Rekordbox writes anywhere in this path. The original per-call guard stays the default (forgetting
    a still-live track is unusual enough to need an explicit flag, never a stray click)."""
    key = str(req.get("key") or "")
    if not key:
        raise ApiError("BAD_KEY", TXT.review_api.identificador_de_tema_invalido)
    confirm_still_in_rekordbox = bool(req.get("confirmStillInRekordbox"))
    db, tables, pid = _open_db()
    try:
        plan = _resolve(db, tables, key)
        tr, _err = sync._find_track(db.session, tables, plan)
        if tr is not None and not confirm_still_in_rekordbox:
            raise ApiError("STILL_IN_REKORDBOX", TXT.review_api.este_tema_todavia_esta_en)
    finally:
        _close(db)
    decision, vocal_doc = _load_forget_state(key, plan)
    entry_doc = ft.forget_track(key, plan, decision, vocal_doc)
    _forget_siblings_by_path(plan.get("path"), key)
    _reset_plans_cache()
    return {"ok": True, "key": key, "forgottenAt": entry_doc["forgotten_at"]}


MAX_BATCH_KEYS = 300  # matches the existing batch-preview slicing convention (cmd_preview's batch branch)


def _batch_keys(req: dict) -> list[str]:
    keys = [str(k) for k in (req.get("keys") or [])][:MAX_BATCH_KEYS]
    if not keys:
        raise ApiError("NOTHING_SELECTED", TXT.review_api.no_hay_tracks_seleccionados)
    return keys


def cmd_delete_preview_batch(req: dict) -> dict:
    """Read-only: preview_delete() for every given key, one row each - never a partial mutation (see
    cmd_delete_preview). A key not in Rekordbox reports its own NOT_IN_REKORDBOX row instead of raising, so the
    frontend can show the whole batch (saying which ones are in Rekordbox) in one dialog."""
    keys = _batch_keys(req)
    db, tables, pid = _open_db()
    try:
        rows = []
        for key in keys:
            try:
                _plan, content_id = _resolve_content_id(db, tables, key)
                result = dt.preview_delete(content_id)
                rows.append({**result, "key": key} if result.get("ok") else
                            {"ok": False, "key": key, "error": result.get("error", "UNKNOWN_TRACK"), "message": result.get("message")})
            except ApiError as exc:
                rows.append({"ok": False, "key": key, "error": exc.code, "message": exc.message})
        return {"ok": True, "tracks": rows, "rekordboxOpen": bool(pid())}
    finally:
        _close(db)


def cmd_delete_batch(req: dict) -> dict:
    """Deletes from Rekordbox, all-or-nothing PER TRACK (backup, verified
    transaction, readback), run in sequence for every given key - never one all-or-nothing transaction across
    multiple tracks (each track's own audio-file move and DB delete stay independently safe). Requires Rekordbox
    closed AND confirm:true, and the frontend's dialog gates this behind
    the same rigor (an acknowledgement checkbox + a typed confirmation bound to the exact count), just without
    retyping every individual title. One track's failure (blocked, or an unexpected integrity abort) is reported as
    its own row and never hides whether the OTHER tracks in the same batch actually succeeded."""
    keys = _batch_keys(req)
    if req.get("confirm") is not True:
        raise ApiError("CONFIRM_REQUIRED", TXT.review_api.falta_la_confirmacion_explicita_no_2)
    db, tables, pid = _open_db()
    try:
        if pid():
            raise ApiError("REKORDBOX_OPEN", TXT.review_api.cerra_rekordbox_para_borrar_tambien)
        resolved: list[tuple[str, dict | None, str | ApiError]] = []
        for key in keys:
            try:
                plan, content_id = _resolve_content_id(db, tables, key)
                resolved.append((key, plan, content_id))
            except ApiError as exc:
                resolved.append((key, None, exc))
    finally:
        _close(db)
    rows = []
    for key, plan, content_id_or_err in resolved:
        if plan is None:
            exc = content_id_or_err
            rows.append({"ok": False, "key": key, "error": exc.code, "message": exc.message})
            continue
        decision, vocal_doc = _load_forget_state(key, plan)
        try:
            result = dt.delete_track(content_id_or_err, confirm=True, track_id=plan.get("track_id"))
            rows.append({**result, "key": key})
            _forget_after_delete(key, plan, decision, vocal_doc)
        except dt.DeleteBlocked as exc:
            rows.append({"ok": False, "key": key, "error": exc.code, "message": str(exc)})
        except Exception as exc:  # noqa: BLE001 - an unexpected per-track abort must never erase the others' real results
            rows.append({"ok": False, "key": key, "error": "DELETE_FAILED", "message": str(exc)})
    _reset_plans_cache()
    return {"ok": True, "tracks": rows}


def cmd_forget_batch(req: dict) -> dict:
    """Stops showing every given track (cmd_forget_track, one row each; nothing is deleted). A key still IN Rekordbox
    reports its own STILL_IN_REKORDBOX row unless the request says confirmStillInRekordbox: "Sacar tema, solo de PHA"."""
    keys = _batch_keys(req)
    rows = []
    for key in keys:
        try:
            rows.append(cmd_forget_track({"key": key, "confirmStillInRekordbox": req.get("confirmStillInRekordbox") is True}))
        except ApiError as exc:
            rows.append({"ok": False, "key": key, "error": exc.code, "message": exc.message})
    return {"ok": True, "tracks": rows}


def cmd_waveform_3band(req: dict) -> dict:
    """Real Rekordbox 3-band waveform (PWV6 preview + PWV7 detail), read straight from this track's own ANLZ .2EX
    file via pyrekordbox - read-only, no audio decode of any kind. This is the SAME extraction
    scripts/rekordbox_readers/export_rekordbox_waveform_for_trainer_v1.py already uses for Mix Trainer's two demo
    tracks (imported and reused here, not reimplemented): PWV6/PWV7 are 3 raw bytes per column, order
    [low, mid, high], read directly from pyrekordbox's own already-parsed Construct entries - see that module's
    ``read_3band_entries`` docstring for the byte-order provenance/cross-checks.

    A "Para revisar" track is already `entry.inRekordbox` (it has a DjmdContent row and a PQTZ grid from its
    .EXT file), but PWV6/PWV7 live in a SEPARATE .2EX file that Rekordbox only writes when it has run its
    color-waveform analysis specifically - an older track, or one analyzed under different Rekordbox settings,
    can have a normal .EXT (so it works everywhere else in this app) but no .2EX yet. That case is reported as
    ``available: false`` here, never as an error and never by inventing a substitute band - the frontend must
    show plainly that there is nothing real to draw yet, exactly per this feature's guardrail against fabricated
    waveform data (an earlier attempt at approximating bands from ffmpeg band-pass filters over the plain audio
    was reverted for this same reason: it was never real Rekordbox data).
    """
    key = str(req.get("key") or "")
    if not key:
        raise ApiError("BAD_KEY", TXT.review_api.identificador_de_tema_invalido)
    db, tables, pid = _open_db()
    try:
        # a playlist can hold a track PHA does not know: its ContentID is enough to read its own waveform
        track = db.session.query(tables.DjmdContent).filter_by(ID=key).one_or_none() if key.isdigit() else None
        if track is None:
            _plan, content_id = _resolve_content_id(db, tables, key)
            track = db.session.query(tables.DjmdContent).filter_by(ID=content_id).one()
        analysis_data_path = str(track.AnalysisDataPath or "")
        duration_seconds = float(track.Length or 0)
    finally:
        _close(db)
    if not analysis_data_path:
        return {"ok": True, "available": False}
    ex2_path = waveform_export.anlz_2ex_path(analysis_data_path)
    if not ex2_path.is_file():
        return {"ok": True, "available": False}
    from pyrekordbox.anlz import AnlzFile
    ex2_file = AnlzFile.parse_file(str(ex2_path))
    pwv7 = ex2_file.get_tag("PWV7")  # 3-band detail, ~150 Hz
    pwv6 = ex2_file.get_tag("PWV6")  # 3-band preview, 1200 fixed buckets
    if pwv7 is None or pwv6 is None:
        return {"ok": True, "available": False}
    detail_low, detail_mid, detail_high = waveform_export.read_3band_entries(bytes(pwv7.content["entries"]))
    preview_low, preview_mid, preview_high = waveform_export.read_3band_entries(bytes(pwv6.content["entries"]))
    resolution_hz = waveform_export.PWV_DETAIL_HZ
    return {
        "ok": True, "available": True, "resolutionHz": resolution_hz, "durationSeconds": duration_seconds,
        "detail": {"low": detail_low, "mid": detail_mid, "high": detail_high},
        "preview": {"low": preview_low, "mid": preview_mid, "high": preview_high},
    }


def cmd_playlists(req: dict) -> dict:
    """Where an imported track can go: Rekordbox's playlists and folders, each with its path. «Loops» is not one of them:
    only PHA fills it. Read-only, also with Rekordbox open."""
    db, tables, pid = _open_db()
    try:
        playlists, folders = pl.playlist_paths(db.session, tables)
        loops = ple.loops_protected(db.session, tables, lpw.load_state())
    finally:
        _close(db)
    listed = lambda found: sorted(({"id": i, "path": p} for i, p in found.items() if str(i) not in loops), key=lambda x: x["path"].lower())  # noqa: E731
    return {"ok": True, "playlists": listed(playlists), "folders": listed(folders)}


MAX_PLAYLIST_TRACKS = 2000


def cmd_playlist_edit(req: dict) -> dict:
    """New order for ONE normal Rekordbox playlist (move / remove tracks), all-or-nothing, through playlist_edit_v1
    (backup, one transaction, verified before and after the commit). Needs confirm:true and Rekordbox closed. The
    caller sends the order it saw (`expectedBefore`): if the playlist is different now, nothing is written."""
    playlist_id, order, before = req.get("playlistId"), req.get("order"), req.get("expectedBefore")
    lists_ok = all(isinstance(x, list) and all(isinstance(i, str) and i for i in x) and len(x) <= MAX_PLAYLIST_TRACKS for x in (order, before))
    if not (isinstance(playlist_id, str) and playlist_id) or not lists_ok:
        raise ApiError("BAD_REQUEST", TXT.review_api.pl_edit_pedido_invalido)
    if req.get("confirm") is not True:
        raise ApiError("CONFIRM_REQUIRED", TXT.review_api.pl_edit_falta_confirmacion)
    refusals = {"REKORDBOX_OPEN": TXT.review_api.pl_edit_cerra_rekordbox, "REKORDBOX_OPEN_BEFORE_COMMIT": TXT.review_api.pl_edit_cerra_rekordbox,
                "PLAYLIST_NOT_FOUND": TXT.review_api.pl_edit_no_existe, "NOT_A_NORMAL_PLAYLIST": TXT.review_api.pl_edit_no_es_normal,
                "CONTENT_NOT_FOUND": TXT.review_api.pl_edit_tema_no_existe, "DUPLICATE_CONTENT_IN_ORDER": TXT.review_api.pl_edit_pedido_invalido,
                "PLAYLIST_ALREADY_HAS_DUPLICATES": TXT.review_api.pl_edit_repetidos, "LOOPS_PROTECTED": TXT.review_api.pl_folder_loops}
    loops = lpw.load_state()
    try:
        plan = ple.edit_playlist(DB, order, playlist_id=playlist_id, apply=False, loops_state=loops)["plan"]
        if plan["before"] != before:
            raise ApiError("PLAYLIST_CHANGED", TXT.review_api.pl_edit_cambio_en_rekordbox)
        report = ple.edit_playlist(DB, order, playlist_id=playlist_id, apply=True, loops_state=loops)
    except ple.PlaylistEditError as exc:
        raise ApiError(exc.code, refusals.get(exc.code) or TXT.review_api.pl_edit_no_se_pudo + str(exc)) from exc
    if not report["passed"]:
        raise ApiError("READBACK_MISMATCH", TXT.review_api.pl_edit_verificacion_fallo + "; ".join(report["post_problems"][:5]))
    return {"ok": True, "playlistId": playlist_id, "order": [r["content_id"] for r in report["readback_after_commit"]],
            "removed": report["plan"]["remove"], "added": report["plan"]["add"], "backup": report["backup"]}


def cmd_playlist_create(req: dict) -> dict:
    """A NEW normal playlist (empty or with the chosen tracks) at the root or inside an existing folder, through
    playlist_edit_v1 (backup, one transaction, verified before and after the commit). Needs confirm:true and Rekordbox
    closed. Never touches another playlist or any track."""
    name, parent, order = req.get("name"), req.get("parentId"), req.get("order", [])
    ids_ok = isinstance(order, list) and len(order) <= MAX_PLAYLIST_TRACKS and all(isinstance(i, str) and i for i in order)
    if not isinstance(name, str) or not (parent is None or (isinstance(parent, str) and parent)) or not ids_ok:
        raise ApiError("BAD_REQUEST", TXT.review_api.pl_create_pedido_invalido)
    if req.get("confirm") is not True:
        raise ApiError("CONFIRM_REQUIRED", TXT.review_api.pl_create_falta_confirmacion)
    refusals = {"REKORDBOX_OPEN": TXT.review_api.pl_edit_cerra_rekordbox, "REKORDBOX_OPEN_BEFORE_COMMIT": TXT.review_api.pl_edit_cerra_rekordbox,
                "EMPTY_NAME": TXT.review_api.pl_create_nombre_vacio, "INVALID_NAME": TXT.review_api.pl_create_nombre_invalido,
                "NAME_ALREADY_EXISTS": TXT.review_api.pl_create_nombre_repetido, "PARENT_NOT_A_FOLDER": TXT.review_api.pl_create_carpeta_invalida,
                "CONTENT_NOT_FOUND": TXT.review_api.pl_edit_tema_no_existe, "DUPLICATE_CONTENT_IN_ORDER": TXT.review_api.pl_create_pedido_invalido,
                "LOOPS_PROTECTED": TXT.review_api.pl_folder_loops}
    try:
        report = ple.edit_playlist(DB, order, create_name=name, parent_id=parent, apply=True, loops_state=lpw.load_state())
    except ple.PlaylistEditError as exc:
        raise ApiError(exc.code, refusals.get(exc.code) or TXT.review_api.pl_create_no_se_pudo + str(exc)) from exc
    if not report["passed"]:
        raise ApiError("READBACK_MISMATCH", TXT.review_api.pl_edit_verificacion_fallo + "; ".join(report["post_problems"][:5]))
    return {"ok": True, "playlistId": report["playlist_id"], "name": report["plan"]["name"], "parentId": report["plan"]["parent_id"],
            "order": [r["content_id"] for r in report["readback_after_commit"]], "backup": report["backup"]}


def cmd_playlist_add(req: dict) -> dict:
    """Adds tracks at the END of ONE existing normal playlist, through playlist_edit_v1 (backup, one transaction, verified
    before and after the commit). Needs confirm:true and Rekordbox closed. Nothing already in the playlist moves, nothing
    is taken out, and a track already there is refused (never a second copy). Same `expectedBefore` guard as playlist-edit."""
    playlist_id, add, before = req.get("playlistId"), req.get("add"), req.get("expectedBefore")
    lists_ok = all(isinstance(x, list) and all(isinstance(i, str) and i for i in x) and len(x) <= MAX_PLAYLIST_TRACKS for x in (add, before))
    if not (isinstance(playlist_id, str) and playlist_id) or not lists_ok or not add:
        raise ApiError("BAD_REQUEST", TXT.review_api.pl_add_pedido_invalido)
    if req.get("confirm") is not True:
        raise ApiError("CONFIRM_REQUIRED", TXT.review_api.pl_add_falta_confirmacion)
    refusals = {"REKORDBOX_OPEN": TXT.review_api.pl_edit_cerra_rekordbox, "REKORDBOX_OPEN_BEFORE_COMMIT": TXT.review_api.pl_edit_cerra_rekordbox,
                "PLAYLIST_NOT_FOUND": TXT.review_api.pl_edit_no_existe, "NOT_A_NORMAL_PLAYLIST": TXT.review_api.pl_edit_no_es_normal,
                "CONTENT_NOT_FOUND": TXT.review_api.pl_edit_tema_no_existe, "DUPLICATE_CONTENT_IN_ORDER": TXT.review_api.pl_add_ya_estan,
                "PLAYLIST_ALREADY_HAS_DUPLICATES": TXT.review_api.pl_edit_repetidos, "LOOPS_PROTECTED": TXT.review_api.pl_folder_loops}
    if set(add) & set(before) or len(set(add)) != len(add):
        raise ApiError("ALREADY_IN_PLAYLIST", TXT.review_api.pl_add_ya_estan)
    order = before + add
    loops = lpw.load_state()
    try:
        plan = ple.edit_playlist(DB, order, playlist_id=playlist_id, apply=False, loops_state=loops)["plan"]
        if plan["before"] != before:
            raise ApiError("PLAYLIST_CHANGED", TXT.review_api.pl_edit_cambio_en_rekordbox)
        report = ple.edit_playlist(DB, order, playlist_id=playlist_id, apply=True, loops_state=loops)
    except ple.PlaylistEditError as exc:
        raise ApiError(exc.code, refusals.get(exc.code) or TXT.review_api.pl_edit_no_se_pudo + str(exc)) from exc
    if not report["passed"]:
        raise ApiError("READBACK_MISMATCH", TXT.review_api.pl_edit_verificacion_fallo + "; ".join(report["post_problems"][:5]))
    return {"ok": True, "playlistId": playlist_id, "order": [r["content_id"] for r in report["readback_after_commit"]],
            "added": report["plan"]["add"], "backup": report["backup"]}


def _playlist_tree() -> tuple[dict, tuple[dict, dict]]:
    """(the folder tree, (playlist paths, folder paths) by id) as Rekordbox has them now. Query-only."""
    Database, tables, _pid = sync._db_modules()
    db = ple._open(Database, DB)
    try:
        return pfo.read_tree(db.session, tables), pl.playlist_paths(db.session, tables)
    finally:
        _close(db)


def _carry_destinations(before: tuple[dict, dict], after: tuple[dict, dict]) -> int:
    """Tracks imported and still waiting to be sent follow the playlist they were going to. PHA's own registry only."""
    if not pl.REGISTRY_PATH.is_file():
        return 0

    def apply(entries: dict) -> int:
        moved = 0
        for entry in entries.values():
            chosen = entry.discover_classification
            if chosen.playlist_name and chosen.rekordbox_status.value == "imported":
                now = pfo.carried_destination(chosen.playlist_name, before, after)
                if now != chosen.playlist_name:
                    chosen.playlist_name = now
                    moved += 1
        return moved

    return TrackRegistry.load(pl.REGISTRY_PATH).mutate(apply)


def cmd_playlist_folders(req: dict) -> dict:
    """Folders: make one, rename a folder or a playlist, move a playlist in or out, delete a folder (what is inside comes
    out first), or delete a playlist (never a track), through playlist_folders_v1 (backup, one transaction, verified before and after the commit). Needs
    confirm:true and Rekordbox closed. Never touches "Loops"."""
    op = {k: req[k] for k in ("op", "id", "name", "parentId", "expected") if req.get(k) is not None}
    wanted = {"create_folder": {"name"}, "rename": {"id", "name"}, "move": {"id"}, "delete_folder": {"id", "expected"},
              "delete_playlist": {"id", "expected"}}.get(str(op.get("op")))
    strings = all(isinstance(op[k], str) and op[k] for k in ("id", "parentId") if k in op) and isinstance(op.get("name", ""), str)
    expected = op.get("expected", [])
    if wanted is None or not wanted <= set(op) or not strings or not (isinstance(expected, list) and all(isinstance(i, str) for i in expected)):
        raise ApiError("BAD_REQUEST", TXT.review_api.pl_folder_pedido_invalido)
    if req.get("confirm") is not True:
        raise ApiError("CONFIRM_REQUIRED", TXT.review_api.pl_folder_falta_confirmacion)
    t = TXT.review_api
    refusals = {"REKORDBOX_OPEN": t.pl_folder_cerra_rekordbox, "REKORDBOX_OPEN_BEFORE_COMMIT": t.pl_folder_cerra_rekordbox,
                "LOOPS_PROTECTED": t.pl_folder_loops, "LOOPS_NAME": t.pl_folder_nombre_loops, "EMPTY_NAME": t.pl_folder_nombre_vacio,
                "INVALID_NAME": t.pl_create_nombre_invalido, "NAME_ALREADY_EXISTS": t.pl_folder_nombre_repetido,
                "CHANGED_IN_REKORDBOX": t.pl_folder_cambio, "SMART_LIST_INSIDE": t.pl_folder_lista_inteligente,
                "PLAYLIST_NOT_FOUND": t.pl_folder_no_existe, "PARENT_NOT_A_FOLDER": t.pl_create_carpeta_invalida}
    if op["op"] == "delete_playlist":
        refusals.update(CHANGED_IN_REKORDBOX=t.pl_playlist_cambio, NOT_A_NORMAL_PLAYLIST=t.pl_playlist_no_es_normal)
    before = _playlist_tree()[1]
    try:
        report = pfo.change(DB, op, apply=True, loops_state=lpw.load_state())
    except pfo.PlaylistEditError as exc:
        raise ApiError(exc.code, refusals.get(exc.code) or t.pl_folder_no_se_pudo + str(exc)) from exc
    if not report["passed"]:
        raise ApiError("READBACK_MISMATCH", t.pl_folder_verificacion_fallo + "; ".join(report["post_problems"][:5]))
    carried = _carry_destinations(before, _playlist_tree()[1])
    return {"ok": True, "folderId": report.get("folder_id"), "moved": report["moved"], "carried": carried, "backup": report["backup"]}


def _start_over(run) -> dict:
    """Runs one of start_over_v1's two changes and words its refusals. Neither one opens Rekordbox."""
    t = TXT.review_api
    try:
        done = run()
    except sov.StartOverError as exc:
        plain = {"CONFIRM_REQUIRED": t.ec_falta_confirmacion, "BUSY": t.ec_ocupado, "NO_COPY": t.ec_sin_copia}
        detailed = {"COPY_FAILED": t.ec_copia_fallo, "COULD_NOT_EMPTY": t.ec_no_se_pudo_vaciar, "COPY_DAMAGED": t.ec_copia_danada}
        raise ApiError(exc.code, plain.get(exc.code) or detailed[exc.code] + exc.detail) from exc
    _reset_plans_cache()
    return {"ok": True, **done}


def cmd_start_over_state(req: dict) -> dict:
    return {"ok": True, **sov.status()}


def cmd_start_over(req: dict) -> dict:
    """«Empezar de cero»: needs `confirm` to be the word the person typed."""
    return _start_over(lambda: sov.start_over(str(req.get("confirm") or "")))


def cmd_start_over_back(req: dict) -> dict:
    """«Volver a como estaba»: needs confirm:true."""
    return _start_over(lambda: sov.go_back(req.get("confirm") is True))


def _loop_playlists_now(playlist_view: dict | None = None) -> tuple[dict, dict, set[str], str | None]:
    """The loop data (made now if missing or older than its plan) joined with what is live: sections, added date, which
    tracks Rekordbox has. Reads Rekordbox and the plans; writes only the loop data cache."""
    view = (playlist_view or cmd_playlist_view({}))["tracks"]
    error = lpa.ensure_inputs()
    tracks, not_judged = lpa.load_tracks({cid: t.get("addedDate") for cid, t in view.items()})
    known = set(view) - ft.forgotten_keys()  # a forgotten track is in no PHA list: not counted, and nothing to answer about it
    return ({c: t for c, t in tracks.items() if c in known}, {c: why for c, why in not_judged.items() if c in known},
            set(view), error)


def cmd_loop_playlists_state(req: dict) -> dict:
    """The seven loop playlists as the rule gives them now, who stays out of each and why, and whether Rekordbox is out of
    date. Never writes Rekordbox, also works with it open."""
    view = cmd_playlist_view({})
    tracks, not_judged, in_rekordbox, error = _loop_playlists_now(view)
    # compared against the same read of Rekordbox the lists come from
    by_hand = lpa.changed_by_hand({n["id"]: n["contentIds"] for n in view["tree"]})
    return {"ok": True, **lpa.state(tracks, not_judged, in_rekordbox), "changedByHand": by_hand, "buildError": error}


def cmd_loop_playlists_decide(req: dict) -> dict:
    """Pin / exclude / clear one track in one loop playlist (PHA's own store; Rekordbox is not touched)."""
    try:
        entry = lpd.decide(req.get("loop"), req.get("contentId"), req.get("action"))
    except lpd.DecisionError as exc:
        text = TXT.review_api.lp_ya_decidido if exc.code in ("ALREADY_DECIDED", "NOTHING_TO_CLEAR") else TXT.review_api.lp_decision_invalida
        raise ApiError(exc.code, text) from exc
    return {"ok": True, "decision": entry}


def cmd_loop_playlists_write(req: dict) -> dict:
    """Writes the folder "Loops" and its playlists, through loop_playlists_write_v1 (backup, one transaction, verified
    before and after the commit). `dryRun: true` only reports what would change (what is added, what is taken out). A real
    write needs confirm:true, Rekordbox closed and `expected` = the lists the person saw: if they are different now, nothing
    is written.

    `frozen`: tracks that are ready to be written and were left unmarked - they stay in the playlists exactly as they are.
    The dry run answers the lists to send back as `expected` and, for the tracks that change and are not in `listed`, how
    they look in Rekordbox today."""
    dry = req.get("dryRun") is True
    expected = req.get("expected")
    ok = isinstance(expected, dict) and all(isinstance(v, list) and all(isinstance(i, str) and i for i in v) for v in expected.values())
    if not ok and not dry:
        raise ApiError("BAD_REQUEST", TXT.review_api.lp_pedido_invalido)
    frozen = {str(i) for i in req.get("frozen") or []}
    if not dry and req.get("confirm") is not True:
        raise ApiError("CONFIRM_REQUIRED", TXT.review_api.lp_falta_confirmacion)
    tracks, _not_judged, in_rekordbox, _error = _loop_playlists_now()
    desired = lpa.desired(tracks, in_rekordbox, frozen=frozen)[1]
    lists = {str(k): v for k, v in desired.items()}
    if ok and lists != expected:
        raise ApiError("PLAYLISTS_CHANGED", TXT.review_api.lp_cambiaron)
    refusals = {"REKORDBOX_OPEN": TXT.review_api.lp_cerra_rekordbox, "REKORDBOX_OPEN_BEFORE_COMMIT": TXT.review_api.lp_cerra_rekordbox,
                "FOLDER_NAME_TAKEN": TXT.review_api.lp_carpeta_ocupada, "FOLDER_GONE": TXT.review_api.lp_carpeta_borrada}
    try:
        report = lpw.write(DB, desired, apply=not dry)
    except lpw.PlaylistEditError as exc:
        raise ApiError(exc.code, refusals.get(exc.code) or TXT.review_api.lp_no_se_pudo + str(exc)) from exc
    if not dry and not report["passed"]:
        raise ApiError("READBACK_MISMATCH", TXT.review_api.lp_verificacion_fallo + "; ".join(report["post_problems"][:5]))
    items = [{"loop": i["loop"], "name": i["name"], "status": i["status"], "added": len(i["added"]), "removed": len(i["removed"]),
              "removedTitles": i["removed_titles"], "addedTitles": i["added_titles"], "renamedFrom": (i.get("rename") or {}).get("from"),
              "addedIds": i["added"], "removedIds": i["removed"]} for i in report["plan"]["items"]]
    others = {}
    if dry and isinstance(req.get("listed"), list):
        listed = {str(i) for i in req["listed"]}
        others = _strips_of(sorted({c for i in items for c in [*i["addedIds"], *i["removedIds"]]} - listed))
    return {"ok": True, "dryRun": dry, "folder": report["plan"]["folder"]["action"], "playlists": items,
            "lists": lists, "others": others, "backup": report.get("backup")}


def cmd_section_marks(req: dict) -> dict:
    """Read-only, for the game «Encastrar fragmentos»: the tracks whose four section transitions are all marked and none
    waits to be marked again, each with its four marks in seconds and what Rekordbox says of it today. Asked again every
    time the game is opened, so a track just marked is there. Reads mate's decisions and Rekordbox, nothing else."""
    import human_decisions_v1 as hd
    marks = {}
    for path in sorted(hd.DEFAULT_STORE_DIR.glob("*.json")):
        content_id = path.name[:-len(".json")]
        if "." in content_id:  # a backup of a decisions file
            continue
        answered = hd.section_decisions(content_id)
        if all(d is not None and d.get("answer") == "marcado" for d in answered.values()) and hd.sections_to_remark(content_id) is None:
            marks[content_id] = [float(answered[tipo]["seconds"]) for tipo in hd.SECCION_TIPOS]
    if not marks:
        return {"ok": True, "tracks": []}
    tracks = []
    db, tables, _pid = _open_db()
    try:
        for content_id, seconds in marks.items():
            row = db.session.query(tables.DjmdContent).filter_by(ID=content_id).one_or_none()
            if row is None or getattr(row, "rb_local_deleted", 0):
                continue
            tracks.append({"contentId": content_id, "marks": seconds, "title": str(row.Title or ""),
                           "artist": str(row.ArtistName or ""), "key": str(row.KeyName or ""),
                           "bpm": float(row.BPM or 0) / 100.0, "path": str(row.FolderPath or "")})
    finally:
        _close(db)
    return {"ok": True, "tracks": tracks}


COMMANDS = {"health": cmd_health, "section-marks": cmd_section_marks, "review-list": cmd_review_list, "preview": cmd_preview,
            "decision": cmd_decision, "fix-grid": cmd_fix_grid, "write": cmd_write,
            "confirm-write-reviewed": cmd_confirm_write_reviewed,
            "write-screen": cmd_write_screen, "rekordbox-open": cmd_rekordbox_open,
            "last-write": cmd_last_write, "undo-write": cmd_undo_write,
            
            "delete-preview-batch": cmd_delete_preview_batch, "delete-batch": cmd_delete_batch, "forget-batch": cmd_forget_batch, "playlist-edit": cmd_playlist_edit, "playlist-create": cmd_playlist_create, "playlist-add": cmd_playlist_add, "playlist-folders": cmd_playlist_folders, "loop-playlists-state": cmd_loop_playlists_state, "loop-playlists-decide": cmd_loop_playlists_decide, "loop-playlists-write": cmd_loop_playlists_write,
            "waveform-3band": cmd_waveform_3band, "playlist-view": cmd_playlist_view, "unanalyzed-tracks": cmd_unanalyzed_tracks,
            "question-list": cmd_question_list,
            "start-over-state": cmd_start_over_state, "start-over": cmd_start_over, "start-over-back": cmd_start_over_back,
            "playlists": cmd_playlists}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        cmd = COMMANDS[argv[0]]
    except (IndexError, KeyError):
        print(json.dumps({"ok": False, "error": "BAD_COMMAND", "message": "Comando desconocido."}))
        return 2
    try:
        raw = sys.stdin.buffer.read().decode("utf-8").strip() if not sys.stdin.isatty() else ""
        with perf.command(argv[0]):
            result = cmd(json.loads(raw) if raw else {})
    except ApiError as exc:
        result = {"ok": False, "error": exc.code, "message": exc.message}
        if argv[0] == "write":  # a refusal always comes before anything is written
            result["unchanged"] = True
    except Exception as exc:  # never leak a traceback to the UI
        result = {"ok": False, "error": "INTERNAL", "message": f"Error interno: {str(exc)[:300]}"}
    print(json.dumps(result, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
