"""loop_playlists_write_v1: the folder "Loops" and its playlists, written like every master.db write - on an isolated
SQLite database built with pyrekordbox's own schema, NEVER the real master.db. Run with .venv-rekordbox-audit."""
from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from pyrekordbox.db6 import tables
    from pyrekordbox.db6.database import Rekordbox6Database

    import loop_playlists_v1 as lp
    import loop_playlists_write_v1 as lw
    import playlist_edit_v1 as pe
    import rekordbox_sync as sync
    import test_playlist_edit_v1 as tpe
    from test_delete_track_v1 import _remove_test_folder  # noqa: F401
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv-rekordbox-audit (not .venv)")


class LoopPlaylistsWriteTests(unittest.TestCase):
    def setUp(self):
        tpe.PlaylistEditTests.setUp(self)           # the same isolated database: tracks A-F, "Other", a folder, a smart list
        self.state_dir = self.tmp / "state"
        self.out = self.tmp / "out"

    def _write(self, desired, apply=True):
        return lw.write(self.db_path, desired, apply=apply, state_dir=self.state_dir, out_root=self.out)

    def _tree(self):
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            rows = db.session.query(tables.DjmdPlaylist).all()
            songs = db.session.query(tables.DjmdSongPlaylist).all()
            return ({r.ID: (r.Name, r.ParentID, int(r.Attribute)) for r in rows},
                    {p: [s.ContentID for s in sorted((s for s in songs if s.PlaylistID == p), key=lambda s: s.TrackNo)]
                     for p in {s.PlaylistID for s in songs}})
        finally:
            sync._release_db(db)

    def _by_hand(self, playlist_id, order):
        """What a person does in Rekordbox: PHA's own playlist editor refuses to touch "Loops"."""
        db = pe._open(Rekordbox6Database, self.db_path)
        try:
            pe._apply_in_session(db, tables, pe.plan_edit(db.session, tables, order, playlist_id, None, None))
            db.commit()
        finally:
            sync._release_db(db)

    def test_dry_run_writes_nothing(self):
        sha = hashlib.sha256(self.db_path.read_bytes()).hexdigest()
        r = self._write({0: ["A", "B"], 1: ["C"]}, apply=False)
        self.assertEqual([i["status"] for i in r["plan"]["items"]], ["create", "create"])
        self.assertEqual(r["plan"]["folder"]["action"], "create")
        self.assertEqual(hashlib.sha256(self.db_path.read_bytes()).hexdigest(), sha)
        self.assertEqual(list(self.tmp.glob("*.bak")), [])
        self.assertFalse(lw.state_path(self.state_dir).exists())

    def test_first_write_makes_the_folder_and_the_playlists_in_order_and_keeps_everything_else(self):
        before_playlists, before_songs = self._tree()
        r = self._write({0: ["A", "B", "C"], 2: ["D"]})
        self.assertTrue(r["passed"], r.get("post_problems"))
        playlists, songs = self._tree()
        folder = r["folder_id"]
        self.assertEqual(playlists[folder], ("Loops", "root", 1))
        by_name = {v[0]: k for k, v in playlists.items() if v[1] == folder}
        self.assertEqual(set(by_name), {"Naranja", "Celeste"})
        self.assertEqual(songs[by_name["Naranja"]], ["A", "B", "C"])
        self.assertEqual(songs[by_name["Celeste"]], ["D"])
        for k, v in before_playlists.items():                       # nothing that was there moved
            self.assertEqual(playlists[k], v)
        self.assertEqual(songs["other"], before_songs["other"])
        state = lw.load_state(self.state_dir)
        self.assertEqual((state["folder_id"], state["written"]), (folder, {"0": ["A", "B", "C"], "2": ["D"]}))
        self.assertTrue(list(self.out.glob("*/RESTORE.txt")) and list(self.tmp.glob("master.db.pha_loops_*.bak")))

    def test_a_second_write_updates_by_id_and_reports_what_was_taken_out_with_titles(self):
        first = self._write({0: ["A", "B", "C"]})
        again = self._write({0: ["A", "B", "C"]})
        self.assertEqual(again["plan"]["items"][0]["status"], "unchanged")
        r = self._write({0: ["C", "A", "D"]})
        item = r["plan"]["items"][0]
        self.assertEqual((item["status"], item["added"], item["removed"], item["removed_titles"]), ("update", ["D"], ["B"], ["TB"]))
        _, songs = self._tree()
        self.assertEqual(songs[item["playlist_id"]], ["C", "A", "D"])
        self.assertEqual(r["folder_id"], first["folder_id"])          # same folder, never a second one
        self.assertEqual(sum(1 for v in self._tree()[0].values() if v[0] == "Loops"), 1)

    def test_a_playlist_edited_by_hand_is_not_touched_but_the_others_are(self):
        self._write({0: ["A", "B"], 1: ["C", "D"]})
        pid = lw.load_state(self.state_dir)["playlists"]["0"]
        self._by_hand(pid, ["B", "A"])   # mate reordered it
        r = self._write({0: ["A", "B", "E"], 1: ["C", "D", "E"]})
        status = {i["loop"]: i["status"] for i in r["plan"]["items"]}
        self.assertEqual(status, {0: "edited_by_hand", 1: "update"})
        _, songs = self._tree()
        self.assertEqual(songs[pid], ["B", "A"])                      # his order stays
        self.assertEqual(lw.load_state(self.state_dir)["written"]["0"], ["A", "B"])   # not claimed as written

    def test_a_playlist_deleted_by_hand_is_not_made_again(self):
        self._write({0: ["A"], 1: ["B"]})
        pid = lw.load_state(self.state_dir)["playlists"]["1"]
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            db.delete_playlist(db.session.query(tables.DjmdPlaylist).filter_by(ID=pid).one())
            db.commit()
        finally:
            sync._release_db(db)
        r = self._write({0: ["A", "C"], 1: ["B"]})
        self.assertEqual({i["loop"]: i["status"] for i in r["plan"]["items"]}, {0: "update", 1: "deleted_by_hand"})
        self.assertEqual(sum(1 for v in self._tree()[0].values() if v[0] == "Amarillo"), 0)

    def _set_name(self, playlist_id, name):
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            db.rename_playlist(db.session.query(tables.DjmdPlaylist).filter_by(ID=playlist_id).one(), name)
            db.commit()
        finally:
            sync._release_db(db)

    def _legacy_state(self):
        state = lw.load_state(self.state_dir)
        state.pop("names", None)                       # a state written before the names were remembered
        lw.save_state(state, self.state_dir)
        return state

    def test_a_playlist_that_still_has_the_name_pha_gave_it_is_renamed_to_the_new_one(self):
        self._write({0: ["A"], 1: ["B"]})
        state = self._legacy_state()
        for loop, old in (("0", "Naranja · 9–10"), ("1", "Amarillo · 11–12")):
            self._set_name(state["playlists"][loop], old)
        self.assertEqual(lw.outdated({0: ["A"], 1: ["B"]}, lw.load_state(self.state_dir)), {0: {"added": 0, "removed": 0}, 1: {"added": 0, "removed": 0}})
        dry = self._write({0: ["A"], 1: ["B"]}, apply=False)
        self.assertEqual([(i["status"], i["rename"]) for i in dry["plan"]["items"]],
                         [("unchanged", {"from": "Naranja · 9–10", "to": "Naranja"}), ("unchanged", {"from": "Amarillo · 11–12", "to": "Amarillo"})])
        before_playlists, before_songs = self._tree()
        r = self._write({0: ["A"], 1: ["B"]})
        self.assertTrue(r["passed"], r.get("post_problems"))
        playlists, songs = self._tree()
        self.assertEqual({playlists[state["playlists"][k]][0] for k in "01"}, {"Naranja", "Amarillo"})
        self.assertEqual(songs, before_songs)                                   # no track moved
        for k, v in before_playlists.items():
            if k not in state["playlists"].values():
                self.assertEqual(playlists[k], v)
        self.assertEqual(lw.load_state(self.state_dir)["names"], {"0": "Naranja", "1": "Amarillo"})
        self.assertEqual(lw.outdated({0: ["A"], 1: ["B"]}, lw.load_state(self.state_dir)), {})
        again = self._write({0: ["A"], 1: ["B"]}, apply=False)
        self.assertEqual([i["rename"] for i in again["plan"]["items"]], [None, None])

    def test_a_playlist_mate_renamed_by_hand_keeps_his_name(self):
        self._write({0: ["A"]})
        state = self._legacy_state()
        self._set_name(state["playlists"]["0"], "Mi lista de naranja")
        r = self._write({0: ["A", "B"]})
        self.assertTrue(r["passed"])
        self.assertIsNone(r["plan"]["items"][0]["rename"])
        self.assertEqual(self._tree()[0][state["playlists"]["0"]][0], "Mi lista de naranja")
        self.assertEqual(self._tree()[1][state["playlists"]["0"]], ["A", "B"])         # its content was still updated

    def test_a_rename_that_would_repeat_a_name_inside_the_folder_is_refused_before_anything(self):
        r = self._write({0: ["A"]})
        state = self._legacy_state()
        self._set_name(state["playlists"]["0"], "Naranja · 9–10")
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            db.create_playlist("Naranja", parent=r["folder_id"])
            db.commit()
        finally:
            sync._release_db(db)
        sha = hashlib.sha256(self.db_path.read_bytes()).hexdigest()
        with self.assertRaises(pe.PlaylistEditError) as cm:
            self._write({0: ["A"]})
        self.assertEqual(cm.exception.code, "NAME_ALREADY_EXISTS")
        self.assertEqual(hashlib.sha256(self.db_path.read_bytes()).hexdigest(), sha)

    def test_a_folder_with_that_name_that_pha_did_not_make_is_never_adopted(self):
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            db.create_playlist_folder("Loops")
            db.commit()
        finally:
            sync._release_db(db)
        sha = hashlib.sha256(self.db_path.read_bytes()).hexdigest()
        with self.assertRaises(pe.PlaylistEditError) as cm:
            self._write({0: ["A"]})
        self.assertEqual(cm.exception.code, "FOLDER_NAME_TAKEN")
        self.assertEqual(hashlib.sha256(self.db_path.read_bytes()).hexdigest(), sha)

    def test_a_folder_that_vanished_stops_the_whole_write(self):
        r = self._write({0: ["A"]})
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            db.delete_playlist(db.session.query(tables.DjmdPlaylist).filter_by(ID=r["folder_id"]).one())
            db.commit()
        finally:
            sync._release_db(db)
        with self.assertRaises(pe.PlaylistEditError) as cm:
            self._write({0: ["A", "B"]})
        self.assertEqual(cm.exception.code, "FOLDER_GONE")

    def _start_over(self):
        """What start_over_v1 leaves of the loops: the ids, nothing written, fresh."""
        state = lw.load_state(self.state_dir)
        lw.save_state({"folder_id": state["folder_id"], "playlists": state["playlists"], "names": state.get("names", {}),
                       "written": {}, "written_at": None, "fresh": True}, self.state_dir)

    def test_after_starting_over_the_playlists_are_filled_again_whatever_they_hold(self):
        first = self._write({0: ["A", "B"], 1: ["C"]})
        ids = lw.load_state(self.state_dir)["playlists"]
        self._by_hand(ids["0"], ["B"])   # the old music was removed
        self._start_over()
        r = self._write({0: ["E"], 1: []})
        self.assertTrue(r["passed"], r.get("post_problems"))
        self.assertEqual([i["status"] for i in r["plan"]["items"]], ["update", "update"])
        _, songs = self._tree()
        self.assertEqual((songs[ids["0"]], songs.get(ids["1"], [])), (["E"], []))
        state = lw.load_state(self.state_dir)
        self.assertEqual((state["folder_id"], state["playlists"], state.get("fresh")), (first["folder_id"], ids, None))

    def test_after_starting_over_a_missing_folder_and_playlists_are_made_again(self):
        first = self._write({0: ["A"], 1: ["B"]})
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            for pid in [*lw.load_state(self.state_dir)["playlists"].values(), first["folder_id"]]:
                row = db.session.query(tables.DjmdPlaylist).filter_by(ID=pid).one()
                db.session.query(tables.DjmdSongPlaylist).filter_by(PlaylistID=pid).delete()
                db.session.delete(row)
            db.session.commit()
        finally:
            sync._release_db(db)
        self._start_over()
        r = self._write({0: ["C"], 1: ["D"]})
        self.assertTrue(r["passed"], r.get("post_problems"))
        self.assertEqual(r["plan"]["folder"]["action"], "create")
        self.assertEqual([i["status"] for i in r["plan"]["items"]], ["create", "create"])
        state = lw.load_state(self.state_dir)
        self.assertNotEqual(state["folder_id"], first["folder_id"])
        playlists, songs = self._tree()
        self.assertEqual([songs[state["playlists"][k]] for k in ("0", "1")], [["C"], ["D"]])
        self.assertEqual({playlists[i][1] for i in state["playlists"].values()}, {state["folder_id"]})

    def test_after_starting_over_a_folder_pha_did_not_make_is_still_not_adopted(self):
        self._write({0: ["A"]})
        state = lw.load_state(self.state_dir)
        lw.save_state({"folder_id": "nope", "playlists": {}, "written": {}, "fresh": True}, self.state_dir)
        self.assertTrue(state["folder_id"])                             # the real "Loops" is now someone else's
        with self.assertRaisesRegex(lw.PlaylistEditError, "FOLDER_NAME_TAKEN"):
            self._write({0: ["B"]})

    def test_rekordbox_open_blocks_before_any_backup(self):
        self._open_rekordbox = True
        with self.assertRaises(pe.PlaylistEditError) as cm:
            self._write({0: ["A"]})
        self.assertEqual(cm.exception.code, "REKORDBOX_OPEN")
        self.assertEqual(list(self.tmp.glob("*.bak")), [])

    def test_unknown_or_repeated_tracks_are_refused_before_anything(self):
        for desired, code in (({0: ["A", "Z"]}, "CONTENT_NOT_FOUND"), ({0: ["A", "A"]}, "DUPLICATE_CONTENT_IN_ORDER")):
            with self.assertRaises(pe.PlaylistEditError) as cm:
                self._write(desired)
            self.assertEqual(cm.exception.code, code)
        self.assertEqual(list(self.tmp.glob("*.bak")), [])

    def test_a_failed_check_before_the_commit_rolls_back_the_folder_and_every_playlist(self):
        sha = hashlib.sha256(self.db_path.read_bytes()).hexdigest()
        original = pe._verify_target
        pe._verify_target = lambda *a, **k: ["FORCED"]
        self.addCleanup(setattr, pe, "_verify_target", original)
        with self.assertRaises(pe.PlaylistEditError) as cm:
            self._write({0: ["A"], 1: ["B"]})
        self.assertEqual(cm.exception.code, "PRE_COMMIT_CHECK_FAILED")
        self.assertEqual(sum(1 for v in self._tree()[0].values() if v[0] == "Loops"), 0)
        self.assertFalse(lw.state_path(self.state_dir).exists())


class PureParts(unittest.TestCase):
    def test_desired_lists_keep_owned_empty_playlists_and_never_create_an_empty_sin_armonia(self):
        result = {k: [] for k in lp.LOOP_KEYS}
        result[0] = [{"content_id": "a"}]
        self.assertEqual(lw.desired_lists(result, {"playlists": {}}), {0: ["a"], 1: [], 2: [], 3: [], 4: [], 5: []})
        result[0] = []
        self.assertEqual(lw.desired_lists(result, {"playlists": {"sin_armonia": "9"}})[lp.SIN_ARMONIA_KEY], [])

    def test_outdated_names_what_changed_since_the_last_write(self):
        state = {"written": {"0": ["a", "b"], "1": ["c"]}}
        self.assertEqual(lw.outdated({0: ["a", "b"], 1: ["c"]}, state), {})
        self.assertEqual(lw.outdated({0: ["b", "x"], 1: ["c"], 2: []}, state), {0: {"added": 1, "removed": 1}})
        self.assertEqual(lw.outdated({2: ["z"]}, state), {2: {"added": 1, "removed": 0}})


if __name__ == "__main__":
    unittest.main()
