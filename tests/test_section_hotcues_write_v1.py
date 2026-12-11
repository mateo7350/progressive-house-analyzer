"""Section hot cues written for real, against a throw-away COPY of master.db (never the original): what lands on
pads A-E, what is never touched, conflicts, undo and an interrupted write."""
import json
import os
import shutil
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import pyrekordbox  # noqa: F401
    import psutil  # noqa: F401
    import harm_write_v1 as hw  # noqa: E402
    import harm_plan_store_v1 as hps  # noqa: E402
    import human_decisions_v1 as hd  # noqa: E402
    import rekordbox_adapter_v1 as ra  # noqa: E402
    import rekordbox_sync as rs  # noqa: E402
    import review_questions_v1 as rqv  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402
import _real_master_db_copy as dbcopy  # noqa: E402

if _MISSING_DEP is None:
    from test_harm_write_real_run_v1 import RealRunContractTestBase, VALID_PLAN, _set_live_pha_cues  # noqa: E402
else:
    RealRunContractTestBase = unittest.TestCase


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv-rekordbox-audit (not .venv)")
    copy_path, cleanup = dbcopy.make_copy()
    if copy_path is None:
        raise unittest.SkipTest("real master.db not safely copyable right now (missing, or Rekordbox is open)")
    cleanup()


GRID = [{"beat_in_bar": i % 4 + 1, "time_ms": 250 + i * 500} for i in range(400)]
MARKS = {"intro_buildup": 32.25, "buildup_main": 64.25, "main_builddown": 96.25, "builddown_outro": 128.25}
FULL = {1: (250, 22, "Intro"), 2: (32250, 45, "Build Up"), 3: (64250, 38, "Main"), 5: (96250, 22, "Build Down"),
        6: (128250, 9, "Outro")}


def hot_plan(*bits):
    """VALID_PLAN plus its quadratures, one every 32 s - what colours the hot cues."""
    bits = bits or ("000", "010", "200", "000", "400")
    return {**VALID_PLAN, "rows": [{"start_seconds": 0.25 + 32 * i, "state_bits": b} for i, b in enumerate(bits)]}


class SectionHotCueBase(RealRunContractTestBase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"PHA_SECTION_HOTCUES": "1", "PHA_HOT_COLORS_CONFIRMED": "1"})
        env.start()
        self.addCleanup(env.stop)
        self.work = Path(tempfile.mkdtemp(prefix="pha_f17_hot_"))
        self.addCleanup(lambda: shutil.rmtree(self.work, ignore_errors=True))
        self.decisions_dir, self.grid_dir = self.work / "decisions", self.work / "grid"
        self.decisions_dir.mkdir()
        self.grid_dir.mkdir()
        self.cid = self._a_real_content_id()
        (self.grid_dir / f"{self.cid}.json").write_text(json.dumps({"grid": GRID}), encoding="utf-8")
        _set_live_pha_cues(self.db_path, self.cid, [])
        self._clear_hot()
        self._give_vigente_plan(self.cid, hot_plan())
        self.mark(MARKS)

    def mark(self, marks: dict):
        for tipo, seconds in marks.items():
            rqv.answer_section_question(self.cid, tipo, "marcado" if seconds is not None else "no_existe",
                                        seconds=seconds, grid=GRID, decisions_dir=self.decisions_dir)

    def _kw(self):
        return {"store_dir": self.store_dir, "snapshot_dir": self.snapshot_dir, "db_path": self.db_path,
                "decisions_dir": self.decisions_dir, "grid_cache_dir": self.grid_dir}

    def write(self) -> dict:
        return hw.real_run([self.cid], **self._kw())[self.cid]

    def preview(self) -> dict:
        return hw.preview_real_write([self.cid], **self._kw())[self.cid]

    def _db(self, fn, commit=False):
        db = self._open()
        try:
            out = fn(db, db.session.query(self.tables.DjmdContent).filter_by(ID=str(self.cid)).one())
            if commit:
                db.commit()
            return out
        finally:
            rs._release_db(db)

    def _hot_rows(self, db, track):
        return db.session.query(self.tables.DjmdCue).filter(
            self.tables.DjmdCue.ContentID == track.ID, self.tables.DjmdCue.Kind != 0).all()

    def _clear_hot(self):
        def run(db, track):
            for c in self._hot_rows(db, track):
                db.session.delete(c)
            cache = db.session.query(self.tables.ContentCue).filter_by(ContentID=track.ID).one_or_none()
            if cache is not None:
                items = [i for i in json.loads(cache.Cues or "[]") if i.get("Kind") == 0]
                cache.Cues, cache.rb_cue_count = json.dumps(items), len(items)
        self._db(run, commit=True)

    def mate_adds(self, kind, ms=5000, comment="mio"):
        def run(db, track):
            db.session.add(self.tables.DjmdCue(
                ID=str(db.generate_unused_id(self.tables.DjmdCue, is_28_bit=False)), UUID=str(uuid.uuid4()),
                ContentID=track.ID, ContentUUID=track.UUID, InMsec=ms, InFrame=rs.frame_from_ms(ms), Kind=kind,
                Color=-1, ColorTableIndex=45, OutMsec=-1, Comment=comment))
        self._db(run, commit=True)

    def mate_changes(self, kind, **values):
        def run(db, track):
            row = next(c for c in self._hot_rows(db, track) if c.Kind == kind)
            if values:
                for k, v in values.items():
                    setattr(row, k, v)
            else:
                db.session.delete(row)
        self._db(run, commit=True)

    def hot(self) -> dict:
        return self._db(lambda db, t: {int(c.Kind): (int(c.InMsec), c.ColorTableIndex, c.Comment)
                                       for c in self._hot_rows(db, t)})

    def cache_hot_ids(self) -> set:
        def run(db, track):
            cache = db.session.query(self.tables.ContentCue).filter_by(ContentID=track.ID).one()
            items = json.loads(cache.Cues)
            assert int(cache.rb_cue_count) == len(items)
            return {str(i["ID"]) for i in items if i["Kind"] != 0}
        return self._db(run)

    def row_ids(self) -> set:
        return self._db(lambda db, t: {str(c.ID) for c in self._hot_rows(db, t)})


class WriteTests(SectionHotCueBase):
    def test_the_marked_pads_land_with_their_colour_and_name_in_rows_cache_and_snapshot(self):
        self.assertEqual(self.write()["status"], "WRITTEN")
        self.assertEqual(self.hot(), FULL)
        self.assertEqual(self.cache_hot_ids(), self.row_ids())
        owned = ra.load_write_snapshot(self.cid, self.snapshot_dir)["hot_cues"]
        self.assertEqual({c["id"] for c in owned}, self.row_ids())

    def test_a_second_run_writes_nothing(self):
        self.write()
        self.assertEqual(self.write()["status"], "NOOP_ALREADY_CURRENT")

    def test_switched_off_nothing_about_hot_cues_happens(self):
        with mock.patch.dict(os.environ, {"PHA_SECTION_HOTCUES": "0"}):
            self.assertEqual(self.write()["status"], "WRITTEN")
        self.assertEqual(self.hot(), {})

    def test_a_moved_mark_replaces_phas_own_hot_cue(self):
        self.write()
        self.mark({"buildup_main": 80.25})
        self.assertEqual(self.write()["status"], "WRITTEN")
        self.assertEqual(self.hot()[3], (80250, 38, "Main"))
        self.assertEqual(self.cache_hot_ids(), self.row_ids())

    def test_a_section_that_stops_existing_empties_its_pad(self):
        self.write()
        self.mark({"main_builddown": None})
        self.write()
        self.assertEqual(sorted(self.hot()), [1, 2, 3, 6])


class ColourFollowsThePlanTests(SectionHotCueBase):
    def test_a_recalculated_colour_replaces_phas_hot_cue_and_undo_brings_the_old_one_back(self):
        self.write()
        self._give_vigente_plan(self.cid, hot_plan("000", "010", "600", "000", "400"))
        self.assertEqual(self.write()["status"], "WRITTEN")
        self.assertEqual(self.hot(), {**FULL, 3: (64250, 56, "Main")})
        self.assertTrue(hw.undo_recorded_write(self.db_path, hw.last_write_info(self.db_path, self.snapshot_dir)["written_at"],
                                               self.snapshot_dir)["restored"])
        self.assertEqual(self.hot(), FULL)

    def test_until_the_colours_are_confirmed_nothing_is_written_changed_or_forgotten(self):
        with mock.patch.dict(os.environ, {"PHA_HOT_COLORS_CONFIRMED": "0"}):
            result = self.write()
            self.assertEqual((result["status"], self.hot()), ("WRITTEN", {}))  # the memory cues still go
            self.assertIn("en pausa", " ".join(result["reasons"]))
        self.write()
        owned = ra.load_write_snapshot(self.cid, self.snapshot_dir)["hot_cues"]
        with mock.patch.dict(os.environ, {"PHA_HOT_COLORS_CONFIRMED": "0"}):
            self.mark({"buildup_main": 80.25})
            self.assertEqual(self.write()["status"], "NOOP_ALREADY_CURRENT")
        self.assertEqual(self.hot(), FULL)
        self.assertEqual(ra.load_write_snapshot(self.cid, self.snapshot_dir)["hot_cues"], owned)


class MateOwnsThePadTests(SectionHotCueBase):
    def test_a_foreign_hot_cue_is_never_touched_and_the_other_pads_are_written(self):
        self.mate_adds(kind=3)
        self.mate_adds(kind=9, ms=7000)
        result = self.write()
        self.assertEqual(result["status"], "WRITTEN")
        self.assertIn("El pad C tiene un hot cue tuyo", " ".join(result["reasons"]))
        hot = self.hot()
        self.assertEqual((hot[3], hot[9]), ((5000, 45, "mio"), (7000, 45, "mio")))
        self.assertEqual({k: v for k, v in hot.items() if k not in (3, 9)}, {k: v for k, v in FULL.items() if k != 3})
        again = self.write()
        self.assertEqual(again["status"], "NOOP_ALREADY_CURRENT")
        self.assertIn("pad C", " ".join(again["reasons"]))

    def test_freeing_the_pad_lets_pha_write_it(self):
        self.mate_adds(kind=3)
        self.write()
        self.mate_changes(3)
        self.assertEqual(self.write()["status"], "WRITTEN")
        self.assertEqual(self.hot(), FULL)

    def _assert_blocked_like_a_manual_memory_edit(self, words):
        before = (self.hot(), self._live_pha(self.cid))
        self.mark({"buildup_main": 80.25})
        for _ in range(2):
            result = self.write()
            self.assertEqual(result["status"], "REVIEW_MANUAL_EDIT_DETECTED")
            self.assertIn(words, " ".join(result["reasons"]))
        self.assertEqual((self.hot(), self._live_pha(self.cid)), before)

    def test_a_hot_cue_mate_moved_stops_the_track(self):
        self.write()
        self.mate_changes(3, InMsec=70000)
        self._assert_blocked_like_a_manual_memory_edit("Cambiaste en Rekordbox")

    def test_a_hot_cue_mate_deleted_is_not_put_back_even_after_saving_the_sections_again(self):
        self.write()
        self.mate_changes(3)
        self._assert_blocked_like_a_manual_memory_edit("Borraste en Rekordbox")
        self.assertNotIn(3, self.hot())

    def test_a_hot_cue_mate_replaced_with_their_own_stops_the_track(self):
        self.write()
        self.mate_changes(3)
        self.mate_adds(kind=3)
        self._assert_blocked_like_a_manual_memory_edit("Cambiaste en Rekordbox")


class TakeMateChangeTests(SectionHotCueBase):
    def take(self) -> dict:
        return hw.take_hot_cue_changes(self.cid, ra.RealRekordboxAdapter(self.db_path), self.snapshot_dir,
                                       self.decisions_dir, self.grid_dir, self.store_dir)

    def seconds(self, tipo):
        return hd.section_decisions(self.cid, self.decisions_dir)[tipo]["seconds"]

    def test_a_moved_hot_cue_becomes_the_mark_and_the_track_can_be_written_again(self):
        self.write()
        self.mate_changes(3)
        self.mate_adds(kind=3, ms=80250, comment="")  # moving a hot cue re-creates its row
        self.assertEqual(self.take(), {"marked": ["Main"], "released": []})
        self.assertEqual(self.seconds("buildup_main"), 80.25)
        self.assertEqual(self.write()["status"], "WRITTEN")
        self.assertEqual(self.hot()[3], (80250, 38, "Main"))
        self.assertLessEqual(self.row_ids(), self.cache_hot_ids())  # (the simulated move did not clean the old cache entry)

    def test_a_renamed_one_and_a_moved_intro_become_mates_own(self):
        self.write()
        self.mate_changes(3, Comment="drop")
        self.mate_changes(1, InMsec=4250)
        self.assertEqual(self.take(), {"marked": [], "released": ["Intro", "Main"]})
        self.write()
        self.assertEqual((self.hot()[3][2], self.hot()[1][0]), ("drop", 4250))

    def test_a_move_that_breaks_the_order_saves_nothing(self):
        self.write()
        self.mate_changes(3, InMsec=140250)  # past the Outro
        before = (ra.load_write_snapshot(self.cid, self.snapshot_dir), self.seconds("buildup_main"))
        with self.assertRaisesRegex(ValueError, "fuera de orden"):
            self.take()
        self.assertEqual((ra.load_write_snapshot(self.cid, self.snapshot_dir), self.seconds("buildup_main")), before)

    def test_nothing_to_take(self):
        self.write()
        with self.assertRaisesRegex(ValueError, "No hay ningún"):
            self.take()


class ShownPlanFingerprintTests(SectionHotCueBase):
    def test_a_mark_moved_after_the_preview_changes_the_fingerprint(self):
        sig = lambda: hw.section_pads_signature(self.cid, self.decisions_dir, self.grid_dir, self.store_dir)
        before = sig()
        self.assertEqual(len(before), 5)
        self.mark({"buildup_main": 80.25})
        self.assertNotEqual(sig(), before)
        import review_decisions as rd
        plain = {"cues": VALID_PLAN["projected_cues"]}
        self.assertEqual(rd.fingerprint({**plain, "hot_pads": []}, GRID), rd.fingerprint(plain, GRID))
        self.assertNotEqual(rd.fingerprint({**plain, "hot_pads": before}, GRID), rd.fingerprint(plain, GRID))


class UndoTests(SectionHotCueBase):
    def undo(self):
        return hw.undo_last_write(self.db_path, [self.cid], confirm=True, snapshot_dir=self.snapshot_dir)

    def test_undoing_the_first_write_empties_phas_pads_and_keeps_mates(self):
        self.mate_adds(kind=3)
        self.write()
        self.assertTrue(self.undo()["restored"])
        self.assertEqual(self.hot(), {3: (5000, 45, "mio")})
        self.assertEqual(self.cache_hot_ids() & self.row_ids(), self.cache_hot_ids())

    def test_undoing_a_replacement_brings_the_previous_position_back_as_phas(self):
        import time
        self.write()
        time.sleep(1.1)
        self.mark({"buildup_main": 80.25})
        self.write()
        time.sleep(1.1)
        self.undo()
        self.assertEqual(self.hot(), FULL)
        self.assertEqual({c["id"] for c in ra.load_write_snapshot(self.cid, self.snapshot_dir)["hot_cues"]},
                         self.row_ids())

    def test_a_pad_mate_changed_after_the_write_is_not_undone(self):
        self.write()
        self.mate_changes(3, InMsec=70000)
        self.undo()
        self.assertEqual(self.hot(), {3: (70000, 38, "Main")})


class RecordedUndoTests(SectionHotCueBase):
    """The "Deshacer la última escritura" button: harm_write_v1.undo_recorded_write()."""

    def memory(self) -> list:
        return self._db(lambda db, t: sorted(
            (int(c.InMsec), int(c.Color), c.Comment)
            for c in db.session.query(self.tables.DjmdCue).filter_by(ContentID=t.ID, Kind=0).all()))

    def record(self):
        return hw.last_write_info(self.db_path, self.snapshot_dir)

    def undo(self, written_at=None):
        return hw.undo_recorded_write(self.db_path, written_at or self.record()["written_at"], self.snapshot_dir)

    def test_nothing_written_nothing_to_undo(self):
        self.assertIsNone(self.record())
        self.assertEqual(self.undo("x")["reason"], "NOTHING_TO_UNDO")

    def test_it_brings_back_what_was_there_once_and_the_track_can_be_written_again(self):
        self.mate_adds(kind=7)
        before = (self.hot(), self.memory())
        self.write()
        written = (self.hot(), self.memory())
        self.assertEqual(self.record()["content_ids"], [self.cid])
        self.assertTrue(self.undo()["restored"])
        self.assertEqual((self.hot(), self.memory()), before)
        self.assertIsNone(self.record())  # a second press cannot redo the write
        self.assertEqual(self.write()["status"], "WRITTEN")
        self.assertEqual((self.hot(), self.memory()), written)
        self.assertEqual(self.write()["status"], "NOOP_ALREADY_CURRENT")

    def test_a_run_that_writes_nothing_keeps_the_previous_record(self):
        self.write()
        first = self.record()
        self.write()
        self.assertEqual(self.record(), first)

    def test_a_track_changed_by_hand_since_the_write_is_left_alone(self):
        self.write()
        self.mate_changes(3, InMsec=70000)
        kept = (self.hot(), self.memory())
        out = self.undo()
        self.assertEqual((out["reason"], out["skipped"]), ("ALL_EDITED_BY_HAND", [self.cid]))
        self.assertEqual((self.hot(), self.memory()), kept)
        self.assertIsNotNone(self.record())

    def test_only_the_write_the_person_was_shown(self):
        self.write()
        self.assertEqual(self.undo("2020-01-01T00:00:00")["reason"], "LAST_WRITE_CHANGED")
        self.assertEqual(self.hot(), FULL)

    def test_a_write_of_two_tracks_is_undone_on_both(self):
        first = self.cid
        other = self._db(lambda db, t: str(db.session.query(self.tables.DjmdContent)
                                           .filter(self.tables.DjmdContent.ID != t.ID).first().ID))
        self.cid = other
        (self.grid_dir / f"{other}.json").write_text(json.dumps({"grid": GRID}), encoding="utf-8")
        _set_live_pha_cues(self.db_path, other, [])
        self._clear_hot()
        self._give_vigente_plan(other, hot_plan())
        self.mark(MARKS)
        out = hw.real_run([first, other], **self._kw())
        self.assertEqual({v["status"] for v in out.values()}, {"WRITTEN"})
        self.assertEqual(self.undo()["restored_tracks"], [first, other])
        for cid in (first, other):
            self.cid = cid
            self.assertEqual((self.hot(), self.memory()), ({}, []))


class InterruptedWriteTests(SectionHotCueBase):
    def test_a_write_cut_before_its_snapshot_is_completed_with_the_ownership(self):
        with mock.patch.object(hw, "_confirm_persisted", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.write()
        self.assertEqual(self.hot(), FULL)
        out = hw.recover_pending_write_intent(self.db_path, snapshot_dir=self.snapshot_dir)
        self.assertEqual(out["results"][0]["resolution"], "COMPLETED_MISSING_SNAPSHOT")
        self.assertEqual(self.write()["status"], "NOOP_ALREADY_CURRENT")

    def test_a_pad_filled_between_preview_and_write_aborts_everything(self):
        wp = self.preview()["write_plan"]
        self.mate_adds(kind=3)
        with self.assertRaises(hw.WriteIntentMismatch):
            hw.replace_pha_cues_transactional(self.db_path, [wp], self.snapshot_dir)
        self.assertEqual(self.hot(), {3: (5000, 45, "mio")})


if __name__ == "__main__":
    unittest.main()
