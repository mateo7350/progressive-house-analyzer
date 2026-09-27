"""rekordbox_sync.run_write / run_dry_run called WITHOUT a db_path must use the module's DB as it is at call time.

Regression for a default argument bound at import time (``db_path: Path = DB``): pointing ``sync.DB`` at a temp file
used to change nothing, so a call that forgot ``db_path`` went straight to the user's real Rekordbox master.db.

Safe even against that bug: every way run_write/run_dry_run reach the database file - opening it, hashing it, copying
it for the backup - is guarded and refuses any path outside this test's temp folder BEFORE doing anything, so a
regression fails here instead of touching the real master.db. Nothing Rekordbox-specific is imported (pyrekordbox is
faked), so this runs under any project venv.
"""
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import rekordbox_sync as sync  # noqa: E402


class OutsideTempFolder(AssertionError):
    """Raised by the guards the moment anything reaches a database path outside the test's temp folder."""


class _Result:
    def __init__(self, value):
        self.value = value

    def scalar(self):
        return self.value

    def fetchone(self):
        return self.value


class _Session:
    autoflush = True

    def close(self):
        pass

    def flush(self):
        pass

    def execute(self, stmt):
        return _Result((0, 0, 0) if "wal_checkpoint" in str(stmt) else "ok")


class DefaultDbPathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tmp_root = Path(self.tmp.name).resolve()
        self.db_path = self.tmp_root / "master.db"
        self.db_path.write_bytes(b"test-db")
        self.real_db = sync.DB  # whatever DB pointed at before this test (the real master.db in normal use)
        self.opened: list[Path] = []
        test = self

        def inside(path) -> Path:
            p = Path(path).resolve()
            if test.tmp_root not in p.parents:
                raise OutsideTempFolder(f"refused to touch a database outside the test folder: {p}")
            return p

        class GuardedDb:
            def __init__(self, path, db_dir=None, **kw):
                test.opened.append(inside(path))  # refuse BEFORE anything is opened
                self.session = _Session()

            def commit(self):
                pass

            def rollback(self):
                pass

            def close(self):
                pass

        real_sha256, real_copy2 = sync.sha256, sync.shutil.copy2
        patches = {
            "DB": self.db_path,
            "_db_modules": lambda: (GuardedDb, object(), lambda: 0),
            "sha256": lambda path: real_sha256(inside(path)),
            "inspect_track": lambda session, tables, plan, **kw: {
                "key": "1", "eligible": True, "eligibility_reason": "", "status": "OK", "state_hash": "h", "cues": [], "reasons": []},
            "_write_track": lambda db, tables, d: {"content_id": "1", "expected": [], "unchanged": True},
            "_readback": lambda db, tables, audit: [{"content_id": "1", "ok": True}],
            "_verify_in_new_process": lambda db_path, audit: {"ok": True, "tracks_checked": 1, "mismatches": []},
        }
        for name, value in patches.items():
            self.addCleanup(setattr, sync, name, getattr(sync, name))
            setattr(sync, name, value)
        sync.shutil.copy2 = lambda src, dst, *a, **k: real_copy2(inside(src), inside(dst), *a, **k)
        self.addCleanup(setattr, sync.shutil, "copy2", real_copy2)
        # run_write builds its post-commit PRAGMAs with sqlalchemy.text; the main .venv has no sqlalchemy, so give it
        # a stand-in there (the fake session only reads the SQL text).
        try:
            import sqlalchemy  # noqa: F401
        except ImportError:
            stand_in = types.ModuleType("sqlalchemy")
            stand_in.text = str
            self.addCleanup(sys.modules.pop, "sqlalchemy", None)
            sys.modules["sqlalchemy"] = stand_in

    def test_run_write_without_db_path_uses_the_call_time_db_never_the_real_master_db(self):
        self.assertNotEqual(self.db_path, self.real_db)
        result = sync.run_write([{"track": "a"}], self.tmp_root / "out")  # no db_path on purpose
        self.assertTrue(result["passed"])
        self.assertTrue(self.opened)
        self.assertTrue(all(p == self.db_path for p in self.opened), self.opened)
        backups = list(self.tmp_root.glob("master.db.pha_sync_*.bak"))
        self.assertEqual(len(backups), 1)  # the pre-write backup was made next to the TEST database
        self.assertEqual(Path(result["backup"]).resolve(), backups[0].resolve())

    def test_run_dry_run_without_db_path_uses_the_call_time_db(self):
        sync.run_dry_run([], self.tmp_root / "out")  # no db_path on purpose
        self.assertEqual(self.opened, [self.db_path])


if __name__ == "__main__":
    unittest.main()
