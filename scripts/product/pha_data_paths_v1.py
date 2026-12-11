"""Single source of truth for the data directories the real-write path touches (harm_plan_store_v1's plan
store, human_decisions_v1's decisions store, rekordbox_adapter_v1's write-snapshot store, harm_write_v1's
lock/intent-log files). These used to each be their own ``ROOT / "data" / "..."`` constant, hardcoded
separately in every module - a real bug this round (contamination of the real production snapshot store,
found 3 separate times - from an undo call with no override, from a pre-existing test calling the real
review-list path, from a second pre-existing test with fake IDs) kept coming from that duplication, and
from relying on every test remembering to isolate itself.

2026-11-10 (follow-up round, point 4): flipped the default. Real data access is now OPT-IN, granted only
by ``PHA_REAL_DATA_ACCESS=1`` - set ONLY by the two real entry points (review_cli_v1.py, review_api.py,
right at their own top, before any import of a module that reads these constants) BEFORE importing
anything that reads these constants. Without that variable, every path below resolves under a
process-unique temp directory instead of ``data/`` - ANY test, in ANY file, that never sets the variable
is protected automatically, with nothing to remember per test. A script run directly (migrate_human_
decisions_v1.py, harm_library_batch_v1.py, etc.) that needs real access must set the same env var itself,
the same way the two named entry points do - this is a deliberate, narrow scope (exactly the two entry
points named by the user), not yet extended to every other CLI script in scripts/product/."""
import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REAL_DATA_ACCESS_ENV = "PHA_REAL_DATA_ACCESS"


def _root() -> Path:
    # PHA_TEST_RUN=1 (set by `npm test` for everything it starts) wins over the entry points' own opt-in
    if os.environ.get(REAL_DATA_ACCESS_ENV) == "1" and os.environ.get("PHA_TEST_RUN") != "1":
        return ROOT / "data"
    # One temp root per process (not per import), so multiple modules in the same run agree on where
    # "not real" data lives, and a test suite's own file-count assertions stay stable within one run.
    guard_dir = Path(tempfile.gettempdir()) / f"pha_no_real_data_access_pid{os.getpid()}"
    guard_dir.mkdir(parents=True, exist_ok=True)
    return guard_dir


_DATA_ROOT = _root()

HARM_PLAN_STORE_DIR = _DATA_ROOT / "harm_plans"
HUMAN_DECISIONS_DIR = _DATA_ROOT / "human_decisions"
REKORDBOX_WRITE_SNAPSHOT_DIR = _DATA_ROOT / "rekordbox_write_snapshots"
# exists = section hot cues are switched on for this data folder (mate approves the first real write).
SECTION_HOTCUES_FLAG_PATH = _DATA_ROOT / "section_hotcues_enabled"
HARM_GRID_CACHE_DIR = _DATA_ROOT / "harm_grid_cache"
HARM_WRITE_LOCK_PATH = _DATA_ROOT / ".harm_write_lock.json"
HARM_BATCH_LOCK_PATH = _DATA_ROOT / ".harm_batch_lock.json"  # 2026-11-11 (Opus checkpoint point 7f):
# distinct from HARM_WRITE_LOCK_PATH - guards harm_library_batch_v1.run_batch() against a second
# concurrent batch run (the real incident this round: two run_batch()-style processes writing
# data/harm_plans/ at once), never the real Rekordbox write itself.
HARM_WRITE_INTENT_LOG_PATH = _DATA_ROOT / ".harm_write_intent.json"
# 2026-11-10 (backup-chain protection round): extracted once, by hand, from the real Rekordbox backup
# files (scripts/dev/extract_old_library_history_v1.py) - see that script's docstring and
# rekordbox_adapter_v1.expected_cues_from_old_library() for why this exists instead of reading the real
# backups on every call.
OLD_LIBRARY_HISTORY_PATH = _DATA_ROOT / "old_library_history_v1.json"
