"""loop_playlists_api_v1 (2026-12-22): what the review API needs to show and change the "playlists de loops por color".

* ``ensure_inputs``  makes the loop inputs that are missing or older than their plan (loop_inputs_build_v1, run with the
  audio interpreter), so nobody has to run anything by hand.
* ``load_tracks``  those inputs joined with what must be LIVE: whether each track's sections are complete NOW, and the date
  it was added to Rekordbox. A track with no up to date data is reported as not judged, with the reason.
* ``desired``      what each playlist should hold: what the rule gives, plus - where it was - every track PHA had written that
  it cannot judge right now (data missing, or sections to mark). Missing data never takes a track out of a playlist.
* ``state``        the seven playlists (with the manual decisions applied), who stays out of each and why (time + cause),
  what is out of date against what was last written to Rekordbox.
* ``decide``       pin / exclude / clear, through loop_playlists_decisions_v1.
Never writes Rekordbox; the write is loop_playlists_write_v1.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import human_decisions_v1 as hd  # noqa: E402
import loop_inputs_build_v1 as lib  # noqa: E402
import loop_playlists_decisions_v1 as ld  # noqa: E402
import loop_playlists_v1 as lp  # noqa: E402
import loop_playlists_write_v1 as lw  # noqa: E402

AUDIO_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
BUILD_TIMEOUT_SECONDS = 600
STALE = "viejo"  # the inputs are still older than the plan (the build could not run)
HELD_DATA, HELD_SECTIONS, HELD_UNMARKED = "datos", "secciones", "desmarcado"


def _run_build(path: Path) -> str | None:
    cmd = [str(AUDIO_PYTHON), str(Path(lib.__file__).resolve()), "--out", str(path)]
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=BUILD_TIMEOUT_SECONDS, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return repr(exc)[:300]
    return None if done.returncode == 0 else (done.stderr or done.stdout or str(done.returncode))[-300:]


def ensure_inputs(inputs_path: Path | None = None, plans_dir: Path | None = None, run=_run_build) -> str | None:
    """Makes the missing / outdated loop data before it is read. None when fine, else what went wrong."""
    path = inputs_path or lib.INPUTS
    return run(path) if lib.pending(path, plans_dir) else None


def sections_complete(content_id: str) -> bool:
    """The 4 transitions answered (marcado / no_existe) and none waiting to be marked again."""
    dec = hd.section_decisions(content_id)
    return all((d or {}).get("answer") in hd.SECCION_ANSWERS for d in dec.values()) and hd.sections_to_remark(content_id) is None


def _plan_stamp(content_id: str) -> str | None:
    return lib.plan_stamp(content_id)


def load_tracks(added: dict[str, str | None], inputs_path: Path | None = None) -> tuple[dict, dict[str, str]]:
    """({content_id: {quads, sections_complete, added}}, {content_id: why it is not judged}). ``added`` maps content id ->
    'YYYY-MM-DD' or None."""
    tracks, not_judged = {}, {}
    for cid, t in lib.load_entries(inputs_path or lib.INPUTS).items():
        if t.get("plan_computed_at") is not None and t["plan_computed_at"] != _plan_stamp(cid):
            not_judged[cid] = STALE
        elif "quadratures" not in t:
            not_judged[cid] = t.get("skipped") or lib.UNREADABLE
        else:
            tracks[cid] = {"quads": t["quadratures"], "sections_complete": sections_complete(cid), "added": added.get(cid)}
    return tracks, not_judged


def desired(tracks: dict, in_rekordbox: set[str], decisions_dir: Path | None = None, state_dir: Path | None = None,
            frozen: set[str] | frozenset = frozenset()) -> tuple:
    """(rule detail, {loop: ids the playlist should hold}, {content_id: why it is only held}, write state).
    ``frozen``: ready tracks left out of this write; each stays in the playlists where PHA last wrote it, and only there."""
    written = lw.load_state(state_dir)
    manual = ld.manual_map(decisions_dir)
    tracks = {k: v for k, v in tracks.items() if k not in frozen}
    detail = lp.build_playlists_detail(tracks, manual)
    held = {}
    for cid in sorted({c for ids in written.get("written", {}).values() for c in ids} & in_rekordbox):
        if cid in frozen:
            held[cid] = HELD_UNMARKED
        elif cid not in tracks:
            held[cid] = HELD_DATA
        elif not tracks[cid]["sections_complete"]:
            held[cid] = HELD_SECTIONS
    lists = lw.desired_lists({k: v["entries"] for k, v in detail.items()}, written, set(held), manual)
    return detail, lists, held, written


def _entry(e: dict) -> dict:
    warning = e["warning"]
    return {"held": None, "contentId": e["content_id"], "ownQuadratures": e["own"], "totalQuadratures": e["total"], "pinned": e["pinned"],
            "composition": e["composition"],
            "warning": None if warning is None else {"reason": warning["reason"], "text": lp.describe_exclusion(warning["reason"], warning.get("at"))}}


def _held_entry(content_id: str, why: str) -> dict:
    return {"held": why, "contentId": content_id, "ownQuadratures": 0, "totalQuadratures": 0, "pinned": False, "composition": {},
            "warning": None}


def changed_by_hand(contents: dict[str, list[str]], state_dir: Path | None = None) -> bool:
    """Some playlist PHA wrote no longer holds what it wrote. ``contents``: {playlist id: ids} as Rekordbox has them now;
    one that is gone does not count (the write says it was deleted)."""
    written = lw.load_state(state_dir)
    last = written.get("written", {})
    return any(str(pid) in contents and loop in last and contents[str(pid)] != last[loop]
               for loop, pid in written.get("playlists", {}).items())


def state(tracks: dict, not_judged: dict[str, str], in_rekordbox: set[str], decisions_dir: Path | None = None,
          state_dir: Path | None = None) -> dict:
    """Everything the screen needs about the playlists, read-only."""
    detail, lists, held, written = desired(tracks, in_rekordbox, decisions_dir, state_dir)
    behind = lw.outdated(lists, written)
    never = bool(written.get("fresh"))  # started over: the ids are remembered, but nothing counts as written yet
    playlists = []
    for loop in lp.LOOP_KEYS:
        d = detail[loop]
        by_id = {e["content_id"]: e for e in d["entries"]}
        ids = lists.get(loop, list(by_id))
        playlists.append({"loop": loop, "name": lp.loop_label(loop),
                          "entries": [_entry(by_id[c]) if c in by_id else _held_entry(c, held[c]) for c in ids],
                          "excluded": [{"contentId": x["content_id"], "reason": x["reason"],
                                        "text": lp.describe_exclusion(x["reason"], x["at"])} for x in d["excluded"]],
                          "pendingSections": d["pending_sections"],
                          "written": not never and written.get("playlists", {}).get(str(loop)) is not None,
                          "outdated": loop in behind and behind[loop] or None, "willBeCreated": loop in lists})
    return {"playlists": playlists, "folderWritten": not never and written.get("folder_id") is not None,
            "writtenAt": written.get("written_at"),
            "outdated": bool(behind),
            "notJudged": [{"contentId": c, "reason": why} for c, why in sorted(not_judged.items()) if c in in_rekordbox]}
