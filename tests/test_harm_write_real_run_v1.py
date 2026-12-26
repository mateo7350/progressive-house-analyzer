"""harm_write_v1.real_run() (2026-11-10, the real B7 write): the 7 contract tests the user explicitly
asked for, run against a throw-away COPY of the real master.db (_real_master_db_copy.py) with a REAL
RealRekordboxAdapter/RealUndoAdapter - never a fake, never the original master.db. Each test gets its own
fresh copy."""
import sys
import tempfile
import unittest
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
    import rekordbox_adapter_v1 as ra  # noqa: E402
    import rekordbox_sync as rs  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402
import _real_master_db_copy as dbcopy  # noqa: E402
from _protect_production_paths import ProductionPathsMustStayUntouched  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv-rekordbox-audit (not .venv)")
    copy_path, cleanup = dbcopy.make_copy()
    if copy_path is None:
        raise unittest.SkipTest("real master.db not safely copyable right now (missing, or Rekordbox is open)")
    cleanup()


def tearDownModule():
    import shutil
    for d in Path(tempfile.gettempdir()).glob("pha_f17_contract_*"):
        shutil.rmtree(d, ignore_errors=True)


# the grid was measured against the kicks and sits on them (without it the writer refuses the track)
VALID_PLAN = {"blocked": False, "grid_offset_review": {"unmeasurable": False, "flagged": False, "calibrated_ms": 0.0},
             "unified_phase": {"production_delta": 0}, "windows": [],
             "projected_cues": [{"start_seconds": 1.0, "state_bits": "100"},
                                {"start_seconds": 33.0, "state_bits": "200"}],
             "harm_review_flags": {}, "harm_compressed": False, "vocal_meta": [], "human_vocal_conflicts": []}


def _set_live_pha_cues(db_path, content_id, cues):
    """Test-only direct write (bypasses hw's own primitive on purpose, so fixture setup never depends on
    the code under test): sets the live DjmdCue Kind=0 PHA-matching rows for one track to exactly ``cues``.
    Never touches hot cues or non-PHA memory cues."""
    Rekordbox6Database, tables, _ = rs._db_modules()
    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    try:
        track = db.session.query(tables.DjmdContent).filter_by(ID=str(content_id)).one()
        for c in db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID, Kind=0).all():
            if c.Comment and rs.PHA_RE.fullmatch(c.Comment):
                db.session.delete(c)
        import uuid
        for x in cues:
            db.session.add(tables.DjmdCue(
                ID=str(db.generate_unused_id(tables.DjmdCue, is_28_bit=False)), UUID=str(uuid.uuid4()),
                ContentID=track.ID, ContentUUID=track.UUID, InMsec=x["in_ms"], InFrame=rs.frame_from_ms(x["in_ms"]),
                Kind=0, Color=x["color"], Comment=x["comment"]))
        db.commit()
    finally:
        rs._release_db(db)


class RealRunContractTestBase(ProductionPathsMustStayUntouched, unittest.TestCase):
    """Deliberately never holds a DjmdCue/DjmdContent session open across a whole test (a real, reproduced
    finding this round: a long-lived pyrekordbox session left open on the SAME copy while a SEPARATE
    connection commits a write causes that write's own rows to silently not persist - confirmed by
    reproducing it standalone before writing this comment, not guessed at). Every helper below opens and
    releases (rs._release_db - close() + engine.dispose()) its own short-lived connection instead, the
    same pattern real_run()/the primitive itself already uses."""

    def setUp(self):
        super().setUp()
        self.db_path, cleanup = dbcopy.make_copy()
        self.addCleanup(cleanup)
        self.store_dir = Path(tempfile.mkdtemp(prefix="pha_f17_store_"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.store_dir, ignore_errors=True))
        self.snapshot_dir = Path(tempfile.mkdtemp(prefix="pha_f17_snap_"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.snapshot_dir, ignore_errors=True))
        self.addCleanup(hw._clear_intent_log)
        _, self.tables, _ = rs._db_modules()

    def _open(self):
        Rekordbox6Database, _, _ = rs._db_modules()
        return Rekordbox6Database(path=self.db_path, db_dir=self.db_path.parent)

    def _a_real_content_id(self) -> str:
        db = self._open()
        try:
            row = db.session.query(self.tables.DjmdContent.ID).first()
        finally:
            rs._release_db(db)
        if row is None:
            self.skipTest("real library has no tracks at all - cannot run this contract test")
        return row[0]

    def _live_pha(self, content_id):
        db = self._open()
        try:
            return sorted(((c["in_ms"], c["color"], c["comment"]) for c in hw._live_pha_cues(db, self.tables, content_id)))
        finally:
            rs._release_db(db)

    def _non_pha_cues(self, content_id):
        """Hot cues and any memory cue whose comment doesn't match PHA_RE, as a plain comparable snapshot."""
        db = self._open()
        try:
            rows = db.session.query(self.tables.DjmdCue).filter_by(ContentID=str(content_id)).all()
            return sorted((int(c.ID), int(c.Kind), c.Comment) for c in rows
                          if c.Kind != 0 or not (c.Comment and rs.PHA_RE.fullmatch(c.Comment)))
        finally:
            rs._release_db(db)

    def _give_vigente_plan(self, content_id, plan=VALID_PLAN):
        hps.save_plan(content_id, plan, {"audio_sha256": "x"}, self.store_dir)


class WriteAndRereadMatchesThePlanTests(RealRunContractTestBase):
    def test_reread_is_identical_to_the_write_plan(self):
        content_id = self._a_real_content_id()
        _set_live_pha_cues(self.db_path, content_id, [])
        self._give_vigente_plan(content_id)
        results = hw.real_run([content_id], store_dir=self.store_dir, snapshot_dir=self.snapshot_dir,
                              db_path=self.db_path)
        self.assertEqual(results[content_id]["status"], "WRITTEN")
        expected = sorted((int(c["in_ms"]), c["color"], c["comment"])
                          for c in results[content_id]["write_plan"]["insert"])
        self.assertEqual(self._live_pha(content_id), expected)


class HotAndForeignCuesAreUntouchedTests(RealRunContractTestBase):
    def test_hot_and_non_pha_memory_cues_survive_a_real_write(self):
        content_id = self._a_real_content_id()
        before = self._non_pha_cues(content_id)
        _set_live_pha_cues(self.db_path, content_id, [])
        self._give_vigente_plan(content_id)
        hw.real_run([content_id], store_dir=self.store_dir, snapshot_dir=self.snapshot_dir, db_path=self.db_path)
        after = self._non_pha_cues(content_id)
        self.assertEqual(before, after)


def _add_hot_cue(db_path, content_id, kind=1, ms=1500, cti=45):
    """Test-only: a hot cue row shaped like a real one, plus its entry in the track's cue cache the way
    Rekordbox keeps it (no Comment key, ColorTableIndex present). Returns the cache entry."""
    import json
    import uuid
    Rekordbox6Database, tables, _ = rs._db_modules()
    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    try:
        track = db.session.query(tables.DjmdContent).filter_by(ID=str(content_id)).one()
        for old in db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID, Kind=kind).all():
            db.session.delete(old)
        row_id = str(db.generate_unused_id(tables.DjmdCue, is_28_bit=False))
        row_uuid = str(uuid.uuid4())
        db.session.add(tables.DjmdCue(
            ID=row_id, UUID=row_uuid, ContentID=track.ID, ContentUUID=track.UUID, InMsec=ms,
            InFrame=rs.frame_from_ms(ms), InMpegFrame=0, InMpegAbs=0, OutMsec=-1, OutFrame=0, OutMpegFrame=0,
            OutMpegAbs=0, Kind=kind, Color=-1, ColorTableIndex=cti, Comment="Test"))
        item = {"ID": row_id, "ContentID": track.ID, "ContentUUID": track.UUID, "InMsec": ms,
                "InFrame": rs.frame_from_ms(ms), "InMpegFrame": 0, "InMpegAbs": 0, "OutMsec": -1,
                "OutFrame": 0, "OutMpegFrame": 0, "OutMpegAbs": 0, "Kind": kind, "Color": -1,
                "ColorTableIndex": cti, "UUID": row_uuid, "created_at": "2026-12-09T10:00:00.000Z",
                "updated_at": "2026-12-09T10:00:00.000Z"}
        cache = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).one_or_none()
        if cache is None:
            cache = tables.ContentCue(ID=track.UUID, ContentID=track.ID, Cues="[]", rb_cue_count=0,
                                      UUID=str(uuid.uuid4()))
            db.session.add(cache)
        items = [i for i in json.loads(cache.Cues or "[]") if i.get("Kind") != kind] + [item]
        cache.Cues = json.dumps(items)
        cache.rb_cue_count = len(items)
        db.commit()
    finally:
        rs._release_db(db)
    return item


class HotCuesStayInTheCueCacheTests(RealRunContractTestBase):
    def _cache(self, content_id):
        import json
        db = self._open()
        try:
            cache = db.session.query(self.tables.ContentCue).filter_by(ContentID=str(content_id)).one()
            return json.loads(cache.Cues), int(cache.rb_cue_count)
        finally:
            rs._release_db(db)

    def test_a_memory_cue_write_keeps_the_hot_cue_entries_exactly_as_they_were(self):
        content_id = self._a_real_content_id()
        _set_live_pha_cues(self.db_path, content_id, [])
        item = _add_hot_cue(self.db_path, content_id)
        hot_before = [i for i in self._cache(content_id)[0] if i["Kind"] != 0]
        self.assertIn(item, hot_before)
        self._give_vigente_plan(content_id)
        results = hw.real_run([content_id], store_dir=self.store_dir, snapshot_dir=self.snapshot_dir,
                              db_path=self.db_path)
        self.assertEqual(results[content_id]["status"], "WRITTEN")
        items, count = self._cache(content_id)
        self.assertEqual([i for i in items if i["Kind"] != 0], hot_before)
        self.assertEqual(count, len(items))
        self.assertGreaterEqual(len([i for i in items if i["Kind"] == 0]), len(VALID_PLAN["projected_cues"]))


    def test_the_adapter_reads_the_hot_cue_with_its_row_id_and_uuid(self):
        content_id = self._a_real_content_id()
        item = _add_hot_cue(self.db_path, content_id, kind=3, ms=1500, cti=14)
        got = [c for c in ra.RealRekordboxAdapter(self.db_path).get_hot_cues(content_id) if c["kind"] == 3]
        self.assertEqual(got, [{"id": item["ID"], "uuid": item["UUID"], "kind": 3, "in_ms": 1500,
                                "color_table_index": 14, "comment": "Test"}])


class HandEditedPhaComment(RealRunContractTestBase):
    def test_a_pha_algo_cue_is_never_touched_by_a_real_write(self):
        content_id = self._a_real_content_id()
        _set_live_pha_cues(self.db_path, content_id, [])
        Rekordbox6Database, tables, _ = rs._db_modules()
        db = Rekordbox6Database(path=self.db_path, db_dir=self.db_path.parent)
        try:
            track = db.session.query(tables.DjmdContent).filter_by(ID=str(content_id)).one()
            import uuid
            db.session.add(tables.DjmdCue(
                ID=str(db.generate_unused_id(tables.DjmdCue, is_28_bit=False)), UUID=str(uuid.uuid4()),
                ContentID=track.ID, ContentUUID=track.UUID, InMsec=777, InFrame=rs.frame_from_ms(777),
                Kind=0, Color=2, Comment="PHA algo"))
            db.commit()
        finally:
            rs._release_db(db)
        before = self._non_pha_cues(content_id)
        self.assertTrue(any("PHA algo" in str(row) for row in before))  # it IS counted as a foreign cue
        self._give_vigente_plan(content_id)
        hw.real_run([content_id], store_dir=self.store_dir, snapshot_dir=self.snapshot_dir, db_path=self.db_path)
        self.assertEqual(before, self._non_pha_cues(content_id))


class SecondRunIsIdempotentTests(RealRunContractTestBase):
    def test_running_twice_writes_nothing_the_second_time(self):
        content_id = self._a_real_content_id()
        _set_live_pha_cues(self.db_path, content_id, [])
        self._give_vigente_plan(content_id)
        r1 = hw.real_run([content_id], store_dir=self.store_dir, snapshot_dir=self.snapshot_dir, db_path=self.db_path)
        self.assertEqual(r1[content_id]["status"], "WRITTEN")
        r2 = hw.real_run([content_id], store_dir=self.store_dir, snapshot_dir=self.snapshot_dir, db_path=self.db_path)
        self.assertEqual(r2[content_id]["status"], "NOOP_ALREADY_CURRENT")


class WriteThenUndoRestoresTheOriginalTests(RealRunContractTestBase):
    def test_undo_restores_the_exact_original_pha_cues(self):
        content_id = self._a_real_content_id()
        original = [{"in_ms": 500, "color": 3, "comment": "PHA 300"}]
        _set_live_pha_cues(self.db_path, content_id, original)
        self._give_vigente_plan(content_id)
        hw.real_run([content_id], store_dir=self.store_dir, snapshot_dir=self.snapshot_dir, db_path=self.db_path)
        self.assertNotEqual(self._live_pha(content_id),
                            sorted((c["in_ms"], c["color"], c["comment"]) for c in original))
        backups = sorted(self.db_path.parent.glob("master.db.PHA-antes-de-escribir-*.bak"))
        self.assertTrue(backups)
        # undo_last_write() looks for "master.db.pha_sync*.bak" - point this test at the real backup our
        # own write just made by renaming it into that naming convention (same file, same content).
        sync_backup = backups[-1].with_name("master.db.pha_sync_" + backups[-1].name.split("-")[4] + ".bak")
        backups[-1].rename(sync_backup)
        result = hw.undo_last_write(self.db_path, [content_id], confirm=True, snapshot_dir=self.snapshot_dir)
        self.assertTrue(result["restored"])
        self.assertEqual(self._live_pha(content_id),
                         sorted((c["in_ms"], c["color"], c["comment"]) for c in original))


class ForcedMidTransactionFailureRollsBackCompletelyTests(RealRunContractTestBase):
    def test_a_write_intent_mismatch_rolls_back_the_whole_transaction(self):
        content_id = self._a_real_content_id()
        original = [{"in_ms": 500, "color": 3, "comment": "PHA 300"}]
        _set_live_pha_cues(self.db_path, content_id, original)
        # a write plan whose "delete" names a cue that is NOT live - forces WriteIntentMismatch mid-write
        bad_plan = {"content_id": content_id, "delete": [{"in_ms": 999999, "color": 1, "comment": "PHA 100"}],
                   "insert": [{"in_ms": 777, "color": 2, "comment": "PHA 200"}]}
        with self.assertRaises(hw.WriteIntentMismatch):
            hw.replace_pha_cues_transactional(self.db_path, [bad_plan], self.snapshot_dir)
        self.assertEqual(self._live_pha(content_id),
                         sorted((c["in_ms"], c["color"], c["comment"]) for c in original))
        self.assertIsNone(hw._read_intent_log())  # cleared on failure, never left dangling


class ProgressAndFailureReportTests(RealRunContractTestBase):
    """What «Listos para escribir» shows while and after a write comes from the writer, never from a timer or a guess."""

    def test_the_steps_are_reported_as_they_happen(self):
        content_id = self._a_real_content_id()
        _set_live_pha_cues(self.db_path, content_id, [])
        self._give_vigente_plan(content_id)
        steps = []
        hw.real_run([content_id], store_dir=self.store_dir, snapshot_dir=self.snapshot_dir, db_path=self.db_path,
                    progress=lambda phase, cid=None: steps.append((phase, cid)))
        self.assertEqual(steps, [("copy", None), ("write", None), ("review", None), ("verified", str(content_id))])

    def test_a_write_that_rolls_back_says_it_was_checked_and_nothing_changed(self):
        content_id = self._a_real_content_id()
        _set_live_pha_cues(self.db_path, content_id, [])
        bad_plan = {"content_id": content_id, "delete": [{"in_ms": 999999, "color": 1, "comment": "PHA 100"}],
                    "insert": [{"in_ms": 777, "color": 2, "comment": "PHA 200"}]}
        with self.assertRaises(hw.WriteIntentMismatch) as cm:
            hw.replace_pha_cues_transactional(self.db_path, [bad_plan], self.snapshot_dir)
        self.assertIs(cm.exception.pha_unchanged, True)

    def test_a_failure_after_the_commit_never_says_nothing_changed(self):
        content_id = self._a_real_content_id()
        _set_live_pha_cues(self.db_path, content_id, [])
        self._give_vigente_plan(content_id)
        import unittest.mock as mock
        with mock.patch.object(hw, "_confirm_persisted", side_effect=hw.PersistenceUnconfirmed("x")):
            with self.assertRaises(hw.PersistenceUnconfirmed) as cm:
                hw.real_run([content_id], store_dir=self.store_dir, snapshot_dir=self.snapshot_dir, db_path=self.db_path)
        hw.release_lock()
        self.assertIs(cm.exception.pha_unchanged, False)


class RekordboxOpenRefusesToWriteTests(RealRunContractTestBase):
    def test_refuses_with_a_clear_reason_when_rekordbox_is_open(self):
        content_id = self._a_real_content_id()
        _set_live_pha_cues(self.db_path, content_id, [])
        self._give_vigente_plan(content_id)
        import unittest.mock as mock
        with mock.patch.object(rs, "rekordbox_pid", return_value=99999):
            with self.assertRaises(RuntimeError) as cm:
                hw.replace_pha_cues_transactional(
                    self.db_path, [hw.build_write_plan(content_id, VALID_PLAN, [])], self.snapshot_dir)
        self.assertEqual(str(cm.exception), "BLOCKED_REKORDBOX_OPEN")
        self.assertEqual(self._live_pha(content_id), [])


class PendingWriteIntentRecoveryTests(RealRunContractTestBase):
    """Point 5, the 3 required cases: live matches "after" (complete the snapshot), live matches "before"
    (discard), live matches neither (real error, never guessed)."""

    def _leave_pending_intent(self, content_id, before, after):
        write_plan = {"content_id": content_id, "delete": before, "insert": after}
        hw._write_intent_log([write_plan], self.db_path)
        return write_plan

    def test_live_matches_after_completes_the_missing_snapshot(self):
        content_id = self._a_real_content_id()
        before = [{"in_ms": 500, "color": 3, "comment": "PHA 300"}]
        after = [{"in_ms": 600, "color": 1, "comment": "PHA 100"}]
        _set_live_pha_cues(self.db_path, content_id, after)  # the write DID land, just the snapshot is missing
        self._leave_pending_intent(content_id, before, after)
        result = hw.recover_pending_write_intent(self.db_path, ra.RealRekordboxAdapter(self.db_path), self.snapshot_dir)
        self.assertEqual(result["results"][0]["resolution"], "COMPLETED_MISSING_SNAPSHOT")
        snap = ra.load_write_snapshot(content_id, self.snapshot_dir)
        self.assertEqual(sorted((c["in_ms"], c["color"], c["comment"]) for c in snap["cues"]),
                         sorted((c["in_ms"], c["color"], c["comment"]) for c in after))
        self.assertIsNone(hw._read_intent_log())

    def test_live_matches_before_discards_the_never_written_intent(self):
        content_id = self._a_real_content_id()
        before = [{"in_ms": 500, "color": 3, "comment": "PHA 300"}]
        after = [{"in_ms": 600, "color": 1, "comment": "PHA 100"}]
        _set_live_pha_cues(self.db_path, content_id, before)  # the write never actually reached the DB
        self._leave_pending_intent(content_id, before, after)
        result = hw.recover_pending_write_intent(self.db_path, ra.RealRekordboxAdapter(self.db_path), self.snapshot_dir)
        self.assertEqual(result["results"][0]["resolution"], "DISCARDED_NEVER_WRITTEN")
        self.assertIsNone(ra.load_write_snapshot(content_id, self.snapshot_dir))
        self.assertIsNone(hw._read_intent_log())

    def test_live_matches_neither_raises_a_real_error_never_a_guess(self):
        content_id = self._a_real_content_id()
        before = [{"in_ms": 500, "color": 3, "comment": "PHA 300"}]
        after = [{"in_ms": 600, "color": 1, "comment": "PHA 100"}]
        unexpected = [{"in_ms": 123, "color": 4, "comment": "PHA 000"}]
        _set_live_pha_cues(self.db_path, content_id, unexpected)
        self._leave_pending_intent(content_id, before, after)
        with self.assertRaises(hw.WriteIntentUnresolvable):
            hw.recover_pending_write_intent(self.db_path, ra.RealRekordboxAdapter(self.db_path), self.snapshot_dir)
        self.assertIsNotNone(hw._read_intent_log())  # left in place - a human needs to look, never cleared

    def test_no_pending_intent_is_a_cheap_no_op(self):
        result = hw.recover_pending_write_intent(self.db_path, ra.RealRekordboxAdapter(self.db_path), self.snapshot_dir)
        self.assertEqual(result, {"had_pending_intent": False})


class MemoryCueRowIdsTests(RealRunContractTestBase):
    def _write(self, content_id, plan=VALID_PLAN):
        self._give_vigente_plan(content_id, plan)
        return hw.real_run([content_id], store_dir=self.store_dir, snapshot_dir=self.snapshot_dir,
                           db_path=self.db_path)[content_id]

    def _rows(self, content_id):
        return ra.RealRekordboxAdapter(self.db_path).get_memory_cues(content_id)

    def _edit(self, row_id, **fields):
        db = self._open()
        try:
            row = db.session.query(self.tables.DjmdCue).filter_by(ID=row_id).one()
            for name, value in fields.items():
                setattr(row, name, value)
            db.commit()
        finally:
            rs._release_db(db)

    def _fresh_track(self):
        content_id = self._a_real_content_id()
        _set_live_pha_cues(self.db_path, content_id, [])
        return content_id

    def _written_rows(self, content_id):
        return ra.load_write_snapshot(content_id, self.snapshot_dir)["cues"]

    def test_the_snapshot_names_the_rows_it_wrote(self):
        content_id = self._fresh_track()
        self.assertEqual(self._write(content_id)["status"], "WRITTEN")
        live = {c["id"]: c for c in self._rows(content_id)}
        written = self._written_rows(content_id)
        self.assertEqual(len(written), len(VALID_PLAN["projected_cues"]))
        for c in written:
            self.assertEqual(c, live[c["id"]])

    def test_a_hand_edited_comment_stops_the_write_and_the_cue_stays(self):
        content_id = self._fresh_track()
        self._write(content_id)
        row_id = self._written_rows(content_id)[0]["id"]
        self._edit(row_id, Comment="mi nota")
        before = self._rows(content_id)
        self.assertEqual(self._write(content_id)["status"], "REVIEW_MANUAL_EDIT_DETECTED")
        self.assertEqual(self._rows(content_id), before)

    def test_a_cue_made_by_hand_with_a_pha_comment_survives_a_rewrite(self):
        content_id = self._fresh_track()
        self._write(content_id)
        _, tables, _ = rs._db_modules()
        db = self._open()
        try:
            track = db.session.query(tables.DjmdContent).filter_by(ID=str(content_id)).one()
            mine = str(db.generate_unused_id(tables.DjmdCue, is_28_bit=False))
            db.session.add(tables.DjmdCue(ID=mine, UUID="mine-uuid", ContentID=track.ID, ContentUUID=track.UUID,
                                          InMsec=70000, InFrame=rs.frame_from_ms(70000), Kind=0, Color=2,
                                          Comment="PHA 200"))
            db.commit()
        finally:
            rs._release_db(db)
        longer = {**VALID_PLAN, "projected_cues": [{"start_seconds": 2.0, "state_bits": "300"}]}
        self.assertEqual(self._write(content_id, longer)["status"], "WRITTEN")
        rows = self._rows(content_id)
        self.assertIn(mine, [c["id"] for c in rows])
        self.assertEqual([c["in_ms"] for c in rows if c["id"] != mine], [2000])

    def test_undo_puts_back_what_the_write_replaced(self):
        content_id = self._fresh_track()
        self._write(content_id)
        first = sorted(map(hw.pci.contenido, self._written_rows(content_id)))
        self._write(content_id, {**VALID_PLAN, "projected_cues": [{"start_seconds": 2.0, "state_bits": "300"}]})
        record = hw.last_write_info(self.db_path, self.snapshot_dir)
        result = hw.undo_recorded_write(self.db_path, record["written_at"], self.snapshot_dir)
        self.assertTrue(result["restored"], result)
        self.assertEqual(sorted(map(hw.pci.contenido, self._rows(content_id))), first)
        self.assertEqual(sorted(c["id"] for c in self._rows(content_id)),
                         sorted(c["id"] for c in self._written_rows(content_id)))

    def test_a_write_cut_before_its_snapshot_is_completed_with_the_row_ids(self):
        content_id = self._fresh_track()
        with mock.patch.object(hw, "_confirm_persisted", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self._write(content_id)
        hw.release_lock()
        outcome = hw.recover_pending_write_intent(self.db_path, snapshot_dir=self.snapshot_dir)
        self.assertEqual(outcome["results"][0]["resolution"], "COMPLETED_MISSING_SNAPSHOT")
        self.assertEqual(sorted(c["id"] for c in self._written_rows(content_id)),
                         sorted(c["id"] for c in self._rows(content_id)))


if __name__ == "__main__":
    unittest.main()
