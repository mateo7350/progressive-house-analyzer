"""What mate would SEE if the recomputed plans replaced the stored ones (read-only: nothing real is written).

    python scripts/dev/plan_visible_diff_v1.py [--report output/restamp_verify_v1/<stamp>/report.json]

Takes the sandbox of a plan_restamp_verify_v1 check (default: the latest) and compares each recomputed plan with the real
stored one, field by field, split in:

  VISIBLE   what a person sees: the cues (position, colour, state bits), the quadrature rows, the review flags, the cue-plan
            status/detail, the voice conflicts, the section phrase vote, the plan window list.
  NEW NOTES fields that are present in the recomputed plan and absent (or different) in the stored one: the voice answers
            that were replaced (human_vocal_replaced) and the voice questions (human_vocal_questions, which Review turns into
            Dudas questions), the cue notes. Each entry is listed with the quadratures it names, what the stored plan has
            there, and whether the track is already written in Rekordbox (a write snapshot exists).
  INTERNAL  anything else (section_plan.forced_quadratures, ...).

Writes output/plan_recompute_v1/<stamp>/{report.json,report.md}.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

VISIBLE_KEYS = ("projected_cues", "rows", "harm_review_flags", "harm_compressed", "cue_plan_status", "cue_plan_detail",
                "human_vocal_conflicts", "section_phrase_vote", "windows", "blocked", "unified_phase", "vocal_meta",
                "human_cue_decision_conflicts")
NOTE_KEYS = ("human_vocal_replaced", "human_vocal_questions", "human_cue_replaced", "human_cue_deletes_kept", "human_phase_replaced")


def _plan(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")).get("plan") if path.is_file() else None


def _row_bits(plan: dict, quadrature: int) -> str | None:
    return next((r["state_bits"] for r in plan.get("rows") or [] if r["quadrature"] == quadrature), None)


def compare(stored: dict | None, new: dict | None) -> dict:
    """One track: which visible keys differ, and the notes the recomputed plan adds."""
    if stored is None or new is None:
        return {"visible_differs": stored != new, "visible_keys": [], "notes": {}, "internal": [], "no_plan": True}
    visible = [k for k in VISIBLE_KEYS if stored.get(k) != new.get(k)]
    notes = {k: new.get(k) for k in NOTE_KEYS if new.get(k) and new.get(k) != stored.get(k)}
    internal = sorted(k for k in set(stored) | set(new) if k not in VISIBLE_KEYS and k not in NOTE_KEYS and stored.get(k) != new.get(k))
    return {"visible_differs": bool(visible), "visible_keys": visible, "notes": notes, "internal": internal, "no_plan": False}


def voice_entries(stored: dict, new: dict) -> list[dict]:
    """Every quadrature named by a replaced voice answer or a voice question, with what the stored plan holds there."""
    out = []
    for kind in ("human_vocal_replaced", "human_vocal_questions"):
        for e in new.get(kind) or []:
            q = e["quadrature"]
            out.append({"kind": kind, "quadrature": q, "start_seconds": e.get("start_seconds"),
                        "automatic_vocal": e.get("automatic_vocal"), "answers_vocal": sorted({a["vocal"] for a in e.get("answers") or []}),
                        "stored_bits": _row_bits(stored, q), "recomputed_bits": _row_bits(new, q),
                        "changes_colour": _row_bits(stored, q) != _row_bits(new, q)})
    return out


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", type=Path, default=None)
    args = ap.parse_args(argv)
    latest = ROOT / "output" / "restamp_verify_v1" / "latest.json"
    report_path = args.report or Path(json.loads(latest.read_text(encoding="utf-8"))["path"])
    report = json.loads(report_path.read_text(encoding="utf-8"))
    new_dir = Path(report["sandbox"]) / "new_code" / "plans"
    import pha_data_paths_v1 as pdp
    snaps = pdp.REKORDBOX_WRITE_SNAPSHOT_DIR
    tracks, totals = [], {"plans": 0, "visible_differs": 0, "with_new_notes": 0, "written_with_new_notes": 0, "colour_changes": 0}
    for r in report["results"]:
        cid = r["content_id"]
        stored, new = _plan(pdp.HARM_PLAN_STORE_DIR / f"{cid}.json"), _plan(new_dir / f"{cid}.json")
        c = compare(stored, new)
        written = (snaps / f"{cid}.json").is_file()
        entry = {"content_id": cid, "written_in_rekordbox": written, **c}
        if stored and new:
            entry["voice"] = voice_entries(stored, new)
        tracks.append(entry)
        totals["plans"] += 1
        totals["visible_differs"] += c["visible_differs"]
        totals["with_new_notes"] += bool(c["notes"])
        totals["written_with_new_notes"] += bool(c["notes"]) and written
        totals["colour_changes"] += sum(v["changes_colour"] for v in entry.get("voice", []))
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = ROOT / "output" / "plan_recompute_v1" / stamp
    out.mkdir(parents=True, exist_ok=True)
    doc = {"source_report": str(report_path), "totals": totals, "tracks": tracks}
    (out / "report.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    noted = [t for t in tracks if t["notes"]]
    lines = ["# Qué cambia a la vista si se aplican los planes recalculados", "",
             f"Planes comparados: {totals['plans']}. Con alguna diferencia VISIBLE (cues, filas, flags, ...): {totals['visible_differs']}.",
             f"Cuadraturas cuyo color cambia por una respuesta de voz reemplazada o pregunta: {totals['colour_changes']}.",
             f"Tracks con notas nuevas (respuestas de voz reemplazadas, preguntas de voz, notas de cues): {totals['with_new_notes']} "
             f"(ya escritos en Rekordbox: {totals['written_with_new_notes']}).", "",
             "| Track | Escrito en Rekordbox | Voz reemplazada | Preguntas de voz | Notas de cues |", "|---|---|---|---|---|"]
    for t in noted:
        n = t["notes"]
        lines.append(f"| {t['content_id']} | {'sí' if t['written_in_rekordbox'] else 'no'} | {len(n.get('human_vocal_replaced', []))} | "
                     f"{len(n.get('human_vocal_questions', []))} | "
                     f"{len(n.get('human_cue_replaced', [])) + len(n.get('human_cue_deletes_kept', [])) + len(n.get('human_phase_replaced', []))} |")
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(totals))
    print("report:", out / "report.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
