"""Tests for scripts/rekordbox_writers/delete_track_v1.py.

Every test builds a REAL, isolated SQLite database using pyrekordbox's own schema
(``tables.Base.metadata.create_all``) in a fresh temp directory - NEVER the real
master.db. setUp() asserts the temp path is not the real DB path as a belt-and-braces
guard. Rekordbox-open is simulated by monkeypatching sync._db_modules()'s pid-checker
function only (never the real OS process check), so tests are deterministic regardless
of whether Rekordbox happens to be running on the machine that runs them.

Run under the venv that has pyrekordbox (delete_track_v1's subprocess-based persistence
check re-invokes sys.executable, so it must be this same interpreter):

    .venv-rekordbox-audit/Scripts/python.exe -m unittest tests.test_delete_track_v1 -v
"""
from __future__ import annotations

import gc
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
import warnings
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import sqlalchemy  # noqa: E402
    from pyrekordbox.db6 import tables  # noqa: E402
    from pyrekordbox.db6.database import Rekordbox6Database  # noqa: E402
    from pyrekordbox.db6.tables import DateTime as _PyrekordboxDateTime  # noqa: E402

    import delete_track_v1 as dt  # noqa: E402
    import rekordbox_sync as sync  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv-rekordbox-audit (not .venv)")


def _default_for(col):
    if isinstance(col.type, _PyrekordboxDateTime):
        # pyrekordbox's own DateTime TypeDecorator stores real datetimes as TEXT and its .python_type raises
        # (introspection isn't implemented for it) - .astimezone() is called unconditionally on bind, so a NOT
        # NULL column of this type needs a real datetime here, never None.
        return datetime.now(timezone.utc)
    try:
        pt = col.type.python_type
    except NotImplementedError:
        return None
    if pt is bool:
        return False
    if pt is int:
        return 0
    if pt is float:
        return 0.0
    if pt is str:
        return ""
    if pt is date:
        return date.today()
    if pt is datetime:
        return datetime.now(timezone.utc)
    return None


def make_row(cls, **overrides):
    """Fills every NOT NULL column with a type-appropriate placeholder (0 / "" / today), then applies overrides -
    a generic stand-in for pyrekordbox's own Rekordbox6Database.add_content() (which needs real seed rows this
    fresh test schema doesn't have) so any DjmdX row can be built without hand-listing dozens of columns."""
    kwargs = {}
    for c in cls.__table__.columns:
        if c.primary_key or c.nullable or c.default is not None or c.server_default is not None:
            continue
        kwargs[c.name] = _default_for(c)
    kwargs.update(overrides)
    return cls.create(**kwargs)


def _remove_test_folder(path: Path) -> None:
    """Delete a test's temp folder. Windows refuses to delete a file that is still open, and a database connection
    left in a pool keeps test_master.db open: collect garbage (which closes connections nobody references any more),
    retry, and if the folder still cannot go, warn - never leave it behind silently."""
    for _ in range(20):
        gc.collect()
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return
        time.sleep(0.1)
    left = [str(p.relative_to(path)) for p in path.rglob("*")][:5]
    warnings.warn(f"could not delete test folder {path} (still open: {left})", ResourceWarning, stacklevel=2)


class DeleteTrackTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pha_delete_track_test_"))
        self.addCleanup(_remove_test_folder, self.tmp)  # runs even when the test fails
        self.db_path = self.tmp / "test_master.db"
        self.assertNotEqual(self.db_path, sync.DB, "test must never point at the real master.db")
        self.db_path.touch()
        # A test database is never actually SQLCipher-encrypted, so both schema creation and every open below go
        # through pyrekordbox's own engine with unlock=False (see delete_track_v1._open_rekordbox_db) - the
        # env var also reaches the --verify-deleted subprocess, which inherits this process's environment.
        os.environ["PHA_DELETE_TRACK_TEST_UNLOCK_FALSE"] = "1"
        self.addCleanup(os.environ.pop, "PHA_DELETE_TRACK_TEST_UNLOCK_FALSE", None)
        original_unlock_flag = dt._TEST_UNLOCK_FALSE
        dt._TEST_UNLOCK_FALSE = True
        self.addCleanup(setattr, dt, "_TEST_UNLOCK_FALSE", original_unlock_flag)
        seed_db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        tables.Base.metadata.create_all(seed_db.engine)
        # pyrekordbox's own db.commit() (used by both this test's _seed() and the real production code under
        # test) bumps a global USN counter kept in one AgentRegistry row - a real Rekordbox database always has
        # it; this from-scratch schema needs it seeded once so db.commit() doesn't crash on a missing row. Uses
        # a plain session.commit() (not db.commit()) to bootstrap it, since db.commit()'s own timestamp/USN
        # logic needs this very row to already exist - a one-time chicken-and-egg exception, timestamps set here
        # by hand instead of by pyrekordbox's usual auto-population hook.
        _now = datetime.now(timezone.utc)
        seed_db.add(make_row(tables.AgentRegistry, registry_id="localUpdateCount", int_1=0, created_at=_now, updated_at=_now))
        seed_db.session.commit()
        sync._release_db(seed_db)  # close() alone keeps the pooled SQLite connection (and the file) open

        self.out_dir = self.tmp / "out"
        self.decisions_dir = self.tmp / "review_decisions"
        self.answers_dir = self.tmp / "vocal_answers"
        self.melody_answers_dir = self.tmp / "melody_answers"
        self.rhythm_answers_dir = self.tmp / "rhythm_answers"
        self.registry_path = self.tmp / "track_registry.json"
        self.log_path = self.tmp / "deleted_log.json"
        # Every default location delete_track_v1 can fall back to points into this test's temp folder. The module
        # resolves them at call time, so even a call that forgets to pass a path can never reach the real
        # master.db, output/delete_track_v1/, data/ or the waveform cache.
        for module, name, value in ((dt, "DB", self.db_path), (dt, "OUT_DIR", self.out_dir), (dt, "DELETE_LOG", self.log_path),
                                    (dt, "DEFAULT_REGISTRY_PATH", self.registry_path), (dt, "WAVEFORM_CACHE_DIR", self.tmp / "waveform-cache"),
                                    (dt.rd, "DECISIONS_DIR", self.decisions_dir), (dt.vq, "ANSWERS_DIR", self.answers_dir),
                                    (dt.vq, "MELODY_ANSWERS_DIR", self.melody_answers_dir), (dt.vq, "RHYTHM_ANSWERS_DIR", self.rhythm_answers_dir)):
            self.addCleanup(setattr, module, name, getattr(module, name))
            setattr(module, name, value)

        self._rekordbox_open = False
        self._orig_db_modules = sync._db_modules

        def fake_db_modules():
            return Rekordbox6Database, tables, (lambda: 12345 if self._rekordbox_open else 0)

        sync._db_modules = fake_db_modules
        self.addCleanup(setattr, sync, "_db_modules", self._orig_db_modules)

    def _seed(self):
        """One TARGET track (content_id '1') and one CONTROL track (content_id '2'), each with their own
        cues/contentcue/playlist rows - the control track proves "the rest of the DB is untouched" by a delete."""
        library = self.tmp / "library"
        library.mkdir()
        target_audio = library / "target.mp3"
        target_audio.write_bytes(b"fake target audio")
        control_audio = library / "control.mp3"
        control_audio.write_bytes(b"fake control audio")

        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            target = make_row(tables.DjmdContent, ID="1", FolderPath=str(target_audio), Title="Target Track")
            control = make_row(tables.DjmdContent, ID="2", FolderPath=str(control_audio), Title="Control Track")
            db.add(target)
            db.add(control)
            db.flush()
            for cid in ("1", "2"):
                for i in range(2):
                    db.add(make_row(tables.DjmdCue, ID=f"cue-{cid}-{i}", ContentID=cid, InMsec=i * 1000, Comment=f"PHA 10{i}"))
                db.add(make_row(tables.ContentCue, ID=f"cc-{cid}", ContentID=cid, Cues="[]"))
            playlist = make_row(tables.DjmdPlaylist, ID="p1", Name="Test Playlist", Attribute=0, ParentID="root", SmartList="0")
            db.add(playlist)
            db.flush()
            db.add(make_row(tables.DjmdSongPlaylist, ID="sp1", PlaylistID="p1", ContentID="1", TrackNo=1))
            db.commit()
        finally:
            sync._release_db(db)
        return target_audio, control_audio

    def _counts(self, content_id: str):
        db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        try:
            cues = db.session.query(tables.DjmdCue).filter_by(ContentID=content_id).count()
            cc = db.session.query(tables.ContentCue).filter_by(ContentID=content_id).count()
            total = db.session.query(tables.DjmdContent).count()
        finally:
            sync._release_db(db)
        return cues, cc, total

    # ---------------------------------------------------------------- preview
    def test_preview_delete_reports_cascade_playlists_and_sidecars(self):
        target_audio, _ = self._seed()
        self.decisions_dir.mkdir()
        (self.decisions_dir / "1.json").write_text("{}")
        preview = dt.preview_delete("1", db_path=self.db_path, decisions_dir=self.decisions_dir,
                                     answers_dir=self.answers_dir, registry_path=self.registry_path)
        self.assertTrue(preview["ok"])
        self.assertEqual(preview["path"], str(target_audio))
        self.assertEqual(preview["cueCount"], 2)
        self.assertEqual(preview["cascadeCounts"]["ContentCue"], 1)
        self.assertEqual(preview["cascadeCounts"]["DjmdSongPlaylist"], 1)
        self.assertEqual(preview["playlists"], ["Test Playlist"])
        self.assertTrue(preview["hasDecision"])
        self.assertFalse(preview["hasVocalAnswers"])
        self.assertFalse(preview["inTrackRegistry"])

    def test_preview_delete_unknown_track(self):
        self._seed()
        preview = dt.preview_delete("999", db_path=self.db_path)
        self.assertFalse(preview["ok"])
        self.assertEqual(preview["error"], "UNKNOWN_TRACK")

    def test_preview_never_mutates_the_database(self):
        self._seed()
        before = sync.sha256(self.db_path)
        dt.preview_delete("1", db_path=self.db_path)
        self.assertEqual(sync.sha256(self.db_path), before)

    # ---------------------------------------------------------------- guards
    def test_delete_requires_confirm(self):
        self._seed()
        with self.assertRaises(dt.DeleteBlocked) as ctx:
            # Every path explicit and temp: this must stay isolated even if the confirm check ever moves later.
            dt.delete_track("1", confirm=False, db_path=self.db_path, decisions_dir=self.decisions_dir,
                            answers_dir=self.answers_dir, registry_path=self.registry_path,
                            log_path=self.log_path, out_dir=self.out_dir, re_export_labels=False)
        self.assertEqual(ctx.exception.code, "CONFIRM_REQUIRED")
        self.assertEqual(self._counts("1"), (2, 1, 2))  # nothing touched

    def test_delete_blocked_while_rekordbox_is_open(self):
        self._seed()
        self._rekordbox_open = True
        with self.assertRaises(dt.DeleteBlocked) as ctx:
            dt.run_delete_db("1", db_path=self.db_path, out_dir=self.out_dir)
        self.assertEqual(ctx.exception.code, "REKORDBOX_OPEN")
        self.assertEqual(self._counts("1"), (2, 1, 2))
        self.assertFalse(any(self.db_path.parent.glob("*.bak")))  # never even backed up

    def test_delete_unknown_track_is_blocked_before_any_backup(self):
        self._seed()
        with self.assertRaises(dt.DeleteBlocked) as ctx:
            dt.run_delete_db("999", db_path=self.db_path, out_dir=self.out_dir)
        self.assertEqual(ctx.exception.code, "UNKNOWN_TRACK")
        self.assertFalse(any(self.db_path.parent.glob("*.bak")))

    # ---------------------------------------------------------------- successful cascade delete
    def test_successful_delete_cascades_and_leaves_the_control_track_untouched(self):
        self._seed()
        sha_before = sync.sha256(self.db_path)
        result = dt.run_delete_db("1", db_path=self.db_path, out_dir=self.out_dir)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["othersUnchanged"])
        self.assertEqual(result["integrity"], "ok")
        self.assertEqual(result["deletedCounts"]["DjmdCue"], 2)
        self.assertEqual(result["deletedCounts"]["ContentCue"], 1)
        self.assertEqual(result["deletedCounts"]["DjmdSongPlaylist"], 1)
        # target is fully gone; control is byte-for-byte the same as before
        self.assertEqual(self._counts("1"), (0, 0, 1))
        self.assertEqual(self._counts("2"), (2, 1, 1))
        # a verified backup of the ORIGINAL (pre-delete) database was made
        backup = Path(result["backup"])
        self.assertTrue(backup.is_file())
        self.assertEqual(sync.sha256(backup), sha_before)
        self.assertEqual(result["backupSha256"], sha_before)

    def test_run_delete_db_alone_never_touches_the_audio_file_or_app_data(self):
        target_audio, _ = self._seed()
        dt.run_delete_db("1", db_path=self.db_path, out_dir=self.out_dir)
        self.assertTrue(target_audio.is_file())  # DB-only step: file move is a separate, later step

    # ---------------------------------------------------------------- rollback on a detected anomaly
    def test_rollback_when_the_rest_of_the_db_would_be_touched(self):
        self._seed()
        sha_before = sync.sha256(self.db_path)
        real_snapshot = sync.snapshot_cue_hashes
        calls = {"n": 0}

        def poisoned_snapshot(session, tables_mod):
            calls["n"] += 1
            snap = real_snapshot(session, tables_mod)
            if calls["n"] == 2:  # the in-transaction "after" snapshot: simulate an unrelated row changing
                snap["cue"]["2"] = {"n": 999, "sha": "poisoned"}
            return snap

        sync.snapshot_cue_hashes = poisoned_snapshot
        self.addCleanup(setattr, sync, "snapshot_cue_hashes", real_snapshot)
        with self.assertRaises(RuntimeError) as ctx:
            dt.run_delete_db("1", db_path=self.db_path, out_dir=self.out_dir)
        self.assertIn("ABORT_OTHER_CONTENT_CHANGED", str(ctx.exception))
        # rolled back: database on disk is byte-identical to before (the target track is still there)
        self.assertEqual(sync.sha256(self.db_path), sha_before)
        self.assertEqual(self._counts("1"), (2, 1, 2))

    # ---------------------------------------------------------------- audio file move
    def test_move_to_eliminados_moves_into_a_sibling_folder(self):
        target_audio, _ = self._seed()
        result = dt.move_to_eliminados(str(target_audio))
        self.assertIsNone(result["error"])
        self.assertFalse(target_audio.exists())
        dest = Path(result["movedTo"])
        self.assertTrue(dest.is_file())
        self.assertEqual(dest.parent, target_audio.parent / "Eliminados")
        self.assertEqual(dest.name, target_audio.name)

    def test_move_to_eliminados_never_overwrites_a_same_named_file(self):
        target_audio, _ = self._seed()
        eliminados = target_audio.parent / "Eliminados"
        eliminados.mkdir()
        (eliminados / target_audio.name).write_bytes(b"already deleted once before")
        result = dt.move_to_eliminados(str(target_audio))
        dest = Path(result["movedTo"])
        self.assertNotEqual(dest.name, target_audio.name)  # got a "(1)" suffix instead of clobbering
        self.assertEqual((eliminados / target_audio.name).read_bytes(), b"already deleted once before")

    def test_move_to_eliminados_reports_a_missing_source_instead_of_raising(self):
        result = dt.move_to_eliminados(str(self.tmp / "does-not-exist.mp3"))
        self.assertEqual(result["error"], "AUDIO_FILE_NOT_FOUND")
        self.assertIsNone(result["movedTo"])

    # ---------------------------------------------------------------- sidecar cleanup
    def test_cleanup_sidecars_removes_decisions_answers_and_registry_entry(self):
        self.decisions_dir.mkdir()
        self.answers_dir.mkdir()
        (self.decisions_dir / "1.json").write_text("{}")
        (self.answers_dir / "1.json").write_text("{}")
        self.registry_path.write_text(json.dumps({
            "schemaVersion": 1,
            "tracks": {
                "reg-uuid-1": {
                    "registry_track_id": "reg-uuid-1", "entry_schema_version": 1,
                    "source": {"source_platform": "bandcamp", "ingest_method": "manual_add", "source_url": None, "original_audio_path": "x"},
                    "content": {"audio_signature": None},
                    "path": {"current_audio_path": "x", "status": "UNVERIFIED", "last_verified_at": None, "file_signature": None},
                    "metadata": {}, "analysis": {"status": "NOT_ANALYZED"}, "ground_truth": {"status": "NONE"},
                    "rekordbox": {"imported_status": "UNKNOWN", "content_id": "1"},
                    "timestamps": {"registered_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z"},
                    "notes": None,
                }
            },
        }))
        removed = dt.cleanup_sidecars("1", None, None, decisions_dir=self.decisions_dir, answers_dir=self.answers_dir,
                                       registry_path=self.registry_path, re_export_labels=False)
        self.assertEqual(removed["reviewDecisions"], ["1"])
        self.assertEqual(removed["vocalAnswers"], ["1"])
        self.assertEqual(removed["trackRegistry"], "reg-uuid-1")
        self.assertFalse((self.decisions_dir / "1.json").exists())
        self.assertFalse((self.answers_dir / "1.json").exists())
        remaining = json.loads(self.registry_path.read_text())
        self.assertNotIn("reg-uuid-1", remaining["tracks"])

    def test_cleanup_sidecars_removes_melody_and_rhythm_answers_too(self):
        """2026-10-14 bug fix: this cleanup used to only ever remove vocal_answers, silently leaving a deleted
        track's melody/rhythm doubts behind forever. Covers both content_id AND the pre-Rekordbox-migration
        pha_<track_id> key, same as the existing vocal/decisions coverage above."""
        self.melody_answers_dir.mkdir()
        self.rhythm_answers_dir.mkdir()
        (self.melody_answers_dir / "1.json").write_text("{}")
        (self.rhythm_answers_dir / "1.json").write_text("{}")
        (self.melody_answers_dir / "pha_trk1.json").write_text("{}")
        (self.rhythm_answers_dir / "pha_trk1.json").write_text("{}")
        removed = dt.cleanup_sidecars("1", "trk1", None, decisions_dir=self.decisions_dir, answers_dir=self.answers_dir,
                                       registry_path=self.registry_path, re_export_labels=False)
        self.assertEqual(sorted(removed["melodyAnswers"]), ["1", "pha_trk1"])
        self.assertEqual(sorted(removed["rhythmAnswers"]), ["1", "pha_trk1"])
        self.assertFalse((self.melody_answers_dir / "1.json").exists())
        self.assertFalse((self.rhythm_answers_dir / "1.json").exists())
        self.assertFalse((self.melody_answers_dir / "pha_trk1.json").exists())
        self.assertFalse((self.rhythm_answers_dir / "pha_trk1.json").exists())

    def test_cleanup_sidecars_is_a_safe_no_op_when_nothing_exists_for_this_track(self):
        removed = dt.cleanup_sidecars("no-such-id", None, None, decisions_dir=self.decisions_dir,
                                       answers_dir=self.answers_dir, registry_path=self.registry_path, re_export_labels=False)
        self.assertEqual(removed, {"reviewDecisions": [], "vocalAnswers": [], "melodyAnswers": [], "rhythmAnswers": [], "trackRegistry": None, "waveformCache": None})

    # ---------------------------------------------------------------- the whole feature end to end
    def test_delete_track_end_to_end_db_then_file_then_sidecars_in_order(self):
        target_audio, _ = self._seed()
        self.decisions_dir.mkdir()
        (self.decisions_dir / "1.json").write_text("{}")
        result = dt.delete_track("1", confirm=True, db_path=self.db_path, decisions_dir=self.decisions_dir,
                                  answers_dir=self.answers_dir, registry_path=self.registry_path,
                                  log_path=self.log_path, out_dir=self.out_dir, re_export_labels=False)
        self.assertTrue(result["ok"])
        self.assertTrue(result["db"]["ok"])
        self.assertEqual(self._counts("1"), (0, 0, 1))
        self.assertFalse(target_audio.exists())
        self.assertTrue(Path(result["audio"]["movedTo"]).is_file())
        self.assertEqual(result["sidecars"]["reviewDecisions"], ["1"])
        log = json.loads(self.log_path.read_text())
        self.assertEqual(log[0]["contentId"], "1")

    def test_delete_with_no_paths_given_stays_entirely_inside_the_temp_folder(self):
        # Regression: run_delete_db's report used to default to the REAL output/delete_track_v1/ (bound at import
        # time), so every test run left a fake delete_1_*.json among the user's real delete reports.
        def real_snapshot():
            data = ROOT / "data"
            files = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in data.rglob("*") if p.is_file()} if data.is_dir() else {}
            reports = ROOT / "output" / "delete_track_v1"
            listing = sorted((p.name, p.stat().st_mtime_ns) for p in reports.iterdir()) if reports.is_dir() else []
            return files, listing

        target_audio, _ = self._seed()
        orig_contexts = (dt.vq.old_contexts, dt.vq.new_contexts)
        dt.vq.old_contexts = dt.vq.new_contexts = lambda *a, **k: []  # keep the (default) label re-export fast
        self.addCleanup(lambda: (setattr(dt.vq, "old_contexts", orig_contexts[0]), setattr(dt.vq, "new_contexts", orig_contexts[1])))
        self.assertEqual(dt.DB, self.db_path)
        self.assertNotEqual(dt.DB, sync.DB, "the default DB must be the temp test DB, never the real master.db")
        before = real_snapshot()
        result = dt.delete_track("1", confirm=True)  # no db/out/log/registry/decisions/answers paths at all
        self.assertTrue(result["ok"])
        self.assertFalse(target_audio.exists())
        self.assertEqual(len(list(self.out_dir.glob("delete_1_*.json"))), 1)  # the report landed in the temp folder
        self.assertEqual(json.loads(self.log_path.read_text())[0]["contentId"], "1")
        self.assertTrue((self.answers_dir / "labels_export.csv").is_file())
        self.assertEqual(before, real_snapshot())  # real data/ and output/delete_track_v1/ byte-for-byte unchanged

    def test_delete_track_does_not_move_the_file_if_the_db_delete_is_blocked(self):
        target_audio, _ = self._seed()
        self._rekordbox_open = True
        with self.assertRaises(dt.DeleteBlocked):
            dt.delete_track("1", confirm=True, db_path=self.db_path, decisions_dir=self.decisions_dir,
                             answers_dir=self.answers_dir, registry_path=self.registry_path,
                             log_path=self.tmp / "deleted_log.json", re_export_labels=False)
        self.assertTrue(target_audio.is_file())  # audio untouched: the DB half never committed


if __name__ == "__main__":
    unittest.main()
