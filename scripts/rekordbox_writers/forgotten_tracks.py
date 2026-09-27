""""Olvidar" a track PHA's own review list ("Para revisar") still shows even though it is no longer in Rekordbox
(deleted by hand, together with its audio file, outside the app) - see delete_track_v1.py for the case where the
track IS still in Rekordbox and there is something real to delete there.

This is deliberately NOT the same operation: there is nothing left in Rekordbox to touch, so there is no DB write,
no audio file move, and no double-confirmation requirement to match. It also never touches the track's ORIGINAL
analysis source (output/memory_cue_library_preparation_v1/.../summary.json, output/memory_cue_projection_v1/.../
rekordbox_write_plan.json, or a data/new_library_analysis/<track>/ folder) - those are shared/frozen artifacts, not
per-track files review_api.py could safely move or edit for one row. Instead, everything PHA-local for that key
(the plan snapshot, its decision if any, its vocal-answers doc if any) is archived into one entry here first, so
nothing is silently lost, and all_plans() (review_api.py) filters the key out of the review list from here on. If
the track is ever legitimately re-imported into Rekordbox, it gets a fresh key/plan and just reappears on its own -
no "un-forget" step needed.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FORGOTTEN_PATH = ROOT / "data" / "review_decisions" / "_forgotten.json"
SAFE_KEY = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")


def forgotten_path(path: Path | str | None = None) -> Path:
    """The forgotten-tracks archive file. ``None`` means the module-level ``FORGOTTEN_PATH``, looked up at CALL time
    (not bound as a default argument at import time), so pointing ``FORGOTTEN_PATH`` at a temp file redirects every
    read and write in this module."""
    return Path(path) if path is not None else FORGOTTEN_PATH


def load_forgotten(path: Path | None = None) -> dict:
    path = forgotten_path(path)
    return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).is_file() else {}


def forgotten_keys(path: Path | None = None) -> set[str]:
    path = forgotten_path(path)
    return set(load_forgotten(path).keys())


def forget_track(key: str, plan: dict, decision: dict | None, vocal_answers: dict | None,
                 path: Path | None = None, now: datetime | None = None) -> dict:
    """Archives ``plan``/``decision``/``vocal_answers`` under ``key`` and returns the saved entry. An explicit user
    action only (review_api.cmd_forget_track) - never called automatically."""
    path = forgotten_path(path)
    if not SAFE_KEY.match(key):
        raise ValueError(f"unsafe forgotten-track key: {key!r}")
    doc = load_forgotten(path)
    entry = {"key": key, "track": plan.get("track"), "path": plan.get("path"), "source": plan.get("source"),
             "forgotten_at": (now or datetime.now(timezone.utc)).isoformat(),
             "plan": plan, "decision": decision, "vocal_answers": vocal_answers}
    doc[key] = entry
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(doc, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return entry
