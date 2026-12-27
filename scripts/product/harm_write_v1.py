"""harm_write_v1 (2026-11-02, plan B7; real_run() built 2026-11-10): the write command for HARM plans.

HARD RULE: this command only writes plans
that come from build_harm_plan(). A track with no valid HARM plan is "pendiente de análisis" - left
alone, its current Rekordbox cues untouched, never guessed at or filled in from an older mechanism.

2026-11-10: real_run() is now a real write. The low-level DB mechanics (the DjmdCue delete/insert pair,
the same-session pre-commit readback, and the post-commit persistence confirmation - forced WAL
checkpoint + an independent, fresh-connection re-read, PersistenceUnconfirmed if it doesn't check out) are
recovered from the old pre-HARM writer (rekordbox_sync.py's ``_write_track``/``run_write``/
``confirm_persisted``, committed at HEAD before "Paso b" deleted them from the working tree, never
reinvented from scratch) - this module's own audit of everything else "Paso b" deleted found nothing
else, beyond this writer itself, that was real I/O mechanics rather than now-superseded H/V/R decision
logic.

ContentCue IS now touched by the live write path (2026-11-10, correction round: reversing the earlier
"deliberately not touched" decision above). Reading the old writer's code straight from git history
(commit 2c4b406, before "Paso b" deleted it) rather than guessing from its shape settled the open question:
``_write_track`` rebuilt ``ContentCue.Cues`` (one row per ContentID) as a JSON mirror of every remaining
memory cue (manual + newly-inserted PHA) via its own ``_cache_item``, and set ``rb_cue_count`` to match, on
EVERY real write - this is exactly what ``contentcue_consistent: true`` in every one of the 188 tracks'
real ``write_result.json`` records was verifying (a count/shape sanity check against this same cache row).
A mechanic proven on 188 real writes outweighs the earlier caution about an unprovable addition - restored
via ``_update_content_cue_cache()`` (dropped the "_OPTIONAL" suffix), called from inside
``_apply_and_verify_write()`` itself, and checked by ``_verify_write()`` the same way the old ``_readback``
did (count match, not full content comparison - the old writer never did more than that either).

One primitive, ``_apply_and_verify_write()``, does the actual mutation + same-session readback (cues AND
hot/non-PHA cues unchanged); real_run() and RealUndoAdapter.replace_many() (used by undo_last_write())
both go through ``replace_pha_cues_transactional()`` around it - there is no second, parallel
implementation of "replace this track's PHA cues with this list" anywhere in this module.

Crash recovery (the one genuinely new design point this round): if the process is cut AFTER the write
transaction commits but BEFORE the new snapshot is saved, the next run would otherwise see its own write
as an unexplained manual edit. ``replace_pha_cues_transactional()`` writes an intent-log entry (the exact
write plans) BEFORE committing, and calls ``recover_pending_write_intent()`` at its own start on every
call - if Rekordbox's live cues match what the pending intent was ABOUT to write, the write is confirmed
and only the missing snapshot is completed; if they match what was live BEFORE that write, the write never
reached the DB and the intent is discarded; if neither, this is a genuine, real system error
(``WriteIntentUnresolvable``) and nothing guesses - a human needs to look.

Scope kept from B7 (2026-11-02): the build_harm_plan-only gate, idempotency pre-check, dry-run report, and
the concurrent-run lock (now held for the duration of real_run(), not just advisory)."""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
from pha_data_paths_v1 import HARM_WRITE_LOCK_PATH as LOCK_PATH  # noqa: E402
import pha_cue_identity_v1 as pci  # noqa: E402
import harmonic_comment_v1 as hcm  # noqa: E402
from pha_data_paths_v1 import HARM_WRITE_INTENT_LOG_PATH as INTENT_LOG_PATH  # noqa: E402
from pha_data_paths_v1 import HARM_GRID_CACHE_DIR, SECTION_HOTCUES_FLAG_PATH  # noqa: E402
import section_hotcues_v1 as shc  # noqa: E402
from texts_v1 import TXT  # noqa: E402

# Inlined rather than imported from build_harm_plan_v1 (2026-11-02): that module pulls in librosa just to
# define this dict, and no single venv in this repo has both librosa and pyrekordbox - this module needs
# pyrekordbox-side tools at runtime, so it must stay importable without librosa. Keep this literally
# identical to build_harm_plan_v1.HARM_COLOR_INT - a test (test_harm_write_v1.py) asserts that.
HARM_COLOR_INT = {"000": 4, "010": 0, "100": 1, "200": 2, "300": 3, "400": 5, "500": 6, "600": 7}

LOCK_STALE_SECONDS = 3600  # a lock older than this is assumed to be from a crashed run, not a live one


class NotAHarmPlan(ValueError):
    """Raised when something that isn't build_harm_plan()'s own output is handed to this writer."""


class AnotherRunInProgress(RuntimeError):
    pass


class WriteIntentMismatch(RuntimeError):
    """A write plan's own ``delete`` list named a cue that isn't live anymore - the DB diverged from what
    this plan assumed between it being built and the transaction actually running."""


class WriteVerificationFailed(RuntimeError):
    """The same-session readback right after insert does not match what the write plan said it would
    insert - the whole transaction is rolled back, never partially applied."""


class WriteIntentUnresolvable(RuntimeError):
    """A pending write-intent entry's live Rekordbox cues match neither what the write was about to
    produce nor what was live before it started - a real, unanticipated system state. Never guessed at."""


class PersistenceUnconfirmed(RuntimeError):
    """Recovered from the old writer (rekordbox_sync.py, committed at HEAD): the transaction committed
    inside this process's own session, but a FRESH connection opened right after still does not read back
    the expected cues, or the WAL file isn't empty after a forced checkpoint - the write may not really be
    on disk yet. Distinct from WriteVerificationFailed (same-session, pre-commit) - this is the
    post-commit, independent-read confirmation the old writer always did before reporting success."""


def _require_harm_plan(plan: dict) -> None:
    """The one real gate: a build_harm_plan() output always has these exact keys (see its own docstring) -
    anything else (an old-style {"cues": [...]} plan, a hand-built dict, a stale cached one from a
    different function) is rejected outright, never guessed at."""
    required = {"blocked", "unified_phase", "windows", "projected_cues", "harm_review_flags",
               "harm_compressed", "vocal_meta", "human_vocal_conflicts"}
    if not required.issubset(plan.keys()):
        missing = sorted(required - plan.keys())
        raise NotAHarmPlan(f"not a build_harm_plan() output - missing keys: {missing}")
    up = plan.get("unified_phase") or {}
    if "production_delta" not in up:
        raise NotAHarmPlan("unified_phase.production_delta missing - not a build_harm_plan() output")


def _cues_from_projected(projected_cues: list[dict], rows: list[dict] | None = None) -> list[dict]:
    """projected_cues (build_harm_plan() shape, or cue_plan_adapter_v1's own re-compressed shape - both
    carry "start_seconds"/"state_bits") -> [{"in_ms", "color", "comment"}]. Factored out of plan_to_cues()
    (2026-11-11) so _dynamic_insert_cues()'s re-compressed cues go through the exact same conversion -
    never a second, parallel implementation."""
    cues = []
    notation = hcm.current_notation()
    following = [c["start_seconds"] for c in projected_cues[1:]] + [None]
    for c, next_start in zip(projected_cues, following):
        bits = c["state_bits"]
        ms = round(float(c["start_seconds"]) * 1000.0)
        cues.append({"in_ms": ms, "color": HARM_COLOR_INT[bits],
                     "comment": hcm.comment_for(c, next_start, rows, notation)})
    return cues


def plan_to_cues(plan: dict, grid_sorted_seconds: list[float]) -> list[dict]:
    """build_harm_plan() output -> [{"in_ms", "color", "comment"}] - the same shape
    rekordbox_adapter_v1.get_memory_cues() returns for LIVE cues, so the two compare directly (see
    is_idempotent_noop()). rekordbox_sync.run_write()'s own internal shape uses "pqtz_ms" for the same
    value - a future real_run() wiring this module into that guarded writer renames at that one boundary,
    never anywhere else. Raises NotAHarmPlan via _require_harm_plan() first; raises ValueError if
    plan["blocked"] is True (nothing to write for a blocked plan - the caller must not call this at all in
    that case, this is a defensive double-check)."""
    _require_harm_plan(plan)
    if plan["blocked"]:
        raise ValueError("plan is blocked - nothing to write")
    return _cues_from_projected(plan["projected_cues"], plan.get("rows"))


def is_idempotent_noop(plan_cues: list[dict], live_cues: list[dict]) -> bool:
    """Same comparison run_write()/_write_track() already does internally (have == want) - exposed here so
    the dry-run report can say "nothing would change" BEFORE any backup or write attempt, matching B7's
    "corrarlo dos veces seguidas sin cambios no escribe nada" requirement."""
    want = sorted((c["in_ms"], c["color"], c["comment"]) for c in plan_cues)
    have = sorted((c["in_ms"], c["color"], c["comment"]) for c in live_cues)
    return want == have


def _process_alive(pid) -> bool:
    """False only when that process is certainly gone. (Never os.kill on Windows: signal 0 there is Ctrl+C.)"""
    if not isinstance(pid, int) or pid <= 0:
        return True
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except OSError:
            return True
        return True
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() != 87            # ERROR_INVALID_PARAMETER: there is no such process
    try:
        code = ctypes.c_ulong()
        ok = kernel32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
        return not ok or code.value == 259              # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(handle))


def acquire_lock(lock_path: Path | None = None) -> dict:
    """Refuses to start a second run while one is already in progress. A lock whose process is gone, or older than
    LOCK_STALE_SECONDS, is treated as abandoned (a run cut short: the app or the PC closed), not a live one - but is
    reported in the result so the caller knows it cleaned up after a crash, never silently.

    ``lock_path`` (2026-11-11, Opus checkpoint point 7f): None keeps using LOCK_PATH (the real Rekordbox
    write lock, unchanged) - harm_library_batch_v1.run_batch() reuses this exact function with its own,
    separate HARM_BATCH_LOCK_PATH, never a second hand-rolled copy of this logic."""
    lock_path = lock_path or LOCK_PATH
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    stale_cleared = False
    if lock_path.is_file():
        try:
            existing = json.loads(lock_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):  # just created by another run, not written yet (or cut short while writing)
            existing = {"pid": None, "started_at": 0}
            if time.time() - lock_path.stat().st_mtime < 10:
                raise AnotherRunInProgress("another run is starting - refusing to start a second one")
        age = time.time() - existing.get("started_at", 0)
        if age < LOCK_STALE_SECONDS and _process_alive(existing.get("pid")):
            raise AnotherRunInProgress(f"another run started {age:.0f}s ago (pid {existing.get('pid')}) - "
                                       "refusing to start a second one")
        stale_cleared = True
    lock = {"pid": os.getpid(), "started_at": time.time()}
    if stale_cleared:
        lock_path.unlink(missing_ok=True)
    try:
        with lock_path.open("x", encoding="utf-8") as taken:  # fails if another run took it just now
            taken.write(json.dumps(lock))
    except FileExistsError:
        raise AnotherRunInProgress("another run started a moment ago - refusing to start a second one") from None
    return {"acquired": True, "stale_cleared": stale_cleared}


def release_lock(lock_path: Path | None = None) -> None:
    lock_path = lock_path or LOCK_PATH
    if lock_path.is_file():
        lock_path.unlink()


NEW_WRITER_BACKUP_PATTERN = "master.db.PHA-antes-de-escribir-*.bak"
DEFAULT_BACKUP_KEEP = 20  # 2026-11-11 (Opus checkpoint 2, point 5): a real write every day keeps this
# folder growing forever otherwise - 20 is enough for several days of real undo-able history without
# needing to think about it; mate can pass a different ``keep`` to rotate_write_backups() any time.


def rotate_write_backups(db_path: Path, keep: int = DEFAULT_BACKUP_KEEP) -> dict:
    """Deletes every ``master.db.PHA-antes-de-escribir-*.bak`` (the NEW writer's own backups, see
    ``replace_pha_cues_transactional()``) beyond the ``keep`` most recent, by real mtime - never
    alphabetical order, same lesson latest_backup() already learned. ONLY ever matches that one exact
    pattern - ``master.db.pha_sync*.bak`` (the OLD writer's own backups, the one and only source of
    old_library_history_v1.json) is never even listed here, let alone deleted; there is no code path from
    this function to that pattern at all, by construction, not by a runtime check that could have a gap.
    Returns {"kept": [...], "deleted": [...]} (paths, as strings) - never silent about what went."""
    candidates = sorted(db_path.parent.glob(NEW_WRITER_BACKUP_PATTERN), key=lambda p: p.stat().st_mtime,
                       reverse=True)
    kept, to_delete = candidates[:keep], candidates[keep:]
    for p in to_delete:
        p.unlink()
    return {"kept": [str(p) for p in kept], "deleted": [str(p) for p in to_delete]}


def latest_backup(db_path: Path) -> Path | None:
    """Finds the most recent pre-write backup, from EITHER writer - the file "undo the last write"
    restores from. Never creates or deletes anything itself - read-only discovery.

    2026-11-11 (real bug found right before the first real undo): this used to glob only
    ``master.db.pha_sync*.bak`` (the OLD writer's own naming) and pick the alphabetically-last match -
    missing every backup ``replace_pha_cues_transactional()`` itself creates under the NEW writer's own
    naming (``master.db.PHA-antes-de-escribir-*.bak``), and even within one pattern, alphabetical order is
    not chronological order across prefixes ("pha_sync_2..." sorts before "pha_sync_batch_2..." regardless
    of date). Confirmed empirically: right after a real write of content_id 139291053 (Guy J) today, this
    would have resolved to a backup from 2026-10-28 instead of today's - the restore would have happened
    to be correct for that one track only because nothing else touched it in between, never because the
    mechanism was right. Now globs both patterns and picks the real most-recent one by mtime."""
    candidates = [p for pattern in ("master.db.pha_sync*.bak", "master.db.PHA-antes-de-escribir-*.bak")
                 for p in db_path.parent.glob(pattern)]
    return max(candidates, key=lambda p: p.stat().st_mtime) if candidates else None


def _cache_item(c, now) -> dict:
    """The DjmdContentCue.Cues JSON blob shape, AS SHAPED by the old writer's own ``_cache_item``
    (rekordbox_sync.py, committed at HEAD) - kept here as a documented OPTION, not called by the live write
    path (see _update_content_cue_cache_OPTIONAL below for why)."""
    return {"ID": c.ID, "ContentID": c.ContentID, "ContentUUID": c.ContentUUID, "InMsec": c.InMsec,
            "InFrame": c.InFrame, "InMpegFrame": 0, "InMpegAbs": 0, "OutMsec": -1, "OutFrame": 0,
            "OutMpegFrame": 0, "OutMpegAbs": 0, "Kind": 0, "Color": c.Color, "Comment": c.Comment,
            "UUID": c.UUID, "created_at": now.isoformat(), "updated_at": now.isoformat()}


def _hot_cache_item(c, now) -> dict:
    """The cache shape Rekordbox itself uses for a hot cue (read from a real row set, 2026-12-10): no
    Comment key, ColorTableIndex present. Only used when there is no entry to carry over."""
    return {"ID": c.ID, "ContentID": c.ContentID, "ContentUUID": c.ContentUUID, "InMsec": c.InMsec,
            "InFrame": c.InFrame, "InMpegFrame": c.InMpegFrame or 0, "InMpegAbs": c.InMpegAbs or 0,
            "OutMsec": c.OutMsec, "OutFrame": c.OutFrame or 0, "OutMpegFrame": c.OutMpegFrame or 0,
            "OutMpegAbs": c.OutMpegAbs or 0, "Kind": c.Kind, "Color": c.Color,
            "ColorTableIndex": c.ColorTableIndex, "UUID": c.UUID, "created_at": now.isoformat(),
            "updated_at": now.isoformat()}


def _non_memory_cache_items(cache) -> list:
    """The hot cue entries of a track's cue cache, exactly as stored. An unreadable cache raises (the
    transaction rolls back) instead of being replaced and silently losing them."""
    if cache is None:
        return []
    return [i for i in json.loads(cache.Cues or "[]") if i.get("Kind") != 0]


def _update_content_cue_cache(db, tables, track, all_memory, now, hot_removed=(), hot_added=()) -> None:
    """One ContentCue row per ContentID; its Cues column mirrors the track's cues, hot AND memory. This
    writer replaces only the memory entries: hot cue entries are carried over exactly as stored (2026-12-10:
    rebuilding the blob from memory cues alone dropped them). With no cache row yet, hot cue entries are
    built from their DjmdCue rows."""
    cache = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).one_or_none()
    if cache is None:
        hot = [_hot_cache_item(c, now)
               for c in db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all() if c.Kind != 0]
        cache = tables.ContentCue(ID=track.UUID, ContentID=track.ID, Cues="[]", rb_cue_count=0,
                                  UUID=str(uuid.uuid4()))
        db.session.add(cache)
    else:
        hot = [i for i in _non_memory_cache_items(cache) if str(i.get("ID")) not in hot_removed]
        hot += [_hot_cache_item(c, now) for c in hot_added]
    items = hot + [_cache_item(c, now) for c in all_memory]
    cache.Cues = json.dumps(items, separators=(",", ":"), ensure_ascii=False)
    cache.rb_cue_count = len(items)


def _memory_entry(c) -> dict:
    return {"id": str(c.ID), "uuid": c.UUID, "in_ms": int(c.InMsec), "color": int(c.Color), "comment": c.Comment}


def _live_pha_cues(db, tables, content_id: str, written: list[dict] | None = None) -> list[dict]:
    """PHA's memory cues in this database. ``written`` = the track's write snapshot "cues"."""
    rows = db.session.query(tables.DjmdCue).filter_by(ContentID=str(content_id), Kind=0).all()
    return pci.cues_de_pha([_memory_entry(c) for c in rows], written)


def build_write_plan(content_id: str, plan: dict, live_cues: list[dict],
                     grid_sorted_seconds: list[float] = ()) -> dict:
    """The dry-run mode's own concrete output (point 3): the EXACT cues to delete (today's live PHA cues)
    and insert (from the plan) for one track - never recomputed by real_run(), which executes this object
    as given. Raises the same way plan_to_cues() does for a blocked/not-a-harm-plan input."""
    insert = plan_to_cues(plan, list(grid_sorted_seconds))
    delete = [c for c in live_cues]
    return {"content_id": str(content_id), "delete": delete, "insert": insert}


def _cue_rows(db, tables, track, skip=()) -> list:
    """Every cue row of the track except the ids in ``skip`` (the ones a write removes or adds): what the write must
    never touch, as a comparable snapshot."""
    rows = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all()
    return sorted((int(c.ID), int(c.Kind), int(c.InMsec), int(c.Color), c.Comment or "",
                   -1 if c.ColorTableIndex is None else int(c.ColorTableIndex)) for c in rows
                  if str(c.ID) not in skip)


def _memory_rows_ok(db, tables, content_id, a: dict) -> bool:
    """The rows this write inserted are there exactly as planned, and the ones it deleted are not."""
    import rekordbox_sync as rs
    rows = {str(c.ID): c for c in db.session.query(tables.DjmdCue).filter_by(ContentID=content_id, Kind=0).all()}
    return all(h["id"] in rows and _memory_entry(rows[h["id"]]) == h
               and int(rows[h["id"]].InFrame) == rs.frame_from_ms(h["in_ms"]) for h in a["new"]) \
        and sorted(map(pci.contenido, a["new"])) == sorted(map(pci.contenido, a["expected_insert"])) \
        and not a["removed"] & set(rows)


def section_hotcues_enabled() -> bool:
    """Off until switched on for this data folder: no section hot cue is planned, written or reported before that.
    PHA_SECTION_HOTCUES=1/0 overrides it (tests, sandbox)."""
    forced = os.environ.get("PHA_SECTION_HOTCUES")
    return forced == "1" if forced in ("0", "1") else SECTION_HOTCUES_FLAG_PATH.is_file()


def hot_colors_confirmed() -> bool:
    """PHA_HOT_COLORS_CONFIRMED=1/0 overrides it (tests, sandbox)."""
    forced = os.environ.get("PHA_HOT_COLORS_CONFIRMED")
    return forced == "1" if forced in ("0", "1") else shc.HOT_COLORS_CONFIRMED


def _section_pad_plan(content_id: str, decisions_dir: Path | None = None,
                      grid_cache_dir: Path | None = None, store_dir: Path | None = None) -> dict | None:
    """The plan_pads() result - None when switched off, unanswered, no grid or no harmonic plan (no colour to give)."""
    if not section_hotcues_enabled():
        return None
    import human_decisions_v1 as hd
    import harm_plan_store_v1 as hps
    decisions = hd.section_decisions(str(content_id), decisions_dir)
    answered = any(d is not None for d in decisions.values())
    grid_path = Path(grid_cache_dir or HARM_GRID_CACHE_DIR) / f"{content_id}.json"
    rows = (((hps.load(str(content_id), store_dir) or {}).get("plan")) or {}).get("rows")
    if not answered or not grid_path.is_file() or not rows:
        return None
    pad_plan = shc.plan_pads_on_grid(decisions, json.loads(grid_path.read_text(encoding="utf-8"))["grid"], rows)
    return None if pad_plan["status"] == "sin_grilla" else pad_plan


def take_hot_cue_changes(content_id: str, adapter, snapshot_dir: Path | None = None,
                         decisions_dir: Path | None = None, grid_cache_dir: Path | None = None,
                         store_dir: Path | None = None) -> dict:
    """"Tomar mi cambio como la nueva marca": where mate moved a section hot cue becomes that section's mark, and the
    row is PHA's again as it is now. A change that cannot be a mark - the Intro (it is the start of the track) or a new
    colour / name in the same place - makes the hot cue mate's: PHA stops touching it. Never writes Rekordbox.

    Returns {"marked": [section], "released": [section]}. ValueError (nothing saved) when there is nothing to take or
    the new positions are out of order - which would make the next write remove the section hot cues."""
    import harm_plan_store_v1 as hps
    import human_decisions_v1 as hd
    import rekordbox_adapter_v1 as ra
    content_id = str(content_id)
    snapshot = ra.load_write_snapshot(content_id, snapshot_dir) or {}
    changes = shc.hand_changes(adapter.get_hot_cues(content_id), snapshot.get("hot_cues"))
    if not changes:
        raise ValueError(TXT.harm_write_v1.no_hay_ningun_hot_cue)
    marks = [c for c in changes if c["moved"] and c["pad"] != "A"]
    if marks:
        decisions = dict(hd.section_decisions(content_id, decisions_dir))
        for c in marks:
            tipo = shc.TRANSITIONS[shc.PADS.index(c["pad"]) - 1]
            decisions[tipo] = {"answer": "marcado", "seconds": c["live"]["in_ms"] / 1000.0}
        grid_path = Path(grid_cache_dir or HARM_GRID_CACHE_DIR) / f"{content_id}.json"
        rows = (((hps.load(content_id, store_dir) or {}).get("plan")) or {}).get("rows")
        if not grid_path.is_file() or not rows:
            raise ValueError(TXT.harm_write_v1.falta_la_grilla_o_el)
        grid = json.loads(grid_path.read_text(encoding="utf-8"))["grid"]
        if shc.plan_pads_on_grid(decisions, grid, rows)["status"] != "ok":
            raise ValueError(TXT.harm_write_v1.donde_quedo_ese_hot_cue)
        import review_questions_v1 as rqv
        for c in marks:
            tipo = shc.TRANSITIONS[shc.PADS.index(c["pad"]) - 1]
            rqv.answer_section_question(content_id, tipo, "marcado", seconds=c["live"]["in_ms"] / 1000.0,
                                        grid=grid, decisions_dir=decisions_dir)
    changed = {c["expected"]["kind"] for c in changes}
    owned = [h for h in snapshot["hot_cues"] if h["kind"] not in changed] + [dict(c["live"]) for c in marks]
    ra.save_write_snapshot(content_id, snapshot["cues"], snapshot_dir, snapshot.get("db_identity"), hot_cues=owned,
                           undo_hot=snapshot.get("undo_hot"), undo_memory=snapshot.get("undo_memory"))
    return {"marked": [shc.PAD_SECTION[c["pad"]] for c in marks],
            "released": [shc.PAD_SECTION[c["pad"]] for c in changes if c not in marks]}


def section_pads_signature(content_id: str, decisions_dir: Path | None = None,
                           grid_cache_dir: Path | None = None, store_dir: Path | None = None) -> list:
    """What goes into the shown-plan fingerprint, so a mark changed after the preview refuses the write. Empty for a
    track with no section hot cues, which keeps its fingerprint as it always was."""
    found = _section_pad_plan(content_id, decisions_dir, grid_cache_dir, store_dir)
    return [[v["kind"], v["in_ms"], v["color_table_index"]] for v in found["pads"].values()] if found else []


def plan_track_hot_cues(content_id: str, adapter, snapshot_dir: Path | None = None,
                        decisions_dir: Path | None = None, grid_cache_dir: Path | None = None,
                        store_dir: Path | None = None) -> dict | None:
    """The section hot cues part of one track's write, or None when there is nothing to say about them (switched
    off, no section answer, no grid). Marks out of order: reported, nothing touched."""
    pad_plan = _section_pad_plan(content_id, decisions_dir, grid_cache_dir, store_dir)
    if pad_plan is None:
        return None
    if not hot_colors_confirmed():  # nothing to insert or delete: what is in Rekordbox and its ownership stay as they are
        return {"pads": {}, "insert": [], "delete": [], "keep": [], "previous_owned": [], "conflicts": [
            {"pad": None, "state": "colores", "message": TXT.harm_write_v1.los_hot_cues_de_seccion}]}
    import rekordbox_adapter_v1 as ra
    if pad_plan["status"] == "orden_inconsistente":
        return {"pads": {}, "insert": [], "delete": [], "keep": [], "previous_owned": [], "conflicts": [
            {"pad": None, "state": "orden", "message": TXT.harm_write_v1.las_marcas_de_seccion_de}]}
    snapshot = ra.load_write_snapshot(str(content_id), snapshot_dir) or {}
    owned = snapshot.get("hot_cues") or []
    actions = shc.pad_actions(pad_plan["pads"], adapter.get_hot_cues(str(content_id)), owned)
    return {"pads": pad_plan["pads"], "previous_owned": owned, **actions}


def _hot_changes(hot: dict | None) -> bool:
    return bool(hot and (hot["insert"] or hot["delete"]))


def _apply_hot_cues(db, tables, track, hot: dict) -> tuple[set, list]:
    """Deletes exactly the PHA-owned rows in hot["delete"] and inserts hot["insert"] on pads that are empty.
    Anything not as planned aborts the whole transaction. Returns (deleted ids, new rows)."""
    import rekordbox_sync as rs
    kinds = set(shc.PAD_KIND.values())
    removed = set()
    for d in hot["delete"]:
        row = db.session.query(tables.DjmdCue).filter_by(ID=str(d["id"]), ContentID=track.ID).one_or_none()
        if (row is None or d["kind"] not in kinds or row.UUID != d["uuid"] or int(row.Kind) != d["kind"]
                or int(row.InMsec) != d["in_ms"]):
            raise WriteIntentMismatch(TXT.harm_write_v1.the_hot_cue_to_replace(track.ID, d))
        db.session.delete(row)
        removed.add(str(d["id"]))
    db.session.flush()
    new = []
    for h in hot["insert"]:
        if h["kind"] not in kinds or db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID, Kind=h["kind"]).count():
            raise WriteIntentMismatch(f"{track.ID}: the pad is not free for {h}")
        ms = int(h["in_ms"])
        c = tables.DjmdCue(ID=str(db.generate_unused_id(tables.DjmdCue, is_28_bit=False)),
                           UUID=h.get("uuid") or str(uuid.uuid4()), ContentID=track.ID, ContentUUID=track.UUID,
                           InMsec=ms, InFrame=rs.frame_from_ms(ms), InMpegFrame=0, InMpegAbs=0, OutMsec=-1,
                           OutFrame=0, OutMpegFrame=0, OutMpegAbs=0, Kind=h["kind"], Color=-1,
                           ColorTableIndex=h["color_table_index"], ActiveLoop=None, Comment=h["comment"])
        db.session.add(c)
        db.session.flush()
        new.append(c)
    return removed, new


def _hot_entry(c) -> dict:
    return {"id": str(c.ID), "uuid": c.UUID, "kind": int(c.Kind), "in_ms": int(c.InMsec),
            "color_table_index": None if c.ColorTableIndex is None else int(c.ColorTableIndex),
            "comment": c.Comment or ""}


def _apply_and_verify_write(db, tables, write_plans: list[dict]) -> list[dict]:
    """THE one primitive (point 2): deletes exactly ``delete``, inserts exactly ``insert``, then - in the
    SAME session, before commit - reads back and verifies every inserted cue sits at its planned
    ms/color/comment with the right InFrame, AND that hot cues / non-PHA memory cues are byte-identical to
    before the mutation (this used to only be checked by tests, never at runtime - recovered here from the
    old writer's own ``_readback``, which checked this on every real write). real_run() and
    RealUndoAdapter.replace_many() both call this; neither re-implements it. Caller owns the
    transaction boundary (begin/commit/rollback), the backup, the lock, and the Rekordbox-closed check -
    none of that belongs inside the mutation itself.

    Also rebuilds ContentCue via _update_content_cue_cache() - see module docstring."""
    import rekordbox_sync as rs
    now = datetime.now(timezone.utc)
    audit = []
    for wp in write_plans:
        content_id = wp["content_id"]
        track = db.session.query(tables.DjmdContent).filter_by(ID=str(content_id)).one()
        cache_before = _non_memory_cache_items(
            db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).one_or_none())
        live = {str(c.ID): c for c in db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID, Kind=0).all()}
        doomed = []
        for d in wp["delete"]:
            if d.get("id"):
                row = live.get(str(d["id"]))
                if row is not None and pci.contenido(_memory_entry(row)) != pci.contenido(d):
                    row = None
            else:
                row = next((c for c in live.values()
                            if (int(c.InMsec), c.Comment) == (int(d["in_ms"]), d["comment"])), None)
            if row is None:
                raise WriteIntentMismatch(TXT.harm_write_v1.expected_to_delete_a_cue(content_id, d))
            doomed.append(live.pop(str(row.ID)))
        replaced = {str(c.ID) for c in doomed}
        other_before = _cue_rows(db, tables, track, skip=replaced)
        deleted = [_memory_entry(c) for c in doomed]
        for row in doomed:
            db.session.delete(row)
        manual = list(live.values())
        new = []
        for x in wp["insert"]:
            ms = int(x["in_ms"])
            c = tables.DjmdCue(ID=str(db.generate_unused_id(tables.DjmdCue, is_28_bit=False)),
                               UUID=x.get("row_uuid") or str(uuid.uuid4()), ContentID=track.ID,
                               ContentUUID=track.UUID, InMsec=ms, InFrame=rs.frame_from_ms(ms), InMpegFrame=0, InMpegAbs=0, OutMsec=-1, OutFrame=0,
                               OutMpegFrame=0, OutMpegAbs=0, Kind=0, Color=x["color"], ColorTableIndex=None,
                               ActiveLoop=None, Comment=x["comment"])
            db.session.add(c)
            new.append(c)
        db.session.flush()
        removed, new_hot = _apply_hot_cues(db, tables, track, wp["hot"]) if wp.get("hot") else (set(), [])
        other_before = [t for t in other_before if str(t[0]) not in removed]
        cache_before = [i for i in cache_before if str(i.get("ID")) not in removed]
        _update_content_cue_cache(db, tables, track, [*manual, *new], now, hot_removed=removed, hot_added=new_hot)
        audit.append({"content_id": str(content_id), "expected_insert": wp["insert"], "other_before": other_before,
                      "new": [_memory_entry(c) for c in new], "deleted": deleted, "removed": replaced,
                      "hot_cache_before": cache_before, "hot_new": [_hot_entry(c) for c in new_hot],
                      "hot_removed": removed})
    db.session.flush()
    _verify_write(db, tables, audit)
    return audit


def _hot_rows_ok(db, tables, content_id, a: dict) -> bool:
    rows = {str(c.ID): _hot_entry(c) for c in db.session.query(tables.DjmdCue)
            .filter(tables.DjmdCue.ContentID == content_id, tables.DjmdCue.Kind != 0).all()}
    return all(rows.get(h["id"]) == h for h in a["hot_new"]) and not a["hot_removed"] & set(rows)


def _verify_write(db, tables, audit: list[dict]) -> None:
    for a in audit:
        track = db.session.query(tables.DjmdContent).filter_by(ID=a["content_id"]).one()
        cues_ok = _memory_rows_ok(db, tables, track.ID, a)
        new_ids = {h["id"] for h in a["hot_new"]}
        other_after = _cue_rows(db, tables, track, skip=new_ids | {h["id"] for h in a["new"]})
        hot_ok = _hot_rows_ok(db, tables, track.ID, a)
        other_ok = other_after == a["other_before"]
        all_memory = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID, Kind=0).all()
        cache = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).one_or_none()
        contentcue_ok = False
        if cache is not None:
            items = json.loads(cache.Cues or "[]")
            hot = [i for i in items if i.get("Kind") != 0]
            # every stored hot cue entry survives as it was (a cache created by this write may add them)
            contentcue_ok = (int(cache.rb_cue_count) == len(items)
                             and len(items) - len(hot) == len(all_memory)
                             and all(i in hot for i in a["hot_cache_before"])
                             and new_ids <= {str(i.get("ID")) for i in hot}
                             and not a["hot_removed"] & {str(i.get("ID")) for i in hot})
        if not (cues_ok and hot_ok and other_ok and contentcue_ok):
            problems = ", ".join(p for p, ok in (
                ("live PHA cues do not match the write plan", cues_ok),
                ("section hot cues do not match the write plan", hot_ok),
                ("cues this write must not touch changed unexpectedly", other_ok),
                ("ContentCue cache is out of sync", contentcue_ok)) if not ok)
            raise WriteVerificationFailed(f"{a['content_id']}: {problems} right after insert - rolling back")


def _write_intent_log(write_plans: list[dict], db_path: Path) -> None:
    INTENT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    INTENT_LOG_PATH.write_text(json.dumps({"db_path": str(db_path), "write_plans": write_plans,
                                           "written_at": datetime.now().isoformat()}, ensure_ascii=False),
                               encoding="utf-8")


def _read_intent_log() -> dict | None:
    if not INTENT_LOG_PATH.is_file():
        return None
    return json.loads(INTENT_LOG_PATH.read_text(encoding="utf-8"))


def _clear_intent_log() -> None:
    if INTENT_LOG_PATH.is_file():
        INTENT_LOG_PATH.unlink()


def recover_pending_write_intent(db_path: Path | None = None, adapter=None,
                                 snapshot_dir: Path | None = None) -> dict:
    """Point 5: called at the start of every replace_pha_cues_transactional() - resolves an intent left
    behind by a process that was cut after commit but before its snapshot was saved. Never guesses: live
    matching "after" completes the snapshot, live matching "before" discards the intent (never written),
    anything else is a real, unanticipated system error."""
    intent = _read_intent_log()
    if intent is None:
        return {"had_pending_intent": False}
    import rekordbox_adapter_v1 as ra
    import rekordbox_sync as rs
    resolved_db_path = rs.db_path_or_default(db_path if db_path is not None else intent.get("db_path"))
    adapter = adapter or ra.RealRekordboxAdapter(resolved_db_path)
    results = []
    for wp in intent["write_plans"]:
        content_id = wp["content_id"]
        every = adapter.get_memory_cues(content_id)
        planned_rows = {x["row_uuid"] for x in wp["insert"] if x.get("row_uuid")}
        doomed = {str(d["id"]) for d in wp["delete"] if d.get("id")}
        by_row = bool(planned_rows or doomed)  # rows named before the commit: recognised whatever their text says
        if by_row:
            written = [c for c in every if c.get("uuid") in planned_rows]
            previous = [c for c in every if str(c.get("id")) in doomed]
        else:
            written = previous = [c for c in every if pci.es_cue_de_pha(c["comment"])]
        after_ok = (sorted(map(pci.contenido, written)) == sorted(map(pci.contenido, wp["insert"]))
                    and not (by_row and previous))
        before_ok = (sorted(map(pci.contenido, previous)) == sorted(map(pci.contenido, wp["delete"]))
                     and not (by_row and written))
        hot = wp.get("hot")
        hot_after = hot_before = True
        owned = None
        if hot:
            live_hot = adapter.get_hot_cues(content_id)
            live_ids = {c["id"] for c in live_hot}
            planned = {h["uuid"] for h in hot["insert"]}
            inserted = [c for c in live_hot if c["uuid"] in planned]
            still = [d for d in hot["delete"] if d["id"] in live_ids]
            hot_after = len(inserted) == len(planned) and not still
            hot_before = not inserted and len(still) == len(hot["delete"])
            owned = hot["keep"] + inserted
        if after_ok and hot_after:
            db_identity = adapter.get_db_identity() if hasattr(adapter, "get_db_identity") else None
            ra.save_write_snapshot(content_id, written if by_row else wp["insert"], snapshot_dir, db_identity,
                                   hot_cues=owned)
            results.append({"content_id": content_id, "resolution": "COMPLETED_MISSING_SNAPSHOT"})
        elif before_ok and hot_before:
            results.append({"content_id": content_id, "resolution": "DISCARDED_NEVER_WRITTEN"})
        else:
            raise WriteIntentUnresolvable(
                f"{content_id}: a pending write intent's live cues match neither what it was about to "
                "write nor what was live before it started - real system error, needs a human look")
    _clear_intent_log()
    return {"had_pending_intent": True, "results": results}


def _say_unchanged(exc: BaseException, unchanged: bool) -> None:
    """Marks a failure with what was CHECKED: True = the database holds what it held before the write, False =
    something may have been written. The exception stays the one it was."""
    exc.pha_unchanged = unchanged


def _no_progress(phase: str, content_id: str | None = None) -> None:
    pass


def _confirm_persisted(db_path: Path, audit: list[dict], progress=_no_progress) -> None:
    """Recovered I/O mechanics (point 1 of this round's audit): the old writer never trusted its own
    in-session commit - it forced the SQLite WAL to checkpoint into master.db itself, then re-read from a
    FRESH connection to prove the write is really on disk, not just visible to the session that wrote it.
    The old code did this from a brand-new OS PROCESS specifically to defeat any ORM-level caching; a
    fresh engine/session in this same process already defeats that (SQLAlchemy never shares identity-map
    state across separate engines), so that part is simplified - the actual safety property (independent
    read-back + forced checkpoint) is unchanged."""
    import rekordbox_sync as rs
    Rekordbox6Database, tables, _ = rs._db_modules()
    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    try:
        sql = __import__("sqlalchemy").text
        db.session.execute(sql("PRAGMA wal_checkpoint(TRUNCATE)"))
        wal = db_path.with_name(db_path.name + "-wal")
        wal_bytes = wal.stat().st_size if wal.is_file() else 0
        mismatches = []
        for a in audit:
            if not _memory_rows_ok(db, tables, a["content_id"], a) or not _hot_rows_ok(db, tables, a["content_id"], a):
                mismatches.append(a["content_id"])
            elif not wal_bytes:  # on disk and read back from a fresh connection
                progress("verified", a["content_id"])
    finally:
        rs._release_db(db)
    if mismatches or wal_bytes:
        raise PersistenceUnconfirmed(
            f"commit did not verifiably persist - mismatches={mismatches}, wal_bytes_remaining={wal_bytes}")


LAST_WRITE_FILE = "_last_write.json"  # beside the write snapshots; content ids are numbers, so no clash


def _last_write_path(snapshot_dir: Path | None) -> Path:
    import rekordbox_adapter_v1 as ra
    return Path(snapshot_dir or ra.SNAPSHOT_DIR) / LAST_WRITE_FILE


def load_last_write(snapshot_dir: Path | None = None) -> dict | None:
    path = _last_write_path(snapshot_dir)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _save_last_write(doc: dict | None, snapshot_dir: Path | None) -> None:
    path = _last_write_path(snapshot_dir)
    if doc is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _cue_fingerprint(db_path: Path, content_ids: list[str]) -> list:
    """Every cue row and cue cache of these tracks, as a comparable value (read-only)."""
    import rekordbox_sync as rs
    Rekordbox6Database, tables, _ = rs._db_modules()
    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    try:
        out = []
        for content_id in content_ids:
            track = db.session.query(tables.DjmdContent).filter_by(ID=str(content_id)).one()
            cache = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).one_or_none()
            out.append((str(content_id), _cue_rows(db, tables, track), None if cache is None else cache.Cues))
        return out
    finally:
        rs._release_db(db)


def _nothing_written(db_path: Path, before_hash: str, content_ids: list[str], before: list) -> bool:
    """Checked, never assumed: the same file, or at least the same cues on every track the write was going to touch."""
    import rekordbox_sync as rs
    try:
        return rs.sha256(db_path) == before_hash or _cue_fingerprint(db_path, content_ids) == before
    except Exception:  # could not look: not checked
        return False


def replace_pha_cues_transactional(db_path: Path, write_plans: list[dict],
                                   snapshot_dir: Path | None = None, record_last_write: bool = False,
                                   progress=_no_progress) -> dict:
    """THE shared entry point (point 2): real_run() and RealUndoAdapter.replace_many() both call this,
    never a parallel implementation. Recovers any pending intent first (point 5), refuses while Rekordbox
    is open or another run holds the lock, backs up the live DB (hash-verified), writes the intent log,
    mutates + same-session-verifies via _apply_and_verify_write() (all-or-nothing - any failure rolls back
    the WHOLE transaction), commits, saves one new snapshot per written track, then clears the intent."""
    import rekordbox_sync as rs
    db_path = rs.db_path_or_default(db_path)
    recovery = recover_pending_write_intent(db_path, snapshot_dir=snapshot_dir)
    Rekordbox6Database, tables, get_rekordbox_pid = rs._db_modules()
    if get_rekordbox_pid():
        raise RuntimeError("BLOCKED_REKORDBOX_OPEN")
    acquire_lock()
    try:
        # Point 3 (safeguards round): a recognizable, self-describing name - never just a timestamp -
        # shown to the user before they confirm, so it's findable without reading code afterward.
        backup = db_path.with_name(
            f"master.db.PHA-antes-de-escribir-{datetime.now():%Y%m%d_%H%M%S}-{len(write_plans)}temas.bak")
        n = 2
        while backup.exists():  # never overwrite a backup: an undo may still need it
            backup = backup.with_name(f"{backup.stem.split('+')[0]}+{n}.bak")
            n += 1
        progress("copy")
        before_hash = rs.sha256(db_path)
        touched = [str(wp["content_id"]) for wp in write_plans]
        before_cues = _cue_fingerprint(db_path, touched)
        try:
            shutil.copy2(db_path, backup)
            if rs.sha256(backup) != before_hash:
                raise RuntimeError("BACKUP_HASH_MISMATCH")
        except BaseException as exc:
            _say_unchanged(exc, _nothing_written(db_path, before_hash, touched, before_cues))
            raise
        for wp in write_plans:  # known before the intent log, so an interrupted write can be recognised
            wp["insert"] = [{**x, "row_uuid": str(uuid.uuid4())} for x in wp["insert"]]
            for h in (wp.get("hot") or {}).get("insert", []):
                h["uuid"] = h.get("uuid") or str(uuid.uuid4())
        _write_intent_log(write_plans, db_path)
        previous_record = load_last_write(snapshot_dir)
        if record_last_write:  # before the commit: a write cut halfway still has its undo
            import rekordbox_adapter_v1 as ra
            _save_last_write({"written_at": datetime.now().isoformat(timespec="microseconds"), "backup": backup.name,
                              "content_ids": [str(wp["content_id"]) for wp in write_plans],
                              "db_identity": ra.RealRekordboxAdapter(db_path).get_db_identity(),
                              "undone_at": None}, snapshot_dir)
        progress("write")
        db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
        failed: BaseException | None = None
        try:
            audit = _apply_and_verify_write(db, tables, write_plans)
            db.commit()
        except BaseException as exc:
            failed = exc
            db.rollback()
            _clear_intent_log()
            if record_last_write:
                _save_last_write(previous_record, snapshot_dir)
        finally:
            rs._release_db(db)
        if failed is not None:
            _say_unchanged(failed, _nothing_written(db_path, before_hash, touched, before_cues))
            raise failed
        progress("review")
        try:
            _confirm_persisted(db_path, audit, progress)
        except BaseException as exc:  # committed: whatever happened, it cannot be said that nothing was written
            _say_unchanged(exc, False)
            raise
        import rekordbox_adapter_v1 as ra
        db_identity = ra.RealRekordboxAdapter(db_path).get_db_identity()
        for wp, a in zip(write_plans, audit):
            hot = wp.get("hot")
            ra.save_write_snapshot(
                wp["content_id"], a["new"], snapshot_dir, db_identity,
                undo_memory={"backup": backup.name, "deleted": a["deleted"]},
                hot_cues=hot["keep"] + a["hot_new"] if hot else None,
                undo_hot={"backup": backup.name, "inserted": a["hot_new"], "deleted": hot["delete"],
                          "previous_owned": hot["previous_owned"]} if hot and (a["hot_new"] or hot["delete"]) else None)
        _clear_intent_log()
        return {"written": [a["content_id"] for a in audit], "backup": str(backup), "recovery": recovery}
    finally:
        release_lock()


class RealUndoAdapter:
    """2026-11-02 (point 4), rebuilt 2026-11-10 to go through replace_pha_cues_transactional() - undo and
    real_run() share the exact same mutation+verification primitive, never two parallel implementations.
    Restores ONLY the PHA memory cues of the specific tracks THIS write touched, reading their old values from
    what that write recorded it replaced (older writes: from the backup) - hot cues and non-PHA memory cues are never read
    from the backup and never touched in the live DB, for ANY track, scoped or not."""

    def __init__(self, live_db_path: Path, snapshot_dir: Path | None = None):
        self._live_db_path = live_db_path
        self._snapshot_dir = snapshot_dir

    def pid_open(self) -> bool:
        import rekordbox_sync as rs
        return bool(rs.rekordbox_pid())

    def read_backup_pha_cues(self, backup_path: Path, content_id: str) -> list[dict]:
        import rekordbox_adapter_v1 as ra
        import rekordbox_sync as rs
        undo = (ra.load_write_snapshot(content_id, self._snapshot_dir) or {}).get("undo_memory")
        if undo and undo["backup"] == backup_path.name:
            return undo["deleted"]
        Rekordbox6Database, tables, _ = rs._db_modules()
        db = Rekordbox6Database(path=backup_path, db_dir=backup_path.parent)
        try:
            return _live_pha_cues(db, tables, content_id)
        finally:
            rs._release_db(db)

    def replace_many(self, backup: Path, cues_by_content: dict[str, list[dict]]) -> None:
        """Every track in ONE transaction: one new backup, all or nothing."""
        replace_pha_cues_transactional(
            self._live_db_path, [self.reversal_plan(cid, cues, backup) for cid, cues in cues_by_content.items()],
            self._snapshot_dir)

    def reversal_plan(self, content_id: str, cues: list[dict], backup: Path) -> dict:
        import rekordbox_adapter_v1 as ra
        import rekordbox_sync as rs
        Rekordbox6Database, tables, _ = rs._db_modules()
        db = Rekordbox6Database(path=self._live_db_path, db_dir=self._live_db_path.parent)
        try:
            written = (ra.load_write_snapshot(content_id, self._snapshot_dir) or {}).get("cues")
            live_pha = _live_pha_cues(db, tables, content_id, written)
        finally:
            rs._release_db(db)
        write_plan = {"content_id": str(content_id), "delete": live_pha, "insert": list(cues)}
        hot = self._hot_reversal(str(content_id), backup)
        if hot:
            write_plan["hot"] = hot
        return write_plan

    def _hot_reversal(self, content_id: str, backup: Path, live_adapter=None) -> dict | None:
        """The section hot cue part of undoing the latest write: only if that write touched them (its snapshot
        names the same backup). A hot cue mate changed since stays; a pad mate filled since is not overwritten."""
        import rekordbox_adapter_v1 as ra
        undo = (ra.load_write_snapshot(content_id, self._snapshot_dir) or {}).get("undo_hot")
        if not undo or undo["backup"] != backup.name:
            return None
        live = (live_adapter or ra.RealRekordboxAdapter(self._live_db_path)).get_hot_cues(content_id)
        delete = [c for c in live if c in undo["inserted"]]
        taken = {c["kind"] for c in live if c not in delete}
        replaced = {d["id"] for d in undo["deleted"]}
        keep = [p for p in undo["previous_owned"] if p["id"] not in replaced]
        keep += [i for i in undo["inserted"] if i["kind"] in taken and i["kind"] not in {p["kind"] for p in keep}]
        insert = [{k: v for k, v in d.items() if k not in ("id", "uuid")}
                  for d in undo["deleted"] if d["kind"] not in taken]
        return {"insert": insert, "delete": delete, "keep": keep, "previous_owned": []}


def undo_last_write(db_path: Path, content_ids: list[str], confirm: bool = False, adapter=None,
                    snapshot_dir: Path | None = None) -> dict:
    """Restores ONLY what PHA wrote on ``content_ids`` (the tracks the write being undone actually
    touched): their PHA memory cues from the most recent backup, and the section hot cues that write added
    or replaced - never the whole database, never a hot cue of mate's, never another track. ``confirm`` must be explicitly True - this is the one genuinely irreversible-feeling
    action in this module. ``adapter`` (optional): an object with .pid_open(), .read_backup_pha_cues(),
    .replace_many() - defaults to RealUndoAdapter when None; tests pass a fake. ``snapshot_dir``
    (2026-11-10, real bug found while building the first-write candidate list): only used when
    constructing the default RealUndoAdapter - without it, every undo call wrote its post-undo snapshot
    to the REAL default snapshot directory regardless of what db_path pointed at, which polluted real
    production snapshots from a test run against a copy. Pass it explicitly in any test/sandbox context."""
    adapter = adapter or RealUndoAdapter(db_path, snapshot_dir)
    backup = latest_backup(db_path)
    if backup is None:
        return {"restored": False, "reason": "NO_BACKUP_FOUND"}
    if not confirm:
        return {"restored": False, "reason": "CONFIRM_REQUIRED", "would_restore_from": str(backup),
                "would_restore_tracks": list(content_ids)}
    if adapter.pid_open():
        return {"restored": False, "reason": "BLOCKED_REKORDBOX_OPEN"}
    adapter.replace_many(backup, {cid: adapter.read_backup_pha_cues(backup, cid) for cid in content_ids})
    return {"restored": True, "restored_from": str(backup), "restored_tracks": list(content_ids)}


def last_write_info(db_path: Path, snapshot_dir: Path | None = None) -> dict | None:
    """The write the "Deshacer la última escritura" button would undo, or None: nothing written yet, already undone,
    its backup is gone, or it belongs to another library."""
    import rekordbox_adapter_v1 as ra
    record = load_last_write(snapshot_dir)
    if not record or record.get("undone_at") or not (db_path.parent / record["backup"]).is_file():
        return None
    identity = ra.RealRekordboxAdapter(db_path).get_db_identity()
    if record.get("db_identity") is not None and identity is not None and record["db_identity"] != identity:
        return None
    return record


def undo_recorded_write(db_path: Path, written_at: str, snapshot_dir: Path | None = None) -> dict:
    """Undoes the recorded last write, from ITS OWN backup (never "the newest file"), in one transaction.
    ``written_at`` must be the one the person was shown. A track whose PHA cues or hot cues were changed by hand
    since that write is left alone (the same rule a write follows) and stays recorded as still to be undone."""
    import rekordbox_adapter_v1 as ra
    record = last_write_info(db_path, snapshot_dir)
    if record is None:
        return {"restored": False, "reason": "NOTHING_TO_UNDO"}
    if record["written_at"] != written_at:
        return {"restored": False, "reason": "LAST_WRITE_CHANGED"}
    undoer = RealUndoAdapter(db_path, snapshot_dir)
    if undoer.pid_open():
        return {"restored": False, "reason": "BLOCKED_REKORDBOX_OPEN"}
    recover_pending_write_intent(db_path, snapshot_dir=snapshot_dir)
    live = ra.RealRekordboxAdapter(db_path)
    backup = db_path.parent / record["backup"]
    skipped = [cid for cid in record["content_ids"]
               if ra.detect_manual_edit(cid, live, snapshot_dir)["manual_edit"]]
    todo = [cid for cid in record["content_ids"] if cid not in skipped]
    if not todo:
        return {"restored": False, "reason": "ALL_EDITED_BY_HAND", "restored_tracks": [], "skipped": skipped}
    undoer.replace_many(backup, {cid: undoer.read_backup_pha_cues(backup, cid) for cid in todo})
    _save_last_write({**record, "content_ids": skipped or record["content_ids"],
                      "undone_at": None if skipped else datetime.now().isoformat(timespec="seconds")}, snapshot_dir)
    return {"restored": True, "restored_tracks": todo, "skipped": skipped, "restored_from": str(backup)}


MAX_REKORDBOX_MEMORY_CUES = 10


def _dynamic_insert_cues(plan: dict, reserved_for_user: int) -> tuple[list[dict] | None, str | None]:
    """2026-11-11 (K dinámico): re-runs cue_plan_adapter_v1.compress_harm_quadratures() against
    plan["rows"] (persisted by build_harm_plan() since this round) with the cap reduced by however many
    Rekordbox slots the user's own kept_unrecognized cues already occupy for this track - never a fixed
    10. No audio is re-analyzed; "rows" is the real per-quadrature sequence build_harm_plan() already
    computed. Returns (insert_cues, None) on success, or (None, reason_code) when it still doesn't fit:
    "irresoluble_por_voz" when the plan's OWN cue_plan_status (computed with the FULL cap, reserving
    nothing) was already "irresoluble" - no number of free slots would have helped, this is a real
    voice-density problem; "sin_lugar_por_cues_conservados" when it WOULD have fit with the full cap but
    not once slots are reserved for the user's own kept cues; "no_rows_recompute_pending" when this plan
    predates this round (no "rows" persisted yet) - recomputing it (same audio, cached features) would add
    it."""
    rows = plan.get("rows")
    if not rows:
        return None, "no_rows_recompute_pending"
    cap = MAX_REKORDBOX_MEMORY_CUES - reserved_for_user
    if cap <= 0:
        return None, "sin_lugar_por_cues_conservados"
    import cue_plan_adapter_v1 as cpa
    result = cpa.compress_harm_quadratures(rows, cap=cap)
    if result["status"] == "irresoluble":
        reason = ("irresoluble_por_voz" if plan.get("cue_plan_status") == "irresoluble"
                  else "sin_lugar_por_cues_conservados")
        return None, reason
    return _cues_from_projected(result["cues"], rows), None


def _plan_real_write(content_ids: list[str], store_dir: Path | None, snapshot_dir: Path | None,
                     adapter, db_path: Path, decisions_dir: Path | None = None,
                     grid_cache_dir: Path | None = None) -> tuple[dict, list[dict]]:
    """Shared by preview_real_write() and real_run() (point 2's "no parallel logic" rule applies to the
    PLANNING step too, not just the DB mutation): per track, no vigente plan -> PENDIENTE_DE_ANALISIS; a
    real manual edit (detect_manual_edit_with_bootstrap, now per-cue - see rekordbox_adapter_v1.
    classify_live_cues()) -> REVIEW_MANUAL_EDIT_DETECTED, frena SOLO ese tema; already matching live cues
    -> NOOP_ALREADY_CURRENT; kept-unrecognized + new cues over Rekordbox's real 10-cue limit ->
    REVIEW_TOO_MANY_CUES, a real Review question, never a manual-edit alarm. Returns (results,
    write_plans) - never writes anything itself. Every WOULD_WRITE result carries the 3 groups point 5
    asks for: write_plan["delete"] (PHA cues replaced), write_plan["insert"] (new cues), and
    "kept_unrecognized" (untouched, unrecognized cues - never deleted, ever)."""
    import harm_plan_store_v1 as hps
    import rekordbox_adapter_v1 as ra
    results: dict[str, dict] = {}
    write_plans = []
    for content_id in content_ids:
        st = hps.load(content_id, store_dir)
        if st is None or st.get("plan") is None:
            results[content_id] = {"status": "PENDIENTE_DE_ANALISIS", "reasons": ["sin plan HARM vigente"]}
            continue
        plan = st["plan"]
        manual_edit = ra.detect_manual_edit_with_bootstrap(content_id, adapter, directory=snapshot_dir)
        if manual_edit["manual_edit"]:
            reason_code = manual_edit.get("reason")
            reason = {
                "snapshot_db_mismatch": "The saved snapshot belongs to a different master.db than the one "
                                        "being checked now.",
                "manual_edit_on_bootstrap": "A PHA-tagged cue doesn't match anything the old writer's own "
                                            "record says it put there - looks like the user moved/recolored "
                                            "it by hand.",
                "hot_cue_edited": " ".join(manual_edit.get("hot_edits") or []),
            }.get(reason_code, "Rekordbox cues differ from the last PHA write - a manual edit happened since then.")
            results[content_id] = {"status": "REVIEW_MANUAL_EDIT_DETECTED", "reasons": [
                reason + " Never overwritten automatically."]}
            continue
        try:
            _require_harm_plan(plan)
        except NotAHarmPlan as exc:
            results[content_id] = {"status": "PENDIENTE_DE_ANALISIS", "reasons": [str(exc)]}
            continue
        if plan["blocked"]:
            results[content_id] = {"status": "PENDIENTE_DE_ANALISIS",
                                   "reasons": ["plan blocked (unified_phase bar_status insuficiente/conflicto)"]}
            continue
        grid_problem = grid_not_writable(content_id, st, decisions_dir)
        if grid_problem:
            results[content_id] = {"status": grid_problem[0], "reasons": [grid_problem[1]]}
            continue
        classified = ra.classify_live_cues(content_id, adapter, directory=snapshot_dir)
        wp = build_write_plan(content_id, plan, classified["recognized"])
        kept = classified["kept_unrecognized"]
        if len(kept) + len(wp["insert"]) > MAX_REKORDBOX_MEMORY_CUES:
            recompressed, reason_code = _dynamic_insert_cues(plan, len(kept))
            if recompressed is not None:
                wp = {"content_id": wp["content_id"], "delete": wp["delete"], "insert": recompressed}
            else:
                detail = plan.get("cue_plan_detail")
                voice_suggestion = ""
                if reason_code == "irresoluble_por_voz" and detail:
                    import cue_plan_v1 as cpv
                    voice_suggestion = " " + cpv.message(detail)
                reason_text = {
                    "irresoluble_por_voz": (
                        TXT.harm_write_v1.este_tema_necesita_mas_de(MAX_REKORDBOX_MEMORY_CUES) + voice_suggestion),
                    "sin_lugar_por_cues_conservados": (
                        TXT.harm_write_v1.el_usuario_ya_conserva_cue(len(kept), MAX_REKORDBOX_MEMORY_CUES)),
                    "no_rows_recompute_pending": (
                        TXT.harm_write_v1.este_plan_se_calculo_antes),
                }[reason_code]
                results[content_id] = {"status": "REVIEW_TOO_MANY_CUES", "kept_unrecognized": kept,
                                       "reason_code": reason_code, "reasons": [reason_text]}
                continue
        hot = plan_track_hot_cues(content_id, adapter, snapshot_dir, decisions_dir, grid_cache_dir, store_dir)
        notes = [c["message"] for c in hot["conflicts"]] if hot else []
        if is_idempotent_noop(wp["insert"], wp["delete"]) and not _hot_changes(hot):
            results[content_id] = {"status": "NOOP_ALREADY_CURRENT", "reasons": notes, "kept_unrecognized": kept}
            continue
        if _hot_changes(hot):
            wp["hot"] = {k: hot[k] for k in ("insert", "delete", "keep", "previous_owned")}
        results[content_id] = {"status": "WOULD_WRITE", "reasons": notes, "write_plan": wp, "kept_unrecognized": kept}
        write_plans.append(wp)
    return results, write_plans


def grid_not_writable(content_id: str, stored: dict, decisions_dir: Path | None = None) -> tuple[str, str] | None:
    """(status, reason) while the grid of a stored plan does not allow writing on it: never measured against the kicks, or
    measured as shifted and not "left as it is" by the person. The writer asks this itself, whatever the screen showed."""
    import grid_offset_words_v1 as gow
    import human_decisions_v1 as hd
    review = (stored.get("plan") or {}).get("grid_offset_review")
    if review is None:
        return "PENDIENTE_DE_ANALISIS", TXT.harm_write_v1.la_grilla_sin_revisar
    fingerprint = (stored.get("fingerprints") or {}).get("grid_fingerprint")
    if gow.message(review) and not hd.grid_left_as_is(str(content_id), fingerprint, decisions_dir):
        return "REVIEW_GRID_OFFSET", TXT.harm_write_v1.la_grilla_esta_corrida
    return None


def preview_real_write(content_ids: list[str], store_dir: Path | None = None,
                       snapshot_dir: Path | None = None, adapter=None, db_path: Path | None = None,
                       decisions_dir: Path | None = None, grid_cache_dir: Path | None = None) -> dict:
    """Read-only: the exact same planning _plan_real_write() does for real_run(), without writing
    anything. cmd_write's pre-confirm summary (point 3) calls this - never a second, hand-rolled estimate
    of what would happen."""
    import rekordbox_adapter_v1 as ra
    import rekordbox_sync as rs
    db_path = rs.db_path_or_default(db_path)
    adapter = adapter or ra.RealRekordboxAdapter(db_path)
    results, _ = _plan_real_write(content_ids, store_dir, snapshot_dir, adapter, db_path, decisions_dir,
                                  grid_cache_dir)
    return results


def real_run(content_ids: list[str], store_dir: Path | None = None, decisions_dir: Path | None = None,
            snapshot_dir: Path | None = None, adapter=None, db_path: Path | None = None,
            grid_cache_dir: Path | None = None, progress=_no_progress) -> dict:
    """The real write (points 1-5 of the design round, point 4 of the safeguards round). Plans exactly
    like preview_real_write() (never a second calculation), then executes every eligible track's write
    plan exactly as built, in one all-or-nothing transaction (replace_pha_cues_transactional)."""
    import rekordbox_adapter_v1 as ra
    import rekordbox_sync as rs
    db_path = rs.db_path_or_default(db_path)
    adapter = adapter or ra.RealRekordboxAdapter(db_path)
    results, write_plans = _plan_real_write(content_ids, store_dir, snapshot_dir, adapter, db_path,
                                            decisions_dir, grid_cache_dir)
    if write_plans:
        outcome = replace_pha_cues_transactional(db_path, write_plans, snapshot_dir, record_last_write=True,
                                                 progress=progress)
        import harm_plan_store_v1 as hps
        for content_id in outcome["written"]:
            results[content_id]["status"] = "WRITTEN"
            ra.stamp_snapshot_grid(content_id, ((hps.load(content_id, store_dir) or {}).get("fingerprints") or {}).get("grid_fingerprint"), snapshot_dir)
        rotate_write_backups(db_path)
    return results


def dry_run(content_id: str, plan: dict, live_cues: list[dict], grid_sorted_seconds: list[float],
           manual_edit: dict | None = None) -> dict:
    """Test mode (the default, and - this round - the ONLY mode this module actually exercises): validates
    the plan is a real build_harm_plan() output, reports blocked/noop/would-write, never touches
    anything.

    ``manual_edit`` (plan B6, optional): the result of rekordbox_adapter_v1.detect_manual_edit() for this
    track - when it says a manual edit happened, this never proposes a write, no matter what the plan
    says. The caller computes it (this module never imports the adapter itself, same dependency-injection
    pattern the rest of this session's modules use)."""
    report = {"content_id": content_id, "status": None, "would_write": [], "reasons": []}
    if manual_edit and manual_edit.get("manual_edit"):
        report["status"] = "REVIEW_MANUAL_EDIT_DETECTED"
        report["reasons"].append("Rekordbox cues differ from the last PHA write - a manual edit happened "
                                 "since then. Never overwritten automatically.")
        return report
    try:
        _require_harm_plan(plan)
    except NotAHarmPlan as exc:
        report["status"] = "PENDIENTE_DE_ANALISIS"
        report["reasons"].append(str(exc))
        return report
    if plan["blocked"]:
        report["status"] = "PENDIENTE_DE_ANALISIS"
        report["reasons"].append("plan blocked (unified_phase bar_status insuficiente/conflicto)")
        return report
    plan_cues = plan_to_cues(plan, grid_sorted_seconds)
    if is_idempotent_noop(plan_cues, live_cues):
        report["status"] = "NOOP_ALREADY_CURRENT"
        return report
    report["status"] = "WOULD_WRITE"
    report["would_write"] = plan_cues
    return report
