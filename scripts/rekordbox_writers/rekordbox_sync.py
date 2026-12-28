"""Rekordbox DB6 utilities shared by the HARM-only pipeline (harm_write_v1.py is the real writer now -
2026-11-02, Paso b) and the rest of the app: DB/session helpers (_db_modules, db_path_or_default,
rekordbox_pid, _find_track, load_grid, _release_db), plan sources (plans_from_old_library[_all],
plans_from_dev_projection, plans_from_new_library), the canonical color lookup (canonical_label), and
snapshot_cue_hashes (still used by delete_track_v1.py to prove the rest of the DB is untouched).

The old write decision (decide_track/inspect_track/_write_track/run_write/run_dry_run, the
evaluate_phrase_rule fallback, the whole PersistenceUnconfirmed/BatchBlocked machinery) was deleted this
round along with review_flags.evaluate_phrase_rule(), src.rekordbox_pqtz.snap_cues_to_downbeat/
_canonical_shift, and track_plan_v1.py's old-origin fallback - HARM is the only scheme the app computes;
see harm_write_v1.py/harm_review_v1.py/rekordbox_adapter_v1.py for the real write/preview/list path.
"""
from __future__ import annotations

import argparse
import bisect
import csv
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.rekordbox_memorycue_colors import MEMORY_CUE_COLOR_BY_LABEL, state_color
from src.rekordbox_pqtz import analysis_data_file, parse_pqtz

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_decisions as rd  # noqa: E402
import perf_counters_v1 as perf  # noqa: E402
import audio_identity_v1 as aid  # noqa: E402

DB = Path(os.environ.get("APPDATA", ".")) / "Pioneer" / "rekordbox" / "master.db"
SHARE_ROOT = DB.parent / "share"
OLD_LIBRARY = ROOT / "output" / "memory_cue_library_preparation_v1" / "full_frozen_hvr_v1" / "summary.json"
NEW_LIBRARY = ROOT / "data" / "new_library_analysis"
DEV_PROJECTION = ROOT / "output" / "memory_cue_projection_v1" / "summary.json"
DEV_WRITE_PLAN = ROOT / "output" / "mvp_end_to_end_dryrun_v1" / "rekordbox_write_plan.json"
# exists = mate started over (start_over_v1): the frozen lists of the old library under output/ are no longer part of PHA
STARTED_OVER = ROOT / "data" / "started_over.json"
from pha_cue_identity_v1 import PHA_RE  # noqa: E402,F401 - the ONE definition lives in pha_cue_identity_v1; same name kept for callers/tests
_LABEL_BY_INT = {v: k for k, v in MEMORY_CUE_COLOR_BY_LABEL.items()}


# ---------------------------------------------------------------- adapters
def canonical_label(bits, scheme: str | None = None) -> str | None:
    """Canonical colour label of ``bits``: H/V/R table by default, the Melody V1 table for scheme "MVR"."""
    return _LABEL_BY_INT.get(state_color(bits, scheme))


def _cue(c: dict, source_label) -> dict:
    scheme = c.get("state_scheme")
    out = {"start_seconds": c["start_seconds"], "state_bits": c.get("state_bits"),
           "color_label": canonical_label(c.get("state_bits"), scheme), "source_color_label": source_label,
           "quadrature": c.get("quadrature")}
    if scheme:
        out["state_scheme"] = scheme
    if c.get("is_first_section"):
        out["is_first_section"] = True
    return out


def _first_beat_ms(record: dict):
    """Where the ANALYZER puts its beat 1 (start of quadrature 1), in ms; None if unknown."""
    try:
        return float(record["quadratures"][0]["start_seconds"]) * 1000.0
    except (KeyError, IndexError, TypeError, ValueError):
        return None


# The plans_from_* readers below still bind their default paths at import time. Reviewed 2026-09-27 and accepted as
# low risk: they only read (no writes anywhere in them or their helpers). See docs/PATH_DEFAULTS_AUDIT_V1.md.
def _old_plan(r: dict) -> dict:
    """One ``old``-library row -> a plan dict. ``color`` on an H/V/R row is wrong and only kept as info; a HARM row's
    own ``harm_review_flags``/``harm_compressed`` (2026-10-16, Harmonic Compatibility) are passed through only when
    present (every pre-existing H/V/R row has neither, so this is additive and changes nothing for them)."""
    plan = {"content_id": str(r["content_id"]), "path": r["path"], "track": r["track"], "source": "old", "first_beat_ms": _first_beat_ms(r),
            "cues": [_cue(c, c.get("color")) for c in r["projected_cues"]]}
    if r.get("harm_review_flags"):
        plan["harm_review_flags"] = r["harm_review_flags"]
    if r.get("harm_compressed"):
        plan["harm_compressed"] = True
    if r.get("phrase_kick_support"):  # PASO B (2026-10-21): precomputed kick_anchor_review_v1.compute_phrase_kick_support()
        plan["phrase_kick_support"] = r["phrase_kick_support"]
    if r.get("unified_phase"):  # FRENTE 2 (2026-10-21): precomputed scripts/product/unified_phase_v1.resolve()
        plan["unified_phase"] = r["unified_phase"]
    return plan


def plans_from_old_library_all(summary_path: Path = OLD_LIBRARY) -> list[dict]:
    """Review view: ALL tracks of the old library, including the ones the frozen prep marked for manual review."""
    if Path(summary_path) == OLD_LIBRARY and STARTED_OVER.is_file():
        return []
    rows = json.loads(Path(summary_path).read_text(encoding="utf-8"))["tracks"]
    return [_old_plan(r) for r in rows]


def plans_from_dev_projection(summary_path: Path = DEV_PROJECTION, plan_path: Path = DEV_WRITE_PLAN) -> list[dict]:
    """The 5 dev tracks (Rezident, Lane 8, M.O.S., ...): cues from the projection, DB row from the MVP plan."""
    if not Path(summary_path).is_file() or not Path(plan_path).is_file():
        return []
    if Path(summary_path) == DEV_PROJECTION and STARTED_OVER.is_file():
        return []
    proj = json.loads(Path(summary_path).read_text(encoding="utf-8"))["tracks"]
    by_id = {t["id"]: t for t in json.loads(Path(plan_path).read_text(encoding="utf-8"))["tracks"]}
    plans = []
    for t in proj:
        meta = by_id.get(t["id"]) or {}
        path = meta.get("required_folder_path") or meta.get("path") or meta.get("folder_path")
        if not path:
            continue
        plans.append({"content_id": str(meta["content_id"]) if meta.get("content_id") else None, "path": path,
                      "track": t["track"], "track_id": f"dev_{t['id']}", "source": "dev",
                      "cues": [_cue(c, c.get("color")) for c in t["projected_cues"]]})
    return plans


def _read_json(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def plans_from_new_library(root: Path = NEW_LIBRARY) -> list[dict]:
    """READY ``memory_cue_projection.json`` files; the DB row is resolved by path."""
    plans = []
    for folder in sorted(Path(root).iterdir()):
        proj = folder / "memory_cue_projection.json"
        if not proj.is_file():
            continue
        data = json.loads(proj.read_text(encoding="utf-8"))
        if data.get("status") != "READY":
            continue
        summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
        plan = {"content_id": None, "path": summary["audio_path"], "track": Path(summary["audio_path"]).stem,
                "track_id": summary.get("track_id") or folder.name, "source": "new",
                "first_beat_ms": _first_beat_ms(_read_json(folder / "quadratures.json")),
                "cues": [{**_cue(c, c.get("color")), "source_djmd_cue_color": c.get("djmd_cue_color")}
                         for c in data["cues"]]}
        # 2026-10-28 (HARM migration): a new-library track's unified_phase, when present, is resolved against
        # the REAL Rekordbox grid (never this pipeline's own frozen beat-clock estimate) - same file shape and
        # same consumer (track_plan_v1._origin_delta()) as an old-library row's own unified_phase field.
        up_path = folder / "unified_phase.json"
        if up_path.is_file():
            plan["unified_phase"] = json.loads(up_path.read_text(encoding="utf-8"))
        plans.append(plan)
    return plans


def frame_from_ms(ms: int) -> int:
    return round(ms * 150 / 1000)


# ---------------------------------------------------------------- DB layer
AUDIO_SUFFIXES = {".wav", ".mp3", ".flac", ".m4a", ".aiff", ".aif", ".ogg"}


def sha256(path: Path) -> str:
    """The SHA-256 of a file. For an audio file: its identity (audio_identity_v1), which is that hash remembered while
    the file's size and date stay the same, and kept when only its tags change."""
    if Path(path).suffix.lower() in AUDIO_SUFFIXES:
        return aid.identity(path)
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def find_rekordbox_process(procs) -> tuple[int, str] | None:
    """First (pid, name) of a known Rekordbox process: rekordbox.exe, rekordboxAgent.exe and any other ``rekordbox*``."""
    for pid, name in procs:
        if os.path.splitext(name or "")[0].lower().startswith("rekordbox"):
            return int(pid), str(name)
    return None


def _running_processes():
    import psutil
    for proc in psutil.process_iter():
        try:
            yield proc.pid, proc.name()
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            continue


def rekordbox_pid() -> int:
    """PID of any running Rekordbox process (the app OR its background Agent), 0 if none.

    pyrekordbox's own check only matches the exact name 'rekordbox'; the Agent keeps the library
    database open on its own, so it must block writes too.
    """
    try:
        hit = find_rekordbox_process(_running_processes())
    except ImportError:  # psutil is a pyrekordbox dependency; fall back to its (narrower) check
        from pyrekordbox.db6.database import get_rekordbox_pid
        return get_rekordbox_pid()
    return hit[0] if hit else 0


def db_path_or_default(db_path: Path | str | None = None) -> Path:
    """The master.db to use. ``None`` means the module-level ``DB`` (the real Rekordbox master.db), looked up at CALL
    time rather than bound as a default argument at import time: pointing ``DB`` at a temp file (as the tests do)
    therefore redirects every open, hash and backup in run_dry_run()/run_write(), never the real database."""
    return Path(db_path) if db_path is not None else DB


def _db_modules():
    from pyrekordbox import Rekordbox6Database
    from pyrekordbox.db6 import tables

    def open_database(*args, **kwargs):
        perf.count("rekordbox_open")
        return Rekordbox6Database(*args, **kwargs)

    return open_database, tables, rekordbox_pid


def _find_track(session, tables, plan):
    q = session.query(tables.DjmdContent)
    if plan.get("content_id"):
        rows = q.filter_by(ID=str(plan["content_id"])).all()
    else:
        rows = q.filter_by(FolderPath=Path(plan["path"]).resolve(strict=False).as_posix()).all()
        if not rows:  # new tracks: match ignoring slash direction and letter case
            want = rd.normalize_path(plan["path"])
            rows = [t for t in q.all() if rd.normalize_path(t.FolderPath or "") == want]
    if len(rows) != 1:
        return None, f"TRACK_MATCH={len(rows)}"
    track = rows[0]
    if rd.normalize_path(track.FolderPath or "") != rd.normalize_path(plan["path"]):
        return None, "CONTENT_PATH_MISMATCH"
    return track, None


def load_grid(track):
    """Resolve the ANLZ through AnalysisDataPath; (grid, reason)."""
    if not track.AnalysisDataPath:
        return None, "NO_ANLZ: empty AnalysisDataPath"
    try:
        return parse_pqtz(analysis_data_file(SHARE_ROOT, track.AnalysisDataPath)), None
    except (OSError, ValueError) as exc:
        return None, f"NO_PQTZ: {exc}"


def _plain(v):
    return v.isoformat() if isinstance(v, datetime) else v


def snapshot_cue_hashes(session, tables) -> dict:
    """Per-ContentID (count, sha256) of ALL DjmdCue and ContentCue rows: used to prove the rest of the DB is untouched."""
    def rows(model):
        by = {}
        for o in session.query(model).all():
            by.setdefault(str(o.ContentID), []).append({k: _plain(v) for k, v in o.to_dict().items()})
        return {cid: {"n": len(r), "sha": hashlib.sha256(json.dumps(sorted(r, key=lambda x: json.dumps(x, sort_keys=True, default=str)),
                                                                   sort_keys=True, default=str).encode()).hexdigest()}
                for cid, r in by.items()}
    return {"cue": rows(tables.DjmdCue), "contentcue": rows(tables.ContentCue),
            "contents": session.query(tables.DjmdContent).count()}


# ------------------------------------------------------------------ runs
def _release_db(db) -> None:
    """Close the session AND dispose the engine so everything is on disk before hashing."""
    engine = getattr(db, "engine", None)
    db.close()
    if engine is not None:
        engine.dispose()
