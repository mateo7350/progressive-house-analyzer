"""Folders and playlists of Rekordbox: make a folder, rename, move a playlist in or out, delete a folder or a playlist.

Same protocol as every other write to master.db (playlist_edit_v1's pieces):
* dry-run by default; ``apply=True`` needs Rekordbox AND its Agent closed.
* backup of master.db + masterPlaylists6.xml with a verified hash before anything is touched.
* ONE transaction. Before the commit AND again in a fresh session after it: no table but the playlist tree and the update
  counter changed at all, and the tree is exactly the one that was planned.
* report.json + RESTORE.txt under output/playlist_folders_v1/<timestamp>/.

Rekordbox keeps where a playlist is in two places (master.db and masterPlaylists6.xml); both are written and both are read back.

Deleting a folder never deletes a playlist: everything in it is first moved out, to the end of the folder that held it, and
only a folder that is then empty is deleted. Deleting a playlist removes the list, never a track. Never touches the "Loops"
folder, anything in it, or a smart list.
"""
from __future__ import annotations

import datetime
import json
import shutil
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import harm_write_v2 as hw2  # noqa: E402
import playlist_edit_v1 as ple  # noqa: E402
import rekordbox_sync as sync  # noqa: E402
from texts_v1 import TXT  # noqa: E402

PlaylistEditError = ple.PlaylistEditError
OUT_ROOT = ROOT / "output" / "playlist_folders_v1"
ROOT_ID = "root"
NEW_ID = "new"  # the folder of a plan that does not exist yet
KINDS = {0: "playlist", 1: "folder", 4: "smart"}
TREE_TABLE, COUNTER_TABLE, SONG_TABLE = "djmdPlaylist", "agentRegistry", "djmdSongPlaylist"
# the columns a row of the tree may change: always (renumbering), and also for the one renamed or moved
RENUMBERED = {"Seq", "updated_at", "rb_local_usn"}
TOUCHED = RENUMBERED | {"Name", "ParentID"}


# ----------------------------------------------------------------------------------------------------- the tree
def read_tree(session, tables) -> dict:
    """{"nodes": {id: (name, parent id, kind)}, "order": {parent id: [ids, in Rekordbox's order]}} of the live rows."""
    rows = [r for r in session.query(tables.DjmdPlaylist).all() if not getattr(r, "rb_local_deleted", 0)]
    nodes, order = {}, {}
    for r in sorted(rows, key=lambda r: (int(r.Seq or 0), str(r.Name))):
        nodes[str(r.ID)] = (str(r.Name), str(r.ParentID), KINDS.get(int(r.Attribute), "playlist"))
        order.setdefault(str(r.ParentID), []).append(str(r.ID))
    return {"nodes": nodes, "order": order}


def songs_of(session, tables, playlist_id: str) -> list[str]:
    """The tracks a playlist holds, in order, as the screen lists them."""
    links = session.query(tables.DjmdSongPlaylist).filter_by(PlaylistID=str(playlist_id)).all()
    ids = [str(s.ContentID) for s in sorted(links, key=lambda s: int(s.TrackNo or 0)) if not getattr(s, "rb_local_deleted", 0)]
    live = {str(c.ID) for c in session.query(tables.DjmdContent).filter(tables.DjmdContent.ID.in_(ids)).all()
            if not getattr(c, "rb_local_deleted", 0)}
    return [i for i in ids if i in live]


def _check_songs(session, tables, op: dict) -> None:
    """A playlist is deleted only while it holds what the screen showed (the person confirmed that number of tracks)."""
    if op["op"] == "delete_playlist" and songs_of(session, tables, str(op["id"])) != [str(i) for i in op.get("expected") or []]:
        raise PlaylistEditError("CHANGED_IN_REKORDBOX", str(op["id"]))


def loops_ids(tree: dict, state: dict) -> set[str]:
    """Everything that is PHA's "Loops": its folder (by ID, or a root folder with that name), what is inside it and the
    playlists PHA made for it."""
    folders = {str(state["folder_id"])} if state.get("folder_id") else set()
    folders |= {i for i, (name, parent, kind) in tree["nodes"].items()
                if kind == "folder" and parent == ROOT_ID and name.strip().lower() == TXT.loop_playlists_v1.carpeta.lower()}
    inside = {i for i, (_, parent, _) in tree["nodes"].items() if parent in folders}
    return folders | inside | {str(i) for i in (state.get("playlists") or {}).values()}


def _check_name(tree: dict, name: str, parent: str, own_id: str | None) -> str:
    clean = name.strip()
    if not clean:
        raise PlaylistEditError("EMPTY_NAME")
    if ">" in clean or len(clean) > ple.MAX_NAME_LENGTH:
        raise PlaylistEditError("INVALID_NAME", clean[:40])
    if parent == ROOT_ID and clean.lower() == TXT.loop_playlists_v1.carpeta.lower():
        raise PlaylistEditError("LOOPS_NAME", clean)
    if any(i != own_id and n.strip() == clean and p == parent for i, (n, p, _) in tree["nodes"].items()):
        raise PlaylistEditError("NAME_ALREADY_EXISTS", clean)
    return clean


def _node(tree: dict, node_id, protected: set[str]) -> tuple[str, str, str]:
    node_id = str(node_id)
    if node_id in protected:
        raise PlaylistEditError("LOOPS_PROTECTED", node_id)
    if node_id not in tree["nodes"]:
        raise PlaylistEditError("PLAYLIST_NOT_FOUND", node_id)
    return tree["nodes"][node_id]


def plan(tree: dict, op: dict, protected: set[str]) -> dict:
    """Pure. ``op`` is {"op": "create_folder", "name"} | {"op": "rename", "id", "name"} |
    {"op": "move", "id", "parentId": folder id or None} | {"op": "delete_folder", "id", "expected": [ids the screen showed
    inside]} | {"op": "delete_playlist", "id", "expected": [ContentIDs the screen showed in it]}. Returns what the tree has to be afterwards, and the steps to get there."""
    nodes = dict(tree["nodes"])
    order = {parent: list(ids) for parent, ids in tree["order"].items()}
    out = {"op": op["op"], "create": None, "rename": None, "moves": [], "delete": None, "songs_of": None, "touched": set()}

    def move(node_id: str, parent: str) -> None:
        name, old, kind = nodes[node_id]
        _check_free(nodes, name, parent, node_id)
        order[old].remove(node_id)
        order.setdefault(parent, []).append(node_id)
        nodes[node_id] = (name, parent, kind)
        out["moves"].append((node_id, parent))
        out["touched"].add(node_id)

    if op["op"] == "create_folder":
        name = _check_name(tree, op["name"], ROOT_ID, None)
        out["create"] = name
        nodes[NEW_ID] = (name, ROOT_ID, "folder")
        order.setdefault(ROOT_ID, []).append(NEW_ID)
    elif op["op"] == "rename":
        node_id = str(op["id"])
        old_name, parent, kind = _node(tree, node_id, protected)
        if kind == "smart":
            raise PlaylistEditError("SMART_LIST", node_id)
        name = _check_name(tree, op["name"], parent, node_id)
        if name == old_name:
            raise PlaylistEditError("NOTHING_TO_DO", name)
        out["rename"] = (node_id, name)
        out["touched"].add(node_id)
        nodes[node_id] = (name, parent, kind)
    elif op["op"] == "move":
        node_id = str(op["id"])
        _, old, kind = _node(tree, node_id, protected)
        if kind != "playlist":
            raise PlaylistEditError("NOT_A_NORMAL_PLAYLIST", node_id)
        parent = str(op["parentId"]) if op.get("parentId") else ROOT_ID
        if parent != ROOT_ID and _node(tree, parent, protected)[2] != "folder":
            raise PlaylistEditError("PARENT_NOT_A_FOLDER", parent)
        if parent == old:
            raise PlaylistEditError("NOTHING_TO_DO", node_id)
        move(node_id, parent)
    elif op["op"] == "delete_folder":
        folder = str(op["id"])
        _, parent, kind = _node(tree, folder, protected)
        if kind != "folder":
            raise PlaylistEditError("NOT_A_FOLDER", folder)
        inside = list(tree["order"].get(folder, []))
        if inside != [str(i) for i in op.get("expected") or []]:
            raise PlaylistEditError("CHANGED_IN_REKORDBOX", folder)
        for child in inside:
            if child in protected:
                raise PlaylistEditError("LOOPS_PROTECTED", child)
            if nodes[child][2] == "smart":
                raise PlaylistEditError("SMART_LIST_INSIDE", nodes[child][0])
        # the folder leaves first, so a playlist with the folder's own name can come out into its place
        order[parent].remove(folder)
        del nodes[folder]
        for child in inside:
            move(child, parent)
        order.pop(folder, None)
        out["delete"] = folder
    elif op["op"] == "delete_playlist":
        node_id = str(op["id"])
        _, parent, kind = _node(tree, node_id, protected)
        if kind != "playlist":
            raise PlaylistEditError("NOT_A_NORMAL_PLAYLIST", node_id)
        order[parent].remove(node_id)
        del nodes[node_id]
        out["delete"] = out["songs_of"] = node_id
    else:
        raise PlaylistEditError("UNKNOWN_OPERATION", str(op.get("op")))
    out["nodes"] = nodes
    out["order"] = {parent: ids for parent, ids in order.items() if ids}
    return out


def _check_free(nodes: dict, name: str, parent: str, own_id: str) -> None:
    """A playlist being moved keeps the name it has: only the same name already there stops it."""
    if any(i != own_id and n.strip() == name.strip() and p == parent for i, (n, p, _) in nodes.items()):
        raise PlaylistEditError("NAME_ALREADY_EXISTS", name)


def carried_destination(destination: str, before: tuple[dict, dict], after: tuple[dict, dict]) -> str | None:
    """Where a track waiting to be sent goes now. ``destination`` is the path ("Folder > Playlist") chosen when it was
    imported; ``before`` / ``after`` are (playlist paths, folder paths) by id around the change. The playlist it named moved
    or was renamed: it goes after it. A playlist that does not exist yet: it goes after its folder, and out to the top when
    the folder was deleted. None when the playlist was deleted: the track goes in with no playlist (else sending it would make
    the playlist again)."""
    playlists, folders = before
    found = next((i for i, p in playlists.items() if p == destination), None)
    if found is not None:
        if found in after[0]:
            return after[0][found]
        return destination if destination in after[0].values() else None
    parent, _, name = destination.rpartition(" > ")
    folder = next((i for i, p in folders.items() if p == parent), None) if parent else None
    if folder is None:
        return destination
    now = after[1].get(folder)
    if now is None:
        now = parent.rpartition(" > ")[0]
    return f"{now} > {name}" if now else name


# ----------------------------------------------------------------------------------------------------- the write
def _last_seq(db, tables, parent: str, but: str) -> int:
    rows = db.session.query(tables.DjmdPlaylist).filter_by(ParentID=parent).all()
    return max((int(r.Seq or 0) for r in rows if str(r.ID) != but), default=0)


def _reparent(db, tables, node_id: str, parent: str) -> None:
    """To the end of ``parent`` (a folder, or the top level). pyrekordbox's own move_playlist cannot go to the top level and
    takes the number of rows as the last position, so this does what it does, for both."""
    row = db.session.query(tables.DjmdPlaylist).filter_by(ID=node_id).one()
    old_parent, old_seq, now = row.ParentID, int(row.Seq), datetime.datetime.now()
    last = _last_seq(db, tables, parent, node_id)
    row.ParentID = parent
    db.registry.disable_tracking()
    try:
        row.Seq, row.updated_at = last + 1, now
        for other in db.session.query(tables.DjmdPlaylist).filter(tables.DjmdPlaylist.ParentID == old_parent,
                                                                  tables.DjmdPlaylist.Seq > old_seq).all():
            other.Seq, other.updated_at = int(other.Seq) - 1, now
    finally:
        db.registry.enable_tracking()


def _apply_in_session(db, tables, steps: dict) -> str | None:
    """Flushed, never committed. Returns the id of the folder it made, if any."""
    made = None
    if steps["create"] is not None:
        folder = db.create_playlist_folder(steps["create"])
        db.session.flush()
        made = str(folder.ID)
        last = _last_seq(db, tables, ROOT_ID, made)
        if int(folder.Seq) <= last:  # the library counts rows: a gap in the numbering would leave it in the middle
            folder.Seq = last + 1
    if steps["rename"] is not None:
        node_id, name = steps["rename"]
        db.rename_playlist(db.session.query(tables.DjmdPlaylist).filter_by(ID=node_id).one(), name)
        db.session.flush()
    for node_id, parent in steps["moves"]:
        _reparent(db, tables, node_id, parent)
        db.session.flush()
        # the second place where Rekordbox keeps where a playlist is
        db.playlist_xml.update(node_id, parent_id=parent)
    if steps["delete"] is not None:
        db.session.flush()
        db.session.expire_all()
        if db.session.query(tables.DjmdPlaylist).filter_by(ParentID=steps["delete"]).count():
            raise PlaylistEditError("FOLDER_NOT_EMPTY", steps["delete"])
        db.delete_playlist(db.session.query(tables.DjmdPlaylist).filter_by(ID=steps["delete"]).one())
    db.session.flush()
    return made


def _expected(steps: dict, made: str | None) -> dict:
    def real(i: str) -> str:
        return made if i == NEW_ID else i

    return {"nodes": {real(i): v for i, v in steps["nodes"].items()},
            "order": {real(p): [real(i) for i in ids] for p, ids in steps["order"].items()}}


def unexpected_changes(before: dict, after: dict, steps: dict, made: str | None) -> list[str]:
    """``before`` and ``after`` are hw2.read_everything: the tables, and the rows of the tree, that changed in a way this
    write was not meant to."""
    problems = []
    for table in sorted(set(before) | set(after)):
        if table not in before or table not in after or before[table][0] != after[table][0]:
            problems.append(table)
            continue
        if table == TREE_TABLE or before[table][1] == after[table][1]:
            continue
        if table == SONG_TABLE and steps["songs_of"]:
            # only the lines of the deleted playlist go: all of them, and none appears
            at = before[table][0].index("PlaylistID")
            if (after[table][1] - before[table][1]
                    or any(str(r[at]) != steps["songs_of"] for r in (before[table][1] - after[table][1]).elements())
                    or any(str(r[at]) == steps["songs_of"] for r in after[table][1])):
                problems.append(table)
            continue
        gone = list((before[table][1] - after[table][1]).elements())
        new = list((after[table][1] - before[table][1]).elements())
        column = before[table][0].index("registry_id") if table == COUNTER_TABLE else None
        if not (column is not None and len(gone) == len(new) == 1 and gone[0][column] == new[0][column] == "localUpdateCount"):
            problems.append(table)
    columns = before[TREE_TABLE][0]
    old = {str(r[columns.index("ID")]): r for r in before[TREE_TABLE][1].elements()}
    now = {str(r[columns.index("ID")]): r for r in after[TREE_TABLE][1].elements()}
    if set(old) - set(now) != ({steps["delete"]} if steps["delete"] else set()):
        problems.append(f"{TREE_TABLE}: a row disappeared")
    if set(now) - set(old) != ({made} if made else set()):
        problems.append(f"{TREE_TABLE}: a row appeared")
    for node_id in set(old) & set(now):
        changed = {c for i, c in enumerate(columns) if old[node_id][i] != now[node_id][i]}
        if not changed <= (TOUCHED if node_id in steps["touched"] else RENUMBERED):
            problems.append(f"{TREE_TABLE}:{node_id} changed {sorted(changed)}")
    return problems


def read_xml(path: Path) -> dict[str, dict]:
    """{hex id: attributes} of masterPlaylists6.xml."""
    return {n.attrib["Id"]: dict(n.attrib) for n in ElementTree.parse(path).getroot().iter("NODE")}


def xml_problems(before: dict, after: dict, steps: dict, made: str | None) -> list[str]:
    def key(node_id: str) -> str:
        return "0" if node_id == ROOT_ID else f"{int(node_id):X}"

    problems = []
    if set(before) - set(after) != ({key(steps["delete"])} if steps["delete"] else set()):
        problems.append("XML: a playlist disappeared")
    if set(after) - set(before) != ({key(made)} if made else set()):
        problems.append("XML: a playlist appeared")
    moved = {key(i): key(parent) for i, parent in steps["moves"]}
    if made:
        moved[key(made)] = "0"
    for node_id, parent in moved.items():
        if after.get(node_id, {}).get("ParentId") != parent:
            problems.append(f"XML:{node_id} is not where it should be")
    for node_id in set(before) & set(after):
        same = {k for k in before[node_id] if k != "Timestamp" and (k != "ParentId" or node_id not in moved)}
        if any(before[node_id][k] != after[node_id].get(k) for k in same):
            problems.append(f"XML:{node_id} changed")
    return problems


def change(db_path: Path | str | None, op: dict, *, apply: bool = False, loops_state: dict | None = None,
           out_root: Path | None = None) -> dict:
    db_path = sync.db_path_or_default(db_path)
    Rekordbox6Database, tables, rekordbox_pid = sync._db_modules()
    xml = db_path.with_name("masterPlaylists6.xml")
    if not xml.is_file():
        raise PlaylistEditError("XML_MISSING", str(xml))
    db = ple._open(Rekordbox6Database, db_path)
    try:
        tree = read_tree(db.session, tables)
        protected = loops_ids(tree, loops_state or {})
        steps = plan(tree, op, protected)
        _check_songs(db.session, tables, op)
    finally:
        sync._release_db(db)
    report: dict = {"mode": "apply" if apply else "dry-run", "db_path": str(db_path), "op": op,
                    "moved": [i for i, _ in steps["moves"]]}
    if not apply:
        return report
    if rekordbox_pid():
        raise PlaylistEditError("REKORDBOX_OPEN")

    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    sha_before = sync.sha256(db_path)
    backup = db_path.with_name(f"master.db.pha_folders_{stamp}.bak")
    shutil.copy2(db_path, backup)
    if sync.sha256(backup) != sha_before:
        raise PlaylistEditError("BACKUP_HASH_MISMATCH", "nothing written")
    xml_sha_before = sync.sha256(xml)
    xml_backup = xml.with_name(f"masterPlaylists6.xml.pha_folders_{stamp}.bak")
    shutil.copy2(xml, xml_backup)
    if sync.sha256(xml_backup) != xml_sha_before:
        raise PlaylistEditError("XML_BACKUP_HASH_MISMATCH", "nothing written")

    xml_before = read_xml(xml)
    db = ple._open(Rekordbox6Database, db_path)
    try:
        if db.playlist_xml is None:
            raise PlaylistEditError("XML_MISSING", str(xml))
        # planned again from the database as it is inside this transaction
        steps = plan(read_tree(db.session, tables), op, protected)
        _check_songs(db.session, tables, op)
        before = hw2.read_everything(db)
        made = _apply_in_session(db, tables, steps)
        db.session.expire_all()
        problems = unexpected_changes(before, hw2.read_everything(db), steps, made)
        if read_tree(db.session, tables) != _expected(steps, made):
            problems.append("TREE_DIFFERS")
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
        post_problems = unexpected_changes(before, hw2.read_everything(db), steps, made)
        if read_tree(db.session, tables) != _expected(steps, made):
            post_problems.append("TREE_DIFFERS")
        post_problems += xml_problems(xml_before, read_xml(xml), steps, made)
        sql = __import__("sqlalchemy").text
        integrity = db.session.execute(sql("PRAGMA integrity_check")).scalar()
        row = db.session.execute(sql("PRAGMA wal_checkpoint(TRUNCATE)")).fetchone()
        checkpoint = [int(v) for v in row] if row is not None else None
    finally:
        sync._release_db(db)

    wal = Path(str(db_path) + "-wal")
    passed = (not post_problems and integrity == "ok" and sync.sha256(db_path) != sha_before
              and (not wal.exists() or wal.stat().st_size == 0))
    out_dir = (out_root or OUT_ROOT) / stamp
    out_dir.mkdir(parents=True, exist_ok=True)
    report.update({"folder_id": made, "backup": str(backup), "xml_backup": str(xml_backup), "post_problems": post_problems,
                   "integrity": integrity, "wal_checkpoint": checkpoint, "passed": passed, "out_dir": str(out_dir)})
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=list), encoding="utf-8")
    restore = [f'Copy-Item -LiteralPath "{backup}" -Destination "{db_path}" -Force',
               f'Copy-Item -LiteralPath "{xml_backup}" -Destination "{xml}" -Force']
    (out_dir / "RESTORE.txt").write_text("Close Rekordbox first, then in PowerShell:\n" + "\n".join(restore) + "\n", encoding="utf-8")
    return report
