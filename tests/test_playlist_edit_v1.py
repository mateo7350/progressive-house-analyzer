"""Tests for scripts/rekordbox_writers/playlist_edit_v1.py (P2: create / reorder / remove / add in a Rekordbox playlist).

Every test builds an isolated SQLite database with pyrekordbox's own schema in a temp folder - NEVER the real master.db.
Rekordbox-open is simulated through sync._db_modules()'s pid checker only.

    .venv-rekordbox-audit/Scripts/python.exe -m unittest tests.test_playlist_edit_v1 -v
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

    import playlist_edit_v1 as pe
    import rekordbox_sync as sync
    from test_delete_track_v1 import _remove_test_folder, make_row
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv-rekordbox-audit (not .venv)")


class PlaylistEditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pha_playlist_edit_test_"))
        self.addCleanup(_remove_test_folder, self.tmp)
        self.db_path = self.tmp / "test_master.db"
        self.assertNotEqual(self.db_path, sync.DB)
        self.db_path.touch()
        pe._TEST_UNLOCK_FALSE = True
        self.addCleanup(setattr, pe, "_TEST_UNLOCK_FALSE", False)
        # the real master.db lets a playlist have no image / smart list; pyrekordbox's from-scratch schema says NOT NULL
        for model in (tables.DjmdPlaylist, tables.DjmdSongPlaylist):
            for col in model.__table__.columns:
                if not col.primary_key and not col.nullable and col.name in ("ImagePath", "SmartList", "usn", "rb_local_usn"):
                    self.addCleanup(setattr, col, "nullable", False)
                    col.nullable = True
        seed = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        tables.Base.metadata.create_all(seed.engine)
        now = datetime.now(timezone.utc)
        seed.add(make_row(tables.AgentRegistry, registry_id="localUpdateCount", int_1=0, created_at=now, updated_at=now))
        seed.session.commit()
        sync._release_db(seed)
        self._open_rekordbox = False
        orig = sync._db_modules
        sync._db_modules = lambda: (Rekordbox6Database, tables, (lambda: 4242 if self._open_rekordbox else 0))
        self.addCleanup(setattr, sync, "_db_modules", orig)
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            for cid in "ABCDEF":
                db.add(make_row(tables.DjmdContent, ID=cid, FolderPath=f"C:/x/{cid}.wav", Title=f"T{cid}"))
            db.add(make_row(tables.DjmdPlaylist, ID="other", Name="Other", Attribute=0, ParentID="root", SmartList="0", Seq=1))
            db.add(make_row(tables.DjmdPlaylist, ID="folder", Name="Folder", Attribute=1, ParentID="root", SmartList="0", Seq=2))
            db.add(make_row(tables.DjmdPlaylist, ID="smart", Name="Smart", Attribute=4, ParentID="root", SmartList="x", Seq=3))
            db.flush()
            for i, cid in enumerate("AB", 1):
                db.add(make_row(tables.DjmdSongPlaylist, ID=f"o{i}", PlaylistID="other", ContentID=cid, TrackNo=i))
            db.commit()
        finally:
            sync._release_db(db)

    def _order(self, playlist_id):
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            songs = sorted(db.session.query(tables.DjmdSongPlaylist).filter_by(PlaylistID=playlist_id).all(), key=lambda s: s.TrackNo)
            return [(s.TrackNo, s.ContentID) for s in songs]
        finally:
            sync._release_db(db)

    def _edit(self, order, **kw):
        return pe.edit_playlist(self.db_path, list(order), apply=True, out_root=self.tmp / "out", **kw)

    def test_create_then_move_remove_add_each_end_numbered_1_to_n(self):
        r = self._edit("ABCDE", create_name="Prueba")
        self.assertTrue(r["passed"])
        pid = r["playlist_id"]
        self.assertEqual(self._order(pid), [(1, "A"), (2, "B"), (3, "C"), (4, "D"), (5, "E")])
        for want in ("DABCE", "DACE", "DFACE"):
            r = self._edit(want, playlist_id=pid)
            self.assertTrue(r["passed"], r)
            self.assertEqual(self._order(pid), [(i, c) for i, c in enumerate(want, 1)])

    def test_the_other_playlist_and_every_track_stay_identical(self):
        before = self._order("other")
        r = self._edit("CBA", create_name="Prueba")
        self.assertTrue(r["passed"])
        self.assertEqual(self._order("other"), before)

    def test_dry_run_writes_nothing(self):
        import hashlib
        sha = hashlib.sha256(self.db_path.read_bytes()).hexdigest()
        r = pe.edit_playlist(self.db_path, ["A", "B"], create_name="Prueba")
        self.assertEqual(r["mode"], "dry-run")
        self.assertEqual(hashlib.sha256(self.db_path.read_bytes()).hexdigest(), sha)
        self.assertEqual(list(self.tmp.glob("*.bak")), [])

    def test_rekordbox_open_blocks_before_any_backup_or_write(self):
        self._open_rekordbox = True
        with self.assertRaises(pe.PlaylistEditError) as cm:
            self._edit("AB", create_name="Prueba")
        self.assertEqual(cm.exception.code, "REKORDBOX_OPEN")
        self.assertEqual(list(self.tmp.glob("*.bak")), [])

    def test_refuses_folders_smart_lists_unknown_tracks_duplicates_and_existing_names(self):
        for kw, order, code in (({"playlist_id": "folder"}, "A", "NOT_A_NORMAL_PLAYLIST"),
                                ({"playlist_id": "smart"}, "A", "NOT_A_NORMAL_PLAYLIST"),
                                ({"playlist_id": "nope"}, "A", "PLAYLIST_NOT_FOUND"),
                                ({"create_name": "P"}, "AZ", "CONTENT_NOT_FOUND"),
                                ({"create_name": "P"}, "AA", "DUPLICATE_CONTENT_IN_ORDER"),
                                ({"create_name": "Other"}, "A", "NAME_ALREADY_EXISTS"),
                                ({"create_name": "P", "parent_id": "other"}, "A", "PARENT_NOT_A_FOLDER")):
            with self.assertRaises(pe.PlaylistEditError, msg=code) as cm:
                self._edit(order, **kw)
            self.assertEqual(cm.exception.code, code)
        self.assertEqual(list(self.tmp.glob("*.bak")), [])

    def test_loops_is_never_edited_by_this_writer_whatever_the_screen_asks(self):
        """PHA's "Loops": the folder, what is inside and the playlists PHA made for it (also one moved out of the folder)."""
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            db.add(make_row(tables.DjmdPlaylist, ID="loops", Name="Loops", Attribute=1, ParentID="root", SmartList="0", Seq=4))
            db.add(make_row(tables.DjmdPlaylist, ID="naranja", Name="Naranja", Attribute=0, ParentID="loops", SmartList="0", Seq=1))
            db.add(make_row(tables.DjmdPlaylist, ID="moved", Name="Azul", Attribute=0, ParentID="root", SmartList="0", Seq=5))
            db.flush()
            db.add(make_row(tables.DjmdSongPlaylist, ID="n1", PlaylistID="naranja", ContentID="A", TrackNo=1))
            db.commit()
        finally:
            sync._release_db(db)
        state = {"folder_id": "loops", "playlists": {"0": "naranja", "3": "moved"}}
        for kw, order in (({"playlist_id": "naranja"}, "AB"),   # add
                          ({"playlist_id": "naranja"}, ""),     # take out
                          ({"playlist_id": "moved"}, "A"),      # PHA's, out of the folder
                          ({"create_name": "Otra", "parent_id": "loops"}, "A")):
            for loops_state in (state, None) if kw.get("playlist_id") != "moved" else (state,):
                with self.assertRaises(pe.PlaylistEditError) as cm:
                    self._edit(order, loops_state=loops_state, **kw)
                self.assertEqual(cm.exception.code, "LOOPS_PROTECTED", (kw, loops_state))
        self.assertEqual(list(self.tmp.glob("*.bak")), [])
        self.assertEqual(self._order("naranja"), [(1, "A")])
        self.assertTrue(self._edit("BA", playlist_id="other", loops_state=state)["passed"])

    def test_a_failed_check_before_the_commit_rolls_everything_back(self):
        import hashlib
        sha = hashlib.sha256(self.db_path.read_bytes()).hexdigest()
        original = pe._verify_target
        pe._verify_target = lambda *a, **k: ["FORCED"]
        self.addCleanup(setattr, pe, "_verify_target", original)
        with self.assertRaises(pe.PlaylistEditError) as cm:
            self._edit("ABC", create_name="Prueba")
        self.assertEqual(cm.exception.code, "PRE_COMMIT_CHECK_FAILED")
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            self.assertEqual(db.session.query(tables.DjmdPlaylist).filter_by(Name="Prueba").count(), 0)
        finally:
            sync._release_db(db)
        self.assertEqual(hashlib.sha256(self.db_path.read_bytes()).hexdigest(), sha)


class CreatePlaylistTests(PlaylistEditTests):
    def test_creates_an_empty_playlist_and_one_inside_a_folder(self):
        r = self._edit([], create_name="Vacia")
        self.assertTrue(r["passed"])
        self.assertEqual(self._order(r["playlist_id"]), [])
        r = self._edit("CA", create_name="  Dentro  ", parent_id="folder")
        self.assertTrue(r["passed"])
        self.assertEqual(self._order(r["playlist_id"]), [(1, "C"), (2, "A")])
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            row = db.session.query(tables.DjmdPlaylist).filter_by(ID=r["playlist_id"]).one()
            self.assertEqual((row.Name, row.ParentID, int(row.Attribute)), ("Dentro", "folder", 0))
        finally:
            sync._release_db(db)

    def test_the_same_name_is_fine_in_another_folder_but_not_in_the_same_one(self):
        self.assertTrue(self._edit("A", create_name="Otra", parent_id="folder")["passed"])
        with self.assertRaises(pe.PlaylistEditError) as cm:
            self._edit("B", create_name="Otra", parent_id="folder")
        self.assertEqual(cm.exception.code, "NAME_ALREADY_EXISTS")
        self.assertTrue(self._edit("B", create_name="Otra")["passed"])

    def test_names_that_cannot_be_a_destination_are_refused(self):
        for name, code in (("  ", "EMPTY_NAME"), ("a > b", "INVALID_NAME"), ("x" * 121, "INVALID_NAME")):
            with self.assertRaises(pe.PlaylistEditError) as cm:
                self._edit("A", create_name=name)
            self.assertEqual(cm.exception.code, code)


class ReviewApiPlaylistEditTests(PlaylistEditTests):
    """The `playlist-edit` command of review_api.py: the guards the screen relies on."""

    def setUp(self):
        super().setUp()
        import review_api as api
        self.api = api
        self.addCleanup(setattr, api, "DB", api.DB)
        api.DB = self.db_path

    def _req(self, **kw):
        return {"playlistId": "other", "order": ["B", "A"], "expectedBefore": ["A", "B"], "confirm": True, **kw}

    def test_refuses_without_confirm_with_a_bad_request_or_a_stale_view(self):
        for kw, code in (({"confirm": False}, "CONFIRM_REQUIRED"), ({"order": "BA"}, "BAD_REQUEST"), ({"playlistId": ""}, "BAD_REQUEST"),
                         ({"expectedBefore": ["B", "A"]}, "PLAYLIST_CHANGED")):
            with self.assertRaises(self.api.ApiError) as cm:
                self.api.cmd_playlist_edit(self._req(**kw))
            self.assertEqual(cm.exception.code, code)
        self.assertEqual(self._order("other"), [(1, "A"), (2, "B")])
        self.assertEqual(list(self.tmp.glob("*.bak")), [])

    def test_rekordbox_open_is_refused_in_spanish_and_writes_nothing(self):
        self._open_rekordbox = True
        with self.assertRaises(self.api.ApiError) as cm:
            self.api.cmd_playlist_edit(self._req())
        self.assertEqual(cm.exception.code, "REKORDBOX_OPEN")
        self.assertIn("Cerrá Rekordbox", cm.exception.message)
        self.assertEqual(self._order("other"), [(1, "A"), (2, "B")])

    def test_create_refuses_without_confirm_a_bad_request_a_repeated_name_and_an_open_rekordbox(self):
        req = {"name": "Nueva", "parentId": None, "order": ["A"], "confirm": True}
        for kw, code in (({"confirm": False}, "CONFIRM_REQUIRED"), ({"name": 5}, "BAD_REQUEST"), ({"order": "A"}, "BAD_REQUEST"),
                         ({"name": "Other"}, "NAME_ALREADY_EXISTS"), ({"parentId": "other"}, "PARENT_NOT_A_FOLDER")):
            with self.assertRaises(self.api.ApiError) as cm:
                self.api.cmd_playlist_create({**req, **kw})
            self.assertEqual(cm.exception.code, code)
        self._open_rekordbox = True
        with self.assertRaises(self.api.ApiError) as cm:
            self.api.cmd_playlist_create(req)
        self.assertIn("Cerrá Rekordbox", cm.exception.message)
        self.assertEqual(list(self.tmp.glob("*.bak")), [])

    def test_create_makes_it_and_says_where(self):
        out = self.api.cmd_playlist_create({"name": "Nueva", "parentId": "folder", "order": ["B", "A"], "confirm": True})
        self.assertEqual((out["ok"], out["parentId"], out["order"]), (True, "folder", ["B", "A"]))
        self.assertEqual(self._order(out["playlistId"]), [(1, "B"), (2, "A")])

    def test_add_puts_tracks_at_the_end_and_touches_nothing_else(self):
        out = self.api.cmd_playlist_add({"playlistId": "other", "add": ["D", "C"], "expectedBefore": ["A", "B"], "confirm": True})
        self.assertEqual((out["ok"], out["added"]), (True, ["D", "C"]))
        self.assertEqual(self._order("other"), [(1, "A"), (2, "B"), (3, "D"), (4, "C")])

    def test_add_refuses_a_track_already_there_a_stale_view_no_confirm_and_nothing_to_add(self):
        req = {"playlistId": "other", "add": ["C"], "expectedBefore": ["A", "B"], "confirm": True}
        for kw, code in (({"add": ["B"]}, "ALREADY_IN_PLAYLIST"), ({"add": ["C", "C"]}, "ALREADY_IN_PLAYLIST"), ({"expectedBefore": ["B", "A"]}, "PLAYLIST_CHANGED"),
                         ({"confirm": False}, "CONFIRM_REQUIRED"), ({"add": []}, "BAD_REQUEST"), ({"playlistId": "folder"}, "NOT_A_NORMAL_PLAYLIST")):
            with self.assertRaises(self.api.ApiError) as cm:
                self.api.cmd_playlist_add({**req, **kw})
            self.assertEqual(cm.exception.code, code, kw)
        self.assertEqual(self._order("other"), [(1, "A"), (2, "B")])
        self.assertEqual(list(self.tmp.glob("*.bak")), [])

    def test_add_with_rekordbox_open_says_so_in_spanish(self):
        self._open_rekordbox = True
        with self.assertRaises(self.api.ApiError) as cm:
            self.api.cmd_playlist_add({"playlistId": "other", "add": ["C"], "expectedBefore": ["A", "B"], "confirm": True})
        self.assertIn("Cerrá Rekordbox", cm.exception.message)

    def test_the_destinations_of_an_import_leave_loops_and_what_is_in_it_out(self):
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            db.add(make_row(tables.DjmdPlaylist, ID="loops", Name="Loops", Attribute=1, ParentID="root", SmartList="0", Seq=4))
            db.add(make_row(tables.DjmdPlaylist, ID="naranja", Name="Naranja", Attribute=0, ParentID="loops", SmartList="0", Seq=1))
            db.add(make_row(tables.DjmdPlaylist, ID="moved", Name="Azul", Attribute=0, ParentID="root", SmartList="0", Seq=5))
            db.commit()
        finally:
            sync._release_db(db)
        state = self.api.lpw.load_state
        self.api.lpw.load_state = lambda *a, **k: {"folder_id": "loops", "playlists": {"3": "moved"}}
        self.addCleanup(setattr, self.api.lpw, "load_state", state)
        opened = self.api._open_db  # the test database is not encrypted, like the writer opens it in these tests
        self.api._open_db = lambda: (Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False), tables, 0)
        self.addCleanup(setattr, self.api, "_open_db", opened)
        out = self.api.cmd_playlists({})
        self.assertEqual([p["id"] for p in out["playlists"]], ["other"])
        self.assertEqual([f["id"] for f in out["folders"]], ["folder"])

    def test_moves_and_removes(self):
        out = self.api.cmd_playlist_edit(self._req(order=["B"]))
        self.assertEqual((out["ok"], out["order"], out["removed"]), (True, ["B"], ["A"]))
        self.assertEqual(self._order("other"), [(1, "B")])


if __name__ == "__main__":
    unittest.main()
