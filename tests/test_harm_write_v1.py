"""harm_write_v1 (2026-11-02, plan B7): test-mode default, idempotent, build_harm_plan-only gate,
concurrent-run lock, undo-from-backup. No real DB write is exercised here (per this round's explicit
rule) - real_run()/undo_last_write() are tested against a fake adapter only."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import harm_write_v1 as hw  # noqa: E402


class HarmColorIntStaysInSyncTests(unittest.TestCase):
    def test_matches_build_harm_plan_v1s_own_dict(self):
        # harm_write_v1 inlines this dict to avoid a librosa import (see its module comment) - this test
        # is the tripwire if build_harm_plan_v1.HARM_COLOR_INT ever changes without this one following.
        # Skipped (not errored) in a venv without librosa - same reason harm_write_v1 inlines the dict in
        # the first place; the real comparison still runs wherever build_harm_plan_v1 is importable.
        try:
            import build_harm_plan_v1 as bhp
        except ModuleNotFoundError as exc:
            self.skipTest(f"build_harm_plan_v1 not importable here: {exc}")
        self.assertEqual(hw.HARM_COLOR_INT, bhp.HARM_COLOR_INT)

VALID_PLAN_SHAPE = {"blocked": False, "unified_phase": {"production_delta": 0}, "windows": [],
                    "projected_cues": [{"start_seconds": 1.0, "state_bits": "100"}],
                    "harm_review_flags": {}, "harm_compressed": False, "vocal_meta": [],
                    "human_vocal_conflicts": []}


class RequireHarmPlanTests(unittest.TestCase):
    def test_a_real_build_harm_plan_shape_is_accepted(self):
        hw._require_harm_plan(VALID_PLAN_SHAPE)  # no raise

    def test_a_plain_old_style_plan_is_rejected(self):
        with self.assertRaises(hw.NotAHarmPlan):
            hw._require_harm_plan({"cues": [{"start_seconds": 1.0, "state_bits": "100"}]})

    def test_missing_production_delta_is_rejected(self):
        bad = dict(VALID_PLAN_SHAPE, unified_phase={"origin": 0})  # no production_delta
        with self.assertRaises(hw.NotAHarmPlan):
            hw._require_harm_plan(bad)


class PlanToCuesTests(unittest.TestCase):
    def test_converts_projected_cues_to_the_write_shape(self):
        cues = hw.plan_to_cues(VALID_PLAN_SHAPE, [])
        self.assertEqual(cues, [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}])

    def test_blocked_plan_raises(self):
        blocked = dict(VALID_PLAN_SHAPE, blocked=True)
        with self.assertRaises(ValueError):
            hw.plan_to_cues(blocked, [])

    def test_not_a_harm_plan_raises_before_blocked_check(self):
        with self.assertRaises(hw.NotAHarmPlan):
            hw.plan_to_cues({"cues": []}, [])


class IdempotentNoopTests(unittest.TestCase):
    def test_identical_cues_are_a_noop(self):
        cues = [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}]
        self.assertTrue(hw.is_idempotent_noop(cues, list(cues)))

    def test_different_cues_are_not_a_noop(self):
        a = [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}]
        b = [{"in_ms": 2000, "color": 1, "comment": "PHA 100"}]
        self.assertFalse(hw.is_idempotent_noop(a, b))

    def test_order_does_not_matter(self):
        a = [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}, {"in_ms": 2000, "color": 2, "comment": "PHA 200"}]
        b = list(reversed(a))
        self.assertTrue(hw.is_idempotent_noop(a, b))


class LockTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._orig_lock = hw.LOCK_PATH
        hw.LOCK_PATH = Path(self._tmp.name) / "lock.json"
        self.addCleanup(lambda: setattr(hw, "LOCK_PATH", self._orig_lock))

    def test_acquire_then_release_allows_a_second_acquire(self):
        hw.acquire_lock()
        hw.release_lock()
        result = hw.acquire_lock()  # no raise
        self.assertTrue(result["acquired"])
        hw.release_lock()

    def test_second_acquire_without_release_is_refused(self):
        hw.acquire_lock()
        with self.assertRaises(hw.AnotherRunInProgress):
            hw.acquire_lock()
        hw.release_lock()

    def test_a_stale_lock_is_cleared_and_reported(self):
        hw.LOCK_PATH.write_text('{"pid": 1, "started_at": 0}', encoding="utf-8")  # epoch 0 - ancient
        result = hw.acquire_lock()
        self.assertTrue(result["stale_cleared"])
        hw.release_lock()


class DryRunTests(unittest.TestCase):
    def test_not_a_harm_plan_is_pendiente_de_analisis(self):
        report = hw.dry_run("1", {"cues": []}, [], [])
        self.assertEqual(report["status"], "PENDIENTE_DE_ANALISIS")

    def test_blocked_plan_is_pendiente_de_analisis(self):
        report = hw.dry_run("1", dict(VALID_PLAN_SHAPE, blocked=True), [], [])
        self.assertEqual(report["status"], "PENDIENTE_DE_ANALISIS")

    def test_matching_live_cues_is_noop(self):
        live = [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}]
        report = hw.dry_run("1", VALID_PLAN_SHAPE, live, [])
        self.assertEqual(report["status"], "NOOP_ALREADY_CURRENT")

    def test_running_twice_in_a_row_with_no_change_both_report_noop(self):
        live = [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}]
        r1 = hw.dry_run("1", VALID_PLAN_SHAPE, live, [])
        r2 = hw.dry_run("1", VALID_PLAN_SHAPE, live, [])
        self.assertEqual((r1["status"], r2["status"]), ("NOOP_ALREADY_CURRENT", "NOOP_ALREADY_CURRENT"))

    def test_differing_live_cues_would_write(self):
        live = [{"in_ms": 999, "color": 1, "comment": "PHA 100"}]
        report = hw.dry_run("1", VALID_PLAN_SHAPE, live, [])
        self.assertEqual(report["status"], "WOULD_WRITE")
        self.assertEqual(report["would_write"], [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}])
        # dry_run never mutates live_cues or the plan, and performs no I/O - nothing to assert beyond the
        # report shape, but the absence of any db_path/adapter argument here is itself the guarantee.


class ManualEditGateTests(unittest.TestCase):
    def test_manual_edit_blocks_before_anything_else_is_checked(self):
        manual_edit = {"manual_edit": True}
        report = hw.dry_run("1", {"not": "a_harm_plan"}, [], [], manual_edit=manual_edit)
        self.assertEqual(report["status"], "REVIEW_MANUAL_EDIT_DETECTED")

    def test_no_manual_edit_proceeds_normally(self):
        report = hw.dry_run("1", VALID_PLAN_SHAPE, [], [], manual_edit={"manual_edit": False})
        self.assertEqual(report["status"], "WOULD_WRITE")


class FakeUndoAdapter:
    """2026-11-02 (point 4): models the live DB as {content_id: {"hot": [...], "memory_pha": [...],
    "memory_other": [...]}} and the backup as a separate, same-shaped dict - so a test can assert hot
    cues and non-PHA memory cues are BYTE-IDENTICAL before and after undo, for every track, not just the
    ones being restored."""

    def __init__(self, backup_cues: dict, pid_open: bool = False):
        self.backup_cues = backup_cues  # {content_id: [{"in_ms","color","comment"}, ...]} (PHA cues only)
        self.live = {}  # {content_id: {"hot": [...], "memory_pha": [...], "memory_other": [...]}}
        self._pid_open = pid_open
        self.replace_calls = []

    def seed_live(self, content_id, hot=(), memory_pha=(), memory_other=()):
        self.live[content_id] = {"hot": list(hot), "memory_pha": list(memory_pha), "memory_other": list(memory_other)}

    def pid_open(self):
        return self._pid_open

    def read_backup_pha_cues(self, backup_path, content_id):
        return list(self.backup_cues.get(content_id, []))

    def replace_pha_cues(self, content_id, cues):
        self.replace_calls.append(content_id)
        self.live.setdefault(content_id, {"hot": [], "memory_pha": [], "memory_other": []})
        self.live[content_id]["memory_pha"] = list(cues)


class UndoLastWriteTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.db_path = self.dir / "master.db"
        self.db_path.write_text("current", encoding="utf-8")

    def test_no_backup_found(self):
        result = hw.undo_last_write(self.db_path, ["1"], confirm=True, adapter=FakeUndoAdapter({}))
        self.assertEqual(result, {"restored": False, "reason": "NO_BACKUP_FOUND"})

    def test_without_confirm_reports_what_it_would_do_and_does_nothing(self):
        (self.dir / "master.db.pha_sync_20261101_000000.bak").write_text("old", encoding="utf-8")
        adapter = FakeUndoAdapter({})
        result = hw.undo_last_write(self.db_path, ["1"], confirm=False, adapter=adapter)
        self.assertEqual(result["reason"], "CONFIRM_REQUIRED")
        self.assertEqual(result["would_restore_tracks"], ["1"])
        self.assertEqual(adapter.replace_calls, [])

    def test_picks_the_most_recent_backup(self):
        (self.dir / "master.db.pha_sync_20261101_000000.bak").write_text("older", encoding="utf-8")
        (self.dir / "master.db.pha_sync_20261102_000000.bak").write_text("newer", encoding="utf-8")
        adapter = FakeUndoAdapter({"1": [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}]})
        result = hw.undo_last_write(self.db_path, ["1"], confirm=True, adapter=adapter)
        self.assertTrue(result["restored"])
        self.assertIn("20261102_000000", result["restored_from"])

    def test_refuses_to_restore_while_rekordbox_is_open(self):
        (self.dir / "master.db.pha_sync_20261101_000000.bak").write_text("old", encoding="utf-8")
        adapter = FakeUndoAdapter({}, pid_open=True)
        result = hw.undo_last_write(self.db_path, ["1"], confirm=True, adapter=adapter)
        self.assertEqual(result, {"restored": False, "reason": "BLOCKED_REKORDBOX_OPEN"})
        self.assertEqual(adapter.replace_calls, [])

    def test_only_restores_the_given_tracks_never_an_untouched_one(self):
        (self.dir / "master.db.pha_sync_20261101_000000.bak").write_text("x", encoding="utf-8")
        adapter = FakeUndoAdapter({"1": [{"in_ms": 1, "color": 1, "comment": "PHA 100"}],
                                   "2": [{"in_ms": 2, "color": 2, "comment": "PHA 200"}]})
        adapter.seed_live("1", memory_pha=[{"in_ms": 999, "color": 9, "comment": "PHA 600"}])
        adapter.seed_live("2", memory_pha=[{"in_ms": 999, "color": 9, "comment": "PHA 600"}])
        result = hw.undo_last_write(self.db_path, ["1"], confirm=True, adapter=adapter)
        self.assertEqual(result["restored_tracks"], ["1"])
        self.assertEqual(adapter.replace_calls, ["1"])
        self.assertEqual(adapter.live["1"]["memory_pha"], [{"in_ms": 1, "color": 1, "comment": "PHA 100"}])
        self.assertEqual(adapter.live["2"]["memory_pha"], [{"in_ms": 999, "color": 9, "comment": "PHA 600"}])

    def test_hot_cues_are_never_touched(self):
        # THE permanent test point 4 explicitly asks for.
        (self.dir / "master.db.pha_sync_20261101_000000.bak").write_text("x", encoding="utf-8")
        adapter = FakeUndoAdapter({"1": [{"in_ms": 1, "color": 1, "comment": "PHA 100"}]})
        hot_cues = [{"in_ms": 5000, "name": "Verse"}, {"in_ms": 10000, "name": "Drop"}]
        adapter.seed_live("1", hot=hot_cues, memory_pha=[{"in_ms": 999, "color": 9, "comment": "PHA 600"}])
        hw.undo_last_write(self.db_path, ["1"], confirm=True, adapter=adapter)
        self.assertEqual(adapter.live["1"]["hot"], hot_cues)

    def test_non_pha_memory_cues_user_s_own_are_never_touched(self):
        (self.dir / "master.db.pha_sync_20261101_000000.bak").write_text("x", encoding="utf-8")
        adapter = FakeUndoAdapter({"1": [{"in_ms": 1, "color": 1, "comment": "PHA 100"}]})
        user_cue = [{"in_ms": 7000, "color": 3, "comment": "Drop"}]
        adapter.seed_live("1", memory_other=user_cue, memory_pha=[{"in_ms": 999, "color": 9, "comment": "PHA 600"}])
        hw.undo_last_write(self.db_path, ["1"], confirm=True, adapter=adapter)
        self.assertEqual(adapter.live["1"]["memory_other"], user_cue)


if __name__ == "__main__":
    unittest.main()
