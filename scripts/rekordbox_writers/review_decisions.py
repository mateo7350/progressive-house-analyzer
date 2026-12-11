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
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product"))
import decision_origin_v1 as dor  # noqa: E402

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


def validate_decision(d: dict, n_cues: int) -> dict:
    """Return a cleaned copy or raise ValueError (Spanish message, safe to show)."""
    status = d.get("status", "pending")
    if status not in STATUSES:
        raise ValueError("Estado de decisión inválido.")
    phase = d.get("phase_offset_beats", 0)
    if not isinstance(phase, int) or isinstance(phase, bool) or not 0 <= phase <= 3:
        raise ValueError("La fase del compás debe ser 0, 1, 2 o 3 pulsos.")
    gs = d.get("global_shift") or {}
    bars, beats = gs.get("bars", 0), gs.get("beats", 0)
    for v in (bars, beats):
        if not isinstance(v, int) or isinstance(v, bool) or abs(v) > 64:
            raise ValueError("El corrimiento global debe ser un entero entre -64 y 64.")
    overrides = {}
    for idx, ov in (d.get("cue_overrides") or {}).items():
        if not str(idx).isdigit() or int(idx) >= n_cues:
            raise ValueError(f"El cue {idx} no existe en la propuesta.")
        action = ov.get("action")
        if action == "delete":
            overrides[str(idx)] = {"action": "delete"}
        elif action == "move":
            b = ov.get("bars", 0)
            if not isinstance(b, int) or isinstance(b, bool) or abs(b) > 64:
                raise ValueError("Mover un cue requiere un número entero de compases.")
            overrides[str(idx)] = {"action": "move", "bars": b}
        elif action == "pin":
            ms = ov.get("ms")
            if not isinstance(ms, (int, float)) or isinstance(ms, bool) or ms < 0:
                raise ValueError("Fijar un cue requiere una posición válida en milisegundos.")
            overrides[str(idx)] = {"action": "pin", "ms": float(ms)}
        else:
            raise ValueError("Acción de cue inválida (mover, quitar o fijar).")
    return {"status": status, "phase_offset_beats": phase, "global_shift": {"bars": bars, "beats": beats},
            "cue_overrides": overrides}


def save_decision(key: str, plan: dict, fp: str | None, payload: dict, directory: Path | None = None,
                  now: datetime | None = None) -> dict:
    """Explicit user action. Keeps the previous decision in ``history`` (never silently lost)."""
    directory = decisions_dir(directory)
    origin = dor.check(directory)
    clean = validate_decision(payload, len(plan.get("cues") or []))
    old = load_decision(key, directory)
    doc = empty_decision(key, plan, fp)
    doc.update(clean)
    doc["origin"] = origin
    doc["decided_at"] = (now or datetime.now(timezone.utc)).isoformat()
    hist = list((old or {}).get("history") or [])
    if old:
        hist.append({k: v for k, v in old.items() if k != "history"})
    doc["history"] = hist[-MAX_HISTORY:]
    if (old or {}).get("migrated_from"):
        doc["migrated_from"] = old["migrated_from"]
    Path(directory).mkdir(parents=True, exist_ok=True)
    _path(key, directory).write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    return doc


def restore_proposal(key: str, plan: dict, fp: str | None, directory: Path | None = None) -> dict:
    """'Restaurar propuesta': back to pending with no corrections (the corrected one stays in history)."""
    directory = decisions_dir(directory)
    return save_decision(key, plan, fp, {"status": "pending"}, directory)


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


def usable(decision: dict | None, current_fp: str | None) -> bool:
    """A decision the writer may act on: approved/corrected and not stale."""
    return bool(decision) and decision.get("status") in ("approved", "corrected") and not is_stale(decision, current_fp)


def migrate_to_content_id(plan: dict, content_id: str, directory: Path | None = None) -> bool:
    """Copy pha_<track_id> -> <content_id> once the track appears in Rekordbox (old file kept).

    Safe to run from several processes at once (review-list runs it, and more than one review-list can be in flight):
    the copy is written complete to a temp file, then published with os.link, which atomically creates <content_id>
    only if it does not exist yet. So it never overwrites a decision - one another process migrated first, or one the
    user just saved - and nobody can ever read a half-written file. Returns True only for the call that created it."""
    directory = decisions_dir(directory)
    if not plan.get("track_id") or not content_id:
        return False
    src, dst = _path(f"pha_{plan['track_id']}", directory), _path(str(content_id), directory)
    if not src.is_file() or dst.is_file():
        return False
    doc = json.loads(src.read_text(encoding="utf-8"))
    doc.update({"key": str(content_id), "content_id": str(content_id), "migrated_from": src.name})
    fd, tmp = tempfile.mkstemp(dir=str(directory), prefix=f".{dst.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(doc, indent=2, ensure_ascii=False))
        try:
            os.link(tmp, dst)  # atomic create-if-absent: FileExistsError if anyone got there first
        except FileExistsError:
            return False
        return True
    finally:
        os.unlink(tmp)
