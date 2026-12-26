"""harm_write_v1 (2026-11-02, plan B7): test-mode default, idempotent, build_harm_plan-only gate,
concurrent-run lock, undo-from-backup. No real DB write is exercised here (per this round's explicit
rule) - real_run()/undo_last_write() are tested against a fake adapter only."""
import sys
import json
import subprocess
import time
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import harm_write_v1 as hw  # noqa: E402
import harm_plan_store_v1 as hps  # noqa: E402
import rekordbox_adapter_v1 as ra  # noqa: E402


# the grid was measured against the kicks and sits on them (without it the writer refuses)
ON_GRID = {"unmeasurable": False, "flagged": False, "calibrated_ms": 0.0}


class GridMustBeReviewedTests(unittest.TestCase):
    """The writer asks about the grid itself: a track whose grid was never measured, or is shifted, is never written."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.decisions = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _stored(self, review):
        plan = {"blocked": False}
        if review is not None:
            plan["grid_offset_review"] = review
        return {"plan": plan, "fingerprints": {"grid_fingerprint": "g1"}}

    def test_a_grid_on_the_kicks_or_impossible_to_measure_can_be_written(self):
        for review in (ON_GRID, {"unmeasurable": True, "why": "sin_kicks_regulares"}):
            self.assertIsNone(hw.grid_not_writable("1", self._stored(review), self.decisions))

    def test_a_grid_never_measured_is_not_written(self):
        status, reason = hw.grid_not_writable("1", self._stored(None), self.decisions)
        self.assertEqual(status, "PENDIENTE_DE_ANALISIS")
        self.assertTrue(reason)

    def test_a_shifted_grid_is_not_written_until_it_is_left_as_it_is_for_that_grid(self):
        shifted = {"unmeasurable": False, "flagged": True, "kind": "ambiguo", "calibrated_ms": 200.0}
        self.assertEqual(hw.grid_not_writable("1", self._stored(shifted), self.decisions)[0], "REVIEW_GRID_OFFSET")
        import human_decisions_v1 as hd
        hd.record("1", "grilla", grid_beat_index=0, seconds=0.0, plan_origin=0, question="¿?", answer=hd.GRID_LEAVE,
                  grid_fingerprint_value="g1", directory=self.decisions)
        self.assertIsNone(hw.grid_not_writable("1", self._stored(shifted), self.decisions))
        other = self._stored(shifted)
        other["fingerprints"]["grid_fingerprint"] = "g2"
        self.assertEqual(hw.grid_not_writable("1", other, self.decisions)[0], "REVIEW_GRID_OFFSET")


class LatestBackupTests(unittest.TestCase):
    """2026-11-11: a real bug found right before the first real undo - latest_backup() used to glob only
    the OLD writer's naming and pick the alphabetically-last match, which is not chronological order
    across prefixes. It must recognize both writers' backup naming and pick by real mtime."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.db_path = self.dir / "master.db"
        self.db_path.write_text("x")

    def _touch(self, name: str, mtime: float) -> Path:
        p = self.dir / name
        p.write_text("x")
        import os
        os.utime(p, (mtime, mtime))
        return p

    def test_no_backups_returns_none(self):
        self.assertIsNone(hw.latest_backup(self.db_path))

    def test_picks_the_new_writers_backup_when_it_is_actually_most_recent(self):
        self._touch("master.db.pha_sync_batch_20261028_185556.bak", mtime=1000)
        newest = self._touch("master.db.PHA-antes-de-escribir-20261111_093856-1temas.bak", mtime=2000)
        self.assertEqual(hw.latest_backup(self.db_path), newest)

    def test_picks_the_old_writers_backup_when_it_is_actually_most_recent(self):
        newest = self._touch("master.db.pha_sync_batch_20261028_185556.bak", mtime=2000)
        self._touch("master.db.PHA-antes-de-escribir-20261020_093856-1temas.bak", mtime=1000)
        self.assertEqual(hw.latest_backup(self.db_path), newest)

    def test_alphabetical_order_alone_would_have_picked_the_wrong_one(self):
        # "pha_sync_2..." sorts before "pha_sync_batch_2..." alphabetically regardless of date - this is
        # exactly the real case that bit Guy J (139291053): the alphabetically-last pha_sync* match was
        # NOT the chronologically most recent backup once the new writer's own backups entered the mix.
        self._touch("master.db.pha_sync_20260921_101302.bak", mtime=500)
        older_by_name_newer_by_time = self._touch("master.db.pha_sync_batch_20261028_185556.bak", mtime=1500)
        newest = self._touch("master.db.PHA-antes-de-escribir-20261111_093856-1temas.bak", mtime=3000)
        result = hw.latest_backup(self.db_path)
        self.assertEqual(result, newest)
        self.assertNotEqual(result, older_by_name_newer_by_time)


class RotateWriteBackupsTests(unittest.TestCase):
    """2026-11-11 (Opus checkpoint 2, point 5): every real write leaves a new
    master.db.PHA-antes-de-escribir-*.bak behind - unbounded under real daily use without this."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.db_path = self.dir / "master.db"
        self.db_path.write_text("x")

    def _touch(self, name: str, mtime: float) -> Path:
        p = self.dir / name
        p.write_text("x")
        import os
        os.utime(p, (mtime, mtime))
        return p

    def test_keeps_only_the_n_most_recent_by_real_mtime_not_by_name(self):
        old = self._touch("master.db.PHA-antes-de-escribir-20261001_000000-1temas.bak", mtime=1000)
        middle = self._touch("master.db.PHA-antes-de-escribir-20261105_000000-1temas.bak", mtime=2000)
        newest = self._touch("master.db.PHA-antes-de-escribir-20261111_000000-2temas.bak", mtime=3000)
        result = hw.rotate_write_backups(self.db_path, keep=2)
        self.assertEqual(set(result["kept"]), {str(newest), str(middle)})
        self.assertEqual(result["deleted"], [str(old)])
        self.assertFalse(old.is_file())
        self.assertTrue(middle.is_file())
        self.assertTrue(newest.is_file())

    def test_never_touches_the_old_writers_backups_even_when_over_the_limit(self):
        old_writer_backups = [self._touch(f"master.db.pha_sync_batch_2026102{i}_185556.bak", mtime=i)
                              for i in range(5)]
        self._touch("master.db.PHA-antes-de-escribir-20261111_000000-1temas.bak", mtime=100)
        hw.rotate_write_backups(self.db_path, keep=0)  # the extreme case: keep nothing of the new pattern
        for p in old_writer_backups:
            self.assertTrue(p.is_file(), f"{p} must never be touched by this rotation")

    def test_at_or_under_the_limit_deletes_nothing(self):
        a = self._touch("master.db.PHA-antes-de-escribir-20261110_000000-1temas.bak", mtime=1000)
        b = self._touch("master.db.PHA-antes-de-escribir-20261111_000000-1temas.bak", mtime=2000)
        result = hw.rotate_write_backups(self.db_path, keep=20)
        self.assertEqual(result["deleted"], [])
        self.assertTrue(a.is_file())
        self.assertTrue(b.is_file())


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

VALID_PLAN_SHAPE = {"blocked": False, "grid_offset_review": ON_GRID, "unified_phase": {"production_delta": 0}, "windows": [],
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

    def test_a_recent_lock_whose_process_is_gone_does_not_block(self):
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait()
        hw.LOCK_PATH.write_text(json.dumps({"pid": gone.pid, "started_at": time.time()}), encoding="utf-8")
        self.assertTrue(hw.acquire_lock()["stale_cleared"])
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


class TooManyCuesRealLimitTests(unittest.TestCase):
    """Point 1/5 of the safeguards round: kept-unrecognized cues + new inserts over Rekordbox's real
    10-cue limit is a genuine Review question (REVIEW_TOO_MANY_CUES), never the old binary manual-edit
    alarm."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name) / "store"
        self.snapshot_dir = Path(self._tmp.name) / "snap"

    def _plan_with_n_cues(self, n):
        return {"blocked": False, "grid_offset_review": ON_GRID, "unified_phase": {"production_delta": 0}, "windows": [],
               "projected_cues": [{"start_seconds": float(i), "state_bits": "100"} for i in range(n)],
               "harm_review_flags": {}, "harm_compressed": False, "vocal_meta": [], "human_vocal_conflicts": []}

    def test_kept_plus_insert_over_the_limit_is_a_review_question_not_a_write(self):
        hps.save_plan("1", self._plan_with_n_cues(5), {"audio_sha256": "x"}, self.store_dir)
        adapter = ra.FakeRekordboxAdapter()
        # 7 unrecognized "user" cues already live + 5 new PHA cues to insert = 12 > 10
        adapter.seed_cues("1", [{"in_ms": i, "color": 3, "comment": "Drop"} for i in range(7)])
        results, write_plans = hw._plan_real_write(["1"], self.store_dir, self.snapshot_dir, adapter, None)
        self.assertEqual(results["1"]["status"], "REVIEW_TOO_MANY_CUES")
        self.assertEqual(len(results["1"]["kept_unrecognized"]), 7)
        self.assertEqual(write_plans, [])

    def test_kept_plus_insert_at_or_under_the_limit_proceeds_normally(self):
        hps.save_plan("1", self._plan_with_n_cues(3), {"audio_sha256": "x"}, self.store_dir)
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": i, "color": 3, "comment": "Drop"} for i in range(7)])  # 7 + 3 = 10
        results, write_plans = hw._plan_real_write(["1"], self.store_dir, self.snapshot_dir, adapter, None)
        self.assertEqual(results["1"]["status"], "WOULD_WRITE")
        self.assertEqual(len(write_plans), 1)


def _rows_from_labels(labels, sec_per_q=16.0):
    import cue_plan_adapter_v1 as cpa
    rows = []
    for i, lab in enumerate(labels):
        rows.append({"quadrature": i + 1, "start_seconds": i * sec_per_q, "end_seconds": (i + 1) * sec_per_q,
                     "state_bits": cpa._state_bits_of(lab)})
    return rows


def _plan_from_rows(rows):
    """Builds a real plan dict (with "rows"/"cue_plan_status"/"projected_cues") the same way
    build_harm_plan_v1._compress_if_over_limit() would, without importing that librosa-dependent module -
    this venv has pyrekordbox, not librosa, same reason HARM_COLOR_INT is duplicated everywhere."""
    import cue_plan_adapter_v1 as cpa
    runs, i = [], 0
    while i < len(rows):
        j = i + 1
        while j < len(rows) and rows[j]["state_bits"] == rows[i]["state_bits"]:
            j += 1
        runs.append({"start_quadrature": rows[i]["quadrature"], "end_quadrature": rows[j - 1]["quadrature"],
                    "start_seconds": rows[i]["start_seconds"], "end_seconds": rows[j - 1]["end_seconds"],
                    "state_bits": rows[i]["state_bits"], "color": None, "run": len(runs) + 1,
                    "quadrature_count": j - i})
        i = j
    from src.memory_cue_projection import project_state_runs
    _, cues = project_state_runs(runs, protect_vocal_transitions=True)
    projected_cues = [{"start_seconds": c["start_seconds"], "quadrature": c["quadrature"], "state_bits": c["state_bits"]}
                      for c in cues]
    if len(projected_cues) <= hw.MAX_REKORDBOX_MEMORY_CUES:
        return {"blocked": False, "grid_offset_review": ON_GRID, "unified_phase": {"production_delta": 0}, "windows": [],
               "projected_cues": projected_cues, "harm_review_flags": {}, "harm_compressed": False,
               "vocal_meta": [], "human_vocal_conflicts": [], "rows": rows, "cue_plan_status": None,
               "cue_plan_detail": None}
    plan = cpa.compress_harm_quadratures(rows, cap=hw.MAX_REKORDBOX_MEMORY_CUES)
    if plan["status"] == "irresoluble":
        return {"blocked": False, "grid_offset_review": ON_GRID, "unified_phase": {"production_delta": 0}, "windows": [],
               "projected_cues": projected_cues, "harm_review_flags": {}, "harm_compressed": False,
               "vocal_meta": [], "human_vocal_conflicts": [], "rows": rows, "cue_plan_status": "irresoluble",
               "cue_plan_detail": plan["plan"]}
    return {"blocked": False, "grid_offset_review": ON_GRID, "unified_phase": {"production_delta": 0}, "windows": [],
           "projected_cues": plan["cues"], "harm_review_flags": {}, "harm_compressed": False,
           "vocal_meta": [], "human_vocal_conflicts": [], "rows": rows, "cue_plan_status": "comprimido",
           "cue_plan_detail": None}


class DynamicKRecompressionTests(unittest.TestCase):
    """2026-11-11: K dinámico - _plan_real_write() re-compresses against the real plan["rows"] with a cap
    reduced by the user's own kept_unrecognized cues, instead of going straight to REVIEW_TOO_MANY_CUES."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name) / "store"
        self.snapshot_dir = Path(self._tmp.name) / "snap"

    def test_recompresses_with_a_smaller_cap_when_the_user_keeps_cues(self):
        from cue_budget_v1 import VOICE as V
        # 13 natural sections, comprimible to <=10 at full cap, and still comprimible at cap=8 (2 reserved).
        rows = _rows_from_labels([0] + [V, 0] * 6 + [V] + [0])
        plan = _plan_from_rows(rows)
        hps.save_plan("1", plan, {"audio_sha256": "x"}, self.store_dir)
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": i, "color": 3, "comment": "Drop"} for i in range(2)])  # 2 kept
        results, write_plans = hw._plan_real_write(["1"], self.store_dir, self.snapshot_dir, adapter, None)
        self.assertEqual(results["1"]["status"], "WOULD_WRITE")
        self.assertLessEqual(len(results["1"]["write_plan"]["insert"]), 8)  # 10 - 2 reserved
        self.assertEqual(len(write_plans), 1)

    def test_irresoluble_even_at_full_cap_reports_that_reason(self):
        from cue_budget_v1 import VOICE as V
        labels = [0]
        for _ in range(6):
            labels += [V, V] + [0] * 4
        rows = _rows_from_labels(labels)
        plan = _plan_from_rows(rows)
        self.assertEqual(plan["cue_plan_status"], "irresoluble")  # confirms the fixture is a real case
        hps.save_plan("1", plan, {"audio_sha256": "x"}, self.store_dir)
        adapter = ra.FakeRekordboxAdapter()
        results, write_plans = hw._plan_real_write(["1"], self.store_dir, self.snapshot_dir, adapter, None)
        self.assertEqual(results["1"]["status"], "REVIEW_TOO_MANY_CUES")
        self.assertEqual(results["1"]["reason_code"], "irresoluble_por_voz")
        self.assertEqual(write_plans, [])

    def test_fits_at_full_cap_but_not_once_user_cues_are_reserved(self):
        from cue_budget_v1 import VOICE as V
        # 13 natural sections, fits at cap=10, but reserving 9 slots for the user leaves only 1 - too tight.
        rows = _rows_from_labels([0] + [V, 0] * 6 + [V] + [0])
        plan = _plan_from_rows(rows)
        self.assertEqual(plan["cue_plan_status"], "comprimido")  # confirms it DOES fit with the full cap
        hps.save_plan("1", plan, {"audio_sha256": "x"}, self.store_dir)
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": i, "color": 3, "comment": "Drop"} for i in range(9)])  # 9 kept
        results, write_plans = hw._plan_real_write(["1"], self.store_dir, self.snapshot_dir, adapter, None)
        self.assertEqual(results["1"]["status"], "REVIEW_TOO_MANY_CUES")
        self.assertEqual(results["1"]["reason_code"], "sin_lugar_por_cues_conservados")
        self.assertEqual(write_plans, [])

    def test_a_plan_with_no_rows_falls_back_with_its_own_reason_code(self):
        # The exact fixture TooManyCuesRealLimitTests already uses - predates "rows" being persisted.
        plan = {"blocked": False, "grid_offset_review": ON_GRID, "unified_phase": {"production_delta": 0}, "windows": [],
               "projected_cues": [{"start_seconds": float(i), "state_bits": "100"} for i in range(5)],
               "harm_review_flags": {}, "harm_compressed": False, "vocal_meta": [], "human_vocal_conflicts": []}
        hps.save_plan("1", plan, {"audio_sha256": "x"}, self.store_dir)
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": i, "color": 3, "comment": "Drop"} for i in range(7)])
        results, write_plans = hw._plan_real_write(["1"], self.store_dir, self.snapshot_dir, adapter, None)
        self.assertEqual(results["1"]["status"], "REVIEW_TOO_MANY_CUES")
        self.assertEqual(results["1"]["reason_code"], "no_rows_recompute_pending")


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

    def replace_many(self, backup, cues_by_content):
        for content_id, cues in cues_by_content.items():
            self.replace_pha_cues(content_id, cues)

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
        # 2026-11-11: latest_backup() now picks by real mtime, not alphabetical order (a real bug found
        # right before the first real undo - see latest_backup()'s own docstring) - os.utime here makes
        # this deterministic regardless of how fast the two write_text() calls actually run, instead of
        # relying on the filesystem's clock resolution between them (intermittently flaky otherwise).
        import os
        older = self.dir / "master.db.pha_sync_20261101_000000.bak"
        newer = self.dir / "master.db.pha_sync_20261102_000000.bak"
        older.write_text("older", encoding="utf-8")
        newer.write_text("newer", encoding="utf-8")
        os.utime(older, (1000, 1000))
        os.utime(newer, (2000, 2000))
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
