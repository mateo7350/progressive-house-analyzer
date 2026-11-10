"""Code-hash + real generation timestamp, embedded inside a cache/analysis dict (2026-10-26). Motivation: the
previous staleness check ("is unified_phase non-empty?") does not catch a real case - some tracks carry
unified_phase in an OLDER, shorter format (severity/message/bar_status/phrase_status only, no origin/delta),
written before the 2026-10-21 FRENTE 2 full-dict format, that still passes a non-empty check. A file's own mtime
is not a safe substitute either (copying/syncing/restoring a backup changes it without the analysis itself
changing) - the real signal has to live INSIDE the analysis dict, stamped at the moment it was actually produced.

Usage: a cache-producing script calls stamp(result, *source_paths) right before persisting `result` - this adds
"code_hash" (first 16 hex chars of the sha256 of the listed source files' current bytes, same short-hash
convention as the 2026-10-21 PASO A validation's own ad hoc "code_hash a9b991c3512ff5a1") and "generated_at" (a
real UTC ISO timestamp, not a file's mtime). is_current(stored, *source_paths) later checks whether a stored
dict's own code_hash still matches what those source files hash to NOW - a real version check, not a presence
check. Nothing here changes any existing dedupe/staleness decision on its own; callers decide what to do with
the answer.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path


def code_hash(*source_paths: str | Path) -> str:
    """Short hash (16 hex chars) of the real, current bytes of every listed source file, order-independent."""
    h = hashlib.sha256()
    for p in sorted(str(p) for p in source_paths):
        h.update(Path(p).read_bytes())
    return h.hexdigest()[:16]


def stamp(result: dict, *source_paths: str | Path) -> dict:
    """Returns `result` with code_hash/generated_at added (does not mutate `result` in place)."""
    return {**result, "code_hash": code_hash(*source_paths), "generated_at": datetime.now(timezone.utc).isoformat()}


def is_current(stored: dict | None, *source_paths: str | Path) -> bool:
    """True only when `stored` carries a code_hash that matches the listed source files' CURRENT bytes. A dict
    with no code_hash at all (old format, or never stamped) is never current - there is nothing to compare."""
    if not stored or not stored.get("code_hash"):
        return False
    return stored["code_hash"] == code_hash(*source_paths)


ROOT = Path(__file__).resolve().parents[2]
# The real, direct dependencies unified_phase_v1.resolve()'s own behavior depends on - BAR/Anchor from
# phase_anchors_v1.py included, since a change there changes resolve()'s real output even if resolve() itself
# is untouched.
UNIFIED_PHASE_SOURCES = (ROOT / "scripts" / "product" / "unified_phase_v1.py",
                         ROOT / "scripts" / "product" / "phase_anchors_v1.py")


def unified_phase_code_hash() -> str:
    return code_hash(*UNIFIED_PHASE_SOURCES)


def unified_phase_is_current(stored: dict | None) -> bool:
    return is_current(stored, *UNIFIED_PHASE_SOURCES)
