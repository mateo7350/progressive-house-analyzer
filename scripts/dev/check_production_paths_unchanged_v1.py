"""Point 4 (safeguards round, 2026-11-10), reinforced 2026-11-11 (Opus checkpoint 2, point 1): a
before/after check that the real production data directories did not change across a run of the full test
suite - belt-and-suspenders on top of the env-var gate in pha_data_paths_v1.py.

2026-11-11: two real gaps found and fixed in the same round:
  1. This used to check a curated list of files/dirs, not whole roots - it never knew about
     .harm_write_first_review_confirmed.json or .harm_batch_lock.json, so even if it HAD been run, it
     would not have caught either file disappearing/appearing. Now snapshots two whole ROOTS recursively
     (the real data/ directory, and the real Rekordbox folder) - any new file anywhere under either is
     covered automatically, nothing to remember per file.
  2. This was a 3-step MANUAL CLI tool (snapshot, run tests, snapshot, diff) that nothing ever actually
     ran - confirmed: it never caught the first-review-flag deletion because it was never invoked at all,
     not because it missed it. The new ``run`` subcommand below does the whole cycle in one command, so
     there is no "forgot to snapshot before" to repeat - this is now the one correct way to run the full
     suite with this protection active.

Usage:
    python scripts/dev/check_production_paths_unchanged_v1.py run -- .venv/Scripts/python.exe -m unittest discover -s tests
    (exits non-zero and prints the diff if anything under either real root changed; exits with the
    wrapped command's own exit code otherwise)

    Manual 3-step form (still available):
    python scripts/dev/check_production_paths_unchanged_v1.py snapshot > /tmp/before.json
    <run the full test suite>
    python scripts/dev/check_production_paths_unchanged_v1.py snapshot > /tmp/after.json
    python scripts/dev/check_production_paths_unchanged_v1.py diff /tmp/before.json /tmp/after.json
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import os
os.environ["PHA_REAL_DATA_ACCESS"] = "1"  # this script itself IS a real entry point - it must read the
# REAL directories to check them, never the no-access temp guard.
import rekordbox_sync as rs  # noqa: E402

DATA_ROOT = ROOT / "data"


def _rekordbox_root() -> Path:
    return rs.DB.parent


def _snapshot_root(root: Path) -> list[str] | None:
    if not root.is_dir():
        return None
    return sorted(f"{p.relative_to(root)}:{p.stat().st_mtime_ns}:{p.stat().st_size}"
                 for p in root.glob("**/*") if p.is_file())


def snapshot() -> dict:
    return {"data_root": _snapshot_root(DATA_ROOT), "rekordbox_root": _snapshot_root(_rekordbox_root())}


def _diff(before: dict, after: dict) -> dict:
    diffs = {}
    for key in ("data_root", "rekordbox_root"):
        b, a = set(before.get(key) or []), set(after.get(key) or [])
        if b != a:
            diffs[key] = {"added_or_changed": sorted(a - b), "removed": sorted(b - a)}
    return diffs


def main(argv: list[str]) -> int:
    if not argv or argv[0] == "snapshot":
        print(json.dumps(snapshot(), indent=2))
        return 0
    if argv[0] == "diff" and len(argv) == 3:
        before = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        after = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
        diffs = _diff(before, after)
        if not diffs:
            print("OK: no change in any real production data path.")
            return 0
        print("CHANGED - a real production data path was touched:")
        print(json.dumps(diffs, indent=2))
        return 1
    if argv[0] == "run" and "--" in argv:
        cmd = argv[argv.index("--") + 1:]
        if not cmd:
            print(__doc__)
            return 2
        before = snapshot()
        result = subprocess.run(cmd, cwd=ROOT)
        after = snapshot()
        diffs = _diff(before, after)
        if diffs:
            print("\nCHANGED - a real production data path was touched DURING this run:")
            print(json.dumps(diffs, indent=2))
            return 1
        print("\nOK: no change in any real production data path during this run.")
        return result.returncode
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
