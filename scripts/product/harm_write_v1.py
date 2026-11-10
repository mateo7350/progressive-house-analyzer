"""harm_write_v1 (2026-11-02, plan B7; real_run() built 2026-11-10): the write command for HARM plans.

HARD RULE (documented in review_cli_v1.py's own module docstring too): this command only writes plans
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

DjmdContentCue is DELIBERATELY NOT touched by the live write path, even though the old writer's committed
shape does update it: there is no way to confirm from git history (the whole file was introduced in a
single commit - no earlier revision to diff) that THIS exact, ContentCue-touching version is what actually
wrote Tomas Briski for real, as opposed to something added to the file afterward. Kept available as
_update_content_cue_cache_OPTIONAL() - not called by anything - until the first real write is watched in
real Rekordbox and either confirms or rules out that it's needed.

One primitive, ``_apply_and_verify_write()``, does the actual mutation + same-session readback (cues AND
hot/non-PHA cues unchanged); real_run() and RealUndoAdapter.replace_pha_cues() (used by undo_last_write())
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

# Inlined rather than imported from build_harm_plan_v1 (2026-11-02): that module pulls in librosa just to
# define this dict, and no single venv in this repo has both librosa and pyrekordbox - this module needs
# pyrekordbox-side tools at runtime, so it must stay importable without librosa. Keep this literally
# identical to build_harm_plan_v1.HARM_COLOR_INT - a test (test_harm_write_v1.py) asserts that.
HARM_COLOR_INT = {"000": 4, "010": 0, "100": 1, "200": 2, "300": 3, "400": 5, "500": 6, "600": 7}

LOCK_PATH = ROOT / "data" / ".harm_write_lock.json"
LOCK_STALE_SECONDS = 3600  # a lock older than this is assumed to be from a crashed run, not a live one
INTENT_LOG_PATH = ROOT / "data" / ".harm_write_intent.json"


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
    cues = []
    for c in plan["projected_cues"]:
        bits = c["state_bits"]
        ms = round(float(c["start_seconds"]) * 1000.0)
        cues.append({"in_ms": ms, "color": HARM_COLOR_INT[bits], "comment": f"PHA {bits}"})
    return cues


def is_idempotent_noop(plan_cues: list[dict], live_cues: list[dict]) -> bool:
    """Same comparison run_write()/_write_track() already does internally (have == want) - exposed here so
    the dry-run report can say "nothing would change" BEFORE any backup or write attempt, matching B7's
    "corrarlo dos veces seguidas sin cambios no escribe nada" requirement."""
    want = sorted((c["in_ms"], c["color"], c["comment"]) for c in plan_cues)
    have = sorted((c["in_ms"], c["color"], c["comment"]) for c in live_cues)
    return want == have


def acquire_lock() -> dict:
    """Refuses to start a second run while one is already in progress. A lock file older than
    LOCK_STALE_SECONDS is treated as abandoned (a crashed previous run), not a live one - but is reported
    in the result so the caller knows it cleaned up after a crash, never silently."""
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    stale_cleared = False
    if LOCK_PATH.is_file():
        existing = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
        age = time.time() - existing.get("started_at", 0)
        if age < LOCK_STALE_SECONDS:
            raise AnotherRunInProgress(f"another run started {age:.0f}s ago (pid {existing.get('pid')}) - "
                                       "refusing to start a second one")
        stale_cleared = True
    lock = {"pid": os.getpid(), "started_at": time.time()}
    LOCK_PATH.write_text(json.dumps(lock), encoding="utf-8")
    return {"acquired": True, "stale_cleared": stale_cleared}


def release_lock() -> None:
    if LOCK_PATH.is_file():
        LOCK_PATH.unlink()


def latest_backup(db_path: Path) -> Path | None:
    """Finds the most recent backup rekordbox_sync.run_write() itself creates before any real write
    (master.db.pha_sync[_batch]_<timestamp>.bak, right next to master.db) - the file "undo the last write"
    restores from. Never creates or deletes anything itself - read-only discovery."""
    candidates = sorted(db_path.parent.glob("master.db.pha_sync*.bak"))
    return candidates[-1] if candidates else None


def _cache_item(c, now) -> dict:
    """The DjmdContentCue.Cues JSON blob shape, AS SHAPED by the old writer's own ``_cache_item``
    (rekordbox_sync.py, committed at HEAD) - kept here as a documented OPTION, not called by the live write
    path (see _update_content_cue_cache_OPTIONAL below for why)."""
    return {"ID": c.ID, "ContentID": c.ContentID, "ContentUUID": c.ContentUUID, "InMsec": c.InMsec,
            "InFrame": c.InFrame, "InMpegFrame": 0, "InMpegAbs": 0, "OutMsec": -1, "OutFrame": 0,
            "OutMpegFrame": 0, "OutMpegAbs": 0, "Kind": 0, "Color": c.Color, "Comment": c.Comment,
            "UUID": c.UUID, "created_at": now.isoformat(), "updated_at": now.isoformat()}


def _update_content_cue_cache_OPTIONAL(db, tables, track, all_memory, now) -> None:
    """NOT called by the live write path (2026-11-10, after a real review of this round's own work):
    writing DjmdContentCue.Cues/rb_cue_count alongside DjmdCue was added THIS round as new behavior, not
    recovered from a proven mechanism - the committed HEAD version of rekordbox_sync.py's old _write_track
    DOES touch this table (checked directly), but there is no way to confirm from git history (the whole
    file was introduced in one commit, no earlier revision to compare) that this exact, ContentCue-touching
    shape is what actually wrote Tomas Briski for real, versus something added to the file afterward. Absent
    concrete proof, kept out of the write path entirely per instruction - the first real write (a single,
    already-known track, watched in real Rekordbox) is what decides whether this is needed at all. Call
    this by hand afterward if the real write looks wrong in Rekordbox without it."""
    cache = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).one_or_none()
    if cache is None:
        cache = tables.ContentCue(ID=track.UUID, ContentID=track.ID, Cues="[]", rb_cue_count=0,
                                  UUID=str(uuid.uuid4()))
        db.session.add(cache)
    cache.Cues = json.dumps([_cache_item(c, now) for c in all_memory], separators=(",", ":"), ensure_ascii=False)
    cache.rb_cue_count = len(all_memory)


def _live_pha_cues(db, tables, content_id: str) -> list[dict]:
    import rekordbox_sync as rs
    rows = db.session.query(tables.DjmdCue).filter_by(ContentID=str(content_id), Kind=0).all()
    return [{"in_ms": int(c.InMsec), "color": int(c.Color), "comment": c.Comment}
            for c in rows if c.Comment and rs.PHA_RE.fullmatch(c.Comment)]


def build_write_plan(content_id: str, plan: dict, live_cues: list[dict],
                     grid_sorted_seconds: list[float] = ()) -> dict:
    """The dry-run mode's own concrete output (point 3): the EXACT cues to delete (today's live PHA cues)
    and insert (from the plan) for one track - never recomputed by real_run(), which executes this object
    as given. Raises the same way plan_to_cues() does for a blocked/not-a-harm-plan input."""
    insert = plan_to_cues(plan, list(grid_sorted_seconds))
    delete = [c for c in live_cues]
    return {"content_id": str(content_id), "delete": delete, "insert": insert}


def _snapshot_other_cues(db, tables, track) -> list:
    """Hot cues (Kind!=0) and non-PHA memory cues - everything a write must never touch, as a comparable
    snapshot taken BEFORE the mutation."""
    import rekordbox_sync as rs
    rows = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all()
    return sorted((int(c.ID), int(c.Kind), int(c.InMsec), int(c.Color), c.Comment) for c in rows
                 if c.Kind != 0 or not (c.Comment and rs.PHA_RE.fullmatch(c.Comment)))


def _apply_and_verify_write(db, tables, write_plans: list[dict]) -> list[dict]:
    """THE one primitive (point 2): deletes exactly ``delete``, inserts exactly ``insert``, then - in the
    SAME session, before commit - reads back and verifies every inserted cue sits at its planned
    ms/color/comment with the right InFrame, AND that hot cues / non-PHA memory cues are byte-identical to
    before the mutation (this used to only be checked by tests, never at runtime - recovered here from the
    old writer's own ``_readback``, which checked this on every real write). real_run() and
    RealUndoAdapter.replace_pha_cues() both call this; neither re-implements it. Caller owns the
    transaction boundary (begin/commit/rollback), the backup, the lock, and the Rekordbox-closed check -
    none of that belongs inside the mutation itself.

    Does NOT touch DjmdContentCue - see _update_content_cue_cache_OPTIONAL()'s own docstring for why."""
    import rekordbox_sync as rs
    audit = []
    for wp in write_plans:
        content_id = wp["content_id"]
        track = db.session.query(tables.DjmdContent).filter_by(ID=str(content_id)).one()
        other_before = _snapshot_other_cues(db, tables, track)
        live_by_key = {(int(c.InMsec), c.Comment): c
                       for c in db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID, Kind=0).all()}
        for d in wp["delete"]:
            row = live_by_key.pop((int(d["in_ms"]), d["comment"]), None)
            if row is None:
                raise WriteIntentMismatch(f"{content_id}: expected to delete a cue at {d} that is no "
                                          "longer live - something changed since this write plan was built")
            db.session.delete(row)
        for x in wp["insert"]:
            ms = int(x["in_ms"])
            c = tables.DjmdCue(ID=str(db.generate_unused_id(tables.DjmdCue, is_28_bit=False)),
                               UUID=str(uuid.uuid4()), ContentID=track.ID, ContentUUID=track.UUID, InMsec=ms,
                               InFrame=rs.frame_from_ms(ms), InMpegFrame=0, InMpegAbs=0, OutMsec=-1, OutFrame=0,
                               OutMpegFrame=0, OutMpegAbs=0, Kind=0, Color=x["color"], ColorTableIndex=None,
                               ActiveLoop=None, Comment=x["comment"])
            db.session.add(c)
        db.session.flush()
        audit.append({"content_id": str(content_id), "expected_insert": wp["insert"], "other_before": other_before})
    db.session.flush()
    _verify_write(db, tables, audit)
    return audit


def _verify_write(db, tables, audit: list[dict]) -> None:
    import rekordbox_sync as rs
    for a in audit:
        track = db.session.query(tables.DjmdContent).filter_by(ID=a["content_id"]).one()
        live_pha = sorted(([c for c in db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID, Kind=0).all()
                           if c.Comment and rs.PHA_RE.fullmatch(c.Comment)]), key=lambda c: int(c.InMsec))
        exp = sorted(a["expected_insert"], key=lambda x: x["in_ms"])
        cues_ok = len(live_pha) == len(exp) and all(
            int(c.InMsec) == x["in_ms"] and int(c.InFrame) == rs.frame_from_ms(x["in_ms"])
            and int(c.Color) == x["color"] and c.Comment == x["comment"] for c, x in zip(live_pha, exp))
        other_after = _snapshot_other_cues(db, tables, track)
        other_ok = other_after == a["other_before"]
        if not (cues_ok and other_ok):
            raise WriteVerificationFailed(
                f"{a['content_id']}: {'live PHA cues do not match the write plan' if not cues_ok else ''}"
                f"{' and ' if not cues_ok and not other_ok else ''}"
                f"{'hot/non-PHA cues changed unexpectedly' if not other_ok else ''} right after insert - rolling back")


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
        live = [c for c in adapter.get_memory_cues(content_id) if rs.PHA_RE.fullmatch(c["comment"] or "")]
        live_key = sorted((c["in_ms"], c["color"], c["comment"]) for c in live)
        after_key = sorted((x["in_ms"], x["color"], x["comment"]) for x in wp["insert"])
        before_key = sorted((x["in_ms"], x["color"], x["comment"]) for x in wp["delete"])
        if live_key == after_key:
            ra.save_write_snapshot(content_id, wp["insert"], snapshot_dir)
            results.append({"content_id": content_id, "resolution": "COMPLETED_MISSING_SNAPSHOT"})
        elif live_key == before_key:
            results.append({"content_id": content_id, "resolution": "DISCARDED_NEVER_WRITTEN"})
        else:
            raise WriteIntentUnresolvable(
                f"{content_id}: a pending write intent's live cues match neither what it was about to "
                "write nor what was live before it started - real system error, needs a human look")
    _clear_intent_log()
    return {"had_pending_intent": True, "results": results}


def _confirm_persisted(db_path: Path, audit: list[dict]) -> None:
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
            live_pha = sorted(([c for c in db.session.query(tables.DjmdCue)
                               .filter_by(ContentID=a["content_id"], Kind=0).all()
                               if c.Comment and rs.PHA_RE.fullmatch(c.Comment)]), key=lambda c: int(c.InMsec))
            exp = sorted(a["expected_insert"], key=lambda x: x["in_ms"])
            if not (len(live_pha) == len(exp) and all(
                    int(c.InMsec) == x["in_ms"] and int(c.Color) == x["color"] and c.Comment == x["comment"]
                    for c, x in zip(live_pha, exp))):
                mismatches.append(a["content_id"])
    finally:
        rs._release_db(db)
    if mismatches or wal_bytes:
        raise PersistenceUnconfirmed(
            f"commit did not verifiably persist - mismatches={mismatches}, wal_bytes_remaining={wal_bytes}")


def replace_pha_cues_transactional(db_path: Path, write_plans: list[dict],
                                   snapshot_dir: Path | None = None) -> dict:
    """THE shared entry point (point 2): real_run() and RealUndoAdapter.replace_pha_cues() both call this,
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
        before_hash = rs.sha256(db_path)
        shutil.copy2(db_path, backup)
        if rs.sha256(backup) != before_hash:
            raise RuntimeError("BACKUP_HASH_MISMATCH")
        _write_intent_log(write_plans, db_path)
        db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
        try:
            audit = _apply_and_verify_write(db, tables, write_plans)
            db.commit()
        except BaseException:
            db.rollback()
            _clear_intent_log()
            raise
        finally:
            rs._release_db(db)
        _confirm_persisted(db_path, audit)
        import rekordbox_adapter_v1 as ra
        for wp in write_plans:
            ra.save_write_snapshot(wp["content_id"], wp["insert"], snapshot_dir)
        _clear_intent_log()
        return {"written": [a["content_id"] for a in audit], "backup": str(backup), "recovery": recovery}
    finally:
        release_lock()


class RealUndoAdapter:
    """2026-11-02 (point 4), rebuilt 2026-11-10 to go through replace_pha_cues_transactional() - undo and
    real_run() share the exact same mutation+verification primitive, never two parallel implementations.
    Restores ONLY the PHA memory cues (Kind=0, comment matching PHA_RE) of the specific tracks THIS write
    touched, reading their old values from the backup - hot cues and non-PHA memory cues are never read
    from the backup and never touched in the live DB, for ANY track, scoped or not."""

    def __init__(self, live_db_path: Path):
        self._live_db_path = live_db_path

    def pid_open(self) -> bool:
        import rekordbox_sync as rs
        return bool(rs.rekordbox_pid())

    def read_backup_pha_cues(self, backup_path: Path, content_id: str) -> list[dict]:
        import rekordbox_sync as rs
        Rekordbox6Database, tables, _ = rs._db_modules()
        db = Rekordbox6Database(path=backup_path, db_dir=backup_path.parent)
        try:
            return _live_pha_cues(db, tables, content_id)
        finally:
            rs._release_db(db)

    def replace_pha_cues(self, content_id: str, cues: list[dict]) -> None:
        import rekordbox_sync as rs
        Rekordbox6Database, tables, _ = rs._db_modules()
        db = Rekordbox6Database(path=self._live_db_path, db_dir=self._live_db_path.parent)
        try:
            live_pha = _live_pha_cues(db, tables, content_id)
        finally:
            rs._release_db(db)
        write_plan = {"content_id": str(content_id), "delete": live_pha, "insert": list(cues)}
        replace_pha_cues_transactional(self._live_db_path, [write_plan])


def undo_last_write(db_path: Path, content_ids: list[str], confirm: bool = False, adapter=None) -> dict:
    """Restores ONLY the PHA memory cues of ``content_ids`` (the tracks the write being undone actually
    touched) from the most recent run_write() backup - never the whole database, never hot cues, never
    another track. ``confirm`` must be explicitly True - this is the one genuinely irreversible-feeling
    action in this module. ``adapter`` (optional): an object with .pid_open(), .read_backup_pha_cues(),
    .replace_pha_cues() - defaults to RealUndoAdapter when None; tests pass a fake."""
    adapter = adapter or RealUndoAdapter(db_path)
    backup = latest_backup(db_path)
    if backup is None:
        return {"restored": False, "reason": "NO_BACKUP_FOUND"}
    if not confirm:
        return {"restored": False, "reason": "CONFIRM_REQUIRED", "would_restore_from": str(backup),
                "would_restore_tracks": list(content_ids)}
    if adapter.pid_open():
        return {"restored": False, "reason": "BLOCKED_REKORDBOX_OPEN"}
    restored = []
    for content_id in content_ids:
        cues = adapter.read_backup_pha_cues(backup, content_id)
        adapter.replace_pha_cues(content_id, cues)
        restored.append(content_id)
    return {"restored": True, "restored_from": str(backup), "restored_tracks": restored}


def _plan_real_write(content_ids: list[str], store_dir: Path | None, snapshot_dir: Path | None,
                     adapter, db_path: Path) -> tuple[dict, list[dict]]:
    """Shared by preview_real_write() and real_run() (point 2's "no parallel logic" rule applies to the
    PLANNING step too, not just the DB mutation): per track, no vigente plan -> PENDIENTE_DE_ANALISIS; a
    manual edit (detect_manual_edit_with_bootstrap) -> REVIEW_MANUAL_EDIT_DETECTED, frena SOLO ese tema;
    already matching live cues -> NOOP_ALREADY_CURRENT. Returns (results, write_plans) - never writes
    anything itself."""
    import harm_plan_store_v1 as hps
    import rekordbox_adapter_v1 as ra
    import rekordbox_sync as rs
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
            results[content_id] = {"status": "REVIEW_MANUAL_EDIT_DETECTED", "reasons": [
                "Rekordbox cues differ from the last PHA write - a manual edit happened since then. "
                "Never overwritten automatically."]}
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
        live_cues = [c for c in adapter.get_memory_cues(content_id) if rs.PHA_RE.fullmatch(c["comment"] or "")]
        wp = build_write_plan(content_id, plan, live_cues)
        if is_idempotent_noop(wp["insert"], wp["delete"]):
            results[content_id] = {"status": "NOOP_ALREADY_CURRENT", "reasons": []}
            continue
        results[content_id] = {"status": "WOULD_WRITE", "reasons": [], "write_plan": wp}
        write_plans.append(wp)
    return results, write_plans


def preview_real_write(content_ids: list[str], store_dir: Path | None = None,
                       snapshot_dir: Path | None = None, adapter=None, db_path: Path | None = None) -> dict:
    """Read-only: the exact same planning _plan_real_write() does for real_run(), without writing
    anything. cmd_write's pre-confirm summary (point 3) calls this - never a second, hand-rolled estimate
    of what would happen."""
    import rekordbox_adapter_v1 as ra
    import rekordbox_sync as rs
    db_path = rs.db_path_or_default(db_path)
    adapter = adapter or ra.RealRekordboxAdapter(db_path)
    results, _ = _plan_real_write(content_ids, store_dir, snapshot_dir, adapter, db_path)
    return results


def real_run(content_ids: list[str], store_dir: Path | None = None, decisions_dir: Path | None = None,
            snapshot_dir: Path | None = None, adapter=None, db_path: Path | None = None) -> dict:
    """The real write (points 1-5 of the design round, point 4 of the safeguards round). Plans exactly
    like preview_real_write() (never a second calculation), then executes every eligible track's write
    plan exactly as built, in one all-or-nothing transaction (replace_pha_cues_transactional)."""
    import rekordbox_adapter_v1 as ra
    import rekordbox_sync as rs
    db_path = rs.db_path_or_default(db_path)
    adapter = adapter or ra.RealRekordboxAdapter(db_path)
    results, write_plans = _plan_real_write(content_ids, store_dir, snapshot_dir, adapter, db_path)
    if write_plans:
        outcome = replace_pha_cues_transactional(db_path, write_plans, snapshot_dir)
        for content_id in outcome["written"]:
            results[content_id]["status"] = "WRITTEN"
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
