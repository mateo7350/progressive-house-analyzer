"""User-defined libraries (track_libraries.py): create/rename/delete, and single-or-bulk assign - a purely
organizational grouping the user owns, unrelated to the old/new/dev `source` pipeline tag used elsewhere.
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITERS = ROOT / "scripts" / "rekordbox_writers"
sys.path.insert(0, str(WRITERS))

import track_libraries as tl  # noqa: E402


class TrackLibrariesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()) / "track_libraries.json"
        self.addCleanup(lambda: self.tmp.unlink(missing_ok=True))

    def test_starts_empty_without_creating_a_file(self):
        doc = tl.list_libraries(self.tmp)
        self.assertEqual(doc, {"schema": "pha_track_libraries_v1", "libraries": [], "assignments": {}})
        self.assertFalse(self.tmp.exists())

    def test_create_then_list_roundtrip(self):
        lib = tl.create_library("Techno 2024", self.tmp)
        self.assertEqual(lib["name"], "Techno 2024")
        self.assertTrue(lib["id"])
        self.assertTrue(lib["createdAt"])
        doc = tl.list_libraries(self.tmp)
        self.assertEqual([x["id"] for x in doc["libraries"]], [lib["id"]])

    def test_create_collapses_whitespace_and_rejects_empty(self):
        lib = tl.create_library("  Warm   Up  ", self.tmp)
        self.assertEqual(lib["name"], "Warm Up")
        with self.assertRaises(ValueError):
            tl.create_library("   ", self.tmp)
        with self.assertRaises(ValueError):
            tl.create_library("", self.tmp)

    def test_create_rejects_a_name_over_the_length_limit(self):
        with self.assertRaises(ValueError):
            tl.create_library("x" * (tl.MAX_NAME_LEN + 1), self.tmp)
        tl.create_library("x" * tl.MAX_NAME_LEN, self.tmp)  # exactly at the limit is fine

    def test_create_rejects_a_case_insensitive_duplicate_name(self):
        tl.create_library("Techno", self.tmp)
        with self.assertRaises(ValueError):
            tl.create_library("techno", self.tmp)
        with self.assertRaises(ValueError):
            tl.create_library("TECHNO", self.tmp)

    def test_two_libraries_get_different_ids(self):
        a = tl.create_library("A", self.tmp)
        b = tl.create_library("B", self.tmp)
        self.assertNotEqual(a["id"], b["id"])

    def test_rename_changes_the_name_but_keeps_the_id_and_assignments(self):
        lib = tl.create_library("Old Name", self.tmp)
        tl.assign(["1"], lib["id"], self.tmp)
        renamed = tl.rename_library(lib["id"], "New Name", self.tmp)
        self.assertEqual(renamed["id"], lib["id"])
        self.assertEqual(renamed["name"], "New Name")
        doc = tl.list_libraries(self.tmp)
        self.assertEqual(doc["assignments"]["1"], lib["id"])  # unaffected by the rename

    def test_rename_rejects_colliding_with_another_librarys_name(self):
        a = tl.create_library("A", self.tmp)
        tl.create_library("B", self.tmp)
        with self.assertRaises(ValueError):
            tl.rename_library(a["id"], "b", self.tmp)

    def test_rename_to_its_own_current_name_is_fine(self):
        lib = tl.create_library("A", self.tmp)
        renamed = tl.rename_library(lib["id"], "A", self.tmp)
        self.assertEqual(renamed["name"], "A")

    def test_rename_unknown_library_raises(self):
        with self.assertRaises(ValueError):
            tl.rename_library("nope", "X", self.tmp)

    def test_delete_unknown_library_raises(self):
        with self.assertRaises(ValueError):
            tl.delete_library("nope", self.tmp)

    def test_delete_removes_the_library_and_unassigns_its_tracks_only(self):
        a = tl.create_library("A", self.tmp)
        b = tl.create_library("B", self.tmp)
        tl.assign(["1", "2"], a["id"], self.tmp)
        tl.assign(["3"], b["id"], self.tmp)
        tl.delete_library(a["id"], self.tmp)
        doc = tl.list_libraries(self.tmp)
        self.assertEqual([x["id"] for x in doc["libraries"]], [b["id"]])
        self.assertEqual(doc["assignments"], {"3": b["id"]})  # 1 and 2 are gone (back to unassigned), 3 untouched

    def test_assign_a_single_key_and_a_bulk_list_are_the_same_operation(self):
        lib = tl.create_library("A", self.tmp)
        moved = tl.assign(["1", "2", "3"], lib["id"], self.tmp)
        self.assertEqual(moved, 3)
        doc = tl.list_libraries(self.tmp)
        self.assertEqual(doc["assignments"], {"1": lib["id"], "2": lib["id"], "3": lib["id"]})

    def test_assign_none_unassigns(self):
        lib = tl.create_library("A", self.tmp)
        tl.assign(["1", "2"], lib["id"], self.tmp)
        tl.assign(["1"], None, self.tmp)
        doc = tl.list_libraries(self.tmp)
        self.assertEqual(doc["assignments"], {"2": lib["id"]})

    def test_assign_moves_a_track_from_one_library_to_another_in_one_call(self):
        a = tl.create_library("A", self.tmp)
        b = tl.create_library("B", self.tmp)
        tl.assign(["1"], a["id"], self.tmp)
        tl.assign(["1"], b["id"], self.tmp)
        doc = tl.list_libraries(self.tmp)
        self.assertEqual(doc["assignments"], {"1": b["id"]})  # exclusive membership - never in both

    def test_assign_rejects_an_unsafe_key(self):
        lib = tl.create_library("A", self.tmp)
        with self.assertRaises(ValueError):
            tl.assign(["../etc/passwd"], lib["id"], self.tmp)

    def test_assign_rejects_an_unknown_library_id(self):
        with self.assertRaises(ValueError):
            tl.assign(["1"], "nope", self.tmp)

    def test_assign_validates_the_whole_list_before_writing_anything(self):
        lib = tl.create_library("A", self.tmp)
        with self.assertRaises(ValueError):
            tl.assign(["1", "bad key"], lib["id"], self.tmp)
        doc = tl.list_libraries(self.tmp)
        self.assertEqual(doc["assignments"], {})  # "1" was never written either - all or nothing

    # ---------------------------------------------------------------- migrate_registry_key (2026-10-14 bug fix)

    def test_migrate_registry_key_moves_an_assignment_made_before_analysis(self):
        lib = tl.create_library("A", self.tmp)
        tl.assign(["registry_abc123"], lib["id"], self.tmp)
        moved = tl.migrate_registry_key("abc123", "pha_deadbeef", self.tmp)
        self.assertTrue(moved)
        doc = tl.list_libraries(self.tmp)
        self.assertEqual(doc["assignments"], {"pha_deadbeef": lib["id"]})

    def test_migrate_registry_key_is_a_noop_without_an_old_assignment(self):
        moved = tl.migrate_registry_key("abc123", "pha_deadbeef", self.tmp)
        self.assertFalse(moved)
        self.assertEqual(tl.list_libraries(self.tmp)["assignments"], {})

    def test_migrate_registry_key_never_overwrites_an_existing_new_key_assignment(self):
        a = tl.create_library("A", self.tmp)
        b = tl.create_library("B", self.tmp)
        tl.assign(["registry_abc123"], a["id"], self.tmp)
        tl.assign(["pha_deadbeef"], b["id"], self.tmp)
        moved = tl.migrate_registry_key("abc123", "pha_deadbeef", self.tmp)
        self.assertFalse(moved)
        doc = tl.list_libraries(self.tmp)
        # the old registry_ key is left exactly as it was - nothing lost, nothing silently overwritten
        self.assertEqual(doc["assignments"], {"registry_abc123": a["id"], "pha_deadbeef": b["id"]})

    # ---------------------------------------------------------------- migrate_to_content_id (2026-10-14 bug fix)

    def test_migrate_to_content_id_moves_an_assignment_made_under_the_pha_track_id_key(self):
        lib = tl.create_library("A", self.tmp)
        tl.assign(["pha_deadbeef"], lib["id"], self.tmp)
        moved = tl.migrate_to_content_id("deadbeef", "998877", self.tmp)
        self.assertTrue(moved)
        doc = tl.list_libraries(self.tmp)
        self.assertEqual(doc["assignments"], {"998877": lib["id"]})

    def test_migrate_to_content_id_is_a_noop_without_an_old_assignment(self):
        moved = tl.migrate_to_content_id("deadbeef", "998877", self.tmp)
        self.assertFalse(moved)
        self.assertEqual(tl.list_libraries(self.tmp)["assignments"], {})

    def test_migrate_to_content_id_never_overwrites_an_existing_content_id_assignment(self):
        a = tl.create_library("A", self.tmp)
        b = tl.create_library("B", self.tmp)
        tl.assign(["pha_deadbeef"], a["id"], self.tmp)
        tl.assign(["998877"], b["id"], self.tmp)
        moved = tl.migrate_to_content_id("deadbeef", "998877", self.tmp)
        self.assertFalse(moved)
        doc = tl.list_libraries(self.tmp)
        self.assertEqual(doc["assignments"], {"pha_deadbeef": a["id"], "998877": b["id"]})


if __name__ == "__main__":
    unittest.main()
