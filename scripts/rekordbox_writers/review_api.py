"""JSON CLI used by the Prepare dev server (frontend/devserver/rekordboxReviewPlugin.ts).

    python review_api.py <status|review-list|preview|decision|write> < request.json > response.json

Everything is read-only against master.db EXCEPT ``write`` (which delegates to harm_write_v1.real_run():
backup with a self-describing name, one all-or-nothing transaction, same-session + post-commit readback,
rest-of-DB untouched proof - see that module's own docstring). Responses are always one JSON object:
{"ok": true, ...} or {"ok": false, "error": CODE, "message": <Spanish>}.

2026-11-10 (safeguards for the first real write ever): cmd_write() always returns a preview first
(confirmRequired) unless ``confirm`` is set; the FIRST real write after this round additionally requires
``literalConfirmation: "escribir"``, ``confirmedRekordboxBackup: true``, and at most one track per call -
see cmd_write()'s own docstring and cmd_confirm_write_reviewed()."""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product"))
import decision_origin_v1 as dor  # noqa: E402 - imports nothing of ours, so it can come first

# 2026-11-10 (safeguards round, point 4): this is one of the two real entry points allowed to touch the
# real data/ directories (the other is review_cli_v1.py) - set BEFORE any import that reads
# pha_data_paths_v1's defaults, so this process never falls back to the no-real-access temp guard.
dor.opt_in_real_data()
os.environ.setdefault("PHA_DECISION_ORIGIN", "pantalla")  # decision_origin_v1: answers given here come from the app

import json
from datetime import datetime

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rekordbox_sync as sync  # noqa: E402
import review_decisions as rd  # noqa: E402
import playlists_readonly as pl  # noqa: E402
import unanalyzed_tracks as ut  # noqa: E402
import delete_track_v1 as dt  # noqa: E402
import forgotten_tracks as ft  # noqa: E402
import track_libraries as tl  # noqa: E402
import quadrature_view as qv  # noqa: E402
from bar_positions import Locator, phase_bar_pulse, phase_sentence  # noqa: E402
from review_flags import compute_flags  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product"))
import code_provenance_v1 as cpv  # noqa: E402
import grid_offset_review_v1 as gor  # noqa: E402
import harm_review_v1 as hrv  # noqa: E402
import harm_plan_store_v1 as hps  # noqa: E402
import harm_write_v1 as hw  # noqa: E402
import review_questions_v1 as rqv  # noqa: E402
import rekordbox_adapter_v1 as radapt  # noqa: E402
import harm_grid_export_v1 as hgx  # noqa: E402
import harm_preview_panel_v1 as hpp  # noqa: E402
import harmonic_comment_v1 as hc  # noqa: E402
import section_hotcues_v1 as shc  # noqa: E402 - also puts the repo root on sys.path
import text_names_v1 as text_names  # noqa: E402
from src.rekordbox_memorycue_colors import state_color  # noqa: E402

# Real 3-band waveform (PWV6/PWV7 from ANLZ .2EX) - reuses the SAME extraction Mix Trainer's own data export
# already uses (never reimplemented here), see cmd_waveform_3band below.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rekordbox_readers"))
import export_rekordbox_waveform_for_trainer_v1 as waveform_export  # noqa: E402

ROOT = sync.ROOT
DB = sync.DB
SOURCES = ("old", "new", "dev")
FIRST_WRITE_REVIEWED_FLAG = ROOT / "data" / ".harm_write_first_review_confirmed.json"

_GRID_OFFSET_INDEX: dict | None = None


def _grid_offset_index() -> dict:
    """data/grid_offset_review_v1.json: precomputed real-audio kick-vs-grid evidence per track (scripts/product/
    grid_offset_review_v1.py), keyed by the SAME decision_key() every plan uses. Cached per process - this file
    only changes when the measurement script is re-run offline, never at request time."""
    global _GRID_OFFSET_INDEX
    if _GRID_OFFSET_INDEX is None:
        path = ROOT / "data" / "grid_offset_review_v1.json"
        _GRID_OFFSET_INDEX = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return _GRID_OFFSET_INDEX


class ApiError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def _pasa_a_bloque_c(route: str) -> dict:
    """2026-11-02 (Paso b): every route the old scheme (H/V/R, M/V/R, the old per-cue 'decision' mechanism,
    cmd_vocal_mark_beat's 'pin') depended on is gone - these routes are explicitly disabled, VISIBLY,
    never silently accepting an action and dropping it. cmd_decision gets rebuilt in Bloque C as a thin
    layer over the same function the terminal command (review_cli_v1.py) already uses to save answers,
    through human_decisions_v1 - never its own decision logic. cmd_vocal_mark_beat is NOT rebuilt: 0 real
    uses ever recorded (data/review_decisions/*.json has zero "pin" actions across the whole library) and
    the user confirmed never using it.

    BLOQUE C RULE (documented now, not implemented yet): every way of recording a human decision - Review
    (this file's cmd_decision), Vocales (cmd_vocal_answer/cmd_vocal_batch_answer, if that screen ever comes
    back), the terminal command (review_cli_v1.py) - must write exclusively through human_decisions_v1, and
    must only ever be OFFERED to the user if that decision type has a real consumer in build_harm_plan(),
    gated by A2's consumption control. Never ask a question whose answer will not be used. This is the
    contract the thin layers above (screen, terminal) share; neither may grow its own decision logic."""
    raise ApiError("PASA_A_BLOQUE_C", f"'{route}' no está disponible todavía - se reconstruye en el "
                   "Bloque C sobre human_decisions_v1, nunca sobre el camino viejo.")


_PLANS_CACHE: tuple[tuple, list[dict]] | None = None  # (inputs signature, plans)


def _stat_entry(path: Path) -> tuple:
    try:
        st = path.stat()
        return str(path), st.st_mtime_ns, st.st_size
    except FileNotFoundError:
        return str(path), None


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
        raise ApiError("NO_DB", "No encuentro la base de datos de Rekordbox.")
    db = Db(path=DB, db_dir=DB.parent)
    db.session.autoflush = False
    return db, tables, pid


def _close(db) -> None:
    """Close the session AND dispose the engine: a leaked pooled connection keeps the WAL from being consolidated."""
    sync._release_db(db)


def _need_closed_for_write(pid):
    if pid():  # rekordbox.exe OR its background Agent (rekordboxAgent.exe)
        raise ApiError("REKORDBOX_OPEN", "Cerrá Rekordbox para escribir (también su Agent, si sigue abierto en segundo plano).")


def _group_tracks(entries: list[dict]) -> list[dict]:
    return [{"key": e["key"], "content_id": e["contentId"], "path": e["path"], "in_rekordbox": e["inRekordbox"]} for e in entries]


def _read_groups(db, tables, pid, tracks: list[dict]):
    """Playlist groups. Reading them is safe with Rekordbox open (only writing needs it closed)."""
    rb = pl.read_rekordbox_playlists(db.session, tables)
    return (*pl.assign_groups(tracks, rb, pl.read_m3u8_playlists(), pl.active_download_playlist(),
                              pl.read_registry_playlist_names()), True)


def _harm_key(content_id, path: str | None) -> str:
    return str(content_id) if content_id else (path or "")


def cmd_review_list(req: dict) -> dict:
    """2026-11-02 (Paso a): HARM-only - every track's status comes from harm_plan_store_v1 (B5 fingerprints)
    via harm_review_v1, never from inspect_track()/decide_track() (old path, deleted in Paso b). A track
    with no vigente HARM plan shows its status (pendiente_de_reanalisis/desactualizado/fallo), never a
    crash and never a guess from an old scheme."""
    sha_before = sync.sha256(DB)
    db, tables, pid = _open_db()
    out = []
    try:
        forgotten = ft.forgotten_keys()
        tracks = hrv.known_tracks(sync, forgotten, _dedupe_by_path, content_id_by_path=hrv.content_ids_by_path(db.session, tables),
                                  names=hrv.names_by_content_id(db.session, tables))
        adapter = radapt.RealRekordboxAdapter(DB)
        adapter.prefetch_memory_cues(t.get("content_id") for t in tracks)  # one query, not one connection per track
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
                e = hrv.track_entry(str(content_id), t.get("track"), t.get("path"), grid, adapter)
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
                     "eligible": False, "eligibilityReason": "Importá y analizá el track en Rekordbox.", "manualEdit": False,
                     "proposedCues": 0, "stale": False, "dbMatchesDecision": None, "stateHash": None,
                     "phrase": None, "vocalChanged": False, "manualCues": 0, "sectionPads": 0, "padNotes": [], "takeableHotCues": 0, "blockedInfo": None,
                     "sectionsState": "sin_marcar", "wouldWrite": None,
                     "decision": {"status": "pending", "phase_offset_beats": 0, "global_shift": {"bars": 0, "beats": 0},
                                 "cue_overrides": {}, "decided_at": None},
                     "summary": {"blockers": [], "reviews": [], "auto_eligible": False, "doubt_score": 0}}
            e["key"] = _harm_key(content_id, t.get("path"))
            e["source"] = t.get("source")
            e["inRekordbox"] = in_rekordbox
            out.append(e)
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
    return {"ok": True, **view, "legend": _colour_legend(),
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


def _resolve(db, tables, key: str, draft: dict | None = None):
    """2026-11-02 (Paso b): HARM-only track lookup via harm_review_v1.known_tracks() - never all_plans()
    (deleted with the old H/V/R/M/V/R reconstruction machinery)."""
    tracks = hrv.known_tracks(sync, ft.forgotten_keys(), _dedupe_by_path, content_id_by_path=hrv.content_ids_by_path(db.session, tables),
                              names=hrv.names_by_content_id(db.session, tables))
    for t in tracks:
        if t.get("content_id") and str(t["content_id"]) == key:
            return t
    for t in tracks:  # new/dev tracks that already live in Rekordbox are addressed by ContentID
        if not t.get("content_id"):
            tr, err = sync._find_track(db.session, tables, t)
            if tr is not None and str(tr.ID) == key:
                return t
    raise ApiError("UNKNOWN_TRACK", "No conozco ese track.")


def cmd_status(req: dict) -> dict:
    key = str(req.get("trackId") or req.get("key") or "")
    db, tables, pid = _open_db()
    try:
        res = {"ok": True, "rekordboxOpen": bool(pid()), "inRekordbox": None, "hasPqtz": None, "contentId": None}
        res["message"] = "Rekordbox está abierto: cerralo para escribir." if res["rekordboxOpen"] else "Rekordbox está cerrado."
        if key:
            plan = _resolve(db, tables, key)
            tr, err = sync._find_track(db.session, tables, plan)
            res["inRekordbox"] = tr is not None
            if tr is None:
                res["message"] = "Importá el track en Rekordbox y esperá a que analice."
            else:
                grid, gerr = sync.load_grid(tr)
                res.update({"contentId": str(tr.ID), "hasPqtz": bool(grid)})
                if not grid:
                    res["message"] = "Rekordbox todavía no analizó este track: esperá a que termine."
        return res
    finally:
        _close(db)


def cmd_preview(req: dict) -> dict:
    """2026-11-02 (Paso a): HARM-only, via harm_review_v1.preview() - the exact same harm_write_v1.dry_run()
    report cmd_write uses, never a parallel simulation. A track with no vigente plan shows
    PENDIENTE_DE_ANALISIS, never a crash."""
    if req.get("keys") is not None:  # batch: only status + eligibility (no cue tables)
        db, tables, pid = _open_db()
        try:
            adapter = radapt.RealRekordboxAdapter(DB)
            rows = []
            for key in [str(k) for k in req["keys"]][:300]:
                t = _resolve(db, tables, key)
                content_id = t.get("content_id")
                grid = None
                if content_id:
                    tr, _err = sync._find_track(db.session, tables, t)
                    grid, _gerr = sync.load_grid(tr) if tr is not None else (None, None)
                e = (hrv.track_entry(str(content_id), t.get("track"), t.get("path"), grid, adapter) if content_id
                     else {"status": hps.PENDIENTE, "eligible": False, "eligibilityReason": "No está en Rekordbox.", "manualEdit": False})
                rows.append({"key": key, "name": t.get("track"), "status": e["status"], "eligible": e["eligible"],
                            "eligibilityReason": e["eligibilityReason"], "manualEdit": e["manualEdit"],
                            # 2026-11-13 (contract fix): BatchPreviewRow.stateHash was never actually sent -
                            # every batch write silently failed its own `!t.stateHash` guard before this.
                            "stateHash": e.get("stateHash"), "dbMatchesDecision": e.get("dbMatchesDecision"),
                            "manualCues": e.get("manualCues") or 0,
                            "sectionPads": e.get("sectionPads") or 0, "padNotes": e.get("padNotes") or [],
                            "takeableHotCues": e.get("takeableHotCues") or 0})
            return {"ok": True, "tracks": rows, "rekordboxOpen": bool(pid())}
        finally:
            _close(db)
    key = str(req.get("key") or "")
    db, tables, pid = _open_db()
    try:
        t = _resolve(db, tables, key)
        content_id = t.get("content_id")
        if not content_id:
            return {"ok": True, "key": key, "name": t.get("track"), "status": hps.PENDIENTE,
                    "eligibilityReason": "Importá el track en Rekordbox y esperá a que analice.",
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
                                 written_cues=(radapt.load_write_snapshot(str(content_id)) or {}).get("cues"),
                                 include_quadratures=bool(req.get("quadratures"))))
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
            raise ApiError("NOT_IN_REKORDBOX", "Este track no está en Rekordbox.")
        doc = hps.load(str(content_id))
        if not doc or not doc.get("plan"):
            raise ApiError("NOT_VIGENTE", "Este track no tiene un plan HARM vigente - no hay cues para editar.")
        tr, _err = sync._find_track(db.session, tables, t)
        grid, _gerr = sync.load_grid(tr) if tr is not None else (None, None)
    finally:
        _close(db)
    if not grid:
        raise ApiError("NO_GRID", "Este track no tiene grilla de Rekordbox: no se puede guardar el borrado.")
    return str(content_id), doc["plan"], grid


def _delete_cue(key: str, seconds: float) -> tuple[str, dict]:
    """"Quitar": records the delete at the cue's POSITION (seconds, grid beat, grid fingerprint, colour) - never its number."""
    content_id, plan, grid = _cue_edit_context(key)
    cue = min(plan["projected_cues"], key=lambda c: abs(float(c["start_seconds"]) - seconds), default=None)
    if cue is None or abs(float(cue["start_seconds"]) - seconds) > 0.5:
        raise ApiError("BAD_REQUEST", "Ese cue ya no está en el plan: volvé a abrir el tema.")
    if cue.get("is_first_section"):
        raise ApiError("FIRST_CUE", "El primer cue del tema no se puede quitar: es el punto de partida.")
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
STATUS_WORDS = {"vigente": "al día", "bloqueado": "bloqueado: falta resolver el compás", "desactualizado": "recalculándose",
                "pendiente_de_reanalisis": "pendiente de análisis", "no_importado_a_rekordbox": "sin importar a Rekordbox", "fallo": "con un error"}


def status_words(status) -> str:
    return STATUS_WORDS.get(str(status), "actualizado")


def _with_recompute(req: dict, content_id: str, response: dict) -> dict:
    if not req.get("recompute"):
        return response
    r = _recompute_after_answer(content_id)
    response["recompute"] = r
    if r["ok"]:
        response["message"] = f"Guardado y recalculado: el tema está {status_words(r['status'])}."
    else:
        response["message"] = f"Guardado, pero no se pudo recalcular el tema ({r['error']}). Probá de nuevo o corré el Bloque D."
    return response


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
            raise ApiError("NOT_BLOCKED", "Este track no tiene una pregunta de compás abierta.")
        if unknown:
            entry = rqv.answer_compas_unknown(content_id)
        else:
            candidates = rqv.candidates_for_blocked(doc["blocked_info"], content_id)
            try:
                entry = rqv.answer_compas_question(content_id, int(bar_residue), candidates)
            except ValueError as exc:
                raise ApiError("BAD_CANDIDATE", str(exc))
        return _with_recompute(req, content_id, {"ok": True, "decisionId": entry["decision_id"], "answer": entry["answer"],
               "message": "Guardado - se recalcula con tu respuesta en la próxima corrida del Bloque D."})
    if kind == "frase":
        content_id = str(req.get("contentId") or "")
        phrase_residue = req.get("phraseResidue")
        unknown = req.get("answer") == "no_se_puede"
        if not content_id or (phrase_residue is None and not unknown):
            raise ApiError("BAD_REQUEST", "Falta contentId o phraseResidue.")
        state = rqv.frase_question_state(content_id)  # a real phrase conflict OR the section marks' odd-mark question
        if state is None:
            raise ApiError("NOT_BLOCKED", "Este track no tiene una pregunta de frase abierta.")
        if unknown:
            entry = rqv.answer_frase_unknown(content_id)
        else:
            candidates = state["candidates"]
            try:
                entry = rqv.answer_frase_question(content_id, int(phrase_residue), candidates)
            except ValueError as exc:
                raise ApiError("BAD_CANDIDATE", str(exc))
        return _with_recompute(req, content_id, {"ok": True, "decisionId": entry["decision_id"], "answer": entry["answer"],
               "message": "Guardado - se recalcula con tu respuesta en la próxima corrida del Bloque D."})
    if kind == "voz":
        content_id = str(req.get("contentId") or "")
        start_seconds, end_seconds, answer = req.get("startSeconds"), req.get("endSeconds"), req.get("answer")
        if not content_id or start_seconds is None or end_seconds is None or answer not in ("si", "no", "no_se_puede"):
            raise ApiError("BAD_REQUEST", "Falta contentId, startSeconds, endSeconds o answer ('si'/'no'/'no_se_puede').")
        try:
            entry = rqv.answer_vocal_question(content_id, float(start_seconds), float(end_seconds), answer)
        except ValueError as exc:
            raise ApiError("BAD_REQUEST", str(exc))
        return _with_recompute(req, content_id, {"ok": True, "decisionId": entry["decision_id"], "answer": entry["answer"],
               "message": "Guardado - se recalcula con tu respuesta en la próxima corrida del Bloque D."})
    if kind == "deshacer":
        # "Deshacer la última respuesta": revokes the person's latest answer on this track (history kept), recalculates, and says
        # what it was so the screen can show that question again.
        content_id = str(req.get("contentId") or "")
        if not content_id:
            raise ApiError("BAD_REQUEST", "Falta contentId.")
        revoked = rqv.hd.revoke_last(content_id)
        if not revoked:
            raise ApiError("NOTHING_TO_UNDO", "No hay ninguna respuesta tuya para deshacer en este tema.")
        out = _with_recompute(req, content_id, {"ok": True, "undone": [{"kind": d["kind"], "tipo": d["tipo"], "answer": d["answer"],
               "seconds": d.get("seconds"), "endSeconds": d.get("end_seconds")} for d in revoked],
               "message": "Deshecho: tu última respuesta se quitó."})
        out["message"] = out["message"].replace("Guardado y recalculado", "Deshecho y recalculado").replace("Guardado, pero", "Deshecho, pero")
        return out
    if kind == "voz_grupo":
        # several adjacent voice stretches answered the same way, recorded one by one and recalculated ONCE
        content_id = str(req.get("contentId") or "")
        spans, answer = req.get("spans"), req.get("answer")
        if not content_id or not isinstance(spans, list) or not spans or answer not in ("si", "no", "no_se_puede"):
            raise ApiError("BAD_REQUEST", "Falta contentId, spans (tramos) o answer ('si'/'no'/'no_se_puede').")
        ids = []
        try:
            for sp in spans:
                e = rqv.answer_vocal_question(content_id, float(sp["startSeconds"]), float(sp["endSeconds"]), answer)
                ids.append(e["decision_id"])
        except (ValueError, TypeError, KeyError) as exc:
            raise ApiError("BAD_REQUEST", str(exc))
        return _with_recompute(req, content_id, {"ok": True, "decisionIds": ids, "answer": answer,
               "message": "Guardado - se recalcula con tu respuesta en la próxima corrida del Bloque D."})
    if kind == "cue_conflict":
        content_id = str(req.get("contentId") or "")
        human_time, answer = req.get("humanTime"), req.get("answer")
        if not content_id or human_time is None or answer not in rqv.hd.CUE_CONFLICT_ANSWERS:
            raise ApiError("BAD_REQUEST", "Falta contentId, humanTime o answer ('mantener_borrado'/'aceptar_nuevo').")
        try:
            entry = rqv.answer_cue_conflict(content_id, float(human_time), answer)
        except ValueError as exc:
            raise ApiError("BAD_REQUEST", str(exc))
        return _with_recompute(req, content_id, {"ok": True, "decisionId": entry["decision_id"], "answer": entry["answer"],
               "message": "Guardado - se recalcula con tu respuesta en la próxima corrida del Bloque D."})
    if kind == "revisar":
        content_id = str(req.get("contentId") or "")
        if not content_id:
            raise ApiError("BAD_REQUEST", "Falta contentId.")
        try:
            entry = rqv.answer_listen(content_id)
        except ValueError as exc:
            raise ApiError("BAD_REQUEST", str(exc))
        return _with_recompute(req, content_id, {"ok": True, "decisionId": entry["decision_id"], "answer": "revisado",
               "message": "Listo: marcado como revisado."})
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
            rqv.hd.revoke(content_id, decision_id, "Devolviste el cue en Review")
        except KeyError:
            raise ApiError("BAD_REQUEST", "Ese borrado ya no está vigente.")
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
            said.append(f"Pasa a ser un hot cue tuyo y PHA no lo vuelve a tocar: {', '.join(taken['released'])}.")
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
        out = _with_recompute(req, content_id, {"ok": True, "decisionIds": ids,
               "message": "Guardado - se recalcula con tu respuesta en la próxima corrida del Bloque D."})
        if had_phrase_question and out.get("recompute", {}).get("ok") and not _phrase_open():
            out["message"] += " La pregunta de frase de este tema se resolvió con tus secciones."
            out["phraseResolvedBySections"] = True
        return out
    if kind == "seccion":
        content_id = str(req.get("contentId") or "")
        tipo, answer = req.get("tipo"), req.get("answer")
        seconds = req.get("seconds")
        if not content_id or tipo not in rqv.hd.SECCION_TIPOS or answer not in rqv.hd.SECCION_ANSWERS:
            raise ApiError("BAD_REQUEST", "Falta contentId, tipo (uno de los 4 límites reales) o answer "
                           "('marcado'/'no_existe').")
        try:
            entry = rqv.answer_section_question(content_id, tipo, answer,
                                                seconds=float(seconds) if seconds is not None else None)
        except ValueError as exc:
            raise ApiError("BAD_REQUEST", str(exc))
        return _with_recompute(req, content_id, {"ok": True, "decisionId": entry["decision_id"], "answer": entry["answer"],
               "message": "Guardado - se recalcula con tu respuesta en la próxima corrida del Bloque D."})
    return _pasa_a_bloque_c("decision")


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
        raise ApiError("NO_GRID", f"No se pudo leer la grilla real de Rekordbox: {export_result['reason']}")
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
    return {"ok": True, "rekordboxOpen": rekordbox_open,
           "warning": ("Si acabás de corregir la grilla en Rekordbox, asegurate de haber guardado el "
                       "cambio - y, para estar seguro, cerrá Rekordbox - antes de usar esta opción: la "
                       "grilla real se lee del archivo de análisis en disco, no de lo que esté abierto "
                       "en pantalla en este momento."),
           "status": entry["status"], "eligible": entry["eligible"],
           "eligibilityReason": entry["eligibilityReason"],
           "message": f"Grilla re-exportada y tema recalculado: el tema está {status_words(entry['status'])}."}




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
        raise ApiError("PLAN_CHANGED", f"El plan de «{t.get('track') or key}» cambió desde la vista previa. "
                       "Volvé a abrir «Corregir cues», revisalo y escribí de nuevo (nada se escribió).")


def _require_fingerprints(keys: list[str], fingerprints: dict) -> None:
    missing = [k for k in keys if not fingerprints.get(k)]
    if missing:
        raise ApiError("FINGERPRINT_REQUIRED", "Falta la huella del plan mostrado: abrí la vista previa del track "
                       "y volvé a intentar (nada se escribió).")


def cmd_write(req: dict) -> dict:
    """Writes EXCLUSIVELY through harm_write_v1.real_run() - only VIGENTE HARM plans (B5 fingerprints). A
    key with no vigente plan is reported PENDIENTE_DE_ANALISIS, never written, never guessed from an old
    scheme.

    Two-phase, per the safeguards round (point 3): without ``confirm``, ALWAYS returns a preview
    (confirmRequired: true) - never writes - built from harm_write_v1.preview_real_write() (the exact same
    planning real_run() itself uses, never a second estimate): how many tracks would actually change, each
    one's delete/insert cue counts, and every skipped track with its reason. With ``confirm: true``, writes
    for real via real_run() - UNTIL cmd_confirm_write_reviewed() has been called at least once (mate has
    watched a real write in actual Rekordbox and confirmed it looks right), this additionally requires
    ``literalConfirmation`` to be exactly "escribir", ``confirmedRekordboxBackup: true`` (an independent
    backup made from Rekordbox's own Library menu - never just PHA's own automatic one, which could share
    whatever bug this very first write might reveal), and refuses more than one track per call."""
    keys = [str(k) for k in req.get("keys") or []]
    if not keys:
        raise ApiError("NOTHING_TO_WRITE", "No hay tracks para escribir.")
    # Quality gate 2026-11-13 (what you SEE is what gets WRITTEN): ``planFingerprints`` = the stateHash of each plan
    # as the preview showed it. Both phases refuse when the plan changed since (a recompute, a new decision, a grid
    # change), and the real write (confirm) refuses outright without them.
    fingerprints = {str(k): v for k, v in (req.get("planFingerprints") or {}).items()}
    db, tables, pid = _open_db()
    try:
        _need_closed_for_write(pid)
        content_ids = []
        adapter = radapt.RealRekordboxAdapter(DB) if fingerprints else None
        for k in keys:
            t = _resolve(db, tables, k)
            if t.get("content_id"):
                content_ids.append(str(t["content_id"]))
                if fingerprints.get(k):
                    _check_plan_fingerprint(db, tables, adapter, k, t, fingerprints[k])
    finally:
        _close(db)
    first_time = not _first_real_write_reviewed()
    if not req.get("confirm"):
        preview = hw.preview_real_write(content_ids)
        would_write = {k: v for k, v in preview.items() if v["status"] == "WOULD_WRITE"}
        skipped = {k: v for k, v in preview.items() if v["status"] != "WOULD_WRITE"}
        # point 5's 3 explicit groups: cues de PHA reemplazados, cues nuevos insertados, cues conservados
        # porque no se reconocen (never deleted, ever - see rekordbox_adapter_v1.classify_live_cues()).
        summary = [{"key": k, "status": v["status"],
                   "deleteCount": len(v["write_plan"]["delete"]) if "write_plan" in v else None,
                   "insertCount": len(v["write_plan"]["insert"]) if "write_plan" in v else None,
                   "keptUnrecognizedCount": len(v["kept_unrecognized"]) if "kept_unrecognized" in v else None,
                   "reasons": v.get("reasons", [])} for k, v in preview.items()]
        return {"ok": True, "confirmRequired": True, "dryRun": True, "results": preview, "summary": summary,
                "wouldWriteCount": len(would_write), "skippedCount": len(skipped),
                "firstRealWriteEver": first_time,
                "backupFolder": str(DB.parent), "backupNamePattern": "master.db.PHA-antes-de-escribir-<fecha>-<N temas>.bak",
                "message": ("Repasá el resumen. Antes de confirmar, hacé un backup de tu biblioteca desde el "
                           "propio Rekordbox (menú Library > Backup Library) - independiente del backup "
                           "automático de PHA." if first_time else
                           "Repasá el resumen antes de confirmar. Nada se escribió todavía.")}
    if first_time:
        if str(req.get("literalConfirmation") or "").strip().lower() != "escribir":
            raise ApiError("LITERAL_CONFIRMATION_REQUIRED",
                           "Para la primera escritura real, escribí literalmente 'escribir' para confirmar.")
        if not req.get("confirmedRekordboxBackup"):
            raise ApiError("REKORDBOX_BACKUP_REQUIRED",
                           "Confirmá que hiciste un backup de tu biblioteca desde el propio Rekordbox "
                           "(Library > Backup Library) antes de escribir - no alcanza con el backup "
                           "automático de PHA para esta primera vez.")
        if len(content_ids) > 1:
            raise ApiError("SINGLE_TRACK_LIMIT",
                           "Hasta confirmar que revisaste el resultado en Rekordbox (cmd_confirm_write_reviewed), "
                           "solo se puede escribir UN tema por corrida.")
    _require_fingerprints(keys, fingerprints)  # the real write only ever runs for plans the user was shown
    results = hw.real_run(content_ids)
    written = {k: v for k, v in results.items() if v["status"] == "WRITTEN"}
    pendientes = {k: v for k, v in results.items() if v["status"] != "WRITTEN"}
    return {"ok": True, "dryRun": False, "results": results, "writtenCount": len(written),
            "pendingCount": len(pendientes),
            "message": (f"Se escribió {len(written)} tema(s) en Rekordbox." if written else
                        "Nada se escribió - ningún tema quedó elegible.")}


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
    """Undoes the last write (harm_write_v1.undo_recorded_write): only PHA's own cues and section hot cues, only on
    the tracks that write touched. Needs ``confirm: true`` and the ``writtenAt`` the person was shown."""
    if req.get("confirm") is not True:
        raise ApiError("CONFIRM_REQUIRED", "Falta la confirmación explícita: no se deshizo nada.")
    db, tables, pid = _open_db()
    try:
        _need_closed_for_write(pid)
    finally:
        _close(db)
    result = hw.undo_recorded_write(DB, str(req.get("writtenAt") or ""))
    if result.get("reason") == "BLOCKED_REKORDBOX_OPEN":
        raise ApiError("REKORDBOX_OPEN", "Cerrá Rekordbox para deshacer.")
    if result.get("reason") == "NOTHING_TO_UNDO":
        raise ApiError("NOTHING_TO_UNDO", "No hay ninguna escritura para deshacer.")
    if result.get("reason") == "LAST_WRITE_CHANGED":
        raise ApiError("PLAN_CHANGED", "Hubo otra escritura desde que viste este botón: revisá y volvé a intentar "
                       "(no se deshizo nada).")
    names = _track_names(result["skipped"])
    left = (f" Sin tocar porque cambiaste sus cues en Rekordbox después de escribir: {', '.join(names.values())}."
            if result["skipped"] else "")
    done = len(result["restored_tracks"])
    return {"ok": True, "restoredCount": done, "skippedCount": len(result["skipped"]),
            "message": (f"Se deshizo la escritura en {done} tema(s)." if done else "No se deshizo nada.") + left}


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
        raise ApiError("RETIRED_KIND", f"'{requested_kind}' ya no existe - el esquema de voz/melodía/ritmo "
                       "(H/V/R) está cerrado. Dudas ahora es compás/frase/voz/conflictos de cues, mezclados "
                       "por tiempo, sin pedir un kind.")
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












def cmd_vocal_audio_info(req: dict) -> dict:
    """2026-11-02 (Paso b): disabled (the old Vocales scheme this resolved clip paths for is gone). Kept ONLY
    because the Node route GET /vocal-audio (rekordboxReviewPlugin.ts) still asks for it - that route feeds the
    cuadratura mini-player in "Editar cuadraturas", which therefore cannot play audio until this is rebuilt on
    the new decisions store. Every other vocal-* command was deleted in the 2026-11-13 quality gate."""
    return _pasa_a_bloque_c("vocal-audio-info")






def _resolve_content_id(db, tables, key: str) -> tuple[dict, str]:
    """(plan, contentId) for ``key`` - raises NOT_IN_REKORDBOX if the track isn't imported (nothing to delete there)."""
    plan = _resolve(db, tables, key)
    tr, err = sync._find_track(db.session, tables, plan)
    if tr is None:
        raise ApiError("NOT_IN_REKORDBOX", "Este track no está en Rekordbox: no hay nada que borrar ahí.")
    return plan, str(tr.ID)


def cmd_delete_preview(req: dict) -> dict:
    """Read-only: everything deleting this track would remove (name, playlists, cues, saved decisions/answers).
    Never mutates master.db, the app's data, or the audio file - see delete_track_v1.preview_delete."""
    key = str(req.get("key") or "")
    if not key:
        raise ApiError("BAD_KEY", "Identificador de track inválido.")
    db, tables, pid = _open_db()
    try:
        _plan, content_id = _resolve_content_id(db, tables, key)
    finally:
        _close(db)
    result = dt.preview_delete(content_id)
    if not result.get("ok"):
        raise ApiError(str(result.get("error", "UNKNOWN_TRACK")), str(result.get("message", "No encuentro ese track.")))
    result["key"] = key
    return result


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
    """Archives the plan the same way "Olvidar" does (forgotten_tracks.py), right after a real delete succeeds -
    without this, the track's ORIGINAL source (old-library/new-library/dev file) still points at it, so it
    reappears on the very next all_plans() call flagged NOT_IN_REKORDBOX, needing a second manual "Olvidar" step
    for something that's already gone. Also forgets any sibling plan sharing the same audio path
    (_forget_siblings_by_path) - see that function's own docstring for why. Best-effort throughout: a failure
    here never un-deletes the track (already committed to Rekordbox and disk) - worst case it leaves one or more
    ghost entries needing a manual "Olvidar" like before this existed."""
    try:
        ft.forget_track(key, plan, decision, vocal_doc)
    except Exception:  # noqa: BLE001 - archiving is a convenience on top of an already-successful delete, never fatal
        pass
    _forget_siblings_by_path(plan.get("path"), key)


def cmd_delete(req: dict) -> dict:
    """The REAL deletion: master.db (verified, all-or-nothing) -> move the audio file to "Eliminados" -> clean up
    PHA's own data -> archive the plan itself (_forget_after_delete) so it doesn't linger as a NOT_IN_REKORDBOX
    ghost needing a second "Olvidar". Requires Rekordbox closed AND an explicit ``confirm: true`` in the request
    body - the frontend gates this behind its own two-step confirmation dialog; this command is never invoked
    automatically."""
    key = str(req.get("key") or "")
    if not key:
        raise ApiError("BAD_KEY", "Identificador de track inválido.")
    if req.get("confirm") is not True:
        raise ApiError("CONFIRM_REQUIRED", "Falta la confirmación explícita: no se borró nada.")
    db, tables, pid = _open_db()
    try:
        if pid():
            raise ApiError("REKORDBOX_OPEN", "Cerrá Rekordbox para borrar (también su Agent, si sigue abierto en segundo plano).")
        plan, content_id = _resolve_content_id(db, tables, key)
    finally:
        _close(db)
    decision, vocal_doc = _load_forget_state(key, plan)
    try:
        result = dt.delete_track(content_id, confirm=True, track_id=plan.get("track_id"))
    except dt.DeleteBlocked as exc:
        raise ApiError(exc.code, str(exc))
    _forget_after_delete(key, plan, decision, vocal_doc)
    _reset_plans_cache()
    result["key"] = key
    return result


def cmd_forget_track(req: dict) -> dict:
    """"Olvidar": removes a track from PHA's own review list - never touches Rekordbox (archives its
    plan/decision/vocal-answers into forgotten_tracks.py's list first, see its module docstring, then
    filters it out of known_tracks()) nor the track's original analysis source. By default refuses a
    track that IS still in Rekordbox - "Eliminar track" (cmd_delete) is the path meant for actually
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
        raise ApiError("BAD_KEY", "Identificador de track inválido.")
    confirm_still_in_rekordbox = bool(req.get("confirmStillInRekordbox"))
    db, tables, pid = _open_db()
    try:
        plan = _resolve(db, tables, key)
        tr, _err = sync._find_track(db.session, tables, plan)
        if tr is not None and not confirm_still_in_rekordbox:
            raise ApiError("STILL_IN_REKORDBOX", "Este track todavía está en Rekordbox: usá «Eliminar track» en vez de «Olvidar», "
                           "o confirmá explícitamente que querés olvidarlo igual sin tocar Rekordbox.")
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
        raise ApiError("NOTHING_SELECTED", "No hay tracks seleccionados.")
    return keys


def cmd_delete_preview_batch(req: dict) -> dict:
    """Read-only: preview_delete() for every given key, one row each - never a partial mutation (see
    cmd_delete_preview). A key not in Rekordbox reports its own NOT_IN_REKORDBOX row instead of raising, so the
    frontend can show the whole batch (splitting it into "Eliminar" vs "Olvidar" candidates) in one dialog."""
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
    """Batch "Eliminar track": the same all-or-nothing-PER-TRACK machinery as cmd_delete (backup, verified
    transaction, readback), run in sequence for every given key - never one all-or-nothing transaction across
    multiple tracks (each track's own audio-file move and DB delete stay independently safe). Requires Rekordbox
    closed AND confirm:true, exactly like the single-track version: the frontend's batch dialog gates this behind
    the same rigor (an acknowledgement checkbox + a typed confirmation bound to the exact count), just without
    retyping every individual title. One track's failure (blocked, or an unexpected integrity abort) is reported as
    its own row and never hides whether the OTHER tracks in the same batch actually succeeded."""
    keys = _batch_keys(req)
    if req.get("confirm") is not True:
        raise ApiError("CONFIRM_REQUIRED", "Falta la confirmación explícita: no se borró nada.")
    db, tables, pid = _open_db()
    try:
        if pid():
            raise ApiError("REKORDBOX_OPEN", "Cerrá Rekordbox para borrar (también su Agent, si sigue abierto en segundo plano).")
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
    """Batch "Olvidar" - runs cmd_forget_track for every given key, one row each. No Rekordbox/confirm requirement
    (matches the single-track version: nothing there to lose). A key still IN Rekordbox reports its own
    STILL_IN_REKORDBOX row instead of raising - the frontend routes those through delete-batch instead."""
    keys = _batch_keys(req)
    rows = []
    for key in keys:
        try:
            rows.append(cmd_forget_track({"key": key}))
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
        raise ApiError("BAD_KEY", "Identificador de track inválido.")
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


# ------------------------------------------------------------------------------------------ user-defined libraries
# Purely organizational (custom name, created/renamed/deleted/assigned freely by the user) - NOT the old/new/dev
# `source` tag used everywhere above, which is a technical pipeline-provenance marker and is never touched here.
# See track_libraries.py's own module docstring. Every track key here is the same decision_key() scheme used
# throughout this file (Rekordbox ContentID, else `pha_<track_id>`). A library assignment survives a track
# migrating from track_id to content_id via the explicit tl.migrate_to_content_id(...) call in cmd_review_list
# below (mirroring rd.migrate_to_content_id); an assignment made before the track was even analyzed survives via
# track_registry_cli.py's own tl.migrate_registry_key(...) call once "Analizar" gives it a track_id. Neither step
# is automatic just because the key *scheme* matches - both migrations are real calls, not a side effect of this
# comment (2026-10-14: this comment used to claim the parity existed when no caller actually did it).
def cmd_library_list(req: dict) -> dict:
    doc = tl.list_libraries()
    return {"ok": True, "libraries": doc["libraries"], "assignments": doc["assignments"]}


def cmd_library_create(req: dict) -> dict:
    try:
        lib = tl.create_library(str(req.get("name") or ""))
    except ValueError as exc:
        raise ApiError("BAD_NAME", str(exc))
    return {"ok": True, "library": lib}


def cmd_library_rename(req: dict) -> dict:
    try:
        lib = tl.rename_library(str(req.get("id") or ""), str(req.get("name") or ""))
    except ValueError as exc:
        raise ApiError("BAD_NAME", str(exc))
    return {"ok": True, "library": lib}


def cmd_library_delete(req: dict) -> dict:
    library_id = str(req.get("id") or "")
    try:
        tl.delete_library(library_id)
    except ValueError as exc:
        raise ApiError("UNKNOWN_LIBRARY", str(exc))
    return {"ok": True, "id": library_id}


def cmd_library_assign(req: dict) -> dict:
    keys = req.get("keys")
    if not isinstance(keys, list) or not keys or not all(isinstance(k, str) for k in keys):
        raise ApiError("BAD_KEY", "Lista de tracks inválida.")
    library_id = req.get("libraryId")
    if library_id is not None and not isinstance(library_id, str):
        raise ApiError("BAD_LIBRARY", "Identificador de librería inválido.")
    try:
        moved = tl.assign(keys, library_id)
    except ValueError as exc:
        raise ApiError("BAD_ASSIGN", str(exc))
    return {"ok": True, "moved": moved, "libraryId": library_id}


def cmd_playlist_folders(req: dict) -> dict:
    """Existing Rekordbox PLAYLIST FOLDERS (DjmdPlaylist with Attribute==1), read-only, for the Settings target-
    playlist picker (2026-10-07, Discover "Fase 1" point 3) - never creates or writes anything. Reading is safe with
    Rekordbox open."""
    db, tables, pid = _open_db()
    try:
        rows = db.session.query(tables.DjmdPlaylist).filter_by(Attribute=1).all()
        folders = sorted(({"id": str(r.ID), "name": r.Name} for r in rows), key=lambda f: f["name"].lower())
    finally:
        _close(db)
    return {"ok": True, "rekordboxOpen": bool(pid()), "available": True, "folders": folders}


def cmd_playlists(req: dict) -> dict:
    """Existing Rekordbox PLAYLISTS (DjmdPlaylist with Attribute==0, i.e. not a folder), read-only, for the
    Settings target-playlist picker (2026-10-07, Discover "Fase 2" point 1) - never creates or writes anything.
    Reading is safe with Rekordbox open."""
    db, tables, pid = _open_db()
    try:
        folders_by_id = {str(r.ID): r.Name for r in db.session.query(tables.DjmdPlaylist).filter_by(Attribute=1).all()}
        rows = db.session.query(tables.DjmdPlaylist).filter_by(Attribute=0).all()
        playlists = sorted(
            ({"id": str(r.ID), "name": r.Name, "folderId": str(r.ParentID) if r.ParentID != "root" else None,
              "folderName": folders_by_id.get(str(r.ParentID))} for r in rows),
            key=lambda p: ((p["folderName"] or "").lower(), p["name"].lower()),
        )
    finally:
        _close(db)
    return {"ok": True, "rekordboxOpen": bool(pid()), "available": True, "playlists": playlists}


COMMANDS = {"vocal-audio-info": cmd_vocal_audio_info,
            "health": cmd_health, "status": cmd_status, "review-list": cmd_review_list, "preview": cmd_preview,
            "decision": cmd_decision, "fix-grid": cmd_fix_grid, "write": cmd_write,
            "confirm-write-reviewed": cmd_confirm_write_reviewed,
            "last-write": cmd_last_write, "undo-write": cmd_undo_write,
            "delete-preview": cmd_delete_preview, "delete": cmd_delete, "forget-track": cmd_forget_track,
            "delete-preview-batch": cmd_delete_preview_batch, "delete-batch": cmd_delete_batch, "forget-batch": cmd_forget_batch,
            "waveform-3band": cmd_waveform_3band, "playlist-view": cmd_playlist_view, "unanalyzed-tracks": cmd_unanalyzed_tracks,
            "question-list": cmd_question_list, "library-list": cmd_library_list, "library-create": cmd_library_create, "library-rename": cmd_library_rename,
            "library-delete": cmd_library_delete, "library-assign": cmd_library_assign, "playlist-folders": cmd_playlist_folders,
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
        result = cmd(json.loads(raw) if raw else {})
    except ApiError as exc:
        result = {"ok": False, "error": exc.code, "message": exc.message}
    except Exception as exc:  # never leak a traceback to the UI
        result = {"ok": False, "error": "INTERNAL", "message": f"Error interno: {str(exc)[:300]}"}
    print(json.dumps(result, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
