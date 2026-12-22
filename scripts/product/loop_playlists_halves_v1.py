"""loop_playlists_halves_v1 (2026-12-22): the halves rule as a judge for loop_playlists_v1, PREPARED and NOT APPLIED.

Pass ``judge=loop_playlists_halves_v1.judge`` to loop_playlists_v1.build_playlists / evaluate to see the playlists the halves
rule (loop_halves_v1) would give instead of the family rule. Nothing in the app does: the validation against the neighbouring
confident quadratures contradicted it in 57 % of the cases (the criterion was < 10 %), so the family rule is the live one.
Only the dev reports and the tests call this.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import loop_halves_v1 as lh  # noqa: E402
import loop_playlists_v1 as lp  # noqa: E402


def judge(q: dict, loop: int) -> tuple[str, dict | None]:
    """The family rule for everything, except a doubtful stretch that has the scores of its halves: that one goes through
    loop_halves_v1.classify (compatible -> in; anything else -> out)."""
    doubtful = q["kind"] == "green" or (q["kind"] == "voice" and not q.get("reliable"))
    if not doubtful or not (q.get("doubt_arcs") or []) or not q.get("half_scores"):
        return lp.judge_family(q, loop)
    th = q["thresholds"]
    c = lh.classify(q["arc_scores"], q["half_scores"], loop, th["tie_fraction"], th["confidence"])
    if c["verdict"] == lh.COMPATIBLE:
        return ("own", None) if c["family_arc"] == loop else ("neighbor", None)
    where = {"quadrature": q["quadrature"], "start_seconds": q["start_seconds"]}
    return "out", {**where, "how": "halves_" + c["why"], "arcs": list(q["doubt_arcs"]), "half_start_seconds": q.get("half_start_seconds")}
