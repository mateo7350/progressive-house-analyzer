"""Point 3 (safeguards round, 2026-11-10), reinforced by point 4 of the follow-up round, reinforced AGAIN
2026-11-11 (Opus checkpoint 2, point 1) after a real file-by-file gap let a test delete the real first-
review-confirmed flag unnoticed: a test that exercises real pyrekordbox code against a COPY must never be
able to silently leak into the REAL production data directories - that exact mistake happened 4 separate
times across this whole session (undo_last_write with no snapshot_dir override; a pre-existing test calling
the real review-list path; a second pre-existing test with fake content_ids; and this round's own
first-review-flag deletion). A curated file list keeps missing whatever is added next - this round drops
that approach entirely in favor of two whole ROOTS, snapshotted recursively: the real ``data/`` directory
(everything under it, no exceptions) and the real Rekordbox folder (``%APPDATA%\\Pioneer\\rekordbox``,
master.db + every backup + everything else in it). Any new file anywhere under either root is now covered
automatically, with nothing to remember per test.

pha_data_paths_v1.py's own env-var gate (PHA_REAL_DATA_ACCESS) already makes writing to data/ structurally
hard from an ordinary test (no test ever sets that variable) - this mixin checks the REAL paths directly
(hardcoded, bypassing the gate on purpose) as a second, independent layer: it snapshots both real roots at
setUp and FAILS the test immediately at tearDown if anything in either one changed."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

_DATA_ROOT = ROOT / "data"


def _rekordbox_root() -> Path | None:
    try:
        import rekordbox_sync as rs
    except ImportError:
        return None
    return rs.DB.parent


def _snapshot_root(root: Path) -> list[str] | None:
    if not root.is_dir():
        return None
    return sorted(f"{p.relative_to(root)}:{p.stat().st_mtime_ns}:{p.stat().st_size}"
                 for p in root.glob("**/*") if p.is_file())


def _snapshot_state() -> dict:
    state = {"data_root": _snapshot_root(_DATA_ROOT)}
    rb_root = _rekordbox_root()
    state["rekordbox_root"] = _snapshot_root(rb_root) if rb_root is not None else None
    return state


class ProductionPathsMustStayUntouched:
    """Mix this into a unittest.TestCase (before unittest.TestCase in the MRO, or just call its setUp
    explicitly) that opens a real Rekordbox6Database/human_decisions_v1/harm_plan_store_v1 against a copy.
    """

    def setUp(self):
        super().setUp()
        self._production_state_before_test = _snapshot_state()
        self.addCleanup(self._assert_production_paths_untouched)

    def _assert_production_paths_untouched(self):
        after = _snapshot_state()
        before = self._production_state_before_test
        if after == before:
            return
        diffs = {}
        for root_key in ("data_root", "rekordbox_root"):
            b, a = set(before.get(root_key) or []), set(after.get(root_key) or [])
            if b != a:
                diffs[root_key] = {"added_or_changed": sorted(a - b), "removed": sorted(b - a)}
        raise AssertionError(
            "a test just wrote to a REAL production data path - this must never happen.\n"
            f"{diffs}")
