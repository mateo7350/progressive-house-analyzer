"""harm_write_v2: harm_write_v1's write and undo, reading Rekordbox ONCE for the whole batch.

One connection takes Rekordbox's write lock and holds it from the first read to the commit: the check of what was shown,
the planning and the write all see the same database, and nobody else can change it in between. Every row of the database
is read before and after, so "nothing else changed" is checked, and the read from a new connection at the end covers
every row, once for all the tracks.

The planning, the mutation and the in-session check are harm_write_v1's own functions - never a second copy.

The app writes and undoes with it (mate's OK, 2026-12-27). harm_write_v1's own transaction stays until mate has checked
in Rekordbox one track written by this one: in_use() says which of the two review_api runs."""
from __future__ import annotations

import collections
import hashlib
import json
import os
import shutil
import sys
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
import harm_write_v1 as hw  # noqa: E402
import pha_cue_identity_v1 as pci  # noqa: E402
import rekordbox_adapter_v1 as ra  # noqa: E402
import rekordbox_sync as rs  # noqa: E402
from pha_data_paths_v1 import HARM_WRITE_LOCK_PATH  # noqa: E402
from sqlalchemy import text  # noqa: E402

# this file in data/ (with or without .txt) sends every write and undo back to harm_write_v1; PHA_NEW_WRITER=0 too
OLD_WRITER_FLAG = HARM_WRITE_LOCK_PATH.with_name("usar_escritor_anterior")


def in_use() -> bool:
    flagged = any(OLD_WRITER_FLAG.with_name(OLD_WRITER_FLAG.name + end).is_file() for end in ("", ".txt"))
    return not flagged and os.environ.get("PHA_NEW_WRITER") != "0"


class ShownCuesChanged(RuntimeError):
    """What would be written is no longer what the person was shown: nothing is written, the screen shows it again."""

    def __init__(self, content_ids: list[str]):
        super().__init__(f"the cues to write changed since they were shown: {', '.join(content_ids)}")
        self.content_ids = content_ids


def shown_signature(result: dict) -> str:
    """What the write screen showed for one track, as a value: the cues it would delete, the ones it would insert and
    the ones of the person's own that stay. Row ids of new cues are not part of it (they do not exist yet)."""
    plan = result.get("write_plan") or {}
    hot = plan.get("hot") or {}
    doc = [result["status"], sorted(map(list, map(pci.contenido, plan.get("delete") or []))),
           sorted(map(list, map(pci.contenido, plan.get("insert") or []))),
           sorted([h["kind"], h["in_ms"], h.get("color_table_index"), h.get("comment")] for h in hot.get("insert") or []),
           sorted([h["kind"], h["in_ms"]] for h in hot.get("delete") or []),
           len(result.get("kept_unrecognized") or [])]
    return hashlib.sha256(json.dumps(doc, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


# ------------------------------------------------------------------ one read of Rekordbox
def read_everything(db) -> dict[str, tuple[tuple, collections.Counter]]:
    """Every row of every table, as {table: (column names, rows)}: two are equal only if the database holds the same."""
    names = [r[0] for r in db.session.execute(text("select name from sqlite_master where type='table'")).all()]
    out = {}
    for name in names:
        result = db.session.execute(text(f'select * from "{name}"'))
        out[name] = (tuple(result.keys()), collections.Counter(tuple(r) for r in result.all()))
    return out


def unexpected_changes(before: dict, after: dict, audit: list[dict]) -> list[str]:
    """The tables where ``after`` differs from ``before`` in anything this write was not meant to do. A write may only
    delete and add the cue rows it says, rewrite the cue cache of its own tracks and advance the update counter."""
    gone_ids = {str(x) for a in audit for x in a["removed"] | a["hot_removed"]}
    new_ids = {str(h["id"]) for a in audit for h in a["new"] + a["hot_new"]}
    tracks = {str(a["content_id"]) for a in audit}
    problems = []
    for table in sorted(set(before) | set(after)):
        if table not in before or table not in after or before[table][0] != after[table][0]:
            problems.append(table)
            continue
        columns = before[table][0]
        gone = list((before[table][1] - after[table][1]).elements())
        new = list((after[table][1] - before[table][1]).elements())
        if table == "djmdCue":
            column = columns.index("ID")
            ok = (sorted(str(r[column]) for r in gone) == sorted(gone_ids)
                  and sorted(str(r[column]) for r in new) == sorted(new_ids))
        elif not gone and not new:
            continue
        elif table == "contentCue":
            column = columns.index("ContentID")
            written = {str(r[column]) for r in new}
            ok = written <= tracks and {str(r[column]) for r in gone} <= written
        elif table == "agentRegistry":
            column = columns.index("registry_id")
            ok = len(gone) == len(new) == 1 and gone[0][column] == new[0][column] == "localUpdateCount"
        else:
            ok = False
        if not ok:
            problems.append(table)
    return problems


class _Locked:
    """One connection holding Rekordbox's write lock until it is closed."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db = self.tables = None

    def __enter__(self):
        opener, self.tables, _ = rs._db_modules()
        self.db = opener(path=self.db_path, db_dir=self.db_path.parent)
        self.db.playlist_xml = None  # a cue write changes no playlist: no file outside the database is written
        wal = self.db_path.with_name(self.db_path.name + "-wal")
        try:
            for _ in range(3):
                # everything written so far into master.db itself, so that the backup of that one file is complete
                self.db.session.execute(text("PRAGMA wal_checkpoint(TRUNCATE)"))
                self.db.session.commit()
                self.db.session.execute(text("BEGIN IMMEDIATE"))  # from here on nobody else can write
                if not wal.is_file() or wal.stat().st_size == 0:
                    return self
                self.db.session.rollback()
            raise RuntimeError("the database keeps being written by someone else")
        except BaseException:
            rs._release_db(self.db)
            raise

    def __exit__(self, *exc):
        if self.db is not None:
            self.db.session.rollback()  # no-op after a commit
            rs._release_db(self.db)
            self.db = None
        return False

    def adapter(self, content_ids: list[str]) -> ra.RealRekordboxAdapter:
        """The same adapter the planning always uses, filled from THIS connection: it opens no other one."""
        adapter = ra.RealRekordboxAdapter(self.db_path)
        ids = [str(c) for c in content_ids]
        cue = self.tables.DjmdCue
        memory, hot = {i: [] for i in ids}, {i: [] for i in ids}
        for row in (self.db.session.query(cue).filter(cue.ContentID.in_(ids))
                    .order_by(cue.ContentID, cue.InMsec, cue.Kind).all()):
            if row.Kind == 0:
                memory[str(row.ContentID)].append(ra._memory_entry(row))
            else:
                hot[str(row.ContentID)].append(ra._hot_entry(row))
        adapter._cues_prefetched = memory
        adapter._hot_prefetched = {i: sorted(v, key=lambda h: h["kind"]) for i, v in hot.items()}
        prop = self.db.session.query(self.tables.DjmdProperty).first()
        adapter._db_identity_cache = {"path": str(self.db_path.resolve()),
                                      "internal_id": None if prop is None else f"{prop.DBID}:{prop.DeviceID}"}
        return adapter


def _unchanged(db_path: Path, before: dict) -> bool:
    """Checked, never assumed: every row is as it was, read from a new connection."""
    try:
        opener, _, _ = rs._db_modules()
        db = opener(path=db_path, db_dir=db_path.parent)
        try:
            return read_everything(db) == before
        finally:
            rs._release_db(db)
    except Exception:  # could not look: not checked
        return False


def _confirm_on_disk(db_path: Path, intended: dict, audit: list[dict]) -> None:
    """The last look, once for all the tracks, from a new connection: every row of the database is what was about to be
    committed, and every written track is equal to its plan."""
    opener, tables, _ = rs._db_modules()
    db = opener(path=db_path, db_dir=db_path.parent)
    try:
        db.session.execute(text("PRAGMA wal_checkpoint(TRUNCATE)"))
        wal = db_path.with_name(db_path.name + "-wal")
        left = wal.stat().st_size if wal.is_file() else 0
        after = read_everything(db)
        differ = sorted(t for t in set(after) | set(intended) if after.get(t) != intended.get(t))
        if differ or left:
            raise hw.PersistenceUnconfirmed("the database read back from disk is not what was written - tables that "
                                            f"differ: {differ}, wal bytes left: {left}")
        try:
            hw._verify_write(db, tables, audit)
        except hw.WriteVerificationFailed as exc:
            raise hw.PersistenceUnconfirmed(str(exc)) from None
    finally:
        rs._release_db(db)


def _backup_path(db_path: Path, tracks: int) -> Path:
    backup = db_path.with_name(f"master.db.PHA-antes-de-escribir-{datetime.now():%Y%m%d_%H%M%S}-{tracks}temas.bak")
    n = 2
    while backup.exists():  # never overwrite a backup: an undo may still need it
        backup = backup.with_name(f"{backup.stem.split('+')[0]}+{n}.bak")
        n += 1
    return backup


def _apply(lib: _Locked, write_plans: list[dict], adapter, snapshot_dir: Path | None, record_last_write: bool,
           progress) -> str:
    """Backup, write and check, inside the lock ``lib`` holds. All or nothing. Returns the backup's name."""
    db_path, db = lib.db_path, lib.db
    progress("copy")
    before = read_everything(db)
    try:
        before_hash = rs.sha256(db_path)
        backup = _backup_path(db_path, len(write_plans))
        shutil.copy2(db_path, backup)
        if rs.sha256(backup) != before_hash:
            raise RuntimeError("BACKUP_HASH_MISMATCH")
    except BaseException as exc:
        lib.__exit__(None, None, None)
        hw._say_unchanged(exc, _unchanged(db_path, before))
        raise
    for wp in write_plans:  # known before the intent log, so an interrupted write can be recognised
        wp["insert"] = [{**x, "row_uuid": str(uuid.uuid4())} for x in wp["insert"]]
        for h in (wp.get("hot") or {}).get("insert", []):
            h["uuid"] = h.get("uuid") or str(uuid.uuid4())
    identity = adapter.get_db_identity()
    previous_record = hw.load_last_write(snapshot_dir)
    try:
        hw._write_intent_log(write_plans, db_path)
        if record_last_write:  # before the commit: a write cut halfway still has its undo
            hw._save_last_write({"written_at": datetime.now().isoformat(timespec="microseconds"), "backup": backup.name,
                                 "content_ids": [str(wp["content_id"]) for wp in write_plans], "db_identity": identity,
                                 "undone_at": None}, snapshot_dir)
        progress("write")
        audit = hw._apply_and_verify_write(db, lib.tables, write_plans)
        db.registry.autoincrement_local_update_count(set_row_usn=True)
        db.session.flush()
        db.session.expire_all()  # the same check again on what the database holds, not on what the session remembers
        hw._verify_write(db, lib.tables, audit)
        intended = read_everything(db)
        problems = unexpected_changes(before, intended, audit)
        if problems:
            raise hw.WriteVerificationFailed(f"changes this write was not meant to make: {', '.join(problems)} - "
                                             "rolling back")
        if rs.rekordbox_pid():  # Rekordbox or its agent, asked again right before committing
            raise RuntimeError("BLOCKED_REKORDBOX_OPEN")
        db.commit(autoinc=False)
    except BaseException as exc:
        lib.__exit__(None, None, None)
        hw._clear_intent_log()
        if record_last_write:
            hw._save_last_write(previous_record, snapshot_dir)
        hw._say_unchanged(exc, _unchanged(db_path, before))
        raise
    lib.__exit__(None, None, None)
    progress("review")
    try:
        _confirm_on_disk(db_path, intended, audit)
    except BaseException as exc:  # committed: whatever happened, it cannot be said that nothing was written
        hw._say_unchanged(exc, False)
        raise
    for a in audit:
        progress("verified", a["content_id"])
    for wp, a in zip(write_plans, audit):
        hot = wp.get("hot")
        ra.save_write_snapshot(
            wp["content_id"], a["new"], snapshot_dir, identity,
            undo_memory={"backup": backup.name, "deleted": a["deleted"]},
            hot_cues=hot["keep"] + a["hot_new"] if hot else None,
            undo_hot={"backup": backup.name, "inserted": a["hot_new"], "deleted": hot["delete"],
                      "previous_owned": hot["previous_owned"]} if hot and (a["hot_new"] or hot["delete"]) else None)
    hw._clear_intent_log()
    return backup.name


def finish_interrupted_write(db_path: Path | None = None, snapshot_dir: Path | None = None) -> None:
    """A write cut right after committing left its records unsaved, and its tracks would look changed by hand: finishes
    them before anything is judged against them. Cheap when there is nothing pending, and never while a write runs.
    Writes PHA's own records only, never Rekordbox."""
    if not hw.INTENT_LOG_PATH.is_file():
        return
    try:
        hw.acquire_lock()
    except hw.AnotherRunInProgress:
        return  # that write is still going: the intent is its own
    try:
        hw.recover_pending_write_intent(rs.db_path_or_default(db_path), snapshot_dir=snapshot_dir)
    except hw.WriteIntentUnresolvable:
        pass  # the next write stops on it and says so
    finally:
        hw.release_lock()


def write(content_ids: list[str], shown: dict[str, str] | None = None, check=None, store_dir: Path | None = None,
          decisions_dir: Path | None = None, snapshot_dir: Path | None = None, db_path: Path | None = None,
          grid_cache_dir: Path | None = None, progress=hw._no_progress) -> dict:
    """harm_write_v1.real_run() with one read. ``check(db, tables, adapter)``: the caller's own check of what was shown,
    run on the locked database before planning; it raises to stop. ``shown``: {content_id: shown_signature()} of the
    tracks as the write screen drew them - any difference stops the whole batch."""
    db_path = rs.db_path_or_default(db_path)
    if rs.rekordbox_pid():
        raise RuntimeError("BLOCKED_REKORDBOX_OPEN")
    content_ids = [str(c) for c in content_ids]
    hw.acquire_lock()
    try:
        # under the lock: an intent found here belongs to a write that was cut, never to one still running
        hw.recover_pending_write_intent(db_path, snapshot_dir=snapshot_dir)
        with _Locked(db_path) as lib:
            adapter = lib.adapter(content_ids)
            if check:
                check(lib.db, lib.tables, adapter)
            results, write_plans = hw._plan_real_write(content_ids, store_dir, snapshot_dir, adapter, db_path,
                                                       decisions_dir, grid_cache_dir)
            changed = [c for c, s in (shown or {}).items() if c in results and shown_signature(results[c]) != s]
            if changed:
                raise ShownCuesChanged(changed)
            if write_plans:
                _apply(lib, write_plans, adapter, snapshot_dir, True, progress)
        if write_plans:
            import harm_plan_store_v1 as hps
            for wp in write_plans:
                content_id = wp["content_id"]
                results[content_id]["status"] = "WRITTEN"
                stored = hps.load(content_id, store_dir) or {}
                ra.stamp_snapshot_grid(content_id, (stored.get("fingerprints") or {}).get("grid_fingerprint"),
                                       snapshot_dir)
            hw.rotate_write_backups(db_path)
        return results
    finally:
        hw.release_lock()


class _LockedUndo(hw.RealUndoAdapter):
    """harm_write_v1's undo reading the locked connection's cues instead of opening the database per track."""

    def __init__(self, db_path: Path, snapshot_dir: Path | None, adapter):
        super().__init__(db_path, snapshot_dir)
        self._adapter = adapter

    def reversal_plan(self, content_id: str, cues: list[dict], backup: Path) -> dict:
        written = (ra.load_write_snapshot(content_id, self._snapshot_dir) or {}).get("cues")
        write_plan = {"content_id": str(content_id),
                      "delete": pci.cues_de_pha(self._adapter.get_memory_cues(content_id), written),
                      "insert": list(cues)}
        hot = self._hot_reversal(str(content_id), backup, self._adapter)
        if hot:
            write_plan["hot"] = hot
        return write_plan


def undo(db_path: Path, written_at: str, snapshot_dir: Path | None = None, progress=hw._no_progress) -> dict:
    """harm_write_v1.undo_recorded_write() with one read, checked the same way as a write."""
    record = hw.last_write_info(db_path, snapshot_dir)
    if record is None:
        return {"restored": False, "reason": "NOTHING_TO_UNDO"}
    if record["written_at"] != written_at:
        return {"restored": False, "reason": "LAST_WRITE_CHANGED"}
    if rs.rekordbox_pid():
        return {"restored": False, "reason": "BLOCKED_REKORDBOX_OPEN"}
    backup = db_path.parent / record["backup"]
    hw.acquire_lock()
    try:
        hw.recover_pending_write_intent(db_path, snapshot_dir=snapshot_dir)
        with _Locked(db_path) as lib:
            adapter = lib.adapter(record["content_ids"])
            skipped = [c for c in record["content_ids"]
                       if ra.detect_manual_edit(c, adapter, snapshot_dir)["manual_edit"]]
            todo = [c for c in record["content_ids"] if c not in skipped]
            if not todo:
                return {"restored": False, "reason": "ALL_EDITED_BY_HAND", "restored_tracks": [], "skipped": skipped}
            undoer = _LockedUndo(db_path, snapshot_dir, adapter)
            plans = [undoer.reversal_plan(c, undoer.read_backup_pha_cues(backup, c), backup) for c in todo]
            _apply(lib, plans, adapter, snapshot_dir, False, progress)
    finally:
        hw.release_lock()
    hw._save_last_write({**record, "content_ids": skipped or record["content_ids"],
                         "undone_at": None if skipped else datetime.now().isoformat(timespec="seconds")}, snapshot_dir)
    return {"restored": True, "restored_tracks": todo, "skipped": skipped, "restored_from": str(backup)}
