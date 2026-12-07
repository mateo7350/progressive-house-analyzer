"""Prepares the short listening test that decides the policy for voice answers that disagree with the automatic voice
(see vocal_conflict_policy_v1.py). READ-ONLY: it only reads the plan store and the human decisions.

Picks 5 SUBSTANTIVE cases (a human "hay voz" answer that covers >= 75% of a plan window where the automatic detector says no
voice) on 5 DIFFERENT tracks, spread over the detector's real-coverage range (so the answer generalises), and prints for each
one where to go and what to listen for. The person answers, for each, one of:

  "voz sostenida"  - the voice really lasts through that stretch      -> Policy A
  "recorte corto"  - it is only a short clip / a few words            -> Policy B

    python prepare_voz_listening_v1.py [--n 5] [--json]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":  # explicit, read-only use of the data next to THIS copy of the code (pha_data_paths_v1 refuses otherwise)
    os.environ.setdefault("PHA_REAL_DATA_ACCESS", "1")
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import harm_plan_store_v1 as hps  # noqa: E402
import human_decisions_v1 as hd  # noqa: E402
import review_questions_v1 as rqv  # noqa: E402
import vocal_conflict_policy_v1 as vcp  # noqa: E402


def mmss(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60}:{s % 60:02d}"


def substantive_cases(plan_dir: Path | None = None, decisions_dir: Path | None = None) -> list[dict]:
    """Every (window, human answer) of the stored plans that Policy A would call "sustancial" (answer covers >= 75% of the
    window) with the human saying voice and the automatic voice saying none."""
    out = []
    directory = hps.store_dir(plan_dir)
    for path in sorted(Path(directory).glob("*.json")):
        if ".bak." in path.name:
            continue
        cid = path.stem
        doc = hps.load(cid, plan_dir) or {}
        plan = doc.get("plan") or {}
        meta = {m["quadrature"]: m for m in (plan.get("vocal_meta") or [])}
        for c in plan.get("human_vocal_conflicts") or []:
            for a in c["touching_answers"]:
                kind = vcp.classify_overlap(c["start_seconds"], c["end_seconds"], a["start"], a["end"])
                if kind != vcp.SUSTANCIAL or a["vocal"] != 1 or c["automatic_vocal"] != 0:
                    continue
                dates = vcp.original_answer_dates(cid, ROOT / "data" / "vocal_answers")
                out.append({"content_id": cid, "quadrature": c["quadrature"], "window": (c["start_seconds"], c["end_seconds"]),
                            "answer": (a["start"], a["end"]), "real_coverage": (meta.get(c["quadrature"]) or {}).get("real_coverage"),
                            "answered_at": (vcp.original_date_for(a, dates) or "")[:10]})
    return out


def pick(cases: list[dict], n: int = 5) -> list[dict]:
    """n cases on n different tracks, at evenly spaced positions of the detector's real_coverage (lowest .. highest)."""
    best_per_track: dict[str, dict] = {}
    for c in sorted(cases, key=lambda c: (c["real_coverage"] if c["real_coverage"] is not None else 0.0, c["content_id"], c["quadrature"])):
        best_per_track.setdefault(c["content_id"], c)  # lowest coverage window of each track
    tracks = sorted(best_per_track.values(), key=lambda c: (c["real_coverage"] or 0.0, c["content_id"]))
    if len(tracks) <= n:
        return tracks
    idx = [round(i * (len(tracks) - 1) / (n - 1)) for i in range(n)]
    return [tracks[i] for i in idx]


def describe(case: dict, names: dict[str, str]) -> dict:
    cid = case["content_id"]
    w0, w1 = case["window"]
    a0, a1 = case["answer"]
    b = lambda s: rqv._bar_position(cid, s)  # noqa: E731 - the app's own bar numbering (what Dudas shows)
    return {"content_id": cid, "track": names.get(cid, f"(content id {cid})"),
            "answered_at": case["answered_at"], "real_coverage": case["real_coverage"],
            "answer_span": f"{mmss(a0)}–{mmss(a1)}", "answer_start_bar": b(a0)["barLabel"], "answer_end_bar": b(a1)["barLabel"],
            "window_span": f"{mmss(w0)}–{mmss(w1)}", "window_start_bar": b(w0)["barLabel"], "window_end_bar": b(w1)["barLabel"],
            "seconds": {"answer": [a0, a1], "window": [w0, w1]}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    cases = substantive_cases()
    chosen = pick(cases, args.n)
    names: dict[str, str] = {}
    try:
        import review_api  # noqa: WPS433 - only for the track names (the same names the app shows)
        names = {str(t["contentId"]): t["name"] for t in review_api.cmd_review_list({})["tracks"] if t.get("contentId")}
    except Exception as exc:  # noqa: BLE001 - names are a convenience; the ids and times are what matter
        print("(track names unavailable:", exc, ")", file=sys.stderr)
    rows = [describe(c, names) for c in chosen]
    if args.json:
        print(json.dumps({"candidates": len(cases), "tracks_with_candidates": len({c['content_id'] for c in cases}), "cases": rows}, ensure_ascii=False))
        return 0
    print(f"{len(cases)} substantive cases on {len({c['content_id'] for c in cases})} tracks; 5 chosen on different tracks:\n")
    for i, r in enumerate(rows, 1):
        print(f"{i}. {r['track']}")
        d = r["answered_at"]
        when = f"el {int(d[8:10])}/{int(d[5:7])}" if d else "(fecha no disponible)"
        print(f"   {when} dijiste «hay voz» entre {r['answer_span']}  ({r['answer_start_bar']} a {r['answer_end_bar']})")
        print(f"   tramo a escuchar (ventana del plan): {r['window_span']}  ({r['window_start_bar']} a {r['window_end_bar']}) | el detector automático: cobertura de voz {r['real_coverage']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
