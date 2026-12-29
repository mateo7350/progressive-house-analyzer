"""Edit the order of a Rekordbox playlist (P2, 2026-12-21): create a normal playlist with tracks, or give an existing one
a new final order (move, remove, add). Declarative: the caller passes the FINAL list of ContentIDs, in order.

Same protocol as every other write to master.db:
* dry-run by default (prints the plan, writes nothing); ``apply=True`` needs Rekordbox AND its Agent closed.
* backup of master.db + masterPlaylists6.xml with a verified hash before anything is touched.
* ONE transaction, all-or-nothing: any check failing before the commit rolls everything back. (pyrekordbox's own
  remove_from_playlist commits in the middle; it is NOT used here for that reason.)
* the playlist ends numbered 1..N with no gaps, in exactly the order asked.
* before the commit AND again in a fresh session after it: every row of every OTHER playlist, every track
  (DjmdContent) and every cue is byte-identical to what it was before; PRAGMA integrity_check + wal_checkpoint.
* report.json + RESTORE.txt under output/playlist_edit_v1/<timestamp>/.

Never touches a smart list or a folder, never deletes a track, never edits a track, and never touches PHA's "Loops" (its
folder, what is inside and the playlists PHA made for it): only loop_playlists_write_v1 writes there.

Usage (from the repo root):
    .venv-rekordbox-audit/Scripts/python.exe scripts/rekordbox_writers/playlist_edit_v1.py --playlist-id ID --order C1 C2 ... [--apply]
    .venv-rekordbox-audit/Scripts/python.exe scripts/rekordbox_writers/playlist_edit_v1.py --create-name NAME [--parent-id ID] --order C1 C2 ... [--apply]
        [--db-path P]
"""
from __future__ import annotations

import argparse
import datetime
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import rekordbox_sync as sync  # noqa: E402
from texts_v1 import TXT  # noqa: E402

OUT_ROOT = ROOT / "output" / "playlist_edit_v1"
# Tables whose rows must come out of the edit byte-identical (apart from the edited playlist's own rows).
GUARDED = ("DjmdContent", "DjmdCue", "ContentCue", "DjmdArtist", "DjmdPlaylist", "DjmdSongPlaylist")


# tests build a plain (never encrypted) SQLite file: they set this so the file is opened without the key
_TEST_UNLOCK_FALSE = False


def _open(Rekordbox6Database, db_path: Path):
    if _TEST_UNLOCK_FALSE:
        return Rekordbox6Database(path=db_path, db_dir=db_path.parent, unlock=False)
    return Rekordbox6Database(path=db_path, db_dir=db_path.parent)


class PlaylistEditError(RuntimeError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}{' - ' + detail if detail else ''}")
        self.code = code


def _rows(session, model) -> dict[str, tuple]:
    from sqlalchemy import inspect as sa_inspect
    names = [c.key for c in sa_inspect(model).mapper.column_attrs]
    key = "ID" if "ID" in names else names[0]
    out = {}
    for r in session.query(model).all():
        out[str(getattr(r, key))] = tuple((n, repr(getattr(r, n))) for n in names)
    return out


def snapshot_others(session, tables, edited_playlist_id: str | None) -> dict[str, dict[str, tuple]]:
    """Every guarded row except the edited playlist's own row and its song rows."""
    snap: dict[str, dict[str, tuple]] = {}
    for name in GUARDED:
        model = getattr(tables, name, None)
        if model is None:
            continue
        rows = _rows(session, model)
        if edited_playlist_id is not None:
            if name == "DjmdPlaylist":
                rows.pop(edited_playlist_id, None)
            elif name == "DjmdSongPlaylist":
                rows = {k: v for k, v in rows.items() if dict(v).get("PlaylistID") != repr(edited_playlist_id)}
        snap[name] = rows
    return snap


def diff_snapshots(before: dict, after: dict) -> list[str]:
    problems = []
    for name, rows in before.items():
        other = after.get(name, {})
        for k in rows.keys() - other.keys():
            problems.append(f"{name}:{k} disappeared")
        for k in other.keys() - rows.keys():
            problems.append(f"{name}:{k} appeared")
        for k in rows.keys() & other.keys():
            if rows[k] != other[k]:
                problems.append(f"{name}:{k} changed")
    return problems


MAX_NAME_LENGTH = 120


def check_new_playlist(session, tables, name: str, parent_id: str | None) -> str:
    """The ONE rule for making a playlist (the screen "Nueva playlist" and the destination chosen when importing): the
    name is usable, the parent is "root" or a real folder, and that folder has no playlist or folder with that name.
    Returns the parent id. Query-only."""
    if not name.strip():
        raise PlaylistEditError("EMPTY_NAME")
    if ">" in name or len(name.strip()) > MAX_NAME_LENGTH:
        raise PlaylistEditError("INVALID_NAME", name[:40])  # ">" is how a destination spells "folder > name"
    parent = parent_id or "root"
    if parent != "root":
        f = session.query(tables.DjmdPlaylist).filter_by(ID=str(parent)).one_or_none()
        if f is None or getattr(f, "rb_local_deleted", 0) or int(f.Attribute) != 1:
            raise PlaylistEditError("PARENT_NOT_A_FOLDER", str(parent))
    if session.query(tables.DjmdPlaylist).filter_by(ParentID=str(parent), Name=name.strip()).count():
        raise PlaylistEditError("NAME_ALREADY_EXISTS", name.strip())
    return parent


def create_playlist_in_session(db, tables, name: str, parent_id: str | None):
    """Makes the playlist inside the open session (flushed, never committed). Same rule for every caller."""
    parent = check_new_playlist(db.session, tables, name, parent_id)
    playlist = db.create_playlist(name.strip(), parent=None if parent == "root" else parent)
    db.session.flush()
    return playlist


def _live_playlist(session, tables, playlist_id: str):
    p = session.query(tables.DjmdPlaylist).filter_by(ID=str(playlist_id)).one_or_none()
    if p is None or getattr(p, "rb_local_deleted", 0):
        raise PlaylistEditError("PLAYLIST_NOT_FOUND", str(playlist_id))
    if int(p.Attribute) != 0:
        raise PlaylistEditError("NOT_A_NORMAL_PLAYLIST", f"{p.Name} (a folder or a smart list)")
    return p


def _songs_of(session, tables, playlist_id: str) -> list:
    return sorted(session.query(tables.DjmdSongPlaylist).filter_by(PlaylistID=str(playlist_id)).all(),
                  key=lambda s: (int(s.TrackNo or 0), str(s.ID)))


def loops_ids(nodes: dict, state: dict) -> set[str]:
    """Everything that is PHA's "Loops": its folder (by ID, or a root folder with that name), what is inside it and the
    playlists PHA made for it. `nodes` is {id: (name, parent id, kind)}."""
    folders = {str(state["folder_id"])} if state.get("folder_id") else set()
    folders |= {i for i, (name, parent, kind) in nodes.items()
                if kind == "folder" and parent == "root" and name.strip().lower() == TXT.loop_playlists_v1.carpeta.lower()}
    inside = {i for i, (_, parent, _) in nodes.items() if parent in folders}
    return folders | inside | {str(i) for i in (state.get("playlists") or {}).values()}


def loops_protected(session, tables, state: dict | None) -> set[str]:
    """`loops_ids` of what Rekordbox has now."""
    rows = [r for r in session.query(tables.DjmdPlaylist).all() if not getattr(r, "rb_local_deleted", 0)]
    return loops_ids({str(r.ID): (str(r.Name), str(r.ParentID), "folder" if int(r.Attribute) == 1 else "playlist") for r in rows},
                     state or {})


def plan_edit(session, tables, desired: list[str], playlist_id: str | None, create_name: str | None, parent_id: str | None) -> dict:
    if (playlist_id is None) == (create_name is None):
        raise PlaylistEditError("EXACTLY_ONE_OF_PLAYLIST_OR_CREATE")
    desired = [str(c) for c in desired]
    if len(set(desired)) != len(desired):
        raise PlaylistEditError("DUPLICATE_CONTENT_IN_ORDER")
    for cid in desired:
        c = session.query(tables.DjmdContent).filter_by(ID=cid).one_or_none()
        if c is None or getattr(c, "rb_local_deleted", 0):
            raise PlaylistEditError("CONTENT_NOT_FOUND", cid)
    if create_name is not None:
        parent = check_new_playlist(session, tables, create_name, parent_id)
        return {"kind": "create", "name": create_name.strip(), "parent_id": parent, "final": desired, "add": desired, "remove": [], "kept": []}
    _live_playlist(session, tables, str(playlist_id))
    songs = _songs_of(session, tables, str(playlist_id))
    current = [str(s.ContentID) for s in songs]
    if len(set(current)) != len(current):
        raise PlaylistEditError("PLAYLIST_ALREADY_HAS_DUPLICATES", str(playlist_id))
    return {"kind": "edit", "playlist_id": str(playlist_id), "before": current, "final": desired,
            "add": [c for c in desired if c not in current], "remove": [c for c in current if c not in desired],
            "kept": [c for c in desired if c in current], "already_in_order": current == desired}


def _verify_target(session, tables, playlist_id: str, final: list[str]) -> list[str]:
    songs = _songs_of(session, tables, playlist_id)
    problems = []
    if [str(s.ContentID) for s in songs] != final:
        problems.append("ORDER_DIFFERS")
    if [int(s.TrackNo) for s in songs] != list(range(1, len(final) + 1)):
        problems.append("NUMBERING_NOT_1_TO_N")
    return problems


def _apply_in_session(db, tables, plan: dict):
    """Does the whole edit inside the open session (flushed, never committed). Returns the edited DjmdPlaylist."""
    if plan["kind"] == "create":
        playlist = create_playlist_in_session(db, tables, plan["name"], plan["parent_id"])
    else:
        playlist = _live_playlist(db.session, tables, plan["playlist_id"])
    pid = str(playlist.ID)
    now = datetime.datetime.now()
    by_content = {str(s.ContentID): s for s in _songs_of(db.session, tables, pid)}
    for cid in plan["remove"]:
        db.delete(by_content[cid])
    db.session.flush()
    for cid in plan["add"]:
        by_content[cid] = db.add_to_playlist(playlist, cid)
        db.session.flush()
    moved = []
    db.registry.disable_tracking()
    try:
        for i, cid in enumerate(plan["final"], 1):
            s = by_content[cid]
            if int(s.TrackNo or 0) != i:
                s.TrackNo = i
                s.updated_at = now
                moved.append(s)
    finally:
        db.registry.enable_tracking()
    if moved:
        db.registry.on_move(moved)
    db.session.flush()
    return playlist


def edit_playlist(db_path: Path | str | None, desired: list[str], *, playlist_id: str | None = None, create_name: str | None = None,
                  parent_id: str | None = None, apply: bool = False, out_root: Path | None = None,
                  loops_state: dict | None = None) -> dict:
    db_path = sync.db_path_or_default(db_path)
    Rekordbox6Database, tables, rekordbox_pid = sync._db_modules()
    db = _open(Rekordbox6Database, db_path)
    try:
        plan = plan_edit(db.session, tables, desired, playlist_id, create_name, parent_id)
        target = plan["playlist_id"] if plan["kind"] == "edit" else plan["parent_id"]
        if target in loops_protected(db.session, tables, loops_state):
            raise PlaylistEditError("LOOPS_PROTECTED", target)
    finally:
        sync._release_db(db)
    report: dict = {"mode": "apply" if apply else "dry-run", "db_path": str(db_path), "plan": plan}
    if not apply:
        return report
    if rekordbox_pid():
        raise PlaylistEditError("REKORDBOX_OPEN")

    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    sha_before = sync.sha256(db_path)
    backup = db_path.with_name(f"master.db.pha_playlist_{stamp}.bak")
    shutil.copy2(db_path, backup)
    if sync.sha256(backup) != sha_before:
        raise PlaylistEditError("BACKUP_HASH_MISMATCH", "nothing written")
    xml = db_path.with_name("masterPlaylists6.xml")
    xml_backup = xml_sha_before = None
    if xml.is_file():
        xml_sha_before = sync.sha256(xml)
        xml_backup = xml.with_name(f"masterPlaylists6.xml.pha_playlist_{stamp}.bak")
        shutil.copy2(xml, xml_backup)
        if sync.sha256(xml_backup) != xml_sha_before:
            raise PlaylistEditError("XML_BACKUP_HASH_MISMATCH", "nothing written")

    edited_id = plan.get("playlist_id")
    db = _open(Rekordbox6Database, db_path)
    try:
        before = snapshot_others(db.session, tables, edited_id)
        playlist = _apply_in_session(db, tables, plan)
        edited_id = str(playlist.ID)
        problems = _verify_target(db.session, tables, edited_id, plan["final"])
        # the new playlist's own row is excluded from the comparison; so is its song rows
        problems += diff_snapshots(before, snapshot_others(db.session, tables, edited_id))
        if problems:
            raise PlaylistEditError("PRE_COMMIT_CHECK_FAILED", "; ".join(problems[:10]))
        if rekordbox_pid():
            raise PlaylistEditError("REKORDBOX_OPEN_BEFORE_COMMIT")
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        sync._release_db(db)

    db = _open(Rekordbox6Database, db_path)
    try:
        post_problems = _verify_target(db.session, tables, edited_id, plan["final"])
        post_problems += diff_snapshots(before, snapshot_others(db.session, tables, edited_id))
        sql = __import__("sqlalchemy").text
        integrity = db.session.execute(sql("PRAGMA integrity_check")).scalar()
        row = db.session.execute(sql("PRAGMA wal_checkpoint(TRUNCATE)")).fetchone()
        checkpoint = [int(v) for v in row] if row is not None else None
        final_rows = [{"track_no": int(s.TrackNo), "content_id": str(s.ContentID)} for s in _songs_of(db.session, tables, edited_id)]
    finally:
        sync._release_db(db)

    sha_after = sync.sha256(db_path)
    wal = Path(str(db_path) + "-wal")
    passed = (not post_problems and integrity == "ok" and sha_after != sha_before and (not wal.exists() or wal.stat().st_size == 0))
    out_dir = (out_root or OUT_ROOT) / stamp
    out_dir.mkdir(parents=True, exist_ok=True)
    report.update({"playlist_id": edited_id, "backup": str(backup), "backup_sha256": sha_before,
                   "xml_backup": str(xml_backup) if xml_backup else None, "xml_backup_sha256": xml_sha_before,
                   "db_sha256_before": sha_before, "db_sha256_after": sha_after, "readback_after_commit": final_rows,
                   "post_problems": post_problems, "integrity": integrity, "wal_checkpoint": checkpoint, "passed": passed,
                   "out_dir": str(out_dir)})
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    restore = [f'Copy-Item -LiteralPath "{backup}" -Destination "{db_path}" -Force']
    if xml_backup:
        restore.append(f'Copy-Item -LiteralPath "{xml_backup}" -Destination "{xml}" -Force')
    (out_dir / "RESTORE.txt").write_text("Close Rekordbox first, then in PowerShell:\n" + "\n".join(restore) + "\n", encoding="utf-8")
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--playlist-id")
    parser.add_argument("--create-name")
    parser.add_argument("--parent-id")
    parser.add_argument("--order", nargs="+", required=True, help="the FINAL list of ContentIDs, in order")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--db-path", type=Path, default=None, help="default: the real Rekordbox master.db")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    report = edit_playlist(args.db_path, args.order, playlist_id=args.playlist_id, create_name=args.create_name,
                           parent_id=args.parent_id, apply=args.apply)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("passed", True) else 1


if __name__ == "__main__":
    sys.exit(main())
