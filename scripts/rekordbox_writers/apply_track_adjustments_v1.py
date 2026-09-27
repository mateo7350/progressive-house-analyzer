"""Explicit, user-requested adjustments to specific Rekordbox tracks: set the star rating and add the track to
EXISTING playlists. Never creates, renames or removes playlists, never touches cues or any other field.

Dry-run by default (prints the plan, writes nothing). --apply follows the same safety protocol as
rekordbox_sync.run_write: Rekordbox (and its Agent) must be closed; master.db and masterPlaylists6.xml are backed up
next to the originals and the backup hash is verified before any write; every change is read back inside the
transaction before commit (else rollback); after commit a NEW connection reads everything back, runs
PRAGMA integrity_check and checkpoints the WAL into master.db. A report and a RESTORE.txt with the exact rollback
command are written to output/rekordbox_track_adjustments_v1/<timestamp>/.

Plan file (JSON list): [{"content_id": "158519144", "rating": 2, "add_to_playlists": ["Peak", "..."]}, ...]
("rating" and "add_to_playlists" are both optional; a track already in a playlist is left as it is.)

Usage: .venv-rekordbox-audit/Scripts/python.exe apply_track_adjustments_v1.py --plan PLAN.json [--apply] [--db-path P]
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for extra in (ROOT, Path(__file__).resolve().parent):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import rekordbox_sync as sync  # noqa: E402

OUT_ROOT = ROOT / "output" / "rekordbox_track_adjustments_v1"


class AdjustmentError(RuntimeError):
    pass


def _playlist(session, tables, name: str):
    rows = session.query(tables.DjmdPlaylist).filter_by(Name=name).all()
    normal = [r for r in rows if int(r.Attribute or 0) == 0]
    if len(normal) != 1:
        raise AdjustmentError(f"playlist {name!r}: expected exactly one normal playlist, found {len(normal)} "
                              f"(of {len(rows)} with that name) - nothing written")
    return normal[0]


def _memberships(session, tables, content_id: str) -> list[str]:
    ids = [sp.PlaylistID for sp in session.query(tables.DjmdSongPlaylist).filter_by(ContentID=content_id)]
    return sorted(session.query(tables.DjmdPlaylist).filter_by(ID=i).one().Name for i in ids)


def resolve(session, tables, plan: list[dict]) -> list[dict]:
    """Validates the whole plan against the DB (read-only) and returns the concrete actions."""
    actions = []
    for item in plan:
        cid = str(item["content_id"])
        content = session.query(tables.DjmdContent).filter_by(ID=cid).one_or_none()
        if content is None:
            raise AdjustmentError(f"ContentID {cid} is not in master.db - nothing written")
        rating = item.get("rating")
        if rating is not None and (not isinstance(rating, int) or not 0 <= rating <= 5):
            raise AdjustmentError(f"ContentID {cid}: rating must be an int 0-5, got {rating!r}")
        current = _memberships(session, tables, cid)
        to_add = []
        for name in item.get("add_to_playlists", []):
            pl = _playlist(session, tables, name)
            if name not in current:
                to_add.append({"playlist_id": str(pl.ID), "name": name})
        actions.append({
            "content_id": cid, "title": content.Title, "path": content.FolderPath,
            "rating_before": content.Rating, "rating_after": rating if rating is not None else content.Rating,
            "playlists_before": current, "add_to_playlists": to_add,
            "already_in": [n for n in item.get("add_to_playlists", []) if n in current],
        })
    return actions


def _readback(session, tables, actions: list[dict]) -> list[dict]:
    out = []
    for a in actions:
        content = session.query(tables.DjmdContent).filter_by(ID=a["content_id"]).one()
        playlists = _memberships(session, tables, a["content_id"])
        ok = content.Rating == a["rating_after"] and all(p["name"] in playlists for p in a["add_to_playlists"])
        out.append({"content_id": a["content_id"], "rating": content.Rating, "playlists": playlists, "ok": ok})
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--db-path", type=Path, default=None, help="default: the real Rekordbox master.db")
    parser.add_argument("--out-root", type=Path, default=OUT_ROOT)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    db_path = sync.db_path_or_default(args.db_path)

    Rekordbox6Database, tables, rekordbox_pid = sync._db_modules()
    if rekordbox_pid():
        raise AdjustmentError("BLOCKED_REKORDBOX_OPEN: close Rekordbox (and its Agent) first - nothing written")
    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    try:
        actions = resolve(db.session, tables, plan)
    finally:
        sync._release_db(db)
    report = {"mode": "apply" if args.apply else "dry-run", "db_path": str(db_path), "plan": plan, "actions": actions}
    if not args.apply:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    sha_before = sync.sha256(db_path)
    backup = db_path.with_name(f"master.db.pha_adjust_{stamp}.bak")
    shutil.copy2(db_path, backup)
    if sync.sha256(backup) != sha_before:
        raise AdjustmentError("BACKUP_HASH_MISMATCH - nothing written")
    xml = db_path.with_name("masterPlaylists6.xml")
    xml_backup = None
    if xml.is_file():
        xml_backup = xml.with_name(f"masterPlaylists6.xml.pha_adjust_{stamp}.bak")
        shutil.copy2(xml, xml_backup)

    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    try:
        for a in actions:
            content = db.session.query(tables.DjmdContent).filter_by(ID=a["content_id"]).one()
            if a["rating_after"] != content.Rating:
                content.Rating = a["rating_after"]
            for p in a["add_to_playlists"]:
                db.add_to_playlist(db.session.query(tables.DjmdPlaylist).filter_by(ID=p["playlist_id"]).one(), content)
        db.session.flush()
        pre = _readback(db.session, tables, actions)
        if not all(r["ok"] for r in pre):
            raise AdjustmentError(f"ABORT_PRE_COMMIT_READBACK_FAILED: {pre}")
        if rekordbox_pid():
            raise AdjustmentError("BLOCKED_REKORDBOX_OPEN_BEFORE_COMMIT")
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        sync._release_db(db)

    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    try:
        post = _readback(db.session, tables, actions)
        sql = __import__("sqlalchemy").text
        integrity = db.session.execute(sql("PRAGMA integrity_check")).scalar()
        row = db.session.execute(sql("PRAGMA wal_checkpoint(TRUNCATE)")).fetchone()
        checkpoint = [int(v) for v in row] if row is not None else None
    finally:
        sync._release_db(db)
    sha_after = sync.sha256(db_path)
    wal = Path(str(db_path) + "-wal")
    passed = all(r["ok"] for r in post) and integrity == "ok" and sha_after != sha_before and \
        (not wal.exists() or wal.stat().st_size == 0)

    out_dir = args.out_root / stamp
    out_dir.mkdir(parents=True, exist_ok=True)
    report.update({"backup": str(backup), "backup_sha256": sha_before, "xml_backup": str(xml_backup) if xml_backup else None,
                   "db_sha256_before": sha_before, "db_sha256_after": sha_after, "readback_after_commit": post,
                   "integrity": integrity, "wal_checkpoint": checkpoint, "passed": passed})
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    restore = [f'Copy-Item -LiteralPath "{backup}" -Destination "{db_path}" -Force']
    if xml_backup:
        restore.append(f'Copy-Item -LiteralPath "{xml_backup}" -Destination "{xml}" -Force')
    (out_dir / "RESTORE.txt").write_text("Close Rekordbox first, then in PowerShell:\n" + "\n".join(restore) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
