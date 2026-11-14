"""2026-11-10 (protection round): extracts, ONCE, from the real Rekordbox backup files
(master.db.pha_sync*.bak, right next to the real master.db) the real PHA memory cues the old writer
actually wrote for every content_id with a confirmed (ok=True) write_result.json record whose post-write
state was captured by a later backup. Writes the result to OLD_LIBRARY_HISTORY_PATH (data/
old_library_history_v1.json), which rekordbox_adapter_v1.expected_cues_from_old_library() then reads as
its ONLY source - it never opens a real backup itself.

Why extract instead of reading the backups live on every call: those 19 backup files are now the ONLY
surviving evidence of what the old writer wrote (summary.json drifts, write_result.json carries no cue
data). If Rekordbox's own backup rotation, or someone cleaning that folder, removes them, every track's
history becomes permanently unrecoverable unless it is captured into our own data/ first. This script also
records, per content_id, exactly which backup file it came from and that backup's own sha256 - so a later
read of this file can always point back to its real provenance, and a changed hash on disk here (this
file is meant to be read-only after this script writes it) is a signal to re-run the extraction, not a
silent drift.

Re-run this whenever a NEW real write happens (real_run()'s own save_write_snapshot() already covers that
track's future history from then on - this file only matters for tracks written by the OLD writer that
real_run() has not re-written yet).

Usage: python scripts/dev/extract_old_library_history_v1.py
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import os
os.environ["PHA_REAL_DATA_ACCESS"] = "1"  # this script IS a real entry point

import rekordbox_adapter_v1 as ra  # noqa: E402
from pha_data_paths_v1 import OLD_LIBRARY_HISTORY_PATH  # noqa: E402


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def extract() -> dict:
    runs = [r for r in ra._write_result_runs() if r["backup_mtime"] is not None]
    all_ids = sorted(set().union(*[r["ok_ids"] for r in runs])) if runs else []
    print(f"{len(runs)} usable write_result.json runs, {len(all_ids)} distinct confirmed content_ids")

    backup_hash_cache: dict[Path, str] = {}
    out: dict[str, dict] = {}
    skipped_no_later_backup = []
    for content_id in all_ids:
        backup_path = ra.backup_for_content_id(content_id)
        if backup_path is None:
            skipped_no_later_backup.append(content_id)
            continue
        cues = ra._real_cues_from_backup(backup_path, content_id)
        if backup_path not in backup_hash_cache:
            backup_hash_cache[backup_path] = _sha256(backup_path)
        out[content_id] = {"cues": cues, "source_backup": str(backup_path),
                           "source_backup_sha256": backup_hash_cache[backup_path]}

    print(f"extracted {len(out)} content_ids; {len(skipped_no_later_backup)} had no later backup to "
          f"confirm their most recent write (treated as no record): {skipped_no_later_backup}")
    return {"extracted_at": datetime.now(timezone.utc).isoformat(), "tracks": out,
            "backups_used": {str(p): h for p, h in backup_hash_cache.items()}}


def main() -> int:
    data = extract()
    OLD_LIBRARY_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    if OLD_LIBRARY_HISTORY_PATH.is_file():
        backup = OLD_LIBRARY_HISTORY_PATH.with_name(
            f"{OLD_LIBRARY_HISTORY_PATH.stem}.{datetime.now():%Y%m%d_%H%M%S}.bak{OLD_LIBRARY_HISTORY_PATH.suffix}")
        OLD_LIBRARY_HISTORY_PATH.replace(backup)
        print(f"previous extraction backed up to {backup}")
    OLD_LIBRARY_HISTORY_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {OLD_LIBRARY_HISTORY_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
