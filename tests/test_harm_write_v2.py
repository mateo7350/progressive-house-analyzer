"""harm_write_v2 (the writer that reads Rekordbox once): the same result as harm_write_v1, and what it refuses.
Against throw-away COPIES of the real master.db, like test_harm_write_real_run_v1 - never the original."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_harm_write_real_run_v1 as base
from test_harm_write_real_run_v1 import setUpModule, tearDownModule  # noqa: F401 - same skips and cleanup

if base._MISSING_DEP is None:
    import harm_write_v2 as hw2
    from sqlalchemy import text

hw, ra, rs = (base.hw, base.ra, base.rs) if base._MISSING_DEP is None else (None, None, None)


class OneReadWriterTestBase(base.RealRunContractTestBase):
    def setUp(self):
        super().setUp()
        self.content_id = self._a_real_content_id()
        base._set_live_pha_cues(self.db_path, self.content_id, [])
        self._give_vigente_plan(self.content_id)

    def _write(self, **more):
        return hw2.write([self.content_id], store_dir=self.store_dir, snapshot_dir=self.snapshot_dir,
                         db_path=self.db_path, **more)

    def _sql(self, statement, **values):
        db = self._open()
        try:
            result = db.session.execute(text(statement), values)
            rows = result.all() if result.returns_rows else None
            db.session.commit()
            return rows
        finally:
            rs._release_db(db)

    def _everything(self):
        db = self._open()
        try:
            return hw2.read_everything(db)
        finally:
            rs._release_db(db)

    def _another_track(self):
        return self._sql("select ID from djmdContent where ID != :i limit 1", i=self.content_id)[0][0]


class SameResultTests(OneReadWriterTestBase):
    def test_writes_the_planned_cues_and_keeps_every_other_cue(self):
        others = self._non_pha_cues(self.content_id)
        results = self._write()
        self.assertEqual(results[self.content_id]["status"], "WRITTEN")
        expected = sorted((int(c["in_ms"]), c["color"], c["comment"])
                          for c in results[self.content_id]["write_plan"]["insert"])
        self.assertEqual(self._live_pha(self.content_id), expected)
        self.assertEqual(self._non_pha_cues(self.content_id), others)
        self.assertEqual(self._write()[self.content_id]["status"], "NOOP_ALREADY_CURRENT")

    def test_undo_puts_back_what_was_there(self):
        base._set_live_pha_cues(self.db_path, self.content_id, [{"in_ms": 5000, "color": 1, "comment": "PHA 100"}])
        before = self._live_pha(self.content_id)
        self._write()
        stamp = hw.last_write_info(self.db_path, self.snapshot_dir)["written_at"]
        result = hw2.undo(self.db_path, stamp, snapshot_dir=self.snapshot_dir)
        self.assertEqual((result["restored"], result["restored_tracks"]), (True, [self.content_id]))
        self.assertEqual(self._live_pha(self.content_id), before)
        self.assertIsNone(hw.last_write_info(self.db_path, self.snapshot_dir))

    def test_rekordbox_is_opened_the_same_times_for_one_track_or_several(self):
        import perf_counters_v1 as perf
        ids = [r[0] for r in self._sql("select ID from djmdContent limit 4")]
        for i in ids:
            base._set_live_pha_cues(self.db_path, i, [])
            self._give_vigente_plan(i)
        counts = []
        for chosen in (ids[:1], ids[1:]):
            start = perf.COUNTS["rekordbox_open"]
            hw2.write(chosen, store_dir=self.store_dir, snapshot_dir=self.snapshot_dir, db_path=self.db_path)
            counts.append(perf.COUNTS["rekordbox_open"] - start)
        self.assertEqual(counts[0], counts[1])


class RefusalTests(OneReadWriterTestBase):
    def _refused(self, trigger):
        self._sql(f"CREATE TRIGGER fault AFTER INSERT ON djmdCue WHEN NEW.Kind = 0 BEGIN {trigger}; END")
        before = self._everything()
        with self.assertRaises(hw.WriteVerificationFailed) as caught:
            self._write()
        self.assertTrue(caught.exception.pha_unchanged)
        self.assertEqual(self._everything(), before)
        self.assertIsNone(hw._read_intent_log())
        self.assertIsNone(hw.last_write_info(self.db_path, self.snapshot_dir))

    def test_a_cue_written_wrong_is_seen_before_committing(self):
        self._refused("UPDATE djmdCue SET InMsec = InMsec + 7 WHERE ID = NEW.ID")

    def test_another_track_touched_is_seen(self):
        other = self._another_track()
        base._set_live_pha_cues(self.db_path, other, [{"in_ms": 5000, "color": 1, "comment": "mine"}])
        self._refused(f"UPDATE djmdCue SET Comment = 'altered' WHERE ContentID = '{other}'")

    def test_another_table_touched_is_seen(self):
        self._refused(f"UPDATE djmdContent SET Title = 'altered' WHERE ID = '{self._another_track()}'")

    def test_cues_other_than_the_shown_ones_stop_the_whole_write(self):
        before = self._everything()
        with self.assertRaises(hw2.ShownCuesChanged):
            self._write(shown={self.content_id: "what the screen showed earlier"})
        self.assertEqual(self._everything(), before)
        shown = hw2.shown_signature(hw.preview_real_write(
            [self.content_id], store_dir=self.store_dir, snapshot_dir=self.snapshot_dir,
            db_path=self.db_path)[self.content_id])
        self.assertEqual(self._write(shown={self.content_id: shown})[self.content_id]["status"], "WRITTEN")

    def test_nobody_else_can_write_between_the_read_and_the_commit(self):
        outcome = []
        real_plan = hw._plan_real_write

        def plan_then_someone_else_writes(*args, **kwargs):
            planned = real_plan(*args, **kwargs)
            try:
                self._sql("UPDATE djmdContent SET Title = 'someone else'")
                outcome.append("wrote")
            except Exception as exc:  # sqlcipher3 OperationalError: database is locked
                outcome.append("locked" if "locked" in str(exc) else str(exc))
            return planned

        with mock.patch.object(hw, "_plan_real_write", plan_then_someone_else_writes):
            results = self._write()
        self.assertEqual((outcome, results[self.content_id]["status"]), (["locked"], "WRITTEN"))

    def test_rekordbox_or_its_agent_opening_before_the_commit_stops_it(self):
        before = self._everything()
        with mock.patch.object(rs, "rekordbox_pid", side_effect=[0, 4242]):
            with self.assertRaises(RuntimeError) as caught:
                self._write()
        self.assertEqual(str(caught.exception), "BLOCKED_REKORDBOX_OPEN")
        self.assertEqual(self._everything(), before)


class CutWriteTests(OneReadWriterTestBase):
    def test_the_records_of_a_write_cut_after_committing_are_finished_before_judging_its_tracks(self):
        with mock.patch.object(hw2, "_confirm_on_disk", side_effect=KeyboardInterrupt):  # the process stops here
            with self.assertRaises(KeyboardInterrupt):
                self._write()
        self.assertIsNotNone(hw._read_intent_log())
        hw2.finish_interrupted_write(self.db_path, snapshot_dir=self.snapshot_dir)
        self.assertIsNone(hw._read_intent_log())
        adapter = ra.RealRekordboxAdapter(self.db_path)
        self.assertFalse(ra.detect_manual_edit(self.content_id, adapter, Path(self.snapshot_dir))["manual_edit"])


class GoingBackTests(OneReadWriterTestBase):
    """The old writer stays until mate has checked a write of this one: each must take over what the other left."""

    def _old_write(self):
        return hw.real_run([self.content_id], store_dir=self.store_dir, snapshot_dir=self.snapshot_dir,
                           db_path=self.db_path)

    def _stamp(self):
        return hw.last_write_info(self.db_path, self.snapshot_dir)["written_at"]

    def test_the_old_writer_leaves_alone_and_undoes_a_write_of_this_one(self):
        base._set_live_pha_cues(self.db_path, self.content_id, [{"in_ms": 5000, "color": 1, "comment": "PHA 100"}])
        before = self._live_pha(self.content_id)
        self._write()
        self.assertEqual(self._old_write()[self.content_id]["status"], "NOOP_ALREADY_CURRENT")
        result = hw.undo_recorded_write(self.db_path, self._stamp(), snapshot_dir=self.snapshot_dir)
        self.assertTrue(result["restored"])
        self.assertEqual(self._live_pha(self.content_id), before)

    def test_this_writer_undoes_a_write_of_the_old_one(self):
        base._set_live_pha_cues(self.db_path, self.content_id, [{"in_ms": 5000, "color": 1, "comment": "PHA 100"}])
        before = self._live_pha(self.content_id)
        self._old_write()
        self.assertEqual(self._write()[self.content_id]["status"], "NOOP_ALREADY_CURRENT")
        self.assertTrue(hw2.undo(self.db_path, self._stamp(), snapshot_dir=self.snapshot_dir)["restored"])
        self.assertEqual(self._live_pha(self.content_id), before)


@unittest.skipIf(base._MISSING_DEP is not None, str(base._MISSING_DEP))
class SwitchTests(unittest.TestCase):
    def test_this_writer_is_the_one_in_use_until_the_file_or_the_variable_says_the_old_one(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ), \
                mock.patch.object(hw2, "OLD_WRITER_FLAG", Path(folder) / "usar_escritor_anterior"):
            os.environ.pop("PHA_NEW_WRITER", None)
            self.assertTrue(hw2.in_use())
            os.environ["PHA_NEW_WRITER"] = "0"
            self.assertFalse(hw2.in_use())
            os.environ.pop("PHA_NEW_WRITER")
            for name in ("usar_escritor_anterior", "usar_escritor_anterior.txt"):
                (Path(folder) / name).touch()
                self.assertFalse(hw2.in_use(), name)
                (Path(folder) / name).unlink()


if __name__ == "__main__":
    unittest.main()
