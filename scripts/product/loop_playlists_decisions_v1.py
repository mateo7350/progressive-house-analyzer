"""loop_playlists_decisions_v1 (2026-12-22): what a person decided by hand about the "playlists de loops por color".

Two decisions, per playlist and per track, and they always win over the rule (loop_playlists_v1.build_playlists):
  pin      the track goes in this playlist even if the rule leaves it out (it is listed at the end, and only PHA shows why);
  exclude  the track stays out even if the rule lets it in.
A third action, ``clear``, takes the decision back. One decision per (playlist, track): the latest one is the one that counts.

The store is append-only: nothing is overwritten or deleted, a change is a new line, so the history of what mate decided is
always readable. It lives in the loop-playlists folder under data/ (pha_data_paths_v1 decides which one: a test process
never gets the real one). Each write is atomic and keeps a timestamped .bak of the file it replaces.

Never touches Rekordbox. The write command (loop_playlists_write_v1) reads these decisions through ``manual_map()``.
"""
from __future__ import annotations

import json
import shutil
import sys
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import loop_playlists_v1 as lp  # noqa: E402
import pha_data_paths_v1 as pdp  # noqa: E402

PIN, EXCLUDE, CLEAR = "pin", "exclude", "clear"
ACTIONS = (PIN, EXCLUDE, CLEAR)
FILE_NAME = "decisions.json"


class DecisionError(ValueError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}{' - ' + detail if detail else ''}")
        self.code = code


def store_dir() -> Path:
    """data/loop_playlists (a process-unique temp folder when real data access is not granted, see pha_data_paths_v1)."""
    return pdp.HARM_PLAN_STORE_DIR.parent / "loop_playlists"


def loop_key(value) -> int | str:
    """A playlist key as the rule uses it (0..5 or "sin_armonia"), from what travels in JSON (a number or its text)."""
    if isinstance(value, bool):
        raise DecisionError("BAD_LOOP", str(value))
    if value == lp.SIN_ARMONIA_KEY:
        return value
    try:
        key = int(value)
    except (TypeError, ValueError):
        raise DecisionError("BAD_LOOP", str(value)) from None
    if key not in range(6):
        raise DecisionError("BAD_LOOP", str(value))
    return key


def _path(directory: Path | None) -> Path:
    return (directory or store_dir()) / FILE_NAME


def load(directory: Path | None = None) -> list[dict]:
    """Every decision ever taken, oldest first."""
    path = _path(directory)
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("decisions", [])


def _save(decisions: list[dict], directory: Path | None) -> None:
    path = _path(directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        shutil.copy2(path, path.with_name(f"decisions.{datetime.now():%Y%m%d_%H%M%S_%f}.bak.json"))
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"version": 1, "decisions": decisions}, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def decide(loop, content_id: str, action: str, directory: Path | None = None, at: str | None = None) -> dict:
    """Records one decision (append-only) and returns it. ``clear`` on a track with no decision is refused: it would be a
    line that says nothing."""
    key = loop_key(loop)
    if action not in ACTIONS:
        raise DecisionError("BAD_ACTION", str(action))
    if not isinstance(content_id, str) or not content_id.strip():
        raise DecisionError("BAD_TRACK", str(content_id))
    cid = content_id.strip()
    decisions = load(directory)
    current = state_of(decisions, key, cid)
    if action == CLEAR and current is None:
        raise DecisionError("NOTHING_TO_CLEAR", f"{key}/{cid}")
    if action == current:
        raise DecisionError("ALREADY_DECIDED", f"{key}/{cid}/{action}")
    entry = {"decision_id": uuid.uuid4().hex, "loop": key, "content_id": cid, "action": action,
             "at": at or datetime.now().isoformat(timespec="seconds")}
    _save(decisions + [entry], directory)
    return entry


def state_of(decisions: list[dict], loop, content_id: str) -> str | None:
    """pin / exclude / None for one track in one playlist: the latest decision, ``clear`` meaning none."""
    state = None
    for d in decisions:
        if d["loop"] == loop and d["content_id"] == content_id:
            state = None if d["action"] == CLEAR else d["action"]
    return state


def manual_map(directory: Path | None = None) -> dict:
    """What build_playlists takes as ``manual``: {loop_key: {"pin": [ids], "exclude": [ids]}}, ids in decision order."""
    out: dict = {}
    decisions = load(directory)
    for d in decisions:
        if state_of(decisions, d["loop"], d["content_id"]) is None:
            continue
        slot = out.setdefault(d["loop"], {PIN: [], EXCLUDE: []})
        state = state_of(decisions, d["loop"], d["content_id"])
        if d["content_id"] not in slot[state]:
            slot[state].append(d["content_id"])
    return out


def fingerprint(directory: Path | None = None) -> str:
    """A short hash of the decisions that count now: it moves when a pin / exclusion is added or taken back (the playlists
    written earlier are then out of date)."""
    import hashlib
    manual = manual_map(directory)
    flat = sorted((str(k), a, tuple(ids)) for k, slot in manual.items() for a, ids in slot.items())
    return hashlib.sha256(json.dumps(flat, sort_keys=True).encode("utf-8")).hexdigest()
