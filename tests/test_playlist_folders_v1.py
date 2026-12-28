"""Tests for scripts/rekordbox_writers/playlist_folders_v1.py (folders of Rekordbox playlists).

Every test builds an isolated SQLite database with pyrekordbox's own schema, plus a masterPlaylists6.xml, in a temp folder -
NEVER the real master.db. Rekordbox-open is simulated through sync._db_modules()'s pid checker only.

    .venv-rekordbox-audit/Scripts/python.exe -m unittest tests.test_playlist_folders_v1 -v
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from pyrekordbox.db6 import tables
    from pyrekordbox.db6.database import Rekordbox6Database

    import playlist_edit_v1 as ple
    import playlist_folders_v1 as pf
    import rekordbox_sync as sync
    from test_delete_track_v1 import _remove_test_folder, make_row
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv-rekordbox-audit (not .venv)")


# id: (name, attribute, parent, seq). Numbers, because the XML writes them in hexadecimal.
TREE = {
    "10": ("Todo", 1, "root", 1),
    "11": ("Closing", 0, "10", 1),
    "12": ("Warm", 0, "10", 2),
    "20": ("Nuevos", 0, "root", 2),
    "30": ("Loops", 1, "root", 3),
    "31": ("Naranja", 0, "30", 1),
    "40": ("Vacia", 1, "root", 4),
    "50": ("Otra", 1, "root", 5),
    "51": ("Lista", 4, "50", 1),
}
LOOPS = {"folder_id": "30", "playlists": {"0": "31"}}


def _xml(tree) -> str:
    nodes = "".join(f'<NODE Id="{int(i):X}" ParentId="{"0" if p == "root" else format(int(p), "X")}" Attribute="{a}" '
                    f'Timestamp="0" Lib_Type="0" CheckType="0"/>' for i, (_, a, p, _) in tree.items())
    return ('<?xml version="1.0" encoding="UTF-8"?><MASTER_PLAYLIST Version="3.0.0" AutomaticSync="0">'
            f'<PRODUCT Name="rekordbox" Version="7.0.0" Company="x"/><PLAYLISTS>{nodes}</PLAYLISTS></MASTER_PLAYLIST>')


class Library(unittest.TestCase):
    """The invented library the two groups of tests work on."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pha_playlist_folders_test_"))
        self.addCleanup(_remove_test_folder, self.tmp)
        self.db_path = self.tmp / "test_master.db"
        self.assertNotEqual(self.db_path, sync.DB)
        self.db_path.touch()
        ple._TEST_UNLOCK_FALSE = True
        self.addCleanup(setattr, ple, "_TEST_UNLOCK_FALSE", False)
        for model in (tables.DjmdPlaylist, tables.DjmdSongPlaylist):
            for col in model.__table__.columns:
                if not col.primary_key and not col.nullable and col.name in ("ImagePath", "SmartList", "usn", "rb_local_usn"):
                    self.addCleanup(setattr, col, "nullable", False)
                    col.nullable = True
        self.xml_path = self.tmp / "masterPlaylists6.xml"
        self._open_rekordbox = False
        orig = sync._db_modules
        sync._db_modules = lambda: (Rekordbox6Database, tables, (lambda: 4242 if self._open_rekordbox else 0))
        self.addCleanup(setattr, sync, "_db_modules", orig)
        self._build(TREE)

    def _build(self, tree):
        self.db_path.write_bytes(b"")
        seed = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        tables.Base.metadata.create_all(seed.engine)
        now = datetime.now(timezone.utc)
        seed.add(make_row(tables.AgentRegistry, registry_id="localUpdateCount", int_1=0, created_at=now, updated_at=now))
        for i, (name, attribute, parent, seq) in tree.items():
            seed.add(make_row(tables.DjmdPlaylist, ID=i, Name=name, Attribute=attribute, ParentID=parent,
                              SmartList="x" if attribute == 4 else "0", Seq=seq))
        for cid in "ABC":
            seed.add(make_row(tables.DjmdContent, ID=cid, FolderPath=f"C:/x/{cid}.wav", Title=f"T{cid}"))
        for n, (playlist, cid) in enumerate((("11", "A"), ("11", "B"), ("12", "C"), ("31", "A")), 1):
            seed.add(make_row(tables.DjmdSongPlaylist, ID=f"s{n}", PlaylistID=playlist, ContentID=cid, TrackNo=n))
        seed.session.commit()
        sync._release_db(seed)
        self.xml_path.write_text(_xml(tree), encoding="utf-8")

    def _change(self, op, **kw):
        return pf.change(self.db_path, op, apply=True, loops_state=LOOPS, out_root=self.tmp / "out", **kw)

    def _tree(self):
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            return pf.read_tree(db.session, tables)
        finally:
            sync._release_db(db)

    def _songs(self):
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            return sorted((s.PlaylistID, s.ContentID, s.TrackNo) for s in db.session.query(tables.DjmdSongPlaylist).all())
        finally:
            sync._release_db(db)

    def _xml_parent(self, node_id):
        return pf.read_xml(self.xml_path)[f"{int(node_id):X}"]["ParentId"]

    def _names(self, parent):
        tree = self._tree()
        return [tree["nodes"][i][0] for i in tree["order"].get(parent, [])]

    def _refused(self, code, op):
        before = (self.db_path.read_bytes(), self.xml_path.read_bytes())
        with self.assertRaises(pf.PlaylistEditError) as caught:
            self._change(op)
        self.assertEqual(caught.exception.code, code)
        self.assertEqual((self.db_path.read_bytes(), self.xml_path.read_bytes()), before)

class FolderTests(Library):
    def test_create_folder_at_the_end_of_the_top_level_and_in_the_xml(self):
        songs = self._songs()
        r = self._change({"op": "create_folder", "name": " Sets "})
        self.assertTrue(r["passed"], r)
        self.assertEqual(self._names("root"), ["Todo", "Nuevos", "Loops", "Vacia", "Otra", "Sets"])
        self.assertEqual(self._xml_parent(r["folder_id"]), "0")
        self.assertEqual(self._songs(), songs)
        self.assertTrue(Path(r["backup"]).is_file())
        self.assertIn("Copy-Item", (Path(r["out_dir"]) / "RESTORE.txt").read_text(encoding="utf-8"))

    def test_rename_a_folder_and_a_playlist(self):
        self.assertTrue(self._change({"op": "rename", "id": "10", "name": "Fases"})["passed"])
        self.assertTrue(self._change({"op": "rename", "id": "20", "name": "Sin escuchar"})["passed"])
        self.assertEqual(self._names("root")[:2], ["Fases", "Sin escuchar"])
        self.assertEqual(self._names("10"), ["Closing", "Warm"])

    def test_move_into_a_folder_and_out_again_keeps_both_places_in_step(self):
        songs = self._songs()
        self.assertTrue(self._change({"op": "move", "id": "20", "parentId": "10"})["passed"])
        self.assertEqual(self._names("10"), ["Closing", "Warm", "Nuevos"])
        self.assertEqual(self._xml_parent("20"), "A")
        self.assertTrue(self._change({"op": "move", "id": "20", "parentId": None})["passed"])
        self.assertEqual(self._names("root"), ["Todo", "Loops", "Vacia", "Otra", "Nuevos"])
        self.assertEqual(self._xml_parent("20"), "0")
        self.assertEqual(self._songs(), songs)

    def test_a_gap_in_the_numbering_still_leaves_it_at_the_end(self):
        self._build({**TREE, "12": ("Warm", 0, "10", 9), "50": ("Otra", 1, "root", 12)})
        self.assertTrue(self._change({"op": "move", "id": "20", "parentId": "10"})["passed"])
        self.assertEqual(self._names("10"), ["Closing", "Warm", "Nuevos"])
        self.assertTrue(self._change({"op": "create_folder", "name": "Sets"})["passed"])
        self.assertEqual(self._names("root")[-1], "Sets")

    def test_delete_folder_moves_the_playlists_out_and_keeps_them(self):
        songs = self._songs()
        r = self._change({"op": "delete_folder", "id": "10", "expected": ["11", "12"]})
        self.assertTrue(r["passed"], r)
        self.assertEqual(self._names("root"), ["Nuevos", "Loops", "Vacia", "Otra", "Closing", "Warm"])
        self.assertEqual(self._songs(), songs)
        self.assertNotIn("A", pf.read_xml(self.xml_path))
        self.assertEqual([self._xml_parent("11"), self._xml_parent("12")], ["0", "0"])

    def test_delete_an_empty_folder(self):
        self.assertTrue(self._change({"op": "delete_folder", "id": "40", "expected": []})["passed"])
        self.assertNotIn("Vacia", self._names("root"))

    def test_delete_refuses_when_the_folder_is_not_what_the_screen_showed(self):
        self._refused("CHANGED_IN_REKORDBOX", {"op": "delete_folder", "id": "10", "expected": ["11"]})

    def test_delete_refuses_a_folder_with_a_smart_list(self):
        self._refused("SMART_LIST_INSIDE", {"op": "delete_folder", "id": "50", "expected": ["51"]})

    def test_delete_a_playlist_takes_its_lines_and_no_track(self):
        r = self._change({"op": "delete_playlist", "id": "11", "expected": ["A", "B"]})
        self.assertTrue(r["passed"], r)
        self.assertEqual(self._names("10"), ["Warm"])
        self.assertEqual(self._songs(), [("12", "C", 3), ("31", "A", 4)])
        self.assertNotIn("B", pf.read_xml(self.xml_path))
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            self.assertEqual(sorted(c.ID for c in db.session.query(tables.DjmdContent).all()), ["A", "B", "C"])
        finally:
            sync._release_db(db)

    def test_delete_a_playlist_refuses_what_it_must(self):
        self._refused("CHANGED_IN_REKORDBOX", {"op": "delete_playlist", "id": "11", "expected": ["A"]})
        self._refused("LOOPS_PROTECTED", {"op": "delete_playlist", "id": "31", "expected": ["A"]})
        self._refused("NOT_A_NORMAL_PLAYLIST", {"op": "delete_playlist", "id": "10", "expected": []})
        self._refused("NOT_A_NORMAL_PLAYLIST", {"op": "delete_playlist", "id": "51", "expected": []})
        self._open_rekordbox = True
        self._refused("REKORDBOX_OPEN", {"op": "delete_playlist", "id": "11", "expected": ["A", "B"]})

    def test_loops_is_never_touched(self):
        for op in ({"op": "rename", "id": "30", "name": "X"}, {"op": "rename", "id": "31", "name": "X"},
                   {"op": "move", "id": "31", "parentId": None}, {"op": "move", "id": "20", "parentId": "30"},
                   {"op": "delete_folder", "id": "30", "expected": ["31"]}):
            with self.subTest(op=op):
                self._refused("LOOPS_PROTECTED", op)
        self._refused("LOOPS_NAME", {"op": "rename", "id": "40", "name": "loops"})

    def test_a_folder_named_loops_is_protected_even_if_pha_did_not_make_it(self):
        with self.assertRaises(pf.PlaylistEditError) as caught:
            pf.change(self.db_path, {"op": "delete_folder", "id": "30", "expected": ["31"]}, apply=True, loops_state={})
        self.assertEqual(caught.exception.code, "LOOPS_PROTECTED")

    def test_names(self):
        self._refused("EMPTY_NAME", {"op": "create_folder", "name": "  "})
        self._refused("INVALID_NAME", {"op": "create_folder", "name": "a > b"})
        self._refused("NAME_ALREADY_EXISTS", {"op": "create_folder", "name": "Nuevos"})
        self._refused("NAME_ALREADY_EXISTS", {"op": "rename", "id": "11", "name": "Warm"})
        self._refused("NOTHING_TO_DO", {"op": "rename", "id": "11", "name": "Closing"})
        self._refused("NOTHING_TO_DO", {"op": "move", "id": "11", "parentId": "10"})

    def test_moving_next_to_the_same_name_is_refused(self):
        self._build({**TREE, "60": ("Warm", 0, "root", 6)})
        self._refused("NAME_ALREADY_EXISTS", {"op": "move", "id": "12", "parentId": None})
        self._refused("NAME_ALREADY_EXISTS", {"op": "delete_folder", "id": "10", "expected": ["11", "12"]})

    def test_rekordbox_open_writes_nothing(self):
        self._open_rekordbox = True
        self._refused("REKORDBOX_OPEN", {"op": "create_folder", "name": "Sets"})
        self.assertEqual(list(self.tmp.glob("*.bak")), [])

    def test_anything_else_changing_undoes_the_whole_write(self):
        real = pf._apply_in_session

        def and_something_else(db, tables_, steps):
            made = real(db, tables_, steps)
            db.session.query(tables_.DjmdContent).filter_by(ID="A").one().Title = "tocado"
            db.session.flush()
            return made

        pf._apply_in_session = and_something_else
        self.addCleanup(setattr, pf, "_apply_in_session", real)
        xml_before = self.xml_path.read_bytes()
        with self.assertRaises(pf.PlaylistEditError) as caught:
            self._change({"op": "move", "id": "20", "parentId": "10"})
        self.assertEqual(caught.exception.code, "PRE_COMMIT_CHECK_FAILED")
        self.assertIn("djmdContent", str(caught.exception))
        self.assertEqual(self._names("root")[:2], ["Todo", "Nuevos"])
        self.assertEqual(self.xml_path.read_bytes(), xml_before)

    def test_dry_run_writes_nothing(self):
        before = self.db_path.read_bytes()
        r = pf.change(self.db_path, {"op": "delete_folder", "id": "10", "expected": ["11", "12"]}, loops_state=LOOPS)
        self.assertEqual(r["moved"], ["11", "12"])
        self.assertEqual(self.db_path.read_bytes(), before)

    def test_where_a_waiting_track_goes_after_a_change(self):
        before = ({"11": "Todo > Closing", "20": "Nuevos"}, {"10": "Todo"})
        renamed = ({"11": "Fases > Closing", "20": "Nuevos"}, {"10": "Fases"})
        deleted = ({"11": "Closing", "20": "Nuevos"}, {})
        carry = pf.carried_destination
        self.assertEqual(carry("Todo > Closing", before, renamed), "Fases > Closing")
        self.assertEqual(carry("Todo > Sin crear", before, renamed), "Fases > Sin crear")
        self.assertEqual(carry("Todo > Sin crear", before, deleted), "Sin crear")
        self.assertEqual(carry("Todo > Closing", before, deleted), "Closing")
        self.assertEqual(carry("Nuevos", before, renamed), "Nuevos")
        self.assertEqual(carry("Algo nuevo", before, renamed), "Algo nuevo")


class ReviewApiFolderTests(Library):
    """The `playlist-folders` command of review_api.py: the guards the screen relies on, and the waiting tracks."""

    def setUp(self):
        super().setUp()
        import review_api as api
        from src.track_registry import TrackRegistry
        self.api, self.TrackRegistry = api, TrackRegistry
        self.registry_path = self.tmp / "track_registry.json"
        for target, name, value in ((api, "DB", self.db_path), (api.pl, "REGISTRY_PATH", self.registry_path),
                                    (api.lpw, "load_state", lambda *a, **k: LOOPS), (pf, "OUT_ROOT", self.tmp / "out")):
            self.addCleanup(setattr, target, name, getattr(target, name))
            setattr(target, name, value)

    def _waiting(self, playlist, sent=False):
        audio = self.tmp / f"{len(list(self.tmp.glob('*.wav')))}.wav"
        audio.write_bytes(b"x")
        registry = self.TrackRegistry.load(self.registry_path)
        entry, _ = registry.register_import(source_platform="bandcamp", ingest_method="bandcamp_import", source_url=None,
                                            current_audio_path=str(audio), rating=3, color="green", playlist_name=playlist)
        if sent:
            registry.set_discover_rekordbox_status(entry.registry_track_id, "analyzed")
        return entry.registry_track_id

    def _chosen(self, rid):
        return self.TrackRegistry.load(self.registry_path).get_track(rid).discover_classification.playlist_name

    def test_command_refusals_write_nothing(self):
        before = self.db_path.read_bytes()
        good = {"op": "create_folder", "name": "Sets", "confirm": True}
        for req, code in (({**good, "confirm": False}, "CONFIRM_REQUIRED"), ({**good, "op": "borrar"}, "BAD_REQUEST"),
                          ({"op": "delete_folder", "id": "10", "confirm": True}, "BAD_REQUEST"),
                          ({"op": "move", "id": 11, "confirm": True}, "BAD_REQUEST"),
                          ({"op": "rename", "id": "31", "name": "X", "confirm": True}, "LOOPS_PROTECTED")):
            with self.assertRaises(self.api.ApiError) as caught:
                self.api.cmd_playlist_folders(req)
            self.assertEqual(caught.exception.code, code, req)
        self._open_rekordbox = True
        with self.assertRaises(self.api.ApiError) as caught:
            self.api.cmd_playlist_folders(good)
        self.assertEqual(caught.exception.code, "REKORDBOX_OPEN")
        self.assertIn("Cerrá Rekordbox", str(caught.exception.message))
        self.assertEqual(self.db_path.read_bytes(), before)

    def test_a_waiting_track_follows_its_playlist_and_a_sent_one_is_left_alone(self):
        waiting, sent = self._waiting("Todo > Closing"), self._waiting("Todo > Closing", sent=True)
        r = self.api.cmd_playlist_folders({"op": "rename", "id": "10", "name": "Fases", "confirm": True})
        self.assertEqual(r["carried"], 1)
        self.assertEqual((self._chosen(waiting), self._chosen(sent)), ("Fases > Closing", "Todo > Closing"))
        self.api.cmd_playlist_folders({"op": "delete_folder", "id": "10", "expected": ["11", "12"], "confirm": True})
        self.assertEqual(self._chosen(waiting), "Closing")

    def test_a_track_waiting_for_a_deleted_playlist_is_left_with_none(self):
        waiting, other = self._waiting("Todo > Closing"), self._waiting("Todo > Warm")
        r = self.api.cmd_playlist_folders({"op": "delete_playlist", "id": "11", "expected": ["A", "B"], "confirm": True})
        self.assertEqual(r["carried"], 1)
        self.assertEqual((self._chosen(waiting), self._chosen(other)), (None, "Todo > Warm"))

    def test_no_new_playlist_inside_loops(self):
        with self.assertRaises(self.api.ApiError) as caught:
            self.api.cmd_playlist_create({"name": "Mía", "parentId": "30", "order": [], "confirm": True})
        self.assertEqual(caught.exception.code, "LOOPS_PROTECTED")


if __name__ == "__main__":
    unittest.main()
