"""loop_playlists_api_v1 (2026-12-22): what the review API needs to show and change the "playlists de loops por color".

* ``load_tracks``  the loop inputs (output/loop_inputs_v1/inputs.json, made offline by scripts/dev/loop_inputs_report_v1.py
  with the interpreter that has librosa) joined with what must be LIVE: whether each track's sections are complete NOW, and
  the date it was added to Rekordbox. A track whose stored plan is newer than the inputs are is listed as ``stale`` and is
  left out of every playlist (its inputs describe another plan) until the inputs are made again.
* ``state``        the seven playlists as the rule gives them today (with the manual decisions applied), who stays out of each
  and why (time + cause), what is out of date against what was last written to Rekordbox.
* ``decide``       pin / exclude / clear, through loop_playlists_decisions_v1.
Never writes Rekordbox; the write is loop_playlists_write_v1.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import human_decisions_v1 as hd  # noqa: E402
import loop_playlists_decisions_v1 as ld  # noqa: E402
import loop_playlists_v1 as lp  # noqa: E402
import loop_playlists_write_v1 as lw  # noqa: E402
import pha_data_paths_v1 as pdp  # noqa: E402

INPUTS = ROOT / "output" / "loop_inputs_v1" / "inputs.json"


def sections_complete(content_id: str) -> bool:
    """The 4 transitions answered (marcado / no_existe) and none waiting to be marked again."""
    dec = hd.section_decisions(content_id)
    return all((d or {}).get("answer") in hd.SECCION_ANSWERS for d in dec.values()) and hd.sections_to_remark(content_id) is None


def _plan_stamp(content_id: str) -> str | None:
    path = pdp.HARM_PLAN_STORE_DIR / f"{content_id}.json"
    return json.loads(path.read_text(encoding="utf-8")).get("computed_at") if path.is_file() else None


def load_tracks(added: dict[str, str | None], inputs_path: Path | None = None) -> tuple[dict, list[str]]:
    """({content_id: {quads, sections_complete, added}}, stale ids). ``added`` maps content id -> 'YYYY-MM-DD' or None."""
    path = inputs_path or INPUTS
    if not path.is_file():
        return {}, []
    tracks, stale = {}, []
    for t in json.loads(path.read_text(encoding="utf-8")):
        if "quadratures" not in t:
            continue
        cid = t["content_id"]
        if t.get("plan_computed_at") is not None and t["plan_computed_at"] != _plan_stamp(cid):
            stale.append(cid)
            continue
        tracks[cid] = {"quads": t["quadratures"], "sections_complete": sections_complete(cid), "added": added.get(cid)}
    return tracks, sorted(stale)


def _entry(e: dict) -> dict:
    warning = e["warning"]
    return {"contentId": e["content_id"], "ownQuadratures": e["own"], "totalQuadratures": e["total"], "pinned": e["pinned"],
            "composition": e["composition"],
            "warning": None if warning is None else {"reason": warning["reason"], "text": lp.describe_exclusion(warning["reason"], warning.get("at"))}}


def state(tracks: dict, stale: list[str], decisions_dir: Path | None = None, state_dir: Path | None = None) -> dict:
    """Everything the screen needs about the playlists, read-only."""
    written = lw.load_state(state_dir)
    detail = lp.build_playlists_detail(tracks, ld.manual_map(decisions_dir))
    desired = lw.desired_lists({k: v["entries"] for k, v in detail.items()}, written)
    behind = lw.outdated(desired, written)
    playlists = []
    for loop in lp.LOOP_KEYS:
        d = detail[loop]
        playlists.append({"loop": loop, "name": lp.loop_label(loop), "entries": [_entry(e) for e in d["entries"]],
                          "excluded": [{"contentId": x["content_id"], "reason": x["reason"],
                                        "text": lp.describe_exclusion(x["reason"], x["at"])} for x in d["excluded"]],
                          "pendingSections": d["pending_sections"], "written": written.get("playlists", {}).get(str(loop)) is not None,
                          "outdated": loop in behind and behind[loop] or None, "willBeCreated": loop in desired})
    return {"playlists": playlists, "folderWritten": written.get("folder_id") is not None, "writtenAt": written.get("written_at"),
            "outdated": bool(behind), "staleInputs": stale}
