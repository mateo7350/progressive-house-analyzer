"""Point 4 (safeguards round, 2026-11-10): the integration test that would have caught the original
problem - that cmd_write() never actually called a real writer at all. Proves cmd_write() in real mode,
against a COPY of the real master.db, genuinely changes the file on disk (not just that a write plan was
computed correctly - tests/test_harm_write_v1.py and test_harm_write_real_run_v1.py already cover the
plan/primitive in isolation; this is the one level up, through review_api.cmd_write() itself, with its own
confirm/safeguard gates for real). Every case runs twice: with the writer in use (harm_write_v2) and with
harm_write_v1, which stays as the way back."""
import hashlib
import os
import sys
import tempfile
import types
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
    import review_api as api  # noqa: E402
    import harm_write_v1 as hw  # noqa: E402
    import harm_write_v2 as hw2  # noqa: E402
    import harm_plan_store_v1 as hps  # noqa: E402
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


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# the grid was measured against the kicks and sits on them (without it the writer refuses)
ON_GRID = {"unmeasurable": False, "flagged": False, "calibrated_ms": 0.0}


VALID_PLAN = {"blocked": False, "grid_offset_review": ON_GRID, "unified_phase": {"production_delta": 0}, "windows": [],
             "projected_cues": [{"start_seconds": 1.0, "state_bits": "100"}],
             "harm_review_flags": {}, "harm_compressed": False, "vocal_meta": [], "human_vocal_conflicts": []}


class CmdWriteRealIntegrationTests(ProductionPathsMustStayUntouched, unittest.TestCase):
    NEW_WRITER = False

    def setUp(self):
        super().setUp()
        switch = mock.patch.dict(os.environ, {"PHA_NEW_WRITER": "1" if self.NEW_WRITER else "0"})
        switch.start()
        self.addCleanup(switch.stop)
        self.db_path, cleanup = dbcopy.make_copy()
        self.addCleanup(cleanup)
        self.store_dir = Path(tempfile.mkdtemp(prefix="pha_f17_store_"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.store_dir, ignore_errors=True))
        self.snapshot_dir = Path(tempfile.mkdtemp(prefix="pha_f17_snap_"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.snapshot_dir, ignore_errors=True))
        self.addCleanup(hw._clear_intent_log)
        # 2026-11-11 (real bug found and fixed: this used to unlink the REAL, unpatched flag
        # unconditionally after every test in this class - which is exactly how the real Guy J
        # confirmation disappeared from disk, silently, on every later full-suite run. Patched to a
        # sandbox path now, same pattern LOCK_PATH/INTENT_LOG_PATH already use below - nothing in this
        # test needs or should ever touch the real flag file).
        patcher_flag = mock.patch.object(api, "FIRST_WRITE_REVIEWED_FLAG", self.store_dir / "first_review.json")
        patcher_flag.start()
        self.addCleanup(patcher_flag.stop)

        Rekordbox6Database, tables, _ = rs._db_modules()
        db = Rekordbox6Database(path=self.db_path, db_dir=self.db_path.parent)
        try:
            row = db.session.query(tables.DjmdContent.ID).first()
        finally:
            rs._release_db(db)
        if row is None:
            self.skipTest("real library has no tracks at all - cannot run this contract test")
        self.content_id = row[0]
        hps.save_plan(self.content_id, VALID_PLAN, {"audio_sha256": "x"}, self.store_dir)

        # cmd_write()'s own key resolution (_resolve -> harm_review_v1.known_tracks()) depends on PHA's
        # plan-source files, unrelated to what this test checks - shortcut it directly to our real
        # content_id, the same mocking pattern test_review_system.py's own BatchDeleteForgetTests uses.
        patcher_resolve = mock.patch.object(api, "_resolve", return_value={"content_id": self.content_id})
        patcher_resolve.start()
        self.addCleanup(patcher_resolve.stop)
        self._orig_open_db, self._orig_close = api._open_db, api._close
        api._open_db = lambda: (None, None, (lambda: 0))
        api._close = lambda db: None
        self.addCleanup(setattr, api, "_open_db", self._orig_open_db)
        self.addCleanup(setattr, api, "_close", self._orig_close)

        self._patches = [mock.patch.object(rs, "DB", self.db_path),
                         mock.patch.object(hw, "LOCK_PATH", self.store_dir / "lock.json"),
                         mock.patch.object(hw, "INTENT_LOG_PATH", self.store_dir / "intent.json")]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

        real_real_run, real_preview = hw.real_run, hw.preview_real_write  # captured BEFORE patching, so

        def fake_real_run(content_ids, **kwargs):          # the fakes never recurse into themselves
            return real_real_run(content_ids, store_dir=self.store_dir, snapshot_dir=self.snapshot_dir,
                                 db_path=self.db_path)

        def fake_preview(content_ids, **kwargs):
            return real_preview(content_ids, store_dir=self.store_dir, snapshot_dir=self.snapshot_dir,
                                db_path=self.db_path)

        self._patches2 = [mock.patch.object(api.hw, "real_run", side_effect=fake_real_run),
                          mock.patch.object(api.hw, "preview_real_write", side_effect=fake_preview)]
        for p in self._patches2:
            p.start()
            self.addCleanup(p.stop)

        if self.NEW_WRITER:
            self._stand_in_for_the_new_writer()

    def _stand_in_for_the_new_writer(self):
        """The same stubs for harm_write_v2's path: it resolves all the keys at once, writes through hw2.write() and
        judges each track on the locked database."""
        real_write = hw2.write

        def write_in_the_sandbox(content_ids, **kwargs):
            return real_write(content_ids, store_dir=self.store_dir, snapshot_dir=self.snapshot_dir,
                              db_path=self.db_path, **kwargs)

        self.entry_stub = mock.patch.object(api.hrv, "track_entry", return_value={"stateHash": "stub", "eligible": True})
        for p in [mock.patch.object(api, "_resolve_many",
                                    side_effect=lambda db, tables, keys: {k: api._resolve(db, tables, k) for k in keys}),
                  mock.patch.object(api.hw2, "write", side_effect=write_in_the_sandbox),
                  mock.patch.object(api.sync, "_find_track", return_value=(None, None)), self.entry_stub]:
            p.start()
            self.addCleanup(p.stop)

    def test_preview_without_confirm_never_changes_the_file(self):
        before = _sha256(self.db_path)
        result = api.cmd_write({"keys": [self.content_id]})
        self.assertTrue(result["confirmRequired"])
        self.assertEqual(_sha256(self.db_path), before)

    def _bypass_fingerprints(self):
        """These older tests exercise the first-write safeguards and the file change; the fingerprint rule has its own
        tests below, so here it is switched off explicitly rather than silently."""
        p = mock.patch.object(api, "_require_fingerprints")
        p.start()
        self.addCleanup(p.stop)

    def test_confirmed_write_genuinely_changes_the_file_on_disk(self):
        self._bypass_fingerprints()
        before = _sha256(self.db_path)
        result = api.cmd_write({"keys": [self.content_id], "confirm": True, "literalConfirmation": "escribir",
                                "confirmedRekordboxBackup": True})
        self.assertEqual(result["writtenCount"], 1)
        after = _sha256(self.db_path)
        self.assertNotEqual(before, after)  # THE test: the file itself changed, not just a computed plan

    def test_confirm_without_the_literal_word_is_refused_and_writes_nothing(self):
        before = _sha256(self.db_path)
        with self.assertRaises(api.ApiError) as cm:
            api.cmd_write({"keys": [self.content_id], "confirm": True, "confirmedRekordboxBackup": True})
        self.assertEqual(cm.exception.code, "LITERAL_CONFIRMATION_REQUIRED")
        self.assertEqual(_sha256(self.db_path), before)

    def test_confirm_without_rekordbox_backup_ack_is_refused(self):
        before = _sha256(self.db_path)
        with self.assertRaises(api.ApiError) as cm:
            api.cmd_write({"keys": [self.content_id], "confirm": True, "literalConfirmation": "escribir"})
        self.assertEqual(cm.exception.code, "REKORDBOX_BACKUP_REQUIRED")
        self.assertEqual(_sha256(self.db_path), before)

    def test_single_track_limit_before_first_review_confirmation(self):
        second_id = "nonexistent-second-track"
        with mock.patch.object(api, "_resolve",
                              side_effect=lambda db, tables, key: {"content_id": key}):
            with self.assertRaises(api.ApiError) as cm:
                api.cmd_write({"keys": [self.content_id, second_id], "confirm": True,
                              "literalConfirmation": "escribir", "confirmedRekordboxBackup": True})
        self.assertEqual(cm.exception.code, "SINGLE_TRACK_LIMIT")

    def test_confirm_without_the_plan_fingerprint_is_refused_and_writes_nothing(self):
        api.cmd_confirm_write_reviewed({})
        before = _sha256(self.db_path)
        with self.assertRaises(api.ApiError) as cm:
            api.cmd_write({"keys": [self.content_id], "confirm": True})
        self.assertEqual(cm.exception.code, "FINGERPRINT_REQUIRED")
        self.assertEqual(_sha256(self.db_path), before)

    def test_a_plan_that_changed_since_the_preview_is_refused_and_writes_nothing(self):
        api.cmd_confirm_write_reviewed({})
        before = _sha256(self.db_path)
        with mock.patch.object(api, "_open_db", lambda: (types.SimpleNamespace(session=object()), None, (lambda: 0))), \
             mock.patch.object(api.sync, "_find_track", return_value=(None, None)), \
             mock.patch.object(api.hrv, "track_entry", return_value={"stateHash": "the-current-plan", "eligible": True}):
            for confirm in (False, True):  # both phases refuse: what you SEE is what gets WRITTEN
                with self.assertRaises(api.ApiError) as cm:
                    api.cmd_write({"keys": [self.content_id], "confirm": confirm, "planFingerprints": {self.content_id: "the-plan-that-was-shown"}})
                self.assertEqual(cm.exception.code, "PLAN_CHANGED")
        self.assertEqual(_sha256(self.db_path), before)

    def test_the_shown_plan_fingerprint_lets_the_write_through(self):
        api.cmd_confirm_write_reviewed({})
        before = _sha256(self.db_path)
        with mock.patch.object(api, "_open_db", lambda: (types.SimpleNamespace(session=object()), None, (lambda: 0))), \
             mock.patch.object(api.sync, "_find_track", return_value=(None, None)), \
             mock.patch.object(api.hrv, "track_entry", return_value={"stateHash": "the-shown-plan", "eligible": True}):
            result = api.cmd_write({"keys": [self.content_id], "confirm": True, "planFingerprints": {self.content_id: "the-shown-plan"}})
        self.assertEqual(result["writtenCount"], 1)
        self.assertNotEqual(_sha256(self.db_path), before)

    def test_audio_swapped_without_changing_size_or_date_is_noticed_before_writing(self):
        """The list trusts size and date; the write does not: it reads each chosen track's audio whole. Real
        fingerprints and real track_entry here, on a temp audio file and a copy of master.db."""
        self.assertNotEqual(hps.DEFAULT_STORE_DIR, ROOT / "data" / "harm_plans")
        if self.NEW_WRITER:
            self.entry_stub.stop()  # the real judgement of the track is what this case is about
        audio = self.store_dir / "track.wav"
        audio.write_bytes(b"A" * 4096)
        grid = [{"time_ms": i * 500, "beat_in_bar": i % 4 + 1} for i in range(40)]
        plan = {**VALID_PLAN, "unified_phase": {"production_delta": 0, "origin": 0, "severity": "ninguna"},
                "projected_cues": [{"start_seconds": 1.0, "state_bits": "100", "state_scheme": "HARM"}]}
        fingerprints = api.hrv.tf.compute_fingerprints(self.content_id, audio, grid)
        for folder in (self.store_dir, hps.DEFAULT_STORE_DIR):
            hps.save_plan(self.content_id, plan, fingerprints, folder)
        self.addCleanup((hps.DEFAULT_STORE_DIR / f"{self.content_id}.json").unlink, missing_ok=True)
        api.cmd_confirm_write_reviewed({})
        track = {"content_id": self.content_id, "path": str(audio), "track": "Temp"}
        with mock.patch.object(api, "_resolve", return_value=track), \
             mock.patch.object(api, "DB", self.db_path), \
             mock.patch.object(api, "_open_db", lambda: (types.SimpleNamespace(session=object()), None, (lambda: 0))), \
             mock.patch.object(api.sync, "_find_track", return_value=(object(), None)), \
             mock.patch.object(api.sync, "load_grid", return_value=(grid, None)):
            entry = api.hrv.track_entry(self.content_id, "Temp", str(audio), grid, api.radapt.RealRekordboxAdapter(self.db_path))
            self.assertEqual(entry["status"], hps.VIGENTE)
            shown = {self.content_id: entry["stateHash"]}
            date = audio.stat()
            audio.write_bytes(b"B" * 4096)
            os.utime(audio, ns=(date.st_atime_ns, date.st_mtime_ns))
            before = _sha256(self.db_path)
            preview = api.cmd_write({"keys": [self.content_id], "planFingerprints": shown})
            self.assertTrue(preview["confirmRequired"])  # size and date are the same: nothing read, nothing noticed
            with self.assertRaises(api.ApiError) as cm:
                api.cmd_write({"keys": [self.content_id], "confirm": True, "planFingerprints": shown})
            self.assertEqual(cm.exception.code, "PLAN_CHANGED")
            self.assertEqual(_sha256(self.db_path), before)

    def test_after_confirm_write_reviewed_the_limits_are_lifted(self):
        self._bypass_fingerprints()
        api.cmd_confirm_write_reviewed({})
        before = _sha256(self.db_path)
        # no literalConfirmation, no confirmedRekordboxBackup - must still work, since the one-time gate
        # already passed
        result = api.cmd_write({"keys": [self.content_id], "confirm": True})
        self.assertEqual(result["writtenCount"], 1)
        self.assertNotEqual(_sha256(self.db_path), before)


class CmdWriteWithTheNewWriterTests(CmdWriteRealIntegrationTests):
    NEW_WRITER = True


if __name__ == "__main__":
    unittest.main()
