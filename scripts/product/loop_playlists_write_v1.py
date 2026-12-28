"""loop_playlists_write_v1 (2026-12-22): puts the "playlists de loops por color" in Rekordbox, inside ONE folder.

What it writes: the folder "Loops" at the root and, inside it, one normal playlist per colour (+ "Sin armonía" only
while it is not empty), each holding the tracks that loop_playlists_v1 says belong there, in that order.

Same protocol as every other write to master.db (it reuses playlist_edit_v1's pieces):
* dry-run by default (``apply=False``): reports what would happen, writes nothing; ``apply=True`` needs Rekordbox AND its
  Agent closed.
* backup of master.db + masterPlaylists6.xml with a verified hash before anything is touched.
* ONE transaction for the folder and every playlist: any check failing before the commit rolls all of it back.
* before the commit AND again in a fresh session after it: every row of every OTHER playlist, every track and every cue is
  byte-identical to what it was.

Ownership is by ID, never by name: the folder and each playlist this module made are remembered in state.json (next to the
decisions, under data/loop_playlists). Mate's own changes win:
* a playlist PHA made whose tracks are not what PHA last wrote was edited by hand: it is NOT touched, and the report says so;
* a playlist (or the folder) that is gone from Rekordbox is not made again behind mate's back: reported, not recreated;
* a folder called "Loops" that PHA did not make is never adopted: the write refuses (FOLDER_NAME_TAKEN).
Never deletes a track, never edits one, never touches a smart list or any playlist outside the folder.

After «Empezar de cero» the state says ``fresh`` (the ids are kept, what was written is forgotten) until the next write:
PHA's playlists are filled again whatever they hold, and a folder or playlist of its own that is gone is made again. A
folder or playlist PHA did not make is still never adopted.

The report lists, per playlist, what was added and what was TAKEN OUT (with titles), because taking a track out of a
playlist is the one thing in this write that removes something from Rekordbox. "Deshacer" is the backup: RESTORE.txt.
"""
from __future__ import annotations

import datetime
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import loop_playlists_decisions_v1 as ld  # noqa: E402
import loop_playlists_v1 as lp  # noqa: E402
import playlist_edit_v1 as ple  # noqa: E402
import rekordbox_sync as sync  # noqa: E402

PlaylistEditError = ple.PlaylistEditError
OUT_ROOT = ROOT / "output" / "loop_playlists_write_v1"
STATE_FILE = "state.json"

# per-playlist outcomes
CREATE, UPDATE, UNCHANGED = "create", "update", "unchanged"
EDITED_BY_HAND, DELETED_BY_HAND = "edited_by_hand", "deleted_by_hand"

# The names the first write (2026-12-22) gave the six colour playlists, with the number. Only used to recognise a playlist whose
# name PHA wrote itself when the state predates the remembered names: if Rekordbox still shows exactly this name, it is renamed
# to today's short one; if it shows anything else, mate renamed it and it is left alone.
LEGACY_NAMES = {"0": "Naranja · 9–10", "1": "Amarillo · 11–12", "2": "Celeste · 1–2", "3": "Azul · 3–4", "4": "Morado · 5–6", "5": "Rojo · 7–8"}


def _written_name(state: dict, loop) -> str | None:
    """The name PHA last gave this playlist (None when it never made it)."""
    return state.get("names", {}).get(str(loop)) or (LEGACY_NAMES.get(str(loop)) if str(loop) in state.get("playlists", {}) else None)


# ------------------------------------------------------------------------------------------------------------ state
def state_path(directory: Path | None = None) -> Path:
    return (directory or ld.store_dir()) / STATE_FILE


def load_state(directory: Path | None = None) -> dict:
    path = state_path(directory)
    if not path.is_file():
        return {"folder_id": None, "playlists": {}, "written": {}, "written_at": None}
    return json.loads(path.read_text(encoding="utf-8"))


def save_state(state: dict, directory: Path | None = None) -> None:
    path = state_path(directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        shutil.copy2(path, path.with_name(f"state.{datetime.datetime.now():%Y%m%d_%H%M%S_%f}.bak.json"))
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


# --------------------------------------------------------------------------------------------------------- desired
def desired_lists(result: dict, state: dict, held: set[str] | None = None, manual: dict | None = None) -> dict:
    """{loop_key: [content ids in order]} for the playlists to keep: the ones worth creating (never an empty Sin armonía) and
    every one PHA already owns (an emptied colour playlist keeps existing so it can be refreshed). ``held`` = tracks PHA
    cannot judge right now: each one it had written stays where it was, unless mate excluded it by hand."""
    owned = {k for k in state.get("playlists", {})}
    keep = [loop for loop in lp.LOOP_KEYS if loop in lp.playlists_to_create(result) or str(loop) in owned]
    out = {}
    for loop in keep:
        ids = [e["content_id"] for e in result[loop]]
        excluded = set(((manual or {}).get(loop) or {}).get(ld.EXCLUDE) or [])
        for position, cid in enumerate(state.get("written", {}).get(str(loop)) or []):
            if held and cid in held and cid not in ids and cid not in excluded:
                ids.insert(min(position, len(ids)), cid)
        out[loop] = ids
    return out


def outdated(desired: dict, state: dict) -> dict:
    """Which playlists are out of date: what the rule gives now is not what was written last. {loop_key: {"added": n,
    "removed": n}}; empty when everything is current. A playlist never written counts as out of date once it has tracks."""
    out = {}
    for loop, ids in desired.items():
        written = state.get("written", {}).get(str(loop))
        if written is None:
            if ids:
                out[loop] = {"added": len(ids), "removed": 0}
        elif written != ids:
            out[loop] = {"added": len([c for c in ids if c not in written]), "removed": len([c for c in written if c not in ids])}
        if str(loop) in state.get("playlists", {}) and _written_name(state, loop) != lp.loop_label(loop):
            out.setdefault(loop, {"added": 0, "removed": 0})
    return out


# ------------------------------------------------------------------------------------------------------------ plan
def _snapshot(session, tables) -> dict:
    return ple.snapshot_others(session, tables, None)


def _without(snap: dict, ids: set[str]) -> dict:
    """The snapshot minus the rows of the folder and of the playlists this write changes (and their song rows)."""
    out = {}
    for name, rows in snap.items():
        if name == "DjmdPlaylist":
            rows = {k: v for k, v in rows.items() if k not in ids}
        elif name == "DjmdSongPlaylist":
            rows = {k: v for k, v in rows.items() if dict(v).get("PlaylistID") not in {repr(i) for i in ids}}
        out[name] = rows
    return out


def _title(session, tables, content_id: str) -> str:
    c = session.query(tables.DjmdContent).filter_by(ID=str(content_id)).one_or_none()
    return getattr(c, "Title", None) or str(content_id)


def plan_write(session, tables, desired: dict, state: dict) -> dict:
    """What a write would do, from the live database and the state. Query-only. Raises PlaylistEditError when the write
    must not happen at all (the folder is gone or taken by something PHA did not make, an unknown or repeated track)."""
    from texts_v1 import TXT
    folder_name = TXT.loop_playlists_v1.carpeta
    fresh = bool(state.get("fresh"))
    folder_id = state.get("folder_id")
    folder_row = session.query(tables.DjmdPlaylist).filter_by(ID=str(folder_id)).one_or_none() if folder_id else None
    folder_alive = folder_row is not None and not getattr(folder_row, "rb_local_deleted", 0) and int(folder_row.Attribute) == 1
    if folder_id and folder_alive:
        folder = {"action": "keep", "id": str(folder_id), "name": folder_row.Name}
    elif folder_id and not fresh:
        raise PlaylistEditError("FOLDER_GONE", str(folder_id))
    else:
        if session.query(tables.DjmdPlaylist).filter_by(ParentID="root", Name=folder_name).count():
            raise PlaylistEditError("FOLDER_NAME_TAKEN", folder_name)
        folder = {"action": "create", "id": None, "name": folder_name}
    items = []
    for loop in lp.LOOP_KEYS:
        if loop not in desired:
            continue
        final = [str(c) for c in desired[loop]]
        if len(set(final)) != len(final):
            raise PlaylistEditError("DUPLICATE_CONTENT_IN_ORDER", str(loop))
        for cid in final:
            c = session.query(tables.DjmdContent).filter_by(ID=cid).one_or_none()
            if c is None or getattr(c, "rb_local_deleted", 0):
                raise PlaylistEditError("CONTENT_NOT_FOUND", cid)
        item = {"loop": loop, "name": lp.loop_label(loop), "final": final, "playlist_id": None, "added": [], "removed": [], "rename": None}
        pid = state.get("playlists", {}).get(str(loop))
        row = session.query(tables.DjmdPlaylist).filter_by(ID=str(pid)).one_or_none() if pid is not None else None
        if pid is not None and fresh and (row is None or getattr(row, "rb_local_deleted", 0)):
            pid = None  # made again
        if pid is None:
            if folder["action"] == "keep" and session.query(tables.DjmdPlaylist).filter_by(ParentID=folder["id"], Name=item["name"]).count():
                raise PlaylistEditError("NAME_ALREADY_EXISTS", item["name"])
            items.append({**item, "status": CREATE, "added": final})
            continue
        item["playlist_id"] = str(pid)
        if row is None or getattr(row, "rb_local_deleted", 0) or int(row.Attribute) != 0:
            items.append({**item, "status": DELETED_BY_HAND})
            continue
        rename = None
        if row.Name != item["name"] and row.Name == _written_name(state, loop):     # PHA's own name, not one mate typed
            if session.query(tables.DjmdPlaylist).filter_by(ParentID=str(row.ParentID), Name=item["name"]).count():
                raise PlaylistEditError("NAME_ALREADY_EXISTS", item["name"])
            rename = {"from": row.Name, "to": item["name"]}
        item["rename"] = rename
        current = [str(s.ContentID) for s in ple._songs_of(session, tables, str(pid))]
        if current != state.get("written", {}).get(str(loop)) and not fresh:
            items.append({**item, "status": EDITED_BY_HAND, "current": current})
            continue
        if current == final:
            items.append({**item, "status": UNCHANGED})
            continue
        items.append({**item, "status": UPDATE, "added": [c for c in final if c not in current],
                      "removed": [c for c in current if c not in final]})
    for item in items:
        item["removed_titles"] = [_title(session, tables, c) for c in item["removed"]]
        item["added_titles"] = [_title(session, tables, c) for c in item["added"]]
    return {"folder": folder, "items": items}


# ----------------------------------------------------------------------------------------------------------- write
def write(db_path: Path | str | None, desired: dict, *, apply: bool = False, state_dir: Path | None = None,
          out_root: Path | None = None) -> dict:
    db_path = sync.db_path_or_default(db_path)
    Rekordbox6Database, tables, rekordbox_pid = sync._db_modules()
    state = load_state(state_dir)
    db = ple._open(Rekordbox6Database, db_path)
    try:
        plan = plan_write(db.session, tables, desired, state)
    finally:
        sync._release_db(db)
    report: dict = {"mode": "apply" if apply else "dry-run", "db_path": str(db_path), "plan": plan}
    if not apply:
        return report
    if rekordbox_pid():
        raise PlaylistEditError("REKORDBOX_OPEN")

    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    sha_before = sync.sha256(db_path)
    backup = db_path.with_name(f"master.db.pha_loops_{stamp}.bak")
    shutil.copy2(db_path, backup)
    if sync.sha256(backup) != sha_before:
        raise PlaylistEditError("BACKUP_HASH_MISMATCH", "nothing written")
    xml = db_path.with_name("masterPlaylists6.xml")
    xml_backup = xml_sha_before = None
    if xml.is_file():
        xml_sha_before = sync.sha256(xml)
        xml_backup = xml.with_name(f"masterPlaylists6.xml.pha_loops_{stamp}.bak")
        shutil.copy2(xml, xml_backup)
        if sync.sha256(xml_backup) != xml_sha_before:
            raise PlaylistEditError("XML_BACKUP_HASH_MISMATCH", "nothing written")

    changed_ids: set[str] = set()
    written_ids: dict[str, str] = {}
    db = ple._open(Rekordbox6Database, db_path)
    try:
        before = _snapshot(db.session, tables)
        if plan["folder"]["action"] == "create":
            folder = db.create_playlist_folder(plan["folder"]["name"])
            db.session.flush()
            folder_id = str(folder.ID)
        else:
            folder_id = plan["folder"]["id"]
        changed_ids.add(folder_id)
        problems: list[str] = []
        for item in plan["items"]:
            if item["status"] == DELETED_BY_HAND:
                continue
            if item.get("rename"):
                row = db.session.query(tables.DjmdPlaylist).filter_by(ID=item["playlist_id"]).one()
                db.rename_playlist(row, item["rename"]["to"])
                db.session.flush()
                changed_ids.add(item["playlist_id"])
                written_ids[str(item["loop"])] = item["playlist_id"]
            if item["status"] == EDITED_BY_HAND:
                continue
            if item["status"] == CREATE:
                sub = ple.plan_edit(db.session, tables, item["final"], None, item["name"], folder_id)
            else:
                sub = ple.plan_edit(db.session, tables, item["final"], item["playlist_id"], None, None)
            playlist = ple._apply_in_session(db, tables, sub)
            pid = str(playlist.ID)
            item["playlist_id"] = pid
            changed_ids.add(pid)
            written_ids[str(item["loop"])] = pid
            problems += [f"{item['name']}: {p}" for p in ple._verify_target(db.session, tables, pid, item["final"])]
        problems += ple.diff_snapshots(_without(before, changed_ids), _without(_snapshot(db.session, tables), changed_ids))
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

    db = ple._open(Rekordbox6Database, db_path)
    try:
        post_problems: list[str] = []
        readback = {}
        for item in plan["items"]:
            if item.get("rename"):
                now = db.session.query(tables.DjmdPlaylist).filter_by(ID=item["playlist_id"]).one().Name
                if now != item["rename"]["to"]:
                    post_problems.append(f"{item['name']}: NAME_DIFFERS ({now})")
            if item["status"] in (EDITED_BY_HAND, DELETED_BY_HAND):
                continue
            post_problems += [f"{item['name']}: {p}" for p in ple._verify_target(db.session, tables, item["playlist_id"], item["final"])]
            readback[str(item["loop"])] = [str(s.ContentID) for s in ple._songs_of(db.session, tables, item["playlist_id"])]
        post_problems += ple.diff_snapshots(_without(before, changed_ids), _without(_snapshot(db.session, tables), changed_ids))
        sql = __import__("sqlalchemy").text
        integrity = db.session.execute(sql("PRAGMA integrity_check")).scalar()
        row = db.session.execute(sql("PRAGMA wal_checkpoint(TRUNCATE)")).fetchone()
        checkpoint = [int(v) for v in row] if row is not None else None
    finally:
        sync._release_db(db)

    sha_after = sync.sha256(db_path)
    wal = Path(str(db_path) + "-wal")
    passed = (not post_problems and integrity == "ok" and sha_after != sha_before and (not wal.exists() or wal.stat().st_size == 0))
    if passed:
        # after a start over, only the playlists this write found or made are PHA's: an id that no longer exists is dropped
        before_ids = {} if state.get("fresh") else state.get("playlists", {})
        new_state = {"folder_id": folder_id, "playlists": {**before_ids, **written_ids},
                     "written": {**state.get("written", {}), **readback},
                     "names": {**state.get("names", {}), **{str(i["loop"]): i["name"] for i in plan["items"]
                                                           if i["status"] in (CREATE, UPDATE, UNCHANGED) or i.get("rename")}},
                     "written_at": datetime.datetime.now().isoformat(timespec="seconds"),
                     "decisions_fingerprint": ld.fingerprint(state_dir)}
        save_state(new_state, state_dir)
    out_dir = (out_root or OUT_ROOT) / stamp
    out_dir.mkdir(parents=True, exist_ok=True)
    report.update({"folder_id": folder_id, "backup": str(backup), "backup_sha256": sha_before,
                   "xml_backup": str(xml_backup) if xml_backup else None, "xml_backup_sha256": xml_sha_before,
                   "db_sha256_before": sha_before, "db_sha256_after": sha_after, "readback_after_commit": readback,
                   "post_problems": post_problems, "integrity": integrity, "wal_checkpoint": checkpoint, "passed": passed,
                   "out_dir": str(out_dir)})
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    restore = [f'Copy-Item -LiteralPath "{backup}" -Destination "{db_path}" -Force']
    if xml_backup:
        restore.append(f'Copy-Item -LiteralPath "{xml_backup}" -Destination "{xml}" -Force')
    (out_dir / "RESTORE.txt").write_text("Close Rekordbox first, then in PowerShell:\n" + "\n".join(restore) + "\n", encoding="utf-8")
    return report
