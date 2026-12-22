"""rekordbox_adapter_v1 (2026-11-02, plan B6): fake adapter, PHA-cue tagging, write snapshot, manual-edit
detection. No real master.db is touched anywhere in this file."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import rekordbox_adapter_v1 as ra  # noqa: E402


class ExpectedCuesFromOldLibraryTests(unittest.TestCase):
    """2026-11-10 (protection round): the live path reads ONLY the extracted, read-only history file -
    never a real backup - confirmed here with a fake file standing in for OLD_LIBRARY_HISTORY_PATH."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.history_path = Path(self._tmp.name) / "old_library_history_v1.json"
        patcher = mock.patch.object(ra, "OLD_LIBRARY_HISTORY_PATH", self.history_path)
        patcher.start()
        self.addCleanup(patcher.stop)
        ra._HISTORY_CACHE.clear()
        self.addCleanup(ra._HISTORY_CACHE.clear)

    def _write_history(self, tracks: dict) -> None:
        self.history_path.write_text(json.dumps({"extracted_at": "2026-11-10T00:00:00Z", "tracks": tracks}),
                                     encoding="utf-8")

    def test_a_track_present_in_the_extracted_file_returns_its_real_cues(self):
        self._write_history({"1": {"cues": [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}],
                                   "source_backup": "x.bak", "source_backup_sha256": "abc"}})
        self.assertEqual(ra.expected_cues_from_old_library("1"),
                         [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}])

    def test_a_track_absent_from_the_extracted_file_returns_none(self):
        self._write_history({"999": {"cues": [], "source_backup": "x.bak", "source_backup_sha256": "abc"}})
        self.assertIsNone(ra.expected_cues_from_old_library("1"))

    def test_no_extraction_file_at_all_returns_none(self):
        self.assertIsNone(ra.expected_cues_from_old_library("1"))

    def test_history_override_bypasses_the_file_entirely(self):
        self._write_history({"1": {"cues": [{"in_ms": 1, "color": 1, "comment": "PHA 100"}],
                                   "source_backup": "x.bak", "source_backup_sha256": "abc"}})
        self.assertEqual(ra.expected_cues_from_old_library("1", history_override=[]), [])


class IsPhaCueTests(unittest.TestCase):
    def test_pha_comment_is_recognized(self):
        self.assertTrue(ra.is_pha_cue("PHA 100"))

    def test_user_comment_is_not(self):
        self.assertFalse(ra.is_pha_cue("Drop"))

    def test_a_hand_edited_pha_comment_is_not_pha(self):
        self.assertFalse(ra.is_pha_cue("PHA algo"))  # strict rule (2026-12-10): a manual edit, kept like any foreign cue

    def test_a_hand_edited_pha_comment_is_kept_and_never_blocks_or_gets_replaced(self):
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 5000, "color": 6, "comment": "PHA algo"}])
        result = ra.classify_live_cues("1", adapter, history_override=[{"in_ms": 1000, "color": 6, "comment": "PHA 101"}])
        self.assertEqual(result["kept_unrecognized"], [{"in_ms": 5000, "color": 6, "comment": "PHA algo"}])
        self.assertEqual((result["recognized"], result["manual_edits"]), ([], []))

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

    def test_the_grid_a_write_was_made_on_is_stamped_on_the_snapshot_and_nothing_else_changes(self):
        cues = [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}]
        ra.save_write_snapshot("1", cues, self.directory)
        ra.stamp_snapshot_grid("1", "grid-A", self.directory)
        loaded = ra.load_write_snapshot("1", self.directory)
        self.assertEqual((loaded["grid_fingerprint"], loaded["cues"]), ("grid-A", cues))
        ra.stamp_snapshot_grid("999", "grid-A", self.directory)          # no snapshot: nothing is created
        self.assertIsNone(ra.load_write_snapshot("999", self.directory))
        ra.stamp_snapshot_grid("1", None, self.directory)                # no fingerprint: left as it was
        self.assertEqual(ra.load_write_snapshot("1", self.directory)["grid_fingerprint"], "grid-A")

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

    def test_a_snapshot_recorded_against_a_different_db_is_never_silently_trusted(self):
        """A snapshot's own recorded db identity must match the db being compared against now - with a
        FakeRekordboxAdapter's own get_db_identity() override (never the always-None default, which would
        skip this check entirely)."""
        adapter_a = ra.FakeRekordboxAdapter()
        adapter_a._db_identity = {"path": "C:/a/master.db", "internal_id": "1:aaa"}
        adapter_b = ra.FakeRekordboxAdapter()
        adapter_b._db_identity = {"path": "C:/b/master.db", "internal_id": "2:bbb"}
        cues = [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}]
        adapter_a.seed_cues("1", cues)
        ra.save_write_snapshot("1", cues, self.directory, adapter_a.get_db_identity())
        adapter_b.seed_cues("1", cues)  # live cues identical - only the db identity differs
        result = ra.detect_manual_edit("1", adapter_b, self.directory)
        self.assertTrue(result["manual_edit"])
        self.assertEqual(result["reason"], "snapshot_db_mismatch")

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


class RealDbIdentityTests(unittest.TestCase):
    """Point 1 (follow-up safeguards round, real issue found): Rekordbox rewrites master.db on every
    save, even just opening a track - size/mtime would make every snapshot look stale the moment the
    user next opens Rekordbox, right when "deshacer" most needs a trustworthy one. Identity must be WHICH
    library, not WHICH VERSION of the file: the resolved path + DjmdProperty's own DBID/DeviceID (a real
    per-library identifier pyrekordbox exposes, confirmed against the real library). Built against a
    REAL (unencrypted, schema-only) pyrekordbox db, never a fake - this is exactly the real mechanism."""

    def setUp(self):
        try:
            import pyrekordbox  # noqa: F401
        except ImportError as exc:
            self.skipTest(f"pyrekordbox not importable here - run under .venv-rekordbox-audit: {exc}")
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / "master.db"
        self.db_path.touch()
        sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
        import rekordbox_sync as rs
        self.rs = rs
        Rekordbox6Database, self.tables, _ = rs._db_modules()
        seed = Rekordbox6Database(path=self.db_path, db_dir=self._tmp.name, unlock=False)
        self.tables.Base.metadata.create_all(seed.engine)
        seed.session.add(self.tables.DjmdProperty(DBID="prop1", DBVersion="6000", BaseDBDrive="C", CurrentDBDrive="C", DeviceID="fixed-device-uuid", Reserved1="", Reserved2="", Reserved3="", Reserved4="", Reserved5=""))
        seed.session.commit()
        rs._release_db(seed)

    def test_identity_is_stable_across_a_real_file_rewrite_same_path_different_content(self):
        adapter = ra.RealRekordboxAdapter(self.db_path, unlock=False)
        before = adapter.get_db_identity()
        self.assertEqual(before["internal_id"], "prop1:fixed-device-uuid")
        # simulate Rekordbox resaving the file: same path, genuinely different size/bytes/mtime
        import time
        time.sleep(0.05)
        with self.db_path.open("ab") as f:
            f.write(b"\x00" * 5000)
        after = ra.RealRekordboxAdapter(self.db_path, unlock=False).get_db_identity()
        self.assertEqual(before, after)

    def test_a_different_library_at_a_different_path_has_a_different_identity(self):
        other_path = Path(self._tmp.name) / "other.db"
        other_path.touch()
        Rekordbox6Database, _, _ = self.rs._db_modules()
        seed = Rekordbox6Database(path=other_path, db_dir=self._tmp.name, unlock=False)
        self.tables.Base.metadata.create_all(seed.engine)
        seed.session.add(self.tables.DjmdProperty(DBID="prop2", DBVersion="6000", BaseDBDrive="C", CurrentDBDrive="C", DeviceID="other-device-uuid", Reserved1="", Reserved2="", Reserved3="", Reserved4="", Reserved5=""))
        seed.session.commit()
        self.rs._release_db(seed)

        a = ra.RealRekordboxAdapter(self.db_path, unlock=False).get_db_identity()
        b = ra.RealRekordboxAdapter(other_path, unlock=False).get_db_identity()
        self.assertNotEqual(a, b)


class PerInstanceCachingTests(RealDbIdentityTests):
    """2026-11-14 (performance): review-list used to open the encrypted master.db 2-3 times PER TRACK (~85 s of ~105 s
    on 213 tracks). prefetch_memory_cues() = one query for all tracks; get_db_identity() memoized per instance. Both
    caches must answer EXACTLY what the uncached path answers, and never outlive the adapter instance."""

    def _add_cues(self, rows):
        Rekordbox6Database, _, _ = self.rs._db_modules()
        db = Rekordbox6Database(path=self.db_path, db_dir=self._tmp.name, unlock=False)
        try:
            for cid, ms, kind, comment in rows:
                self._n = getattr(self, "_n", 0) + 1
                db.session.add(self.tables.DjmdCue(ID=f"c{self._n}", ContentID=cid, InMsec=ms, InFrame=0, InMpegFrame=0, InMpegAbs=0, OutMsec=-1, OutFrame=0, OutMpegFrame=0, OutMpegAbs=0, Kind=kind, Color=3, ColorTableIndex=0, ActiveLoop=0, BeatLoopSize=0, CueMicrosec=0, InPointSeekInfo="", OutPointSeekInfo="", ContentUUID=f"u{cid}", UUID=f"cue{self._n}", usn=0, rb_local_usn=0, Comment=comment))
            db.session.commit()
        finally:
            self.rs._release_db(db)

    def test_prefetch_matches_the_plain_query_for_every_track_including_none_and_non_memory_kinds(self):
        self._add_cues([("1", 3000, 0, "PHA b"), ("1", 1000, 0, "PHA a"), ("1", 500, 1, "hotcue"), ("2", 700, 0, "")])
        plain = ra.RealRekordboxAdapter(self.db_path, unlock=False)
        fast = ra.RealRekordboxAdapter(self.db_path, unlock=False)
        fast.prefetch_memory_cues(["1", "2", "3", None])
        for cid in ("1", "2", "3"):
            self.assertEqual(fast.get_memory_cues(cid), plain.get_memory_cues(cid), cid)
        self.assertEqual([c["in_ms"] for c in fast.get_memory_cues("1")], [1000, 3000])  # sorted, Kind 0 only
        self.assertEqual(fast.get_memory_cues("3"), [])

    def test_prefetch_is_per_instance_a_new_adapter_sees_cues_written_afterwards(self):
        self._add_cues([("1", 1000, 0, "PHA a")])
        a = ra.RealRekordboxAdapter(self.db_path, unlock=False)
        a.prefetch_memory_cues(["1"])
        self._add_cues([("1", 2000, 0, "PHA z")])
        self.assertEqual(len(a.get_memory_cues("1")), 1)  # frozen snapshot of that one command...
        self.assertEqual(len(ra.RealRekordboxAdapter(self.db_path, unlock=False).get_memory_cues("1")), 2)  # ...never shared

    def test_an_id_that_was_not_prefetched_still_queries_the_db(self):
        self._add_cues([("9", 1000, 0, "PHA a")])
        a = ra.RealRekordboxAdapter(self.db_path, unlock=False)
        a.prefetch_memory_cues(["1"])
        self.assertEqual(len(a.get_memory_cues("9")), 1)

    def test_returned_cues_are_copies_so_a_caller_cannot_corrupt_the_cache(self):
        self._add_cues([("1", 1000, 0, "PHA a")])
        a = ra.RealRekordboxAdapter(self.db_path, unlock=False)
        a.prefetch_memory_cues(["1"])
        a.get_memory_cues("1")[0]["in_ms"] = 999999
        self.assertEqual(a.get_memory_cues("1")[0]["in_ms"], 1000)

    def test_identity_is_memoized_and_equal_to_the_uncached_value(self):
        a = ra.RealRekordboxAdapter(self.db_path, unlock=False)
        first = a.get_db_identity()
        a._rs = None  # a second call must not need the db at all
        self.assertEqual(a.get_db_identity(), first)
        self.assertEqual(first, ra.RealRekordboxAdapter(self.db_path, unlock=False).get_db_identity())


class BootstrapInitialSnapshotTests(unittest.TestCase):
    """2026-11-02 (point 3): the OLD writer (rekordbox_sync.py, still live) never saved a write snapshot -
    without a bootstrap, its first encounter with the NEW writer would either false-positive "manual edit"
    on perfectly normal old-writer cues, or worse, silently overwrite a REAL manual edit nobody recorded
    anywhere else."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_matching_old_writer_cues_bootstrap_cleanly_with_no_false_manual_edit(self):
        history = [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}]  # the old writer's real record
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}])
        result = ra.bootstrap_initial_snapshot("1", adapter, history, self.directory)
        self.assertEqual(result["status"], "BOOTSTRAPPED")
        # the test this point explicitly asks for: no false manual-edit after bootstrapping
        manual_edit = ra.detect_manual_edit("1", adapter, self.directory)
        self.assertFalse(manual_edit["manual_edit"])

    def test_a_pha_tagged_cue_at_a_different_position_is_a_real_manual_edit(self):
        """Refined the same day the per-cue rule was built: a PHA-tagged cue that does NOT match anything
        the old writer's own record says it put there means the user moved/recolored it by hand - this
        must be a real, surfaced manual edit, never silently re-recognized just because the tag is there.
        (Initially implemented as "tag alone is always enough," which would have silently replaced a
        hand-moved PHA cue - caught and fixed before trusting it further.)"""
        history = [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}]
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 5000, "color": 6, "comment": "PHA 101"}])  # different position, still tagged
        result = ra.bootstrap_initial_snapshot("1", adapter, history, self.directory)
        self.assertEqual(result["status"], "MANUAL_EDIT_ON_BOOTSTRAP")
        self.assertEqual(result["manual_edits"], [{"in_ms": 5000, "color": 6, "comment": "PHA 101"}])
        self.assertIsNone(ra.load_write_snapshot("1", self.directory))  # never bootstrapped over a real edit

    def test_a_pha_tagged_cue_with_no_old_record_at_all_is_recognized_on_the_tag_alone(self):
        """When there is NO old-library record for this track, there is nothing to check a tagged cue
        against - the tag alone is enough, same as a genuinely new track."""
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 5000, "color": 6, "comment": "PHA 101"}])
        result = ra.bootstrap_initial_snapshot("1", adapter, [], self.directory)  # no record for "1"
        self.assertEqual(result["status"], "NO_OLD_RECORD")
        self.assertEqual(result["cues"], [{"in_ms": 5000, "color": 6, "comment": "PHA 101"}])

    def test_an_unmarked_cue_matching_the_old_record_position_and_color_is_recognized(self):
        history = [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}]
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 1000, "color": 6, "comment": "Memory Cue"}])  # unmarked, exact match
        result = ra.bootstrap_initial_snapshot("1", adapter, history, self.directory)
        self.assertEqual(result["status"], "BOOTSTRAPPED")
        self.assertEqual(result["cues"], [{"in_ms": 1000, "color": 6, "comment": "Memory Cue"}])
        self.assertEqual(result["kept_unrecognized"], [])

    def test_an_unmarked_cue_matching_nothing_is_kept_unrecognized_never_deleted(self):
        history = [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}]
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 9999, "color": 2, "comment": "Drop"}])  # the user's own cue
        result = ra.bootstrap_initial_snapshot("1", adapter, history, self.directory)
        self.assertEqual(result["status"], "BOOTSTRAPPED")
        self.assertEqual(result["cues"], [])
        self.assertEqual(result["kept_unrecognized"], [{"in_ms": 9999, "color": 2, "comment": "Drop"}])

    def test_track_not_in_old_library_reports_no_old_record(self):
        adapter = ra.FakeRekordboxAdapter()
        result = ra.bootstrap_initial_snapshot("1", adapter, [], self.directory)  # no record, not in output
        self.assertEqual(result["status"], "NO_OLD_RECORD")

    def test_never_overwrites_an_existing_snapshot(self):
        ra.save_write_snapshot("1", [{"in_ms": 42, "color": 1, "comment": "PHA 100"}], self.directory)
        history = [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}]
        adapter = ra.FakeRekordboxAdapter()
        result = ra.bootstrap_initial_snapshot("1", adapter, history, self.directory)
        self.assertEqual(result["status"], "ALREADY_HAS_SNAPSHOT")
        self.assertEqual(ra.load_write_snapshot("1", self.directory)["cues"],
                        [{"in_ms": 42, "color": 1, "comment": "PHA 100"}])


class ClassifyLiveCuesSnapshotPriorityTests(unittest.TestCase):
    """2026-11-11 (real bug found validating the cue_plan connection, Guy J/139291053): once a track has a
    confirmed write_snapshot, THAT is the baseline for classify_live_cues() - never
    old_library_history_v1.json, which can predate a scheme change (old M/V/R positions never match new
    HARM positions by design) and would otherwise misclassify the track's own just-written cues as a
    manual edit."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_no_snapshot_yet_still_compares_against_old_library_history(self):
        history = [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}]
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}])
        result = ra.classify_live_cues("1", adapter, history, self.directory)
        self.assertEqual(result["recognized"], [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}])
        self.assertEqual(result["manual_edits"], [])

    def test_a_confirmed_write_matching_the_snapshot_is_recognized_not_a_manual_edit(self):
        """Guy J's real shape: an old-scheme history record exists (pre-HARM) AND a new-scheme
        write_snapshot now exists too - the snapshot wins, the stale old-scheme record is never consulted,
        so the just-written HARM cues are recognized (no duplicate insert on a second write)."""
        old_scheme_history = [{"in_ms": 312307, "color": 3, "comment": "PHA 100"}]  # pre-HARM, now obsolete
        new_cues = [{"in_ms": 112, "color": 7, "comment": "PHA 600"},
                   {"in_ms": 296697, "color": 4, "comment": "PHA 000"}]
        ra.save_write_snapshot("1", new_cues, self.directory)
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", new_cues)
        result = ra.classify_live_cues("1", adapter, old_scheme_history, self.directory)
        self.assertEqual(result["recognized"], new_cues)
        self.assertEqual(result["manual_edits"], [])

    def test_a_cue_changed_by_hand_after_a_confirmed_write_is_a_real_manual_edit(self):
        ra.save_write_snapshot("1", [{"in_ms": 112, "color": 7, "comment": "PHA 600"}], self.directory)
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 112, "color": 2, "comment": "PHA 600"}])  # recolored by hand
        result = ra.classify_live_cues("1", adapter, [], self.directory)
        self.assertEqual(result["manual_edits"], [{"in_ms": 112, "color": 2, "comment": "PHA 600"}])
        self.assertEqual(result["recognized"], [])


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

    def test_a_pha_tagged_cue_at_a_different_position_blocks_as_a_real_manual_edit(self):
        """A PHA-tagged cue that doesn't match the old writer's own record is a real, per-cue manual edit
        (see BootstrapInitialSnapshotTests for the direct coverage) - this must propagate through
        detect_manual_edit_with_bootstrap() as manual_edit=True, never silently proceed to a write."""
        history = [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}]
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 5000, "color": 6, "comment": "PHA 101"}])  # different position, still tagged
        result = ra.detect_manual_edit_with_bootstrap("1", adapter, history, self.directory)
        self.assertTrue(result["manual_edit"])
        self.assertEqual(result["reason"], "manual_edit_on_bootstrap")
        self.assertIsNone(ra.load_write_snapshot("1", self.directory))

    def test_an_unrecognized_cue_is_reported_but_never_blocks_the_write(self):
        history = [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}]
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 9999, "color": 2, "comment": "Drop"}])  # the user's own cue
        result = ra.detect_manual_edit_with_bootstrap("1", adapter, history, self.directory)
        self.assertFalse(result["manual_edit"])
        self.assertEqual(result["kept_unrecognized"], [{"in_ms": 9999, "color": 2, "comment": "Drop"}])

    def test_a_clean_bootstrap_proceeds_to_a_real_false(self):
        history = [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}]
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 1000, "color": 6, "comment": "PHA 101"}])  # matches the old record
        result = ra.detect_manual_edit_with_bootstrap("1", adapter, history, self.directory)
        self.assertFalse(result["manual_edit"])
        self.assertIsNone(result["reason"])  # a REAL, verified false - not "no_snapshot_yet"
        self.assertIsNotNone(ra.load_write_snapshot("1", self.directory))  # bootstrapped for next time

    def test_an_existing_snapshot_skips_bootstrap_and_compares_directly(self):
        ra.save_write_snapshot("1", [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}], self.directory)
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 1000, "color": 5, "comment": "PHA 100"}])  # recolored by hand
        result = ra.detect_manual_edit_with_bootstrap("1", adapter, [], self.directory)
        self.assertTrue(result["manual_edit"])
        self.assertIsNone(result.get("reason"))  # a real detected edit, not the ambiguous-bootstrap reason

    def test_no_old_record_at_all_still_bootstraps_from_live_state(self):
        """2026-11-10: NO_OLD_RECORD now bootstraps too (a genuinely new track has nothing to compare
        against, but its PHA-tagged cues, if any, are still unambiguously its own)."""
        adapter = ra.FakeRekordboxAdapter()
        adapter.seed_cues("1", [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}])
        result = ra.detect_manual_edit_with_bootstrap("1", adapter, [], self.directory)  # no record for "1"
        self.assertFalse(result["manual_edit"])
        self.assertIsNotNone(ra.load_write_snapshot("1", self.directory))


def _row(i, ms, comment="PHA 100", color=2):
    return {"id": str(i), "uuid": f"u{i}", "in_ms": ms, "color": color, "comment": comment}


class RecognitionByRowTests(unittest.TestCase):
    """2026-12-11: a snapshot that names its rows decides ownership by row, never by the comment."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)
        self.adapter = ra.FakeRekordboxAdapter()
        self.written = [_row(1, 1000, "9\u201310"), _row(2, 5000, "PHA 110")]
        ra.save_write_snapshot("1", self.written, self.directory)

    def _check(self, live):
        self.adapter.seed_cues("1", live)
        return (ra.detect_manual_edit("1", self.adapter, self.directory),
                ra.classify_live_cues("1", self.adapter, directory=self.directory))

    def test_untouched_rows_are_pha_whatever_their_comment_says(self):
        detected, classified = self._check(self.written)
        self.assertFalse(detected["manual_edit"])
        self.assertEqual(classified["recognized"], self.written)

    def test_a_hand_edited_comment_is_a_manual_edit_and_the_cue_is_not_replaced(self):
        edited = {**self.written[1], "comment": "mi nota"}
        detected, classified = self._check([self.written[0], edited])
        self.assertTrue(detected["manual_edit"])
        self.assertEqual(classified["manual_edits"], [edited])
        self.assertEqual(classified["recognized"], [self.written[0]])

    def test_a_deleted_row_is_a_manual_edit_even_if_an_identical_one_was_made_by_hand(self):
        remade = {**self.written[1], "id": "9", "uuid": "u9"}
        detected, classified = self._check([self.written[0], remade])
        self.assertTrue(detected["manual_edit"])
        self.assertEqual(classified["kept_unrecognized"], [remade])

    def test_a_cue_pha_never_wrote_is_the_users_even_with_a_pha_comment(self):
        mine = _row(7, 9000, "PHA 300")
        detected, classified = self._check([*self.written, mine])
        self.assertFalse(detected["manual_edit"])
        self.assertEqual(classified["kept_unrecognized"], [mine])

    def test_a_snapshot_without_row_ids_still_goes_by_the_comment(self):
        old = [{"in_ms": 1000, "color": 2, "comment": "PHA 100"}]
        ra.save_write_snapshot("1", old, self.directory)
        detected, classified = self._check([_row(1, 1000), _row(7, 9000, "Drop")])
        self.assertFalse(detected["manual_edit"])
        self.assertEqual([c["id"] for c in classified["recognized"]], ["1"])


if __name__ == "__main__":
    unittest.main()
