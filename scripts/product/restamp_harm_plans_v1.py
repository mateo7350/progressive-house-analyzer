"""One-time migrations for changes to build_harm_plan_v1.py that move no audio-derived value (no audio is ever read):

  - 2026-12-07 (1): ``state_scheme`` is set in ONE place - compressed plans' cues now carry "HARM".
  - 2026-12-07 (2): a human voice answer that overlaps a window by < 1 s ("roce") is not a conflict. The stored
    ``human_vocal_conflicts`` are re-derived from their own stored fields with the SAME function the plan builder uses
    (build_harm_plan_v1.vocal_conflict), and the voice answers that were only "in conflict" because of a sliver go back to
    "respetada" in human_decisions_v1 (they were consumed; nothing else about them changes).

The text below is the first migration's rationale; it applies to both.

Why this exists: editing build_harm_plan_v1.py changes ``code_fingerprint`` (track_fingerprint_v1.HARM_CODE_FILES), so every
stored plan would count as "desactualizado" and the whole library would need a recompute - with a cold feature cache that
is minutes per track. But this change moves NO computed value: the only difference in a plan is that the compressed
plans' cues now carry ``state_scheme: "HARM"`` (the plain ones already had it). So, instead of recomputing, this script
applies exactly that difference to the stored plans and re-stamps their code fingerprint. No audio is read, nothing is
analysed, Rekordbox is never touched.

Safety rules (each one is tested):
  - DRY RUN by default; ``--apply`` is required to write, and writes go through harm_plan_store_v1 (atomic + .bak copy).
  - A plan is only touched when its stored code_fingerprint equals the fingerprint of the code as it was BEFORE the change
    (computed from git: ``--old-rev``, default HEAD). Anything else (stale for another reason) is left exactly as it is.
  - Only the HARM_CODE_FILES are compared (line endings ignored); audio / grid / decisions fingerprints are never altered.
  - Blocked plans (an open compás question) are re-stamped too - their content does not depend on this change either.
  - Real data needs PHA_REAL_DATA_ACCESS=1 (pha_data_paths_v1), like every other script that touches data/.

    python restamp_harm_plans_v1.py                  # dry run: counts only
    python restamp_harm_plans_v1.py --apply          # write
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import harm_plan_store_v1 as hps  # noqa: E402
import human_decisions_v1 as hd  # noqa: E402
import track_fingerprint_v1 as tf  # noqa: E402
import build_harm_plan_v1 as bhp  # noqa: E402
import cue_plan_adapter_v1 as cpa  # noqa: E402


def code_fingerprint_at(rev: str, root: Path = ROOT) -> str:
    """The code fingerprint the files in tf.HARM_CODE_FILES had at git revision ``rev`` (the hashing of
    track_fingerprint_v1.code_fingerprint(), bytes straight from git)."""
    def read(rel: str) -> bytes | None:
        blob = subprocess.run(["git", "show", f"{rev}:{rel}"], cwd=root, capture_output=True)
        return blob.stdout if blob.returncode == 0 else None
    return tf.hash_sources(read)


def refilter_vocal_conflicts(plan: dict) -> list[dict]:
    """The plan's ``human_vocal_conflicts`` as the CURRENT builder would produce them, from the plan's own stored data."""
    out = []
    for c in plan.get("human_vocal_conflicts") or []:
        item = bhp.vocal_conflict(c["quadrature"], c["start_seconds"], c["end_seconds"], c["automatic_vocal"], c["touching_answers"])
        if item is not None:
            out.append(item)
    return out


def release_sliver_only_voice_conflicts(content_id: str, plan: dict, decisions_dir: Path | None = None, apply: bool = False) -> int:
    """Voice answers still marked "conflicto" although none of the plan's (substantive) conflicts is about them -> "respetada"."""
    in_conflict = [(a["start"], a["end"]) for c in plan.get("human_vocal_conflicts") or [] for a in c.get("touching_answers") or []]
    released = 0
    for d in hd.load(content_id, decisions_dir):
        if d["kind"] != "voz" or not d["closes"] or d["consumed_status"] != "conflicto" or d.get("end_seconds") is None:
            continue
        if any(abs(s - d["seconds"]) < 1e-6 and abs(e - d["end_seconds"]) < 1e-6 for s, e in in_conflict):
            continue
        if apply:
            hd.mark_consumption(content_id, d["decision_id"], "respetada", decisions_dir)
        released += 1
    return released


def has_section_votes(content_id: str, decisions_dir: Path | None = None) -> bool:
    """True when this track has >= 3 'marcado' section marks: the 2026-12-10 phrase vote CAN change its plan, so a stamp-only
    pass must leave it for a real recompute."""
    d = hd.section_decisions(content_id, decisions_dir)
    return sum(1 for x in d.values() if x is not None and x.get("answer") == "marcado") >= 3


def has_voice(plan: dict | None) -> bool:
    """True when a quadrature is vocal: the only rows the 2026-12-11 "voice_arc" field can change."""
    return any(r["state_bits"][1] == "1" for r in (plan or {}).get("rows") or [])


def has_compas_answer(content_id: str, decisions_dir: Path | None = None) -> bool:
    """True when the person answered this track's compás: the only plans the 2026-12-14 frase-vote fix can change."""
    return any(d["kind"] == "compas" and d["closes"] for d in hd.load(content_id, decisions_dir))


def cue_plan_moves(plan: dict | None) -> bool:
    """2026-12-21: True when a compressed plan's stored cues differ (time or colour) from what the CURRENT compression gives for
    its own stored rows. Used when cue_plan_v1 / cue_plan_adapter_v1 joined HARM_CODE_FILES: only such plans can change, so only
    they are left for a recompute; every other plan keeps its cues byte for byte and just gets the new stamp."""
    if not plan or plan.get("cue_plan_status") != "comprimido" or not plan.get("rows"):
        return False
    now = cpa.compress_harm_quadratures(plan["rows"], cap=bhp.MAX_REKORDBOX_MEMORY_CUES)
    if now["status"] != "comprimido":
        return True

    def key(cues):
        return [(round(c["start_seconds"], 2), c["state_bits"]) for c in cues]
    return key(now["cues"]) != key(plan.get("projected_cues") or [])


def restamp_store(old_code_fp: str, new_code_fp: str, store_dir: Path | None = None, apply: bool = False,
                  decisions_dir: Path | None = None, stamp_only: bool = False, recompute_voice: bool = False,
                  compas_only: bool = False, cue_plan_only: bool = False) -> dict:
    """``stamp_only`` (2026-12-10): ONLY swap the stored code fingerprint - none of the migrations above (no cue tagging, no
    voice-conflict re-derivation, no decision is ever touched). For a code change that moves no computed value for most plans
    (the section-marks phrase vote only matters to tracks that have >= 3 section marks: those are left alone, reported under
    ``needs_recompute``, so the batch recomputes them).
    ``compas_only`` (with stamp_only, 2026-12-14): the change only matters where the person answered the compás, so those
    are the ONLY ones left for a recompute (section marks and voice do not matter).
    ``cue_plan_only`` (with stamp_only, 2026-12-21): the change is only that cue_plan_v1 / cue_plan_adapter_v1 joined the
    fingerprint (plus a deterministic tie-break): the ONLY plans left for a recompute are compressed plans whose stored cues
    differ from what the current compression gives (``cue_plan_moves``)."""
    report = {"needs_recompute": [], "restamped": 0, "tagged_cues_in_plans": 0, "left_alone_other_code": 0, "left_alone_failed": 0,
              "already_current": 0, "vocal_conflicts_before": 0, "vocal_conflicts_after": 0,
              "voice_answers_released_from_conflict": 0, "details": []}
    directory = hps.store_dir(store_dir)
    for path in sorted(directory.glob("*.json")):
        if ".bak." in path.name:
            continue
        cid = path.stem
        doc = hps.load(cid, store_dir)
        if not doc:
            continue
        fps = dict(doc.get("fingerprints") or {})
        if doc.get("failed_reason") and not doc.get("plan"):
            report["left_alone_failed"] += 1
            continue
        stored = fps.get("code_fingerprint")
        if stored == new_code_fp:
            report["already_current"] += 1
            continue
        if stored != old_code_fp:
            report["left_alone_other_code"] += 1
            report["details"].append({"content_id": cid, "why": "code fingerprint is neither the old nor the new one: stale for another reason"})
            continue
        if stamp_only and (cue_plan_moves(doc.get("plan")) if cue_plan_only
                           else has_compas_answer(cid, decisions_dir) if compas_only
                           else has_section_votes(cid, decisions_dir) or recompute_voice and has_voice(doc.get("plan"))):
            report["needs_recompute"].append(cid)
            continue
        fps["code_fingerprint"] = new_code_fp
        if stamp_only:
            if apply:
                if doc.get("plan"):
                    hps.save_plan(cid, doc["plan"], fps, store_dir)
                else:
                    hps.save_blocked(cid, doc["blocked_info"], fps, store_dir)
            report["restamped"] += 1
            continue
        if doc.get("plan"):
            plan = dict(doc["plan"])
            cues = plan.get("projected_cues")
            if cues and any(c.get("state_scheme") != bhp.HARM_SCHEME for c in cues):
                plan["projected_cues"] = bhp.tag_harm_cues(cues)
                report["tagged_cues_in_plans"] += 1
            if plan.get("human_vocal_conflicts"):
                report["vocal_conflicts_before"] += len(plan["human_vocal_conflicts"])
                plan["human_vocal_conflicts"] = refilter_vocal_conflicts(plan)
                report["vocal_conflicts_after"] += len(plan["human_vocal_conflicts"])
            problems = bhp.validate_harm_plan(plan)
            if problems:  # never stamp an invalid plan as current: leave it for the batch (which will record the error)
                report["left_alone_other_code"] += 1
                report["details"].append({"content_id": cid, "why": "still invalid after tagging: " + "; ".join(problems[:3])})
                continue
            report["voice_answers_released_from_conflict"] += release_sliver_only_voice_conflicts(cid, plan, decisions_dir, apply)
            if apply:
                hps.save_plan(cid, plan, fps, store_dir)
        elif apply:  # blocked plan: unified_phase stored as blocked_info
            hps.save_blocked(cid, doc["blocked_info"], fps, store_dir)
        report["restamped"] += 1
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="write (default: dry run)")
    ap.add_argument("--old-rev", default="HEAD", help="git revision of the code the stored plans were computed with")
    ap.add_argument("--stamp-only", action="store_true", help="only swap the code fingerprint (no migrations); tracks with >= 3 section marks are left for a recompute")
    ap.add_argument("--voice", action="store_true", help="with --stamp-only: also leave plans with a vocal quadrature for a recompute")
    ap.add_argument("--compas", action="store_true", help="with --stamp-only: leave only tracks with a compás answer for a recompute")
    ap.add_argument("--cue-plan", action="store_true", help="with --stamp-only: leave only compressed plans whose cues the current compression changes for a recompute (lists them)")
    ap.add_argument("--old-code-fp", help="the old code fingerprint itself (for a copy of the repo that has no .git)")
    args = ap.parse_args(argv)
    old, new = args.old_code_fp or code_fingerprint_at(args.old_rev), tf.code_fingerprint()
    print(json.dumps({"old_code_fingerprint": old[:12], "new_code_fingerprint": new[:12], "apply": args.apply}))
    if old == new:
        print("nothing to do: the code is the same as at", args.old_rev)
        return 0
    report = restamp_store(old, new, apply=args.apply, stamp_only=args.stamp_only, recompute_voice=args.voice, compas_only=args.compas, cue_plan_only=args.cue_plan)
    print(json.dumps({k: v for k, v in report.items() if k != "details"}, ensure_ascii=False))
    if report["needs_recompute"]:
        print("  left for a recompute:", ", ".join(report["needs_recompute"]))
    for d in report["details"][:20]:
        print("  left alone:", d)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
