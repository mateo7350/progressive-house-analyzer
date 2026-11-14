"""F17 (2026-11-10): contract tests over a throw-away COPY of the real master.db (never the original -
see _real_master_db_copy.py). These prove invariants that test_harm_write_v1.py already covers against a
FAKE adapter, but now against the REAL RealUndoAdapter/RealRekordboxAdapter running real pyrekordbox
queries on real schema and real data - the one gap neither test_harm_write_v1.py (fake adapter) nor
test_delete_track_v1.py/test_send_to_rekordbox_v1.py (synthetic, schema-only, EMPTY db) closes.

Skips cleanly (not an error) whenever the real master.db can't be safely copied right now - Rekordbox (or
its Agent) open, or the file missing on this machine; see _real_master_db_copy.make_copy()'s own docstring
for why that refusal exists.

UPDATE (2026-11-10): "dry-run and the real write produce exactly the same result" is now covered -
harm_write_v1.real_run() exists and tests/test_harm_write_real_run_v1.py's own
WriteAndRereadMatchesThePlanTests proves exactly this against a real master.db copy (reread after a real
write == preview_real_write()'s own predicted write plan). review_api.cmd_write() now calls real_run()
too (behind the safeguards round's confirm/literal-confirmation/single-track-limit gates) -
tests/test_cmd_write_real_integration_v1.py covers that integration specifically."""
import hashlib
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import pyrekordbox  # noqa: F401 - real pyrekordbox access, needed at CALL time (rekordbox_pid(),
    # DB opens) by every test below even though none of the imports below fail without it at import time
    import psutil  # noqa: F401 - rekordbox_sync.rekordbox_pid()'s primary check, same reason
    import harm_write_v1 as hw  # noqa: E402
    import harm_review_v1 as hrv  # noqa: E402
    import rekordbox_adapter_v1 as ra  # noqa: E402
    import rekordbox_sync as rs  # noqa: E402
    from cue_times_v1 import derive_cue_times, check_cues, CUADRATURA  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402
import _real_master_db_copy as dbcopy  # noqa: E402
from _protect_production_paths import ProductionPathsMustStayUntouched  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv-rekordbox-audit (not .venv)")
    # Each test below makes its OWN fresh copy via _fresh_copy() - this only checks, once, that a copy can
    # be made right now at all, and immediately discards it; nothing is kept open across tests.
    copy_path, cleanup = dbcopy.make_copy()
    if copy_path is None:
        raise unittest.SkipTest("real master.db not safely copyable right now (missing, or Rekordbox is open)")
    cleanup()


def tearDownModule():
    # Best-effort per-test cleanup (addCleanup, in each test below) can leave a copy behind on Windows if
    # pyrekordbox/SQLAlchemy keeps its file handle open past the test's own close() calls (observed even
    # after an explicit gc.collect() - a driver/pooling detail, not something a test should chase further)
    # - this final sweep guarantees nothing from this module's own copies accumulates run after run. Only
    # ever removes directories this module itself creates (pha_f17_contract_* under the system temp dir),
    # never anything else.
    import shutil
    for d in Path(tempfile.gettempdir()).glob("pha_f17_contract_*"):
        shutil.rmtree(d, ignore_errors=True)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class RealDbContractTestBase(ProductionPathsMustStayUntouched, unittest.TestCase):
    def setUp(self):
        super().setUp()
        # Each test gets its OWN fresh copy of the real master.db (never the original) so a mutating test
        # (replace_pha_cues) can never leak into another test's assertions.
        self.db_path, cleanup = dbcopy.make_copy()
        self.addCleanup(cleanup)
        # 2026-11-10 (real bug found and fixed): RealUndoAdapter.replace_pha_cues() writes a post-write
        # snapshot - without an isolated directory here, it landed in the REAL default snapshot store.
        self.snapshot_dir = Path(tempfile.mkdtemp(prefix="pha_f17_snap_"))
        self.addCleanup(lambda: shutil.rmtree(self.snapshot_dir, ignore_errors=True))
        Rekordbox6Database, tables, _ = rs._db_modules()
        self.tables = tables
        self.db = Rekordbox6Database(path=self.db_path, db_dir=self.db_path.parent)
        self.addCleanup(self.db.close)  # disposes the engine too, not just the session - Windows needs
                                        # the file handle fully released before the tmp dir can be removed

    def _all_cues(self, content_id):
        return (self.db.session.query(self.tables.DjmdCue).filter_by(ContentID=str(content_id))
               .order_by(self.tables.DjmdCue.InMsec).all())

    def _some_real_content_ids(self, n=2):
        rows = (self.db.session.query(self.tables.DjmdContent.ID)
               .order_by(self.tables.DjmdContent.ID).limit(n).all())
        ids = [r[0] for r in rows]
        if len(ids) < n:
            self.skipTest(f"real library has fewer than {n} tracks - cannot run this contract test")
        return ids


class RealAdapterNeverTouchesHotCuesOrForeignMemoryCuesTests(RealDbContractTestBase):
    """Point b/c of F17: hot cues (Kind!=0) and non-PHA memory cues (any Comment not matching PHA_RE) for
    the track being touched must be byte-identical before and after a real replace_pha_cues() call -
    tested against test_harm_write_v1.py's FakeUndoAdapter already; this proves the REAL one does the same
    thing against a real schema."""

    def test_hot_and_non_pha_cues_of_the_touched_track_are_untouched(self):
        [content_id] = self._some_real_content_ids(1)
        before = [(int(c.ID), int(c.Kind), c.Comment) for c in self._all_cues(content_id)
                 if c.Kind != 0 or not rs.PHA_RE.fullmatch(c.Comment or "")]
        adapter = hw.RealUndoAdapter(self.db_path, self.snapshot_dir)
        # replace with whatever PHA cues already exist for this track - a representative, non-destructive
        # real call (never invents cues that weren't already there)
        existing_pha = adapter.read_backup_pha_cues(self.db_path, content_id)
        adapter.replace_pha_cues(content_id, existing_pha)
        self.db.session.expire_all()
        after = [(int(c.ID), int(c.Kind), c.Comment) for c in self._all_cues(content_id)
                if c.Kind != 0 or not rs.PHA_RE.fullmatch(c.Comment or "")]
        self.assertEqual(before, after)


class RealAdapterOnlyTouchesTheGivenTrackTests(RealDbContractTestBase):
    """Point d of F17 (undo scope): touching one real track's PHA cues must never change a cue belonging
    to a DIFFERENT real track."""

    def test_a_different_real_tracks_cues_are_fully_untouched(self):
        content_id, other_id = self._some_real_content_ids(2)
        before_other = [(int(c.ID), int(c.Kind), int(c.InMsec), c.Comment) for c in self._all_cues(other_id)]
        adapter = hw.RealUndoAdapter(self.db_path, self.snapshot_dir)
        existing_pha = adapter.read_backup_pha_cues(self.db_path, content_id)
        adapter.replace_pha_cues(content_id, existing_pha)
        self.db.session.expire_all()
        after_other = [(int(c.ID), int(c.Kind), int(c.InMsec), c.Comment) for c in self._all_cues(other_id)]
        self.assertEqual(before_other, after_other)


class NoVigentePlanNeverWritesTests(RealDbContractTestBase):
    """Point e of F17: a real track with no VIGENTE HARM plan must be reported PENDIENTE_DE_ANALISIS and
    must never touch the database at all - proven here by hashing the real db COPY's bytes before and
    after, not just by checking which function got called."""

    def test_no_stored_plan_at_all_never_writes_a_single_byte(self):
        [content_id] = self._some_real_content_ids(1)
        empty_store = Path(tempfile.mkdtemp(prefix="pha_f17_empty_store_"))
        self.addCleanup(lambda: __import__("shutil").rmtree(empty_store, ignore_errors=True))
        before_hash = _sha256(self.db_path)
        adapter = ra.RealRekordboxAdapter(self.db_path)
        results = hrv.write([content_id], store_dir=empty_store, adapter=adapter)
        self.assertEqual(results[content_id]["status"], "PENDIENTE_DE_ANALISIS")
        after_hash = _sha256(self.db_path)
        self.assertEqual(before_hash, after_hash)


class QuadratureOriginContractOnRealGridTests(RealDbContractTestBase):
    """Point a of F17: no PHA cue may ever land outside a quadrature start (origin + 32*k) - derive_cue_
    times()'s own frozen spec (tests/test_cue_times_v1.py) already proves this on synthetic grids; this
    proves the same invariant holds against a REAL PQTZ grid pulled from the real db copy, not just a
    hand-built one."""

    def test_derived_cue_indices_are_always_origin_plus_a_multiple_of_cuadratura(self):
        rows = self.db.session.query(self.tables.DjmdContent).limit(30).all()
        tested = 0
        for tr in rows:
            grid, _ = rs.load_grid(tr)
            if not grid or len(grid) < CUADRATURA * 3:
                continue
            grid_seconds = [r["time_ms"] / 1000.0 for r in sorted(grid, key=lambda r: r["time_ms"])]
            origin = 0
            n_q = min(3, len(grid_seconds) // CUADRATURA)
            starts = derive_cue_times(grid_seconds, origin, list(range(n_q)))
            for q, (idx, _t) in zip(range(n_q), starts):
                self.assertEqual((idx - origin) % CUADRATURA, 0)
            problems = check_cues(grid_seconds, origin, [t for _, t in starts])
            self.assertEqual(problems, [])
            tested += 1
            if tested >= 5:
                break
        if tested == 0:
            self.skipTest("no real track in this library had a long-enough real grid to test against")


if __name__ == "__main__":
    unittest.main()
