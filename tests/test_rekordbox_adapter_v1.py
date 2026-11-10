"""rekordbox_adapter_v1 (2026-11-02, plan B6): fake adapter, PHA-cue tagging, write snapshot, manual-edit
detection. No real master.db is touched anywhere in this file."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import rekordbox_adapter_v1 as ra  # noqa: E402


class IsPhaCueTests(unittest.TestCase):
    def test_pha_comment_is_recognized(self):
        self.assertTrue(ra.is_pha_cue("PHA 100"))

    def test_user_comment_is_not(self):
        self.assertFalse(ra.is_pha_cue("Drop"))

    def test_none_comment_is_not(self):
        self.assertFalse(ra.is_pha_cue(None))


class FakeAdapterTests(unittest.TestCase):
    def test_seeded_cues_are_returned(self):
        fake = ra.FakeRekordboxAdapter()
        fake.seed_cues("1", [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}])
        self.assertEqual(fake.get_memory_cues("1"), [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}])

    def test_returned_cues_are_copies_not_the_internal_list(self):
        fake = ra.FakeRekordboxAdapter()
        fake.seed_cues("1", [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}])
        got = fake.get_memory_cues("1")
        got[0]["color"] = 99
        self.assertEqual(fake.get_memory_cues("1")[0]["color"], 1)

    def test_rekordbox_open_flag(self):
        fake = ra.FakeRekordboxAdapter()
        self.assertFalse(fake.is_rekordbox_open())
        fake.set_rekordbox_open(True)
        self.assertTrue(fake.is_rekordbox_open())


class WriteSnapshotTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_round_trip(self):
        cues = [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}]
        ra.save_write_snapshot("1", cues, self.directory)
        loaded = ra.load_write_snapshot("1", self.directory)
        self.assertEqual(loaded["cues"], cues)

    def test_no_snapshot_yet_returns_none(self):
        self.assertIsNone(ra.load_write_snapshot("999", self.directory))

    def test_second_save_backs_up_the_first(self):
        ra.save_write_snapshot("1", [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}], self.directory)
        ra.save_write_snapshot("1", [{"in_ms": 2000, "color": 2, "comment": "PHA 200"}], self.directory)
        backups = list(self.directory.glob("1.*.bak.json"))
        self.assertEqual(len(backups), 1)


class DetectManualEditTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)
        self.adapter = ra.FakeRekordboxAdapter()

    def test_no_snapshot_yet_is_not_a_manual_edit(self):
        self.adapter.seed_cues("1", [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}])
        result = ra.detect_manual_edit("1", self.adapter, self.directory)
        self.assertFalse(result["manual_edit"])
        self.assertEqual(result["reason"], "no_snapshot_yet")

    def test_live_cues_matching_snapshot_is_not_a_manual_edit(self):
        cues = [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}]
        ra.save_write_snapshot("1", cues, self.directory)
        self.adapter.seed_cues("1", cues)
        result = ra.detect_manual_edit("1", self.adapter, self.directory)
        self.assertFalse(result["manual_edit"])

    def test_a_recolored_cue_is_detected_as_a_manual_edit(self):
        ra.save_write_snapshot("1", [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}], self.directory)
        self.adapter.seed_cues("1", [{"in_ms": 1000, "color": 5, "comment": "PHA 100"}])  # color changed by hand
        result = ra.detect_manual_edit("1", self.adapter, self.directory)
        self.assertTrue(result["manual_edit"])

    def test_a_deleted_cue_is_detected_as_a_manual_edit(self):
        ra.save_write_snapshot("1", [{"in_ms": 1000, "color": 1, "comment": "PHA 100"},
                                    {"in_ms": 2000, "color": 2, "comment": "PHA 200"}], self.directory)
        self.adapter.seed_cues("1", [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}])  # one gone
        result = ra.detect_manual_edit("1", self.adapter, self.directory)
        self.assertTrue(result["manual_edit"])

    def test_a_non_pha_user_cue_alongside_is_never_counted(self):
        ra.save_write_snapshot("1", [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}], self.directory)
        self.adapter.seed_cues("1", [{"in_ms": 1000, "color": 1, "comment": "PHA 100"},
                                    {"in_ms": 5000, "color": 3, "comment": "Drop"}])
        result = ra.detect_manual_edit("1", self.adapter, self.directory)
        self.assertFalse(result["manual_edit"])


class BootstrapInitialSnapshotTests(unittest.TestCase):
    """2026-11-02 (point 3): the OLD writer (rekordbox_sync.py, still live) never saved a write snapshot -
    without a bootstrap, its first encounter with the NEW writer would either false-positive "manual edit"
    on perfectly normal old-writer cues, or worse, silently overwrite a REAL manual edit nobody recorded
    anywhere else."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)
        self._summary_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._summary_tmp.cleanup)
        self.summary_path = Path(self._summary_tmp.name) / "summary.json"

    def _write_summary(self, content_id, cues):
        import json
        self.summary_path.write_text(json.dumps({"tracks": [
            {"content_id": content_id, "projected_cues": cues}]}), encoding="utf-8")

    def test_matching_old_writer_cues_bootstrap_cleanly_with_no_false_manual_edit(self):
        self._write_summary("1", [{"start_seconds": 1.0, "state_bits": "101"}])  # HVR scheme (default)
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}])  # HVR "101" = BLUE = 6
        result = ra.bootstrap_initial_snapshot("1", adapter, self.summary_path, self.directory)
        self.assertEqual(result["status"], "BOOTSTRAPPED")
        # the test this point explicitly asks for: no false manual-edit after bootstrapping
        manual_edit = ra.detect_manual_edit("1", adapter, self.directory)
        self.assertFalse(manual_edit["manual_edit"])

    def test_mismatched_live_cues_are_ambiguous_not_silently_trusted_either_way(self):
        self._write_summary("1", [{"start_seconds": 1.0, "state_bits": "101"}])
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 5000, "color": 6, "comment": "PHA 101"}])  # different position
        result = ra.bootstrap_initial_snapshot("1", adapter, self.summary_path, self.directory)
        self.assertEqual(result["status"], "AMBIGUOUS_NO_RELIABLE_BASELINE")
        self.assertIsNone(ra.load_write_snapshot("1", self.directory))

    def test_track_not_in_old_library_reports_no_old_record(self):
        self._write_summary("999", [])  # some OTHER track, not "1"
        adapter = ra.FakeRekordboxAdapter()
        result = ra.bootstrap_initial_snapshot("1", adapter, self.summary_path, self.directory)
        self.assertEqual(result["status"], "NO_OLD_RECORD")

    def test_never_overwrites_an_existing_snapshot(self):
        ra.save_write_snapshot("1", [{"in_ms": 42, "color": 1, "comment": "PHA 100"}], self.directory)
        self._write_summary("1", [{"start_seconds": 1.0, "state_bits": "101"}])
        adapter = ra.FakeRekordboxAdapter()
        result = ra.bootstrap_initial_snapshot("1", adapter, self.summary_path, self.directory)
        self.assertEqual(result["status"], "ALREADY_HAS_SNAPSHOT")
        self.assertEqual(ra.load_write_snapshot("1", self.directory)["cues"],
                        [{"in_ms": 42, "color": 1, "comment": "PHA 100"}])


class DetectManualEditWithBootstrapTests(unittest.TestCase):
    """2026-11-10 (point 4, real gap found this round - Four Candles/127128717, confirmed against the
    real master.db: 5 expected old-writer cues vs 7 real live cues, different comments - a genuine
    AMBIGUOUS_NO_RELIABLE_BASELINE). The write path must never see a bare manual_edit=False that only
    means "no_snapshot_yet" (detect_manual_edit()'s own, narrower contract) and treat it as "confirmed
    safe to write"."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)
        self._summary_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._summary_tmp.cleanup)
        self.summary_path = Path(self._summary_tmp.name) / "summary.json"

    def _write_summary(self, content_id, cues):
        import json
        self.summary_path.write_text(json.dumps({"tracks": [
            {"content_id": content_id, "projected_cues": cues}]}), encoding="utf-8")

    def test_ambiguous_baseline_is_reported_as_manual_edit_true_never_a_silent_false(self):
        self._write_summary("1", [{"start_seconds": 1.0, "state_bits": "101"}])
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 5000, "color": 6, "comment": "PHA 101"}])  # mismatched, like Four Candles
        result = ra.detect_manual_edit_with_bootstrap("1", adapter, self.summary_path, self.directory)
        self.assertTrue(result["manual_edit"])
        self.assertEqual(result["reason"], "ambiguous_no_reliable_baseline")
        self.assertIsNone(ra.load_write_snapshot("1", self.directory))  # never bootstrapped on ambiguity

    def test_a_clean_bootstrap_proceeds_to_a_real_false(self):
        self._write_summary("1", [{"start_seconds": 1.0, "state_bits": "101"}])
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}])  # matches the old record
        result = ra.detect_manual_edit_with_bootstrap("1", adapter, self.summary_path, self.directory)
        self.assertFalse(result["manual_edit"])
        self.assertIsNone(result["reason"])  # a REAL, verified false - not "no_snapshot_yet"
        self.assertIsNotNone(ra.load_write_snapshot("1", self.directory))  # bootstrapped for next time

    def test_an_existing_snapshot_skips_bootstrap_and_compares_directly(self):
        ra.save_write_snapshot("1", [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}], self.directory)
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 1000, "color": 5, "comment": "PHA 100"}])  # recolored by hand
        result = ra.detect_manual_edit_with_bootstrap("1", adapter, self.summary_path, self.directory)
        self.assertTrue(result["manual_edit"])
        self.assertIsNone(result.get("reason"))  # a real detected edit, not the ambiguous-bootstrap reason

    def test_no_old_record_at_all_proceeds_as_a_genuinely_new_track(self):
        self._write_summary("999", [])  # some OTHER track
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}])
        result = ra.detect_manual_edit_with_bootstrap("1", adapter, self.summary_path, self.directory)
        self.assertFalse(result["manual_edit"])
        self.assertEqual(result["reason"], "no_snapshot_yet")  # NO_OLD_RECORD never bootstraps either


if __name__ == "__main__":
    unittest.main()
