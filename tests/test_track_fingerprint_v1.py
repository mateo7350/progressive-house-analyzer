"""track_fingerprint_v1 (2026-11-02, plan B5)."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import track_fingerprint_v1 as tf  # noqa: E402
import human_decisions_v1 as hd  # noqa: E402


class IdentityTests(unittest.TestCase):
    def test_identity_never_includes_the_path(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.wav"
            p.write_bytes(b"hello world")
            identity = tf.track_identity("123", p)
        self.assertEqual(set(identity.keys()), {"content_id", "audio_sha256"})

    def test_same_bytes_different_path_give_the_same_audio_hash(self):
        with tempfile.TemporaryDirectory() as d:
            p1 = Path(d) / "a.wav"
            p2 = Path(d) / "sub" / "b.wav"
            p2.parent.mkdir()
            p1.write_bytes(b"same content")
            p2.write_bytes(b"same content")
            self.assertEqual(tf.track_identity("1", p1)["audio_sha256"], tf.track_identity("1", p2)["audio_sha256"])

    def test_different_bytes_give_a_different_audio_hash(self):
        with tempfile.TemporaryDirectory() as d:
            p1, p2 = Path(d) / "a.wav", Path(d) / "b.wav"
            p1.write_bytes(b"content one")
            p2.write_bytes(b"content two")
            self.assertNotEqual(tf.track_identity("1", p1)["audio_sha256"], tf.track_identity("1", p2)["audio_sha256"])


class GridFingerprintDelegationTests(unittest.TestCase):
    def test_delegates_to_human_decisions_v1(self):
        grid = [{"time_ms": i * 500, "beat_in_bar": i % 4 + 1} for i in range(10)]
        self.assertEqual(tf.grid_fingerprint(grid), hd.grid_fingerprint(grid))


class CodeFingerprintTests(unittest.TestCase):
    def test_same_root_gives_the_same_fingerprint(self):
        self.assertEqual(tf.code_fingerprint(), tf.code_fingerprint())

    def test_a_changed_file_changes_the_fingerprint(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for rel in tf.HARM_CODE_FILES:
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("v1", encoding="utf-8")
            fp1 = tf.code_fingerprint(root)
            (root / tf.HARM_CODE_FILES[0]).write_text("v2", encoding="utf-8")
            fp2 = tf.code_fingerprint(root)
        self.assertNotEqual(fp1, fp2)

    def test_line_endings_do_not_change_the_fingerprint(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for rel in tf.HARM_CODE_FILES:
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"a = 1\nb = 2\n")
            lf = tf.code_fingerprint(root)
            (root / tf.HARM_CODE_FILES[0]).write_bytes(b"a = 1\r\nb = 2\r\n")
            one_crlf = tf.code_fingerprint(root)
            (root / tf.HARM_CODE_FILES[1]).write_bytes(b"a = 1\r\nb = 2\n")  # mixed inside one file
            mixed = tf.code_fingerprint(root)
        self.assertEqual({lf}, {one_crlf, mixed})

    def test_a_missing_file_still_hashes_deterministically_not_crashes(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)  # none of HARM_CODE_FILES exist here
            fp = tf.code_fingerprint(root)
        self.assertIsInstance(fp, str)
        self.assertEqual(fp, tf.code_fingerprint(root))


class DecisionsFingerprintTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_no_decisions_gives_a_stable_fingerprint(self):
        self.assertEqual(tf.decisions_fingerprint("1", self.directory), tf.decisions_fingerprint("1", self.directory))

    def test_a_new_closed_decision_changes_the_fingerprint(self):
        fp1 = tf.decisions_fingerprint("1", self.directory)
        hd.record("1", "voz", 0, 0.0, 0, "q", "si", end_seconds=16.0, directory=self.directory)
        fp2 = tf.decisions_fingerprint("1", self.directory)
        self.assertNotEqual(fp1, fp2)

    def test_a_pending_decision_does_not_change_the_fingerprint(self):
        fp1 = tf.decisions_fingerprint("1", self.directory)
        hd.record("1", "frase", 0, 0.0, 0, "q", "no_se_por_ahora", directory=self.directory)
        fp2 = tf.decisions_fingerprint("1", self.directory)
        self.assertEqual(fp1, fp2)


class IsStaleTests(unittest.TestCase):
    def test_identical_fingerprints_are_not_stale(self):
        fp = {"audio_sha256": "a", "grid_fingerprint": "g", "code_fingerprint": "c", "decisions_fingerprint": "d"}
        result = tf.is_stale(fp, dict(fp))
        self.assertFalse(result["stale"])
        self.assertEqual(result["changed"], [])

    def test_a_single_changed_field_is_reported_by_name(self):
        stored = {"audio_sha256": "a", "grid_fingerprint": "g", "code_fingerprint": "c", "decisions_fingerprint": "d"}
        current = dict(stored, grid_fingerprint="g2")
        result = tf.is_stale(stored, current)
        self.assertTrue(result["stale"])
        self.assertEqual(result["changed"], ["grid_fingerprint"])

    def test_multiple_changed_fields_are_all_reported(self):
        stored = {"audio_sha256": "a", "grid_fingerprint": "g", "code_fingerprint": "c", "decisions_fingerprint": "d"}
        current = dict(stored, audio_sha256="a2", code_fingerprint="c2")
        result = tf.is_stale(stored, current)
        self.assertTrue(result["stale"])
        self.assertEqual(set(result["changed"]), {"audio_sha256", "code_fingerprint"})


class DedupeByAudioIdentityTests(unittest.TestCase):
    """2026-11-11 (Opus checkpoint 2, point 2): the one canonical grouping Review's known_tracks(), the
    batch's run_batch(), and cmd_fix_grid (via known_tracks()) all build on - never a third, separate
    notion of which tracks are really duplicates."""

    def test_two_entries_sharing_an_audio_hash_collapse_to_the_lowest_content_id(self):
        entries = [{"content_id": "2", "path": "/b.wav"}, {"content_id": "1", "path": "/a.wav"}]
        canonical, duplicates = tf.dedupe_by_audio_identity(entries, lambda cid, path: "same-hash")
        self.assertEqual([e["content_id"] for e in canonical], ["1"])
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(duplicates[0]["kept"]["content_id"], "1")
        self.assertEqual([e["content_id"] for e in duplicates[0]["discarded"]], ["2"])

    def test_distinct_hashes_are_never_merged(self):
        entries = [{"content_id": "1", "path": "/a.wav"}, {"content_id": "2", "path": "/b.wav"}]
        canonical, duplicates = tf.dedupe_by_audio_identity(
            entries, lambda cid, path: f"hash-of-{cid}")
        self.assertEqual(sorted(e["content_id"] for e in canonical), ["1", "2"])
        self.assertEqual(duplicates, [])

    def test_an_uncomputable_hash_is_kept_as_is_never_dropped(self):
        entries = [{"content_id": "1", "path": "/a.wav"}]
        canonical, duplicates = tf.dedupe_by_audio_identity(entries, lambda cid, path: None)
        self.assertEqual(canonical, entries)
        self.assertEqual(duplicates, [])

    def test_an_entry_with_no_path_or_content_id_is_kept_as_is(self):
        entries = [{"content_id": None, "path": "/a.wav"}, {"content_id": "1", "path": None}]
        canonical, duplicates = tf.dedupe_by_audio_identity(
            entries, lambda cid, path: (_ for _ in ()).throw(AssertionError("must not be called")))
        self.assertEqual(canonical, entries)
        self.assertEqual(duplicates, [])


class CodeFilesCoverThePlanComputation(unittest.TestCase):
    """2026-12-22: the code fingerprint is the import closure of the entry point that computes a plan, not a hand list."""

    def test_the_list_is_the_closure_and_includes_what_the_old_hand_list_missed(self):
        self.assertEqual(tf.HARM_CODE_FILES, tf.plan_code_files())
        for rel in ("scripts/product/harm_library_batch_v1.py",     # process_track adds plan fields itself
                    "scripts/product/section_marks_v1.py", "scripts/rekordbox_writers/vocal_questions.py",
                    "scripts/product/human_decisions_v1.py", "scripts/product/cue_budget_v1.py",
                    "src/memory_cue_projection.py", "scripts/rekordbox_writers/audio_probe.py",
                    "scripts/product/plan_texts_v1.py"):
            self.assertIn(rel, tf.HARM_CODE_FILES)

    def test_every_module_really_loaded_by_the_plan_code_is_in_the_list(self):
        import importlib.util
        import subprocess
        if importlib.util.find_spec("librosa") is None:
            raise unittest.SkipTest("the plan code imports librosa: runs in the environment that has it")
        code = ("import sys; sys.path[:0]=['scripts/product','scripts/rekordbox_writers']\n"
                "import harm_library_batch_v1, build_harm_plan_v1\n"
                "import os\n"
                "root=os.getcwd().lower()\n"
                "for m in list(sys.modules.values()):\n"
                "    f=getattr(m,'__file__',None)\n"
                "    if f and f.lower().startswith(root) and '.venv' not in f.lower(): print(os.path.relpath(f).replace(os.sep,'/'))\n")
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
        hidden = {"src/__init__.py"}
        for name in tf.NOT_PLAN_CODE:  # the hidden modules and what only they load
            rel = tf._module_file(name)
            hidden.add(rel)
            hidden |= {t for t in map(tf._module_file, tf._imported_names(ROOT / rel)) if t}
        missing = [f for f in out if f.endswith(".py") and f not in tf.HARM_CODE_FILES and f not in hidden
                   and f.startswith(("scripts/product/", "scripts/rekordbox_writers/", "src/"))]
        self.assertEqual(missing, [], "loaded by the plan code but not in the fingerprint")

    def test_no_file_of_the_fingerprint_keeps_its_words_in_the_unfingerprinted_catalog(self):
        # a word that ends up inside a stored plan must live in plan_texts_v1 (fingerprinted), never in texts_v1
        for rel in tf.HARM_CODE_FILES:
            self.assertNotIn("from texts_v1 import", (ROOT / rel).read_text(encoding="utf-8"), rel)
        self.assertNotIn("scripts/product/texts_v1.py", tf.HARM_CODE_FILES)

    def test_a_hidden_module_imported_from_anywhere_else_is_an_error(self):
        saved = tf.NOT_PLAN_CODE["harm_write_v1"]
        tf.NOT_PLAN_CODE["harm_write_v1"] = (("nobody",), "test")
        try:
            with self.assertRaises(AssertionError):
                tf.plan_code_files()
        finally:
            tf.NOT_PLAN_CODE["harm_write_v1"] = saved


if __name__ == "__main__":
    unittest.main()
