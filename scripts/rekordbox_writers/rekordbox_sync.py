"""Single Rekordbox sync module: the ONLY writer of PHA Memory Cues to DB6.

Flow (see docs/REKORDBOX_SYNC_FLOW.md): the track must already be imported and
analyzed by Rekordbox (its PQTZ grid is the timing truth). Every cue is snapped
to that grid with ``snap_cues_to_pqtz`` -- always, no opt-out -- and InMsec /
InFrame are written from the PQTZ ms. A track is BLOCKED (nothing written for
it) if it has no PQTZ, a snap guard fails (distance >= half beat, two cues on one
beat), a state_bits is missing/invalid, or the 10-cue limit would be exceeded.
Downbeat rule (default): every cue ends on a beat_in_bar == 1 beat when all cues
of the track share the same beat shift vs the simple snap (constant phase). If the
shifts differ the track is PHASE_INCONSISTENT: its cues are NOT moved/written and it
goes to manual review. Large offset (> 50 ms) marks needs_manual_review, no block.

Neutral plan: {content_id, path, cues:[{start_seconds, state_bits, color_label}]}
Adapters per source are thin (``plans_from_old_library`` / ``plans_from_new_library``).
The colour is ALWAYS derived from state_bits (canonical map); a source label is
kept as ``source_color_label`` and its mismatch is informational only.

Default mode is dry-run (read-only). ``--write`` is required to touch master.db,
and Rekordbox must be closed. pyrekordbox is imported lazily so the pure logic
is testable without Rekordbox.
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
import warnings
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.rekordbox_memorycue_colors import MEMORY_CUE_COLOR_BY_LABEL, PRODUCT_STATE_COLOR_BY_BITS, state_color
from src.rekordbox_pqtz import analysis_data_file, parse_pqtz, snap_cues_to_downbeat, snap_cues_to_pqtz

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_decisions as rd  # noqa: E402
from review_flags import BLOCKER, compute_flags, evaluate_phrase_rule, summarize  # noqa: E402

DB = Path(os.environ.get("APPDATA", ".")) / "Pioneer" / "rekordbox" / "master.db"
SHARE_ROOT = DB.parent / "share"
OLD_LIBRARY = ROOT / "output" / "memory_cue_library_preparation_v1" / "full_frozen_hvr_v1" / "summary.json"
NEW_LIBRARY = ROOT / "data" / "new_library_analysis"
DEV_PROJECTION = ROOT / "output" / "memory_cue_projection_v1" / "summary.json"
DEV_WRITE_PLAN = ROOT / "output" / "mvp_end_to_end_dryrun_v1" / "rekordbox_write_plan.json"
PHA_RE = re.compile(r"^PHA [01]{3}$")
MAX_MEMORY_CUES = 10
MANUAL_REVIEW_OFFSET_MS = 50.0
_LABEL_BY_INT = {v: k for k, v in MEMORY_CUE_COLOR_BY_LABEL.items()}


# ---------------------------------------------------------------- adapters
def canonical_label(bits, scheme: str | None = None) -> str | None:
    """Canonical colour label of ``bits``: H/V/R table by default, the Melody V1 table for scheme "MVR"."""
    return _LABEL_BY_INT.get(state_color(bits, scheme))


def _scheme_of(cue: dict) -> dict:
    """{"state_scheme": ...} for a Melody V1 cue, {} otherwise (H/V/R cue dicts keep their exact shape)."""
    return {"state_scheme": cue["state_scheme"]} if cue.get("state_scheme") else {}


def _cue(c: dict, source_label) -> dict:
    return {"start_seconds": c["start_seconds"], "state_bits": c.get("state_bits"),
            "color_label": canonical_label(c.get("state_bits")), "source_color_label": source_label,
            "quadrature": c.get("quadrature")}


def _first_beat_ms(record: dict):
    """Where the ANALYZER puts its beat 1 (start of quadrature 1), in ms; None if unknown."""
    try:
        return float(record["quadratures"][0]["start_seconds"]) * 1000.0
    except (KeyError, IndexError, TypeError, ValueError):
        return None


# The plans_from_* readers below still bind their default paths at import time. Reviewed 2026-09-27 and accepted as
# low risk: they only read (no writes anywhere in them or their helpers). See docs/PATH_DEFAULTS_AUDIT_V1.md.
def plans_from_old_library(summary_path: Path = OLD_LIBRARY) -> list[dict]:
    """READY tracks of the frozen H/V/R library. Its ``color`` label is wrong and only kept as info."""
    rows = json.loads(Path(summary_path).read_text(encoding="utf-8"))["tracks"]
    return [{"content_id": str(r["content_id"]), "path": r["path"], "track": r["track"], "source": "old", "first_beat_ms": _first_beat_ms(r),
             "cues": [_cue(c, c.get("color")) for c in r["projected_cues"]]}
            for r in rows if not r["needs_manual_review"]]


def plans_from_old_library_all(summary_path: Path = OLD_LIBRARY) -> list[dict]:
    """Review view: ALL tracks of the old library, including the ones the frozen prep marked for manual review."""
    rows = json.loads(Path(summary_path).read_text(encoding="utf-8"))["tracks"]
    return [{"content_id": str(r["content_id"]), "path": r["path"], "track": r["track"], "source": "old", "first_beat_ms": _first_beat_ms(r),
             "cues": [_cue(c, c.get("color")) for c in r["projected_cues"]]} for r in rows]


def plans_from_dev_projection(summary_path: Path = DEV_PROJECTION, plan_path: Path = DEV_WRITE_PLAN) -> list[dict]:
    """The 5 dev tracks (Rezident, Lane 8, M.O.S., ...): cues from the projection, DB row from the MVP plan."""
    if not Path(summary_path).is_file() or not Path(plan_path).is_file():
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
        plans.append({"content_id": None, "path": summary["audio_path"], "track": Path(summary["audio_path"]).stem,
                      "track_id": summary.get("track_id") or folder.name, "source": "new",
                      "first_beat_ms": _first_beat_ms(_read_json(folder / "quadratures.json")),
                      "cues": [{**_cue(c, c.get("color")), "source_djmd_cue_color": c.get("djmd_cue_color")}
                               for c in data["cues"]]})
    return plans


# ------------------------------------------------------------- pure logic
def state_errors(cues: list[dict]) -> list[str]:
    """Blocking check: every cue needs a valid state_bits (colour is derived from it)."""
    return [f"invalid/missing state_bits {c.get('state_bits')!r}" for c in cues
            if state_color(c.get("state_bits"), c.get("state_scheme")) is None]


def source_color_mismatch(cue: dict) -> bool:
    """Informational: the source label / djmd colour disagrees with the canonical colour."""
    canon = state_color(cue.get("state_bits"), cue.get("state_scheme"))
    if canon is None:
        return False
    label = cue.get("source_color_label")
    num = cue.get("source_djmd_cue_color")
    return (label is not None and str(label).strip().upper() != _LABEL_BY_INT[canon]) or \
           (num is not None and int(num) != int(canon))


def onset_adjusted_plan(plan: dict, grid: list[dict] | None) -> dict:
    """``plan`` with its is_first_section cue (if any) moved from the raw analyzer position to a later grid beat
    at/after a strong onset (audio_probe.first_strong_onset_ms) - skips a faint noise/breath intro that the looser
    first_audible_ms rule still catches (that rule is untouched, used only as the phrase-rule phase anchor
    elsewhere). Never earlier than the onset, every other cue untouched.

    The new beat is NOT just the nearest one >= onset: ``snap_cues_to_downbeat`` requires every cue in the track to
    land on the SAME ``shift_beats`` (bar-phase) to reach beat_in_bar==1, so the candidate must keep the exact
    ``shift_beats`` the cue's OLD position already had (whatever that was) - otherwise this cue alone could demand a
    different shift than the rest of the track and turn a phase-consistent track into PHASE_INCONSISTENT. If no
    later beat shares that shift (rare - would need a non-constant bar length), this is a no-op.

    Returns ``plan`` unchanged if there's no first-section cue, no grid/path, no onset found, the onset is at/before
    the cue's current position, or the grid can't be snapped at all (fail closed - never guess)."""
    cues = plan.get("cues") or []
    path = plan.get("path")
    if not cues or not grid or not path:
        return plan
    idx = next((i for i, c in enumerate(cues) if c.get("is_first_section")), None)
    if idx is None:
        return plan
    import audio_probe
    onset_ms = audio_probe.first_strong_onset_ms(path)
    if onset_ms is None:
        return plan
    old_ms = float(cues[idx]["start_seconds"]) * 1000.0
    if onset_ms <= old_ms:
        return plan
    try:
        target_shift = snap_cues_to_downbeat([old_ms], grid)["cues"][0]["shift_beats"]
    except ValueError:
        return plan
    new_ms = None
    for b in sorted(grid, key=lambda b: b["time_ms"]):
        bt = float(b["time_ms"])
        if bt < onset_ms:
            continue
        try:
            shift = snap_cues_to_downbeat([bt], grid)["cues"][0]["shift_beats"]
        except ValueError:
            continue
        if shift == target_shift:
            new_ms = bt
            break
    if new_ms is None or new_ms <= old_ms:
        return plan
    new_cues = list(cues)
    new_cues[idx] = {**new_cues[idx], "start_seconds": new_ms / 1000.0}
    return {**plan, "cues": new_cues}


def decide_track(plan: dict, grid: list[dict] | None, n_manual_cues: int = 0, decision: dict | None = None, audible_ms: float | None = None,
                 force_manual: bool = False) -> dict:
    """Snap + guards for one track. ``status`` is OK or BLOCKED; never raises.

    ``decision`` (an approved/corrected, non-stale user decision) is applied BEFORE the snap: track phase,
    global shift, per-cue moves/deletions; a manual decision ALWAYS beats the automatic rules. Only REAL edits count
    as manual (``review_decisions.has_edits``): an approval without edits approves the automatic proposal, so it is
    treated exactly like no decision and the phrase rule still applies (``force_manual`` is for "what would phase k
    give?" tables). Without a manual decision, the
    phrase rule applies when the first audible sound (``audible_ms``) gives a clear anchor, else the constant-phase rule.
    """
    cues = plan["cues"]
    out = {"status": "OK", "reasons": [], "warnings": [], "cues": [], "needs_manual_review": False,
           "offset_median_ms": None, "source_color_mismatches": sum(source_color_mismatch(c) for c in cues),
           "phase_inconsistent": False, "constant_shift": None, "shifts": []}
    state_msgs = state_errors(cues)
    if state_msgs:
        out["reasons"].append("STATE_BITS_INVALID: " + "; ".join(sorted(set(state_msgs))))
    if not cues:
        out["status"], out["reasons"] = "SKIP_NO_CUES", out["reasons"] or ["no cues in plan"]
        return out
    if decision is not None and not state_msgs and (force_manual or rd.has_edits(decision)):
        return _decide_with_decision(plan, grid, decision, n_manual_cues, out)
    if audible_ms is not None and not state_msgs and len(cues) + n_manual_cues <= MAX_MEMORY_CUES:
        phrase = evaluate_phrase_rule([float(c["start_seconds"]) * 1000.0 for c in cues], grid, audible_ms)
        if phrase["status"] == "ALIGNED":
            return _decide_with_phrase(plan, phrase, out)
    if len(cues) + n_manual_cues > MAX_MEMORY_CUES:
        out["reasons"].append(f"CUE_LIMIT: {len(cues)} PHA + {n_manual_cues} manual > {MAX_MEMORY_CUES}")
    res = None
    try:
        res = snap_cues_to_downbeat([float(c["start_seconds"]) * 1000.0 for c in cues], grid or [])
    except ValueError as exc:
        out["reasons"].append(f"SNAP_GUARD: {exc}")
    snapped = res["cues"] if res else []
    out.update({"phase_inconsistent": False, "constant_shift": None, "shifts": []})
    if res:
        out["shifts"], out["constant_shift"] = res["shifts"], res["constant_shift"]
        out["phase_inconsistent"] = not res["phase_consistent"]
        # beat_in_bar warnings only matter when the cues are NOT going to be moved to downbeats
        out["warnings"] += [w for w in res["warnings"] if not (res["phase_consistent"] and "beat_in_bar" in w)]
        if out["phase_inconsistent"]:
            out["warnings"].append(f"phase_inconsistent: beat shifts {sorted(set(res['shifts']))}")
        out["offset_median_ms"] = statistics.median(r["offset_ms"] for r in snapped)
        out["needs_manual_review"] = abs(out["offset_median_ms"]) > MANUAL_REVIEW_OFFSET_MS or out["phase_inconsistent"]
    for i, cue in enumerate(cues):
        s = snapped[i] if snapped else {}
        canon = state_color(cue.get("state_bits"), cue.get("state_scheme"))
        moved = bool(res) and res["phase_consistent"]
        out["cues"].append({
            **_scheme_of(cue), "state_bits": cue.get("state_bits"), "color_label": canonical_label(cue.get("state_bits"), cue.get("state_scheme")),
            "color": None if canon is None else int(canon), "comment": f"PHA {cue.get('state_bits')}",
            "source_color_label": cue.get("source_color_label"), "source_color_mismatch": source_color_mismatch(cue),
            "analyzer_ms": float(cue["start_seconds"]) * 1000.0,
            "pqtz_ms": (s.get("pqtz_ms") if moved else s.get("simple_ms")), "simple_ms": s.get("simple_ms"),
            "shift_beats": s.get("shift_beats"), "offset_ms": s.get("offset_ms"),
            "beat_in_bar": (1 if moved else s.get("beat_in_bar_simple")), "moved_to_downbeat": moved,
            "source_index": i, "quadrature": cue.get("quadrature")})
    if out["reasons"]:
        out["status"] = "BLOCKED"
    elif out["phase_inconsistent"]:
        out["status"] = "PHASE_INCONSISTENT"
    return out


def _decide_with_phrase(plan: dict, phrase: dict, out: dict) -> dict:
    """Automatic phrase alignment (high confidence): same cues, same colours, only the pulse shift changes."""
    cues = plan["cues"]
    out["phrase"] = phrase
    out["phrase_aligned"] = True
    out["offset_median_ms"] = statistics.median(c["offset_ms"] for c in phrase["cues"])
    out["constant_shift"], out["shifts"] = phrase["shift_beats"], [phrase["shift_beats"]] * len(cues)
    for c in phrase["cues"]:
        cue = cues[c["index"]]
        canon = state_color(cue.get("state_bits"), cue.get("state_scheme"))
        out["cues"].append({
            **_scheme_of(cue), "state_bits": cue.get("state_bits"), "color_label": canonical_label(cue.get("state_bits"), cue.get("state_scheme")),
            "color": None if canon is None else int(canon), "comment": f"PHA {cue.get('state_bits')}",
            "source_color_label": cue.get("source_color_label"), "source_color_mismatch": source_color_mismatch(cue),
            "analyzer_ms": float(cue["start_seconds"]) * 1000.0, "pqtz_ms": c["pqtz_ms"], "simple_ms": c["simple_ms"],
            "shift_beats": c["shift_beats"], "offset_ms": c["offset_ms"], "beat_in_bar": 1, "moved_to_downbeat": True,
            "source_index": c["index"], "phrase_aligned": True, "quadrature": cue.get("quadrature")})
    if out["reasons"]:
        out["status"] = "BLOCKED"
    return out


def _decide_with_decision(plan: dict, grid: list[dict] | None, decision: dict, n_manual: int, out: dict) -> dict:
    """User decision wins: bar starts = beats with beat_in_bar == 1 + phase; each cue goes to the nearest one.

    A "pin" override (absolute grid position, e.g. from manually marking the true accent beat while listening in
    "Vocales") is placed exactly at that grid beat instead - phase_offset_beats/global_shift never move a pinned
    cue, unlike "move" (bar-relative to whichever downbeat the current phase resolves)."""
    cues, ov = plan["cues"], decision.get("cue_overrides") or {}
    keep = [i for i in range(len(cues)) if (ov.get(str(i)) or {}).get("action") != "delete"]
    if not keep:
        out["status"], out["reasons"] = "SKIP_NO_CUES", ["Quitaste todos los cues."]
        return out
    if len(keep) + n_manual > MAX_MEMORY_CUES:
        out["reasons"].append(f"CUE_LIMIT: {len(keep)} PHA + {n_manual} manual > {MAX_MEMORY_CUES}")
    pinned = [i for i in keep if (ov.get(str(i)) or {}).get("action") == "pin"]
    phased = [i for i in keep if i not in pinned]
    phase = int(decision.get("phase_offset_beats", 0))
    gs = decision.get("global_shift") or {}
    rows = []  # (source_index, offset_ms, simple_ms, final_time_ms, beat_in_bar, shift_beats, is_pinned)
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            simple = snap_cues_to_pqtz([float(cues[i]["start_seconds"]) * 1000.0 for i in phased], grid or [])
        out["warnings"] += [str(w.message) for w in caught if "beat_in_bar" not in str(w.message)]
        beats = sorted(({"beat_in_bar": int(r["beat_in_bar"]), "time_ms": int(r["time_ms"])} for r in grid), key=lambda r: r["time_ms"])
        pos_by_time = {b["time_ms"]: q for q, b in enumerate(beats)}
        downs = [q for q, b in enumerate(beats) if (b["beat_in_bar"] - 1) % 4 == phase]
        if phased and not downs:
            raise ValueError("la grilla no tiene inicios de compás con esa fase")
        dtimes = [beats[q]["time_ms"] for q in downs]
        for i, sn in zip(phased, simple):
            p0 = pos_by_time[sn["pqtz_ms"]]
            p = p0 + int(gs.get("beats", 0))
            if not 0 <= p < len(beats):
                raise ValueError("el corrimiento saca un cue fuera de la grilla")
            t = beats[p]["time_ms"]
            j = bisect.bisect_left(dtimes, t)
            k = min((c for c in (j - 1, j) if 0 <= c < len(downs)), key=lambda c: (abs(dtimes[c] - t), c))
            k += int(gs.get("bars", 0)) + (int(ov[str(i)].get("bars", 0)) if (ov.get(str(i)) or {}).get("action") == "move" else 0)
            if not 0 <= k < len(downs):
                raise ValueError("el corrimiento saca un cue fuera de la grilla")
            tp = downs[k]
            b = beats[tp]
            rows.append((i, sn["offset_ms"], sn["pqtz_ms"], b["time_ms"], b["beat_in_bar"], tp - p0, False))
        if pinned:
            with warnings.catch_warnings(record=True) as caught_pin:
                warnings.simplefilter("always")
                pin_snap = snap_cues_to_pqtz([float(ov[str(i)]["ms"]) for i in pinned], grid or [])
            out["warnings"] += [str(w.message) for w in caught_pin if "beat_in_bar" not in str(w.message)]
            for i, sn in zip(pinned, pin_snap):
                rows.append((i, sn["offset_ms"], sn["pqtz_ms"], sn["pqtz_ms"], sn["beat_in_bar"], None, True))
        if len({r[3] for r in rows}) != len(rows):
            raise ValueError("dos cues caen en el mismo compás")
    except ValueError as exc:
        out["reasons"].append(f"SNAP_GUARD: {exc}")
        rows = []
    if rows:
        out["offset_median_ms"] = statistics.median(r[1] for r in rows)
    for i, offset_ms, simple_ms, pqtz_ms, beat_in_bar, shift_beats, is_pinned in rows:
        cue = cues[i]
        canon = state_color(cue.get("state_bits"), cue.get("state_scheme"))
        out["cues"].append({
            **_scheme_of(cue), "state_bits": cue.get("state_bits"), "color_label": canonical_label(cue.get("state_bits"), cue.get("state_scheme")),
            "color": None if canon is None else int(canon), "comment": f"PHA {cue.get('state_bits')}",
            "source_color_label": cue.get("source_color_label"), "source_color_mismatch": source_color_mismatch(cue),
            "analyzer_ms": float(cue["start_seconds"]) * 1000.0, "pqtz_ms": pqtz_ms, "simple_ms": simple_ms,
            "shift_beats": shift_beats, "offset_ms": offset_ms, "beat_in_bar": beat_in_bar,
            "moved_to_downbeat": not is_pinned, "pinned": is_pinned, "source_index": i, "quadrature": cue.get("quadrature")})
    out["decision_applied"] = True
    if out["reasons"]:
        out["status"] = "BLOCKED"
    return out


def frame_from_ms(ms: int) -> int:
    return round(ms * 150 / 1000)


# ---------------------------------------------------------------- DB layer
def sha256(path: Path) -> str:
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
    return Rekordbox6Database, tables, rekordbox_pid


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


def _find_decision(plan: dict, content_id, directory):
    for key in (str(content_id) if content_id else None, f"pha_{plan['track_id']}" if plan.get("track_id") else None,
                str(plan["content_id"]) if plan.get("content_id") else None):
        if key:
            dec = rd.load_decision(key, directory)
            if dec:
                return key, dec
    return (str(content_id) if content_id else rd.decision_key(plan)), None


def state_hash(fp, decision, d) -> str:
    """Identity of exactly what would be written: fingerprint + decision + resulting cues."""
    cues = sorted((c["pqtz_ms"], c["beat_in_bar"], c["color"], c["comment"]) for c in d["cues"] if c["pqtz_ms"] is not None)
    dec = None if decision is None else {k: decision.get(k) for k in ("status", "phase_offset_beats", "global_shift", "cue_overrides")}
    return hashlib.sha256(json.dumps({"fp": fp, "decision": dec, "cues": cues}, sort_keys=True).encode()).hexdigest()


def drop_vocal_changed_if_approved(flags: list[dict], decision: dict | None, fp) -> list[dict]:
    """VOCAL_ANSWER_CHANGED means a vocal answer moved this track's cues away from the plain automatic proposal -
    but if a current, non-stale approval already covers exactly this cue set (a plain "Sí, está bien", or
    review_api.py's automatic carry-forward when the answer changes a track that was already approved), there is
    nothing left to review for it. Only drops the one code; every other flag (including a stale/missing approval
    on a track that DOES still need review) is untouched."""
    if not rd.usable(decision, fp):
        return flags
    return [f for f in flags if f["code"] not in ("VOCAL_ANSWER_CHANGED", "QUESTION_ANSWER_CHANGED")]


def eligibility(flags: list[dict], decision: dict | None, fp, d: dict) -> tuple[bool, str]:
    """Write policy: never with a blocker; always needs a current (non-stale) approval; guards must pass."""
    blockers = [f for f in flags if f["severity"] == BLOCKER]
    if blockers:
        return False, blockers[0]["reason_es"]
    if d["status"] != "OK":
        return False, "No se puede escribir: " + "; ".join(d["reasons"] or [d["status"]])
    if decision is None or decision.get("status") == "pending":
        return False, "Falta tu aprobación." if not flags else "Este track tiene dudas: revisalo y aprobalo antes de escribir."
    if rd.is_stale(decision, fp):
        return False, "Tu decisión quedó vieja porque cambió el análisis o la grilla de Rekordbox: revisala y aprobala de nuevo."
    return True, ""


def inspect_track(session, tables, plan, decisions_dir=None, probe=True, decision_override=None):
    """Read-only: flags + decision + proposed/decided cues + current DB cues for one plan."""
    decisions_dir = decisions_dir or rd.DECISIONS_DIR
    track, err = _find_track(session, tables, plan)
    if err:
        flags = compute_flags(plan, None, in_rekordbox=False)
        key, dec = _find_decision(plan, None, decisions_dir)
        return {"status": "BLOCKED", "reasons": [err], "warnings": [], "cues": [], "db_cues": [], "track": None,
                "needs_manual_review": False, "offset_median_ms": None, "source_color_mismatches": 0,
                "phase_inconsistent": False, "constant_shift": None, "shifts": [], "key": key, "flags": flags,
                "summary": summarize(flags), "decision": dec, "stale": rd.is_stale(dec, None), "fingerprint": None,
                "eligible": False, "eligibility_reason": flags[0]["reason_es"] if flags else err, "state_hash": None,
                "in_rekordbox": False, "has_grid": False, "grid": None}
    allc = session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all()
    memory = [c for c in allc if int(c.Kind) == 0]
    manual = [c for c in memory if not c.Comment or not PHA_RE.fullmatch(c.Comment)]
    grid, gerr = load_grid(track)
    if probe:
        plan = onset_adjusted_plan(plan, grid)
    key, dec = _find_decision(plan, track.ID, decisions_dir)
    fp = rd.fingerprint(plan, grid)
    if decision_override is not None:  # unsaved draft from the UI: evaluate as if it were saved now
        dec = {**(dec or rd.empty_decision(key, plan, fp)), **decision_override, "fingerprint": fp}
    audible = None
    if probe and grid and plan.get("cues"):
        import audio_probe
        audible = audio_probe.first_audible_ms(plan["path"])
    flags = drop_vocal_changed_if_approved(compute_flags(plan, grid, in_rekordbox=True, first_audible_ms=audible), dec, fp)
    eff = dec if rd.usable(dec, fp) else None
    # Memory cues without a "PHA xxx" comment are leftovers the write REPLACES (user decision 2026-09-29), so the
    # 10-cue limit counts only the PHA cues that will be written.
    d = decide_track(plan, grid, 0, decision=eff, audible_ms=audible)
    phrase_info = evaluate_phrase_rule([float(c["start_seconds"]) * 1000.0 for c in plan["cues"]], grid, audible) if grid else None
    if gerr:
        d["status"] = "BLOCKED" if d["status"] != "SKIP_NO_CUES" else d["status"]
        d["reasons"] = [gerr] + [r for r in d["reasons"] if not r.startswith("SNAP_GUARD")]
    if len(session.query(tables.ContentCue).filter_by(ContentID=track.ID).all()) > 1:
        d["status"] = "BLOCKED"; d["reasons"].append("CONTENTCUE_ROWS>1")
    d["db_cues"] = [{"ms": int(c.InMsec), "color": int(c.Color), "comment": c.Comment}
                    for c in memory if c.Comment and PHA_RE.fullmatch(c.Comment)]
    d["manual_db_cues"] = [{"ms": int(c.InMsec), "color": int(c.Color), "comment": c.Comment} for c in manual]
    d["track"], d["content_id"], d["track_name"] = track, str(track.ID), plan.get("track")
    ok, why = eligibility(flags, dec, fp, d)
    d.update({"key": key, "flags": flags, "summary": summarize(flags), "decision": dec, "stale": rd.is_stale(dec, fp),
              "fingerprint": fp, "eligible": ok, "eligibility_reason": why, "state_hash": state_hash(fp, eff, d),
              "in_rekordbox": True, "has_grid": bool(grid), "grid": grid, "first_audible_ms": audible, "phrase": phrase_info,
              "manual_cues": len(manual)})
    return d


def _plain(v):
    return v.isoformat() if isinstance(v, datetime) else v


def _cue_snapshot(c):
    return {k: _plain(getattr(c, k)) for k in ("ID", "UUID", "ContentID", "ContentUUID", "InMsec", "InFrame",
                                              "Kind", "Color", "ColorTableIndex", "Comment")}


def _cache_item(c, now):
    return {"ID": c.ID, "ContentID": c.ContentID, "ContentUUID": c.ContentUUID, "InMsec": c.InMsec,
            "InFrame": c.InFrame, "InMpegFrame": 0, "InMpegAbs": 0, "OutMsec": -1, "OutFrame": 0,
            "OutMpegFrame": 0, "OutMpegAbs": 0, "Kind": 0, "Color": c.Color, "Comment": c.Comment,
            "UUID": c.UUID, "created_at": now.isoformat(), "updated_at": now.isoformat()}


def _write_track(db, tables, d):
    """Replace ALL memory cues of the track with the PHA ones: memory cues PHA does not recognise (no 'PHA xxx'
    comment) are leftovers of old tests and are deleted too (user decision 2026-09-29), after being recorded in
    ``replaced_before`` and in the report of write_replaced_report(). Hot cues are kept."""
    track = d["track"]
    allc = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all()
    memory = [c for c in allc if int(c.Kind) == 0]
    hot = [c for c in allc if int(c.Kind) != 0]
    manual = [c for c in memory if not c.Comment or not PHA_RE.fullmatch(c.Comment)]
    caches = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).all()
    audit = {"content_id": str(track.ID), "hot_before": [_cue_snapshot(c) for c in hot],
             "replaced_before": [_cue_snapshot(c) for c in manual], "expected": d["cues"], "unchanged": False}
    have = sorted((int(c.InMsec), int(c.InFrame), int(c.Color), c.Comment) for c in memory)
    want = sorted((int(x["pqtz_ms"]), frame_from_ms(int(x["pqtz_ms"])), x["color"], x["comment"]) for x in d["cues"])
    if have == want and caches and int(caches[0].rb_cue_count) == len(memory) and \
            len(json.loads(caches[0].Cues or "[]")) == len(memory):
        audit["unchanged"] = True
        return audit
    now = datetime.now(timezone.utc)
    cache = caches[0] if caches else tables.ContentCue(ID=track.UUID, ContentID=track.ID, Cues="[]",
                                                       rb_cue_count=0, UUID=str(uuid4()))
    if not caches:
        db.session.add(cache)
    for c in memory:
        db.delete(c)
    new = []
    for x in d["cues"]:
        ms = int(x["pqtz_ms"])
        c = tables.DjmdCue(ID=str(db.generate_unused_id(tables.DjmdCue, is_28_bit=False)), UUID=str(uuid4()),
                           ContentID=track.ID, ContentUUID=track.UUID, InMsec=ms, InFrame=frame_from_ms(ms),
                           InMpegFrame=0, InMpegAbs=0, OutMsec=-1, OutFrame=0, OutMpegFrame=0, OutMpegAbs=0,
                           Kind=0, Color=x["color"], ColorTableIndex=None, ActiveLoop=None, Comment=x["comment"])
        db.session.add(c)
        new.append(c)
    cache.Cues = json.dumps([_cache_item(c, now) for c in new], separators=(",", ":"), ensure_ascii=False)
    cache.rb_cue_count = len(new)
    return audit


def write_replaced_report(out_dir: Path, decisions: list[dict]) -> Path | None:
    """BEFORE overwriting: record every memory cue PHA does not recognise that this write will delete (track, how
    many, position and colour), so a surprise can always be checked later. Nothing to record -> no file."""
    tracks = [{"track": d.get("track_name"), "content_id": d.get("content_id"), "count": len(d["manual_db_cues"]),
               "cues": [{"ms": c["ms"], "time": f"{c['ms'] // 60000}:{c['ms'] // 1000 % 60:02d}.{c['ms'] % 1000:03d}",
                         "color": c["color"], "color_label": _LABEL_BY_INT.get(c["color"]), "comment": c["comment"]}
                        for c in sorted(d["manual_db_cues"], key=lambda c: c["ms"])]}
              for d in decisions if d.get("manual_db_cues")]
    if not tracks:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "replaced_memory_cues.json"
    path.write_text(json.dumps({"written_at": datetime.now().isoformat(timespec="seconds"),
                                "note": "Memory cues sin comentario 'PHA xxx' que esta escritura reemplazó (estado ANTES de escribir).",
                                "tracks": tracks}, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def _readback(db, tables, audit):
    """Fresh-session verification; every PHA cue must sit exactly on a PQTZ beat (delta == 0) with the decided beat_in_bar (1 + phase)."""
    results = []
    for a in audit:
        t = db.session.query(tables.DjmdContent).filter_by(ID=a["content_id"]).one()
        grid, _ = load_grid(t)
        beat_ms = {int(b["time_ms"]) for b in grid or []}
        bib_by_ms = {int(b["time_ms"]): int(b["beat_in_bar"]) for b in grid or []}
        allc = db.session.query(tables.DjmdCue).filter_by(ContentID=t.ID).all()
        memory = [c for c in allc if int(c.Kind) == 0]
        pha = sorted([c for c in memory if c.Comment and PHA_RE.fullmatch(c.Comment)], key=lambda c: int(c.InMsec))
        exp = sorted(a["expected"], key=lambda x: x["pqtz_ms"])
        exact = len(pha) == len(exp) and all(
            int(c.InMsec) - x["pqtz_ms"] == 0 and int(c.InMsec) in beat_ms and int(c.InFrame) == frame_from_ms(x["pqtz_ms"])
            and int(c.Color) == x["color"] and c.Comment == x["comment"] and bib_by_ms.get(int(c.InMsec)) == x["beat_in_bar"]
            for c, x in zip(pha, exp))
        hot_same = [_cue_snapshot(c) for c in allc if int(c.Kind) != 0] == a["hot_before"]
        foreign_gone = not [c for c in memory if c not in pha]
        cache = db.session.query(tables.ContentCue).filter_by(ContentID=t.ID).one()
        cache_ok = len(json.loads(cache.Cues or "[]")) == len(memory) and int(cache.rb_cue_count) == len(memory)
        results.append({"content_id": a["content_id"], "delta_zero_vs_pqtz": exact, "hot_cues_unchanged": hot_same,
                        "foreign_memory_cues_removed": foreign_gone, "contentcue_consistent": cache_ok,
                        "ok": exact and hot_same and foreign_gone and cache_ok})
    return results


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
def run_dry_run(plans: list[dict], out_dir: Path, db_path: Path | None = None) -> dict:
    """Read-only over all plans; writes cues CSV + per-track summary CSV/JSON."""
    db_path = db_path_or_default(db_path)
    Rekordbox6Database, tables, get_rekordbox_pid = _db_modules()
    if get_rekordbox_pid():
        raise RuntimeError("BLOCKED_REKORDBOX_OPEN")
    before = sha256(db_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    cue_rows, track_rows = [], []
    db_color_counts = {}
    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    try:
        db.session.autoflush = False
        for plan in plans:
            d = inspect_track(db.session, tables, plan)
            db_cues = list(d["db_cues"])
            for c in db_cues:
                key = (c["color"], c["comment"][4:])
                db_color_counts[key] = db_color_counts.get(key, 0) + 1
            deltas = []
            for i, x in enumerate(d["cues"]):
                match = min((c for c in db_cues if c["comment"] == x["comment"]),
                            key=lambda c: abs(c["ms"] - x["analyzer_ms"]), default=None)
                if match:
                    db_cues.remove(match)
                ms_db = match["ms"] if match else None
                # phase-inconsistent tracks are left as they are in the DB
                ms_new = ms_db if d["status"] == "PHASE_INCONSISTENT" else x["pqtz_ms"]
                delta = None if ms_new is None or ms_db is None else ms_db - ms_new
                if delta is not None:
                    deltas.append(delta)
                cue_rows.append({"track": plan.get("track"), "content_id": d.get("content_id", plan.get("content_id")),
                                 "cue": x["comment"], "ms_actual_en_DB": ms_db, "ms_nuevo": ms_new,
                                 "delta_ms": delta, "corrimiento_beats": x["shift_beats"],
                                 "beat_in_bar_final": x["beat_in_bar"], "changed": ms_db != ms_new,
                                 "phase_inconsistent": d["status"] == "PHASE_INCONSISTENT",
                                 "color_canonical": x["color_label"],
                                 "source_color_label": x["source_color_label"], "source_color_mismatch": x["source_color_mismatch"],
                                 "db_color": match["color"] if match else None,
                                 "db_color_canonical": None if not match or x["color"] is None else match["color"] == x["color"]})
            track_rows.append({"track": plan.get("track"), "content_id": d.get("content_id", plan.get("content_id")),
                               "cues": len(d["cues"]), "status": d["status"],
                               "cues_changed": sum(r["changed"] for r in cue_rows[len(cue_rows) - len(d["cues"]):]) if d["cues"] else 0,
                               "phase_inconsistent": d["status"] == "PHASE_INCONSISTENT",
                               "constant_shift": d["constant_shift"], "shifts": " ".join(map(str, d["shifts"])),
                               "delta_median_ms": statistics.median(deltas) if deltas else None,
                               "delta_max_abs_ms": max((abs(v) for v in deltas), default=None),
                               "offset_median_ms": d["offset_median_ms"], "needs_manual_review": d["needs_manual_review"],
                               "source_color_mismatches": d["source_color_mismatches"],
                               "warnings": " | ".join(d["warnings"]), "reasons": " | ".join(d["reasons"])})
    finally:
        _release_db(db)
    after = sha256(db_path)
    for name, rows in (("dry_run_cues.csv", cue_rows), ("dry_run_tracks.csv", track_rows)):
        if rows:
            with (out_dir / name).open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
    color_table = []
    for (color, bits), n in sorted(db_color_counts.items(), key=lambda kv: (-kv[1], str(kv[0]))):
        canon = canonical_label(bits)
        color_table.append({"db_color": color, "db_color_label": _LABEL_BY_INT.get(color), "state_bits": bits,
                            "canonical_label_for_bits": canon, "canonical": _LABEL_BY_INT.get(color) == canon, "cues": n})
    if color_table:
        with (out_dir / "dry_run_db_color_table.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(color_table[0]))
            w.writeheader()
            w.writerows(color_table)
    pink = sum(r["cues"] for r in color_table if r["db_color_label"] == "PINK")
    summary = {"mode": "dry-run", "tracks": len(track_rows), "cues": len(cue_rows),
               "by_status": {s: sum(r["status"] == s for r in track_rows) for s in {r["status"] for r in track_rows}},
               "db_sha256_before": before, "db_sha256_after": after, "db_unchanged": before == after,
               "needs_manual_review_tracks": sum(bool(r["needs_manual_review"]) for r in track_rows),
               "tracks_with_changes": sum(r["cues_changed"] > 0 and not r["phase_inconsistent"] for r in track_rows),
               "phase_inconsistent_tracks": sum(bool(r["phase_inconsistent"]) for r in track_rows),
               "shift_distribution_cues": {str(k): sum(r["corrimiento_beats"] == k for r in cue_rows)
                                           for k in sorted({r["corrimiento_beats"] for r in cue_rows if r["corrimiento_beats"] is not None})},
               "cue_rows_source_label_mismatch_info": sum(bool(r["source_color_mismatch"]) for r in cue_rows),
               "cue_rows_non_canonical_db_color": sum(r["db_color_canonical"] is False for r in cue_rows),
               "db_pink_cues": pink,
               "db_pink_cues_state_101": sum(r["cues"] for r in color_table if r["db_color_label"] == "PINK" and r["state_bits"] == "101"),
               "db_pink_by_state": {r["state_bits"]: r["cues"] for r in color_table if r["db_color_label"] == "PINK"}}
    (out_dir / "dry_run_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


class PersistenceUnconfirmed(RuntimeError):
    """The transaction committed but it could not be confirmed that the change reached master.db on disk."""

    def __init__(self, message: str, payload: dict):
        super().__init__(message)
        self.payload = payload


def _verify_child(payload_path: str) -> dict:
    """Runs in a NEW process with a NEW connection: do the committed cues really read back from master.db?"""
    payload = json.loads(Path(payload_path).read_text(encoding="utf-8"))
    Rekordbox6Database, tables, _pid = _db_modules()
    path = Path(payload["db_path"])
    db = Rekordbox6Database(path=path, db_dir=path.parent)
    mismatches = []
    try:
        db.session.autoflush = False
        for item in payload["items"]:
            trk = db.session.query(tables.DjmdContent).filter_by(ID=item["content_id"]).one()
            grid, _ = load_grid(trk)
            bib = {int(b["time_ms"]): int(b["beat_in_bar"]) for b in grid or []}
            cues = db.session.query(tables.DjmdCue).filter_by(ContentID=trk.ID).all()
            have = sorted((int(c.InMsec), int(c.Color), c.Comment) for c in cues if int(c.Kind) == 0 and PHA_RE.fullmatch(c.Comment or ""))
            want = sorted((x["pqtz_ms"], x["color"], x["comment"]) for x in item["expected"])
            wrong_bar = [x["pqtz_ms"] for x in item["expected"] if bib.get(x["pqtz_ms"]) != x["beat_in_bar"]]
            cache = db.session.query(tables.ContentCue).filter_by(ContentID=trk.ID).all()
            memory = [c for c in cues if int(c.Kind) == 0]
            foreign = sum(not PHA_RE.fullmatch(c.Comment or "") for c in memory)
            cache_ok = len(cache) == 1 and len(json.loads(cache[0].Cues or "[]")) == len(memory) and int(cache[0].rb_cue_count) == len(memory)
            if have != want or wrong_bar or not cache_ok or foreign:
                mismatches.append({"content_id": item["content_id"], "cues_match": have == want, "wrong_bar": wrong_bar[:5], "cache_ok": cache_ok,
                                   "foreign_memory_cues_left": foreign})
    finally:
        _release_db(db)
    return {"ok": not mismatches, "tracks_checked": len(payload["items"]), "mismatches": mismatches}


def _verify_in_new_process(db_path: Path, audit: list[dict]) -> dict:
    items = [{"content_id": a["content_id"], "expected": [{"pqtz_ms": int(x["pqtz_ms"]), "color": x["color"], "comment": x["comment"],
                                                           "beat_in_bar": x["beat_in_bar"]} for x in a["expected"]]} for a in audit]
    with tempfile.TemporaryDirectory() as tmp:
        payload_path = Path(tmp) / "verify_payload.json"
        payload_path.write_text(json.dumps({"db_path": str(db_path), "items": items}), encoding="utf-8")
        try:
            proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--verify-persisted", str(payload_path)],
                                  capture_output=True, text=True, encoding="utf-8", timeout=300, cwd=str(ROOT))
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"ok": False, "tracks_checked": 0, "mismatches": [], "error": f"verifier could not run: {exc}"}
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("{")]
    try:
        return json.loads(lines[-1])
    except (IndexError, ValueError):
        return {"ok": False, "tracks_checked": 0, "mismatches": [], "error": f"verifier gave no result (rc={proc.returncode}): {proc.stderr[-200:]}"}


def confirm_persisted(db_path: Path, audit: list[dict], sha_before: str, checkpoint: list | None) -> dict:
    """After commit + full close: a NEW process must read the cues back, the WAL must be consolidated, and if any track
    was rewritten the master.db FILE must have changed (an unchanged file means the commit is not on disk)."""
    rewritten = sum(not a["unchanged"] for a in audit)
    child = _verify_in_new_process(db_path, audit)
    wal = Path(str(db_path) + "-wal")
    wal_bytes = wal.stat().st_size if wal.exists() else 0
    sha_after = sha256(db_path)  # taken after every connection (ours and the verifier's) is closed
    file_changed = sha_after != sha_before
    checkpoint_ok = checkpoint is not None and int(checkpoint[0]) == 0
    ok = bool(child.get("ok")) and wal_bytes == 0 and checkpoint_ok and (file_changed or rewritten == 0)
    return {"ok": ok, "rewritten": rewritten, "file_changed": file_changed, "db_sha256_after": sha_after, "wal_bytes": wal_bytes,
            "checkpoint_truncate": checkpoint, "new_process_readback_ok": bool(child.get("ok")), "tracks_checked": child.get("tracks_checked", 0),
            "mismatches": child.get("mismatches", []), "error": child.get("error")}


class BatchBlocked(RuntimeError):
    """A batch is all-or-nothing: at least one track is not writable, so nothing is written."""

    def __init__(self, message: str, blocked: list[dict]):
        super().__init__(message)
        self.blocked = blocked


def _release_db(db) -> None:
    """Close the session AND dispose the engine so everything is on disk before hashing."""
    engine = getattr(db, "engine", None)
    db.close()
    if engine is not None:
        engine.dispose()


def run_write(plans: list[dict], out_dir: Path, db_path: Path | None = None, expected_hashes: dict | None = None) -> dict:
    """All-or-nothing: any blocked track or failed pre-commit verification -> rollback, nothing written."""
    db_path = db_path_or_default(db_path)
    Rekordbox6Database, tables, get_rekordbox_pid = _db_modules()
    if get_rekordbox_pid():
        raise RuntimeError("BLOCKED_REKORDBOX_OPEN")
    sha_before = sha256(db_path)
    backup = db_path.with_name(f"master.db.pha_sync_batch_{datetime.now():%Y%m%d_%H%M%S}.bak") \
        if len(plans) > 1 else db_path.with_name(f"master.db.pha_sync_{datetime.now():%Y%m%d_%H%M%S}.bak")
    audit, blocked, skipped, phase_skipped = [], [], [], []
    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    try:
        decisions = []
        for plan in plans:
            d = inspect_track(db.session, tables, plan, probe=True)
            if not d["eligible"]:
                blocked.append({"track": plan.get("track"), "content_id": plan.get("content_id"), "key": d["key"],
                                "status": d["status"], "reasons": [d["eligibility_reason"]]})
            elif expected_hashes is not None and expected_hashes.get(d["key"]) != d["state_hash"]:
                blocked.append({"track": plan.get("track"), "content_id": plan.get("content_id"), "key": d["key"],
                                "status": "PREVIEW_STALE",
                                "reasons": ["La vista previa no corresponde al estado actual: volvé a abrirla antes de escribir."]})
            else:
                decisions.append(d)
        if blocked:
            raise BatchBlocked("ABORT_ALL_OR_NOTHING_BLOCKED_TRACKS: " + json.dumps(blocked, ensure_ascii=False)[:2000], blocked)
        # Every guard passed (read-only so far): only now make the verified backup, then write.
        out_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(db_path, backup)
        if sha256(backup) != sha_before:
            raise RuntimeError("BACKUP_HASH_MISMATCH")
        write_replaced_report(out_dir, decisions)
        for d in decisions:
            audit.append(_write_track(db, tables, d))
        db.session.flush()
        pre = _readback(db, tables, audit)  # in-transaction check, before commit
        bad = [r["content_id"] for r in pre if not r["ok"]]
        if bad:
            raise RuntimeError(f"ABORT_PRE_COMMIT_READBACK_FAILED: {bad[:10]}")
        if get_rekordbox_pid():
            raise RuntimeError("BLOCKED_REKORDBOX_OPEN_BEFORE_COMMIT")
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        _release_db(db)
    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    try:
        results = _readback(db, tables, audit)
        sql = __import__("sqlalchemy").text
        integrity = db.session.execute(sql("PRAGMA integrity_check")).scalar()
        # The DB is in WAL mode: force the committed pages into master.db itself before closing.
        row = db.session.execute(sql("PRAGMA wal_checkpoint(TRUNCATE)")).fetchone()
        checkpoint = [int(v) for v in row] if row is not None else None
    finally:
        _release_db(db)
    persisted = confirm_persisted(db_path, audit, sha_before, checkpoint)
    passed = all(r["ok"] for r in results) and integrity == "ok"
    payload = {"mode": "write", "backup": str(backup), "replaced_memory_cues": sum(len(a.get("replaced_before") or []) for a in audit),
"backup_sha256": sha256(backup), "db_sha256_before": sha_before,
               "db_sha256_after": persisted["db_sha256_after"], "persisted": persisted, "tracks_in_plan": len(plans), "tracks_verified": len(results),
               "tracks_rewritten": sum(not a["unchanged"] for a in audit), "tracks_unchanged": sum(a["unchanged"] for a in audit),
               "cues_verified": sum(len(a["expected"]) for a in audit), "skipped_no_cues": skipped, "phase_inconsistent_left_untouched": phase_skipped,
               "blocked": blocked, "integrity": integrity, "passed": passed, "results": results}
    payload["passed"] = passed and persisted["ok"]
    (out_dir / "write_result.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    if not persisted["ok"]:
        raise PersistenceUnconfirmed("PERSISTENCE_UNCONFIRMED", payload)
    if not passed:
        raise RuntimeError("POST_WRITE_VALIDATION_FAILED")
    return payload


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--verify-persisted"]:  # internal: fresh-process read-back used by confirm_persisted()
        print(json.dumps(_verify_child(argv[1])))
        return
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--source", choices=("old", "new"), required=True)
    p.add_argument("--library", type=Path, help="old: summary.json; new: analysis root")
    p.add_argument("--content-id", action="append", help="limit to these ContentIDs (old source)")
    p.add_argument("--out", type=Path, default=ROOT / "output" / "rekordbox_sync_v1")
    p.add_argument("--write", action="store_true", help="REQUIRED to modify master.db (default: dry-run)")
    a = p.parse_args(argv)
    plans = plans_from_old_library(a.library or OLD_LIBRARY) if a.source == "old" else plans_from_new_library(a.library or NEW_LIBRARY)
    if a.content_id:
        plans = [x for x in plans if x["content_id"] in set(a.content_id)]
    result = run_write(plans, a.out) if a.write else run_dry_run(plans, a.out)
    print(json.dumps({k: v for k, v in result.items() if k != "results"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
