"""One-off (2026-12-27, mate's OK for this change only): renames ONE loop playlist PHA made to the name the app uses today
(«Morado» -> «Violeta»). Nothing else: same playlist ID, same tracks.

Protocol of every write to master.db: dry run by default; ``--apply`` needs Rekordbox and its Agent closed; backup of
master.db + masterPlaylists6.xml with a verified hash; one transaction; every other row checked before the commit and again
in a fresh session; integrity check; RESTORE.txt with the two commands that put the backup back.

    .venv-rekordbox-audit/Scripts/python.exe scripts/dev/rename_loop_playlist_v1.py --state-dir data/loop_playlists [--apply]
"""
from __future__ import annotations

import argparse
import datetime
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "product"), str(ROOT / "scripts" / "rekordbox_writers")]

import loop_playlists_v1 as lp  # noqa: E402
import loop_playlists_write_v1 as lw  # noqa: E402
import playlist_edit_v1 as ple  # noqa: E402
import rekordbox_sync as sync  # noqa: E402

# the columns a rename is allowed to move on the renamed row (Rekordbox's own change counters included)
MAY_CHANGE = {"Name", "updated_at", "rb_local_usn"}


def _row(session, tables, playlist_id: str) -> dict:
    snap = ple._rows(session, tables.DjmdPlaylist)
    return dict(snap[playlist_id])


def _others(session, tables, playlist_id: str) -> dict:
    """Every guarded row, the renamed playlist's own row aside (its songs ARE compared: they must not move)."""
    snap = ple.snapshot_others(session, tables, None)
    snap["DjmdPlaylist"].pop(playlist_id)
    return snap


def rename(db_path: Path, state_dir: Path, loop: int = 4, *, apply: bool = False, out_root: Path | None = None) -> dict:
    Database, tables, rekordbox_pid = sync._db_modules()
    state = lw.load_state(state_dir)
    pid = state.get("playlists", {}).get(str(loop))
    if not pid:
        raise ple.PlaylistEditError("NOT_PHA_PLAYLIST", str(loop))
    old, new = lw._written_name(state, loop), lp.loop_label(loop)
    if old == new:
        raise ple.PlaylistEditError("ALREADY_NAMED", new)
    db = ple._open(Database, db_path)
    try:
        row = db.session.query(tables.DjmdPlaylist).filter_by(ID=str(pid)).one_or_none()
        if row is None or getattr(row, "rb_local_deleted", 0) or int(row.Attribute) != 0:
            raise ple.PlaylistEditError("PLAYLIST_NOT_FOUND", str(pid))
        if row.Name != old:
            raise ple.PlaylistEditError("NAME_CHANGED_BY_HAND", f"expected {old!r}, Rekordbox has {row.Name!r}")
        if db.session.query(tables.DjmdPlaylist).filter_by(ParentID=str(row.ParentID), Name=new).count():
            raise ple.PlaylistEditError("NAME_ALREADY_EXISTS", new)
        tracks = [str(s.ContentID) for s in ple._songs_of(db.session, tables, str(pid))]
    finally:
        sync._release_db(db)
    report = {"mode": "apply" if apply else "dry-run", "db_path": str(db_path), "playlist_id": str(pid), "from": old, "to": new,
              "tracks": tracks}
    if not apply:
        return report
    if rekordbox_pid():
        raise ple.PlaylistEditError("REKORDBOX_OPEN")

    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    restore = []
    xml = db_path.with_name("masterPlaylists6.xml")
    for source in (db_path, xml):
        if source.is_file():
            backup = source.with_name(f"{source.name}.pha_rename_{stamp}.bak")
            before_hash = sync.sha256(source)
            shutil.copy2(source, backup)
            if sync.sha256(backup) != before_hash:
                raise ple.PlaylistEditError("BACKUP_HASH_MISMATCH", "nothing written")
            report.setdefault("backups", {})[str(backup)] = before_hash
            restore.append(f'Copy-Item -LiteralPath "{backup}" -Destination "{source}" -Force')

    db = ple._open(Database, db_path)
    try:
        before, before_row = _others(db.session, tables, str(pid)), _row(db.session, tables, str(pid))
        db.rename_playlist(db.session.query(tables.DjmdPlaylist).filter_by(ID=str(pid)).one(), new)
        db.session.flush()
        problems = ple.diff_snapshots(before, _others(db.session, tables, str(pid)))
        if problems:
            raise ple.PlaylistEditError("PRE_COMMIT_CHECK_FAILED", "; ".join(problems[:10]))
        if rekordbox_pid():
            raise ple.PlaylistEditError("REKORDBOX_OPEN_BEFORE_COMMIT")
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        sync._release_db(db)

    db = ple._open(Database, db_path)
    try:
        after_row = _row(db.session, tables, str(pid))
        problems = ple.diff_snapshots(before, _others(db.session, tables, str(pid)))
        moved = sorted(k for k in before_row if before_row[k] != after_row.get(k))
        if after_row["Name"] != repr(new):
            problems.append(f"name is {after_row['Name']}")
        problems += [f"column {k} changed" for k in moved if k not in MAY_CHANGE]
        if [str(s.ContentID) for s in ple._songs_of(db.session, tables, str(pid))] != tracks:
            problems.append("tracks differ")
        sql = __import__("sqlalchemy").text
        integrity = db.session.execute(sql("PRAGMA integrity_check")).scalar()
        db.session.execute(sql("PRAGMA wal_checkpoint(TRUNCATE)"))
    finally:
        sync._release_db(db)
    passed = not problems and integrity == "ok"
    report.update({"columns_changed": moved, "problems": problems, "integrity": integrity, "passed": passed})
    if passed:
        state.setdefault("names", {})[str(loop)] = new
        lw.save_state(state, state_dir)
    out_dir = (out_root or ROOT / "output" / "rename_loop_playlist_v1") / stamp
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "RESTORE.txt").write_text("Close Rekordbox first, then in PowerShell:\n" + "\n".join(restore) + "\n", encoding="utf-8")
    report["out_dir"] = str(out_dir)
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--state-dir", type=Path, required=True)
    ap.add_argument("--db", type=Path, help="default: the real master.db")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    report = rename(sync.db_path_or_default(a.db), a.state_dir.resolve(), apply=a.apply)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if report.get("passed", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
