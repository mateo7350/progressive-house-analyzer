"""F19 safeguards follow-up (2026-11-10, point 1): harm_write_v2._confirm_on_disk() relies on a FRESH
Rekordbox6Database/engine is independent of the writer's own session - never sharing its cache, never
seeing an uncommitted change. That claim was only argued from how SQLAlchemy/pyrekordbox generally work;
this file actually proves it with a real mutation test, and separately confirms (by reading pyrekordbox's
own database.py) that Rekordbox6Database.__init__ calls create_engine() fresh every time - no module-level
engine/connection cache or singleton pyrekordbox could be silently reusing."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import pyrekordbox  # noqa: F401
    import psutil  # noqa: F401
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


class VerifierEngineIsRealIndependenceNotAssumedTests(ProductionPathsMustStayUntouched, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db_path, cleanup = dbcopy.make_copy()
        self.addCleanup(cleanup)
        Rekordbox6Database, tables, _ = rs._db_modules()
        self.Rekordbox6Database, self.tables = Rekordbox6Database, tables

    def _a_real_content_id(self) -> str:
        db = self.Rekordbox6Database(path=self.db_path, db_dir=self.db_path.parent)
        try:
            row = db.session.query(self.tables.DjmdContent.ID).first()
        finally:
            rs._release_db(db)
        if row is None:
            self.skipTest("real library has no tracks at all - cannot run this contract test")
        return row[0]

    def _memory_cue_count(self, content_id) -> int:
        db = self.Rekordbox6Database(path=self.db_path, db_dir=self.db_path.parent)
        try:
            return db.session.query(self.tables.DjmdCue).filter_by(ContentID=str(content_id), Kind=0).count()
        finally:
            rs._release_db(db)

    def test_uncommitted_write_is_invisible_to_a_fresh_engine_committed_write_is_visible(self):
        content_id = self._a_real_content_id()
        before_count = self._memory_cue_count(content_id)

        writer = self.Rekordbox6Database(path=self.db_path, db_dir=self.db_path.parent)
        try:
            track = writer.session.query(self.tables.DjmdContent).filter_by(ID=str(content_id)).one()
            import uuid
            new_cue = self.tables.DjmdCue(
                ID=str(writer.generate_unused_id(self.tables.DjmdCue, is_28_bit=False)), UUID=str(uuid.uuid4()),
                ContentID=track.ID, ContentUUID=track.UUID, InMsec=123456, InFrame=rs.frame_from_ms(123456),
                Kind=0, Color=1, Comment="PHA 100")
            writer.session.add(new_cue)
            writer.session.flush()  # visible to the writer's OWN session/connection, still uncommitted

            # the verifier is a SEPARATE Rekordbox6Database - its own call to create_engine(), its own
            # connection - opened WHILE the writer's transaction is still open and uncommitted.
            mid_transaction_count = self._memory_cue_count(content_id)
            self.assertEqual(mid_transaction_count, before_count,
                             "a fresh engine saw an uncommitted write - it is NOT independent of the writer")

            writer.commit()
        finally:
            rs._release_db(writer)

        after_commit_count = self._memory_cue_count(content_id)
        self.assertEqual(after_commit_count, before_count + 1,
                         "a fresh engine, opened after commit, should see the committed write")

    def test_rekordbox6database_creates_a_fresh_engine_every_call_no_shared_singleton(self):
        """Static confirmation (point 1's second ask): read pyrekordbox's own __init__, not just argue
        about SQLAlchemy in general."""
        import inspect

        from pyrekordbox import Rekordbox6Database  # the class itself: rs hands out a function that counts opens
        source = inspect.getsource(Rekordbox6Database.__init__)
        self.assertIn("create_engine(", source)
        # every engine this class ever makes is assigned straight to the new instance's own attribute -
        # never read from, or written to, a module-level dict/cache/singleton.
        import pyrekordbox.db6.database as dbmod
        module_level_names = vars(dbmod)
        cache_like = [name for name, val in module_level_names.items()
                     if isinstance(val, dict) and any("engine" in str(k).lower() for k in val)]
        self.assertEqual(cache_like, [])
        db1 = Rekordbox6Database(path=self.db_path, db_dir=self.db_path.parent)
        db2 = Rekordbox6Database(path=self.db_path, db_dir=self.db_path.parent)
        try:
            self.assertIsNot(db1.engine, db2.engine)
            self.assertIsNot(db1.session, db2.session)
        finally:
            rs._release_db(db1)
            rs._release_db(db2)


if __name__ == "__main__":
    unittest.main()
