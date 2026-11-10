"""F17 (2026-11-10): shared fixture - a safe, throw-away copy of the REAL master.db for contract tests
that must exercise real pyrekordbox code (RealUndoAdapter's actual SQL queries, the real DjmdCue/
DjmdContent schema) against real data, never a synthetic schema-only DB (test_delete_track_v1.py's own
pattern) or a fake in-memory adapter (test_harm_write_v1.py's own pattern) - this is the one gap neither
covers. The original is NEVER written to: this makes exactly one read (a file copy), and only when
Rekordbox is confirmed CLOSED - a raw copy of a SQLite/SQLCipher file while something else holds it open
risks a torn/inconsistent snapshot, so this refuses (returns None, None) rather than risk that, the same
caution rekordbox_sync.py's own real writes use (pid check before writing)."""
import gc
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
WRITERS = str(ROOT / "scripts" / "rekordbox_writers")
if WRITERS not in sys.path:
    sys.path.insert(0, WRITERS)


def make_copy() -> tuple[Path, Callable[[], None]] | tuple[None, None]:
    """(copy_path, cleanup_fn), or (None, None) if the real master.db doesn't exist or Rekordbox (the app
    or its Agent) is currently open."""
    import rekordbox_sync as rs
    real_db = rs.db_path_or_default(None)
    if not real_db.is_file() or rs.rekordbox_pid():
        return None, None
    tmp_dir = Path(tempfile.mkdtemp(prefix="pha_f17_contract_"))
    copy_path = tmp_dir / "master.db"
    shutil.copy2(real_db, copy_path)

    def cleanup() -> None:
        # Windows can keep the SQLite file handle open even after a caller's db.session.close() if the
        # Rekordbox6Database/SQLAlchemy engine object itself was never disposed and is only pending
        # garbage collection (a real resource-handling detail of harm_write_v1.RealUndoAdapter's own
        # short-lived-connection-per-call pattern, harmless for its real, single-shot production use but
        # a nuisance for a same-process test run right after) - forcing a collection first releases it
        # reliably in practice. A few short retries cover any remaining OS-level delay; ignore_errors only
        # on the very last attempt, so a real, persistent failure doesn't silently leave stale copies
        # behind unnoticed forever.
        gc.collect()
        for attempt in range(5):
            try:
                shutil.rmtree(tmp_dir)
                return
            except OSError:
                if attempt == 4:
                    shutil.rmtree(tmp_dir, ignore_errors=True)
                    return
                gc.collect()
                time.sleep(0.2)

    return copy_path, cleanup
