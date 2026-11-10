"""rekordbox_adapter_v1 (2026-11-02, plan B6): a real adapter (wraps pyrekordbox, read-only here - writing
stays rekordbox_sync.py's guarded run_write(), reused rather than duplicated) and a fake, in-memory one
with the exact same interface, for tests that must never touch a real master.db.

PHA cues are marked by their Comment field ("PHA xyz" - the same convention rekordbox_sync.py already
uses); anything else in Kind=0 (memory cue) territory is a USER cue, never touched.

Manual-edit detection: after a real write, the writer saves a snapshot of exactly what it wrote
(save_write_snapshot()). The next time anything looks at that track, detect_manual_edit() compares the
LIVE PHA cues against that snapshot - any difference means the user changed something in Rekordbox since
the last PHA write (a color, a position, deleted one) with nobody recording it anywhere else. That is
never silently overwritten: it goes to Review, exactly like any other real conflict in this plan.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

PHA_COMMENT_RE = re.compile(r"^PHA ")
SNAPSHOT_DIR = ROOT / "data" / "rekordbox_write_snapshots"


def is_pha_cue(comment: str | None) -> bool:
    return bool(comment) and bool(PHA_COMMENT_RE.match(comment))


class RealRekordboxAdapter:
    """Thin, read-only wrapper over pyrekordbox for this module's purposes - writing is deliberately NOT
    duplicated here, it stays rekordbox_sync.run_write()'s job."""

    def __init__(self, db_path=None):
        import rekordbox_sync as rs
        self._rs = rs
        self._db_path = rs.db_path_or_default(db_path)

    def is_rekordbox_open(self) -> bool:
        return bool(self._rs.rekordbox_pid())

    def get_memory_cues(self, content_id: str) -> list[dict]:
        Rekordbox6Database, tables, _ = self._rs._db_modules()
        db = Rekordbox6Database(path=self._db_path, db_dir=self._db_path.parent)
        try:
            cues = (db.session.query(tables.DjmdCue).filter_by(ContentID=str(content_id), Kind=0)
                   .order_by(tables.DjmdCue.InMsec).all())
            return [{"in_ms": int(c.InMsec), "color": int(c.Color), "comment": c.Comment} for c in cues]
        finally:
            db.session.close()


class FakeRekordboxAdapter:
    """In-memory, same interface as RealRekordboxAdapter - for tests. Nothing here ever touches a file."""

    def __init__(self):
        self._cues: dict[str, list[dict]] = {}
        self._open = False

    def seed_cues(self, content_id: str, cues: list[dict]) -> None:
        self._cues[str(content_id)] = [dict(c) for c in cues]

    def set_rekordbox_open(self, value: bool) -> None:
        self._open = value

    def is_rekordbox_open(self) -> bool:
        return self._open

    def get_memory_cues(self, content_id: str) -> list[dict]:
        return [dict(c) for c in self._cues.get(str(content_id), [])]


def _snapshot_path(content_id: str, directory: Path | None = None) -> Path:
    d = directory or SNAPSHOT_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{content_id}.json"


def save_write_snapshot(content_id: str, written_cues: list[dict], directory: Path | None = None) -> None:
    """Called right after a real write succeeds (never from this module - the caller, harm_write_v1's
    real_run(), is responsible for calling this exactly once per successful write). written_cues: the
    exact PHA cues just written, as {"in_ms", "color", "comment"}. Atomic write + backup, same pattern
    human_decisions_v1 already uses."""
    path = _snapshot_path(content_id, directory)
    if path.is_file():
        backup = path.with_name(f"{path.stem}.{datetime.now():%Y%m%d_%H%M%S}.bak{path.suffix}")
        shutil.copy2(path, backup)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps({"content_id": content_id, "written_at": datetime.now().isoformat(timespec="seconds"),
                               "cues": written_cues}, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def load_write_snapshot(content_id: str, directory: Path | None = None) -> dict | None:
    path = _snapshot_path(content_id, directory)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def expected_cues_from_old_library(content_id: str, summary_path: Path | None = None) -> list[dict] | None:
    """2026-11-02 (point 3): the best available record of what the OLD writer (rekordbox_sync.py's own
    run_write()/_write_track(), still the live writer today) intended to have written for this track - the
    old library's own summary.json (OLD_LIBRARY), via its real color scheme (src.rekordbox_memorycue_
    colors.state_color(), "HVR" default, "HARM"/"MVR" when the row says so - projected_cues already carry
    their own "state_scheme"). There is no separate write-log file; this data file IS the closest thing to
    one. Returns None if the track isn't in it at all."""
    import sys as _sys
    _sys.path.insert(0, str(ROOT))
    from src.rekordbox_memorycue_colors import state_color
    import rekordbox_sync as rs

    path = summary_path or rs.OLD_LIBRARY
    if not Path(path).is_file():
        return None
    rows = json.loads(Path(path).read_text(encoding="utf-8"))["tracks"]
    track = next((t for t in rows if t["content_id"] == str(content_id)), None)
    if track is None:
        return None
    out = []
    for c in track.get("projected_cues") or []:
        color = state_color(c["state_bits"], c.get("state_scheme"))
        if color is None:
            continue
        out.append({"in_ms": round(float(c["start_seconds"]) * 1000.0), "color": color,
                   "comment": f"PHA {c['state_bits']}"})
    return out


def bootstrap_initial_snapshot(content_id: str, adapter, summary_path: Path | None = None,
                               directory: Path | None = None) -> dict:
    """2026-11-02 (point 3): runs ONCE per track, before the new writer (harm_write_v1/B7) ever writes to
    it, for any track that has no write_snapshot yet. Compares the OLD library's own record of what should
    be live (expected_cues_from_old_library()) against what IS live right now:
      - MATCH: the old writer's last write is intact, nothing manual happened since - bootstraps the
        snapshot from this (so detect_manual_edit() has a real baseline from now on) and reports
        "status": "BOOTSTRAPPED".
      - MISMATCH: live cues differ from the old record AND there is no third, independent source to say
        which side is right - this is NOT silently resolved either way. Reports "status":
        "AMBIGUOUS_NO_RELIABLE_BASELINE" and does NOT save a snapshot - the caller must treat this track as
        needing a human look before the new writer ever touches it, per the explicit fallback rule.
      - NO_OLD_RECORD: the track isn't in the old library at all (a genuinely new track) - nothing to
        bootstrap against; "status": "NO_OLD_RECORD", no snapshot saved (the very next real write will
        save the first real one normally).
    Never overwrites an existing snapshot - only acts when load_write_snapshot() returns None."""
    if load_write_snapshot(content_id, directory) is not None:
        return {"status": "ALREADY_HAS_SNAPSHOT"}
    expected = expected_cues_from_old_library(content_id, summary_path)
    if expected is None:
        return {"status": "NO_OLD_RECORD"}
    live = [c for c in adapter.get_memory_cues(content_id) if is_pha_cue(c["comment"])]
    want = sorted((c["in_ms"], c["color"], c["comment"]) for c in expected)
    have = sorted((c["in_ms"], c["color"], c["comment"]) for c in live)
    if want != have:
        return {"status": "AMBIGUOUS_NO_RELIABLE_BASELINE", "expected": expected, "live": live}
    save_write_snapshot(content_id, live, directory)
    return {"status": "BOOTSTRAPPED", "cues": live}


def detect_manual_edit(content_id: str, adapter, directory: Path | None = None) -> dict:
    """Compares the LIVE PHA cues (via the adapter - real or fake) against the last write snapshot.
    {"manual_edit": bool, "reason": "no_snapshot_yet" | None, "live": [...], "snapshot": [...] | None} -
    never a bare boolean, always enough to show WHAT changed.

    "no_snapshot_yet" is NOT a verified "no manual edit" - it means B6's bootstrap never ran for this
    track. A caller about to show or act on this result for a real write must call
    detect_manual_edit_with_bootstrap() instead (2026-11-10) - calling this function directly and trusting
    manual_edit=False on "no_snapshot_yet" is exactly the gap that function closes; this one is kept as
    the plain, bootstrap-free comparison FakeRekordboxAdapter's own tests and other non-write-path callers
    still use."""
    snapshot = load_write_snapshot(content_id, directory)
    live = [c for c in adapter.get_memory_cues(content_id) if is_pha_cue(c["comment"])]
    if snapshot is None:
        return {"manual_edit": False, "reason": "no_snapshot_yet", "live": live, "snapshot": None}
    want = sorted((c["in_ms"], c["color"], c["comment"]) for c in snapshot["cues"])
    have = sorted((c["in_ms"], c["color"], c["comment"]) for c in live)
    return {"manual_edit": want != have, "reason": None, "live": live, "snapshot": snapshot["cues"]}


def detect_manual_edit_with_bootstrap(content_id: str, adapter, summary_path: Path | None = None,
                                      directory: Path | None = None) -> dict:
    """2026-11-10 (point 4, real gap found this round - Four Candles): the write path must never trust a
    bare manual_edit=False that only means "no_snapshot_yet" - that is NOT the same as "confirmed no
    manual edit". Runs bootstrap_initial_snapshot() first (idempotent: instant "ALREADY_HAS_SNAPSHOT" if
    one already exists) so a track with a genuinely reliable baseline gets one established right here,
    and ONLY THEN calls detect_manual_edit() for the real, verified comparison.

    A track whose bootstrap comes back AMBIGUOUS_NO_RELIABLE_BASELINE (the live cues don't match the old
    library's own expected record at all - confirmed real case: Four Candles, content_id 127128717, 5
    expected vs 7 live cues, different comments) is reported here as manual_edit=True with
    reason="ambiguous_no_reliable_baseline" - reusing harm_write_v1.dry_run()'s EXISTING
    REVIEW_MANUAL_EDIT_DETECTED block (never a second, parallel blocking path) so this never silently
    proposes a write over an unresolved alarm."""
    if load_write_snapshot(content_id, directory) is None:
        bootstrap = bootstrap_initial_snapshot(content_id, adapter, summary_path, directory)
        if bootstrap["status"] == "AMBIGUOUS_NO_RELIABLE_BASELINE":
            return {"manual_edit": True, "reason": "ambiguous_no_reliable_baseline",
                   "live": bootstrap["live"], "snapshot": None, "expected": bootstrap["expected"]}
    return detect_manual_edit(content_id, adapter, directory)
