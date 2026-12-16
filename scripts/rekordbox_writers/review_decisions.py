"""Persistent user decisions for PHA Memory Cues: data/review_decisions/<key>.json.

The user's decision is never overwritten by the app: a re-analysis or a new
grid only changes the *fingerprint*, which marks the decision STALE (kept on
disk, shown in the UI, not usable for writing until the user re-approves).
Only ``save_decision`` (an explicit user action) writes these files.

Key = Rekordbox ContentID when known, else ``pha_<track_id>``; when a new
track shows up in Rekordbox its decision is *copied* to the ContentID key
(``migrated_from`` recorded, the old file is left in place).

Decision fields: status (pending|approved|corrected), phase_offset_beats 0..3
(beats whose beat_in_bar == 1 + phase count as bar starts), global_shift
{bars, beats}, cue_overrides {"<index in proposed plan>": {action: move|delete|pin,
bars: N} | {action: pin, ms: N}}, decided_at, fingerprint.

A "pin" override is an absolute grid position (e.g. from manually marking the true
accent beat while listening in "Vocales" - see vocal review "marcar acento"): the
pinned cue is placed exactly there and is immune to phase_offset_beats/global_shift,
unlike "move" (which is relative to whichever downbeat the current phase resolves).
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product"))

ROOT = Path(__file__).resolve().parents[2]
DECISIONS_DIR = ROOT / "data" / "review_decisions"
STATUSES = ("pending", "approved", "corrected")
SAFE_KEY = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
MAX_HISTORY = 20


def decisions_dir(directory: Path | str | None = None) -> Path:
    """The review-decisions folder to read/write. ``None`` means the module-level ``DECISIONS_DIR``, looked up at
    CALL time (not bound as a default argument at import time), so pointing ``DECISIONS_DIR`` at a temp folder
    redirects every read and write in this module."""
    return Path(directory) if directory is not None else DECISIONS_DIR


def normalize_path(path: str | Path) -> str:
    """Slash- and case-insensitive path form used to match audio paths to DjmdContent.FolderPath."""
    return str(path).replace("\\", "/").rstrip("/").lower()


def decision_key(plan: dict) -> str:
    if plan.get("content_id"):
        return str(plan["content_id"])
    if plan.get("track_id"):
        return f"pha_{plan['track_id']}"
    raise ValueError("plan has neither content_id nor track_id")


def fingerprint(plan: dict, grid: list[dict] | None) -> str:
    """Hash of the proposed cues + the PQTZ grid: changes if the analysis or the grid change.

    The "cue del inicio" (the track's first-section cue, ``is_first_section`` - 2026-10-05) is deliberately left out:
    it is a real cue that gets written like any other, but it must never by itself turn an existing approval into
    "Decisión vieja" (same rule already applied to the "human ear" review flags). The one gap this accepts: if ONLY
    that first cue's own state changes and nothing else about the track does, an approval stays usable even though
    what would be written changed - the preview the user opens before writing is always freshly recomputed either way.
    """
    # A Melody V1 cue adds its scheme: the same bits mean another state and colour under M/V/R, so a decision taken on
    # the H/V/R proposal must go stale. H/V/R cues keep the exact entry (and fingerprint) they always had.
    cues = [[round(float(c["start_seconds"]), 3), c.get("state_bits")] + ([c["state_scheme"]] if c.get("state_scheme") else [])
            for c in plan.get("cues") or [] if not c.get("is_first_section")]
    g = [[int(b["time_ms"]), int(b["beat_in_bar"])] for b in (grid or [])]
    payload = {"cues": cues, "grid": g}
    if plan.get("hot_pads"):  # section hot cues; tracks without them keep the fingerprint they always had
        payload["pads"] = plan["hot_pads"]
    return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def empty_decision(key: str, plan: dict, fp: str | None) -> dict:
    return {"schema": "pha_review_decision_v1", "key": key, "content_id": plan.get("content_id"),
            "track_id": plan.get("track_id"), "path": plan.get("path"), "status": "pending",
            "phase_offset_beats": 0, "global_shift": {"bars": 0, "beats": 0}, "cue_overrides": {},
            "decided_at": None, "fingerprint": fp, "history": []}


def _path(key: str, directory: Path) -> Path:
    if not SAFE_KEY.match(key):
        raise ValueError(f"unsafe decision key: {key!r}")
    return Path(directory) / f"{key}.json"


def load_decision(key: str, directory: Path | None = None) -> dict | None:
    directory = decisions_dir(directory)
    p = _path(key, directory)
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def has_edits(decision: dict | None) -> bool:
    """True only for REAL user edits: a manual bar anchor (phase != 0), a global shift, per-cue moves or removed cues.

    An approval WITHOUT edits (status approved, phase 0, no shift, no overrides) is not a manual decision: it approves
    the automatic proposal, phrase rule included, which is recomputed every time it is previewed or written.
    """
    if not decision:
        return False
    gs = decision.get("global_shift") or {}
    return bool(int(decision.get("phase_offset_beats") or 0)) or bool(gs.get("bars")) or bool(gs.get("beats")) or bool(decision.get("cue_overrides"))


def is_stale(decision: dict | None, current_fp: str | None) -> bool:
    return bool(decision) and decision.get("status") != "pending" and decision.get("fingerprint") != current_fp
