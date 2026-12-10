"""migrate_human_decisions_v1 (2026-11-02, plan A1): one-time migration of the two legacy human-decision
formats (data/vocal_answers/*.json, data/review_decisions/*.json) into human_decisions_v1's single store.

Never writes to Rekordbox. Never deletes the legacy files (they stay as the audit trail/backup regardless
of what this migration computed - see dry_run()/migrate() docstrings). Every migrated entry carries
source="vocal_answers_migration_v1"/"review_decisions_migration_v1" and the original raw record under
legacy_raw, so a human can always trace a migrated decision back to exactly what produced it.

Honesty about what each half can and cannot guarantee:
  - vocal_answers: each answer already stores its own absolute start/end SECONDS directly - no "old plan"
    to reconstruct, no ambiguity. grid_beat_index is a plain nearest-downbeat lookup against the track's
    REAL CURRENT grid (read-only, from Rekordbox). Fully trustworthy.
  - review_decisions (cue_overrides index-based deletes/moves, global_shift bars/beats): these are stored
    relative to WHATEVER PLAN WAS LIVE when the human made the decision, which this migration has no
    record of if the track has since been reanalyzed. The best available read-only proxy is the track's
    CURRENT live Rekordbox cues - correct only if nothing has changed the cue layout since the decision was
    recorded. Every such entry is migrated with needs_verification=True and tipo="...legacy_unverified" so
    nothing downstream can mistake it for a decision resolved with full confidence - a human (or a future,
    smarter migration pass with real historical plan snapshots) should spot-check these before they are
    trusted as equal to a freshly-recorded decision.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import human_decisions_v1 as hd  # noqa: E402
import review_decisions as rd  # noqa: E402
import vocal_questions as vq  # noqa: E402
from bar_positions import Locator  # noqa: E402
from phase_anchors_v1 import BAR  # noqa: E402
import pha_cue_identity_v1 as pci  # noqa: E402



def _grid_for(content_id: str, db) -> list[dict] | None:
    import rekordbox_sync as rs
    tables = rs._db_modules()[1]
    try:
        content = db.session.query(tables.DjmdContent).filter_by(ID=str(content_id)).one()
    except Exception:  # noqa: BLE001
        return None
    grid, _ = rs.load_grid(content)
    return grid


def _live_cue_times_ms(content_id: str, db) -> list[float]:
    import rekordbox_sync as rs
    tables = rs._db_modules()[1]
    cues = (db.session.query(tables.DjmdCue).filter_by(ContentID=str(content_id), Kind=0)
            .order_by(tables.DjmdCue.InMsec).all())
    return [float(c.InMsec) for c in cues if pci.es_cue_de_pha(c.Comment)]


def migrate_vocal_answers(content_id: str, grid: list[dict], answers_doc: dict,
                          target_dir: Path | None = None) -> int:
    """Fully trustworthy half: each answer already has its own absolute seconds. Returns count migrated."""
    fp = hd.grid_fingerprint(grid)
    loc = Locator(grid)
    n = 0
    for a in answers_doc.get("answers", []):
        respuesta = a.get("respuesta")
        answer = {"si": "si", "no": "no"}.get(respuesta, "no_se_por_ahora")
        c = a["cuadrante"]
        start_s, end_s = float(c["start_seconds"]), float(c["end_seconds"])
        beat_idx = loc.nearest_downbeat_index(start_s * 1000.0)
        hd.record(content_id, "voz", grid_beat_index=beat_idx if beat_idx is not None else 0,
                  seconds=start_s, end_seconds=end_s, plan_origin=beat_idx or 0,
                  question=f"¿hay voz entre {start_s:.1f}s y {end_s:.1f}s? (migrado)", answer=answer,
                  tipo="respuesta", grid_fingerprint_value=fp, source="vocal_answers_migration_v1",
                  directory=target_dir)
        n += 1
    return n


def migrate_review_decisions(content_id: str, grid: list[dict], decision_doc: dict, live_cue_ms: list[float],
                             target_dir: Path | None = None) -> int:
    """Unverified half - see module docstring. live_cue_ms: the track's CURRENT real PHA cue times, used as
    the best available read-only proxy for "the plan this decision was made against". Returns count
    migrated."""
    if not rd.has_edits(decision_doc):
        return 0
    fp = hd.grid_fingerprint(grid)
    loc = Locator(grid)
    n = 0
    for idx_str, override in (decision_doc.get("cue_overrides") or {}).items():
        idx = int(idx_str)
        if idx >= len(live_cue_ms):
            continue
        old_ms = live_cue_ms[idx]
        action = override.get("action")
        tipo = {"delete": "eliminado_legacy_unverified", "move": "movido_legacy_unverified",
                "pin": "fijado_legacy_unverified"}.get(action)
        if tipo is None:
            continue
        beat_idx = loc.nearest_downbeat_index(old_ms)
        hd.record(content_id, "cue", grid_beat_index=beat_idx if beat_idx is not None else 0,
                  seconds=old_ms / 1000.0, plan_origin=beat_idx or 0,
                  question=f"cue_override legado ({action}, índice {idx}) - migrado sin verificación",
                  answer="si", tipo=tipo, grid_fingerprint_value=fp,
                  source="review_decisions_migration_v1", directory=target_dir)
        n += 1
    gs = decision_doc.get("global_shift") or {}
    if gs.get("bars") or gs.get("beats"):
        old_cue0_ms = live_cue_ms[0] if live_cue_ms else 0.0
        base_idx = loc.nearest_downbeat_index(old_cue0_ms)
        bars, beats = int(gs.get("bars", 0)), int(gs.get("beats", 0))
        # 2026-11-10 (F16 fix, real bug): the shift itself (bars*BAR + beats) was never added here before -
        # only the base downbeat lookup got recorded, silently dropping the human's actual correction (same
        # formula build_harm_plan_v1.translate_global_shift() already uses for this exact legacy shape).
        # bars*BAR is always a multiple of BAR, so this never changed the stored value's residue mod BAR
        # (compás) - which is exactly why it went unnoticed once "compas" consumption was wired in and
        # marked these "respetada" - but a correction expressed in whole compases is a FRASE-level
        # correction (mod PHRASE), not a compás one; migrated as kind="frase" here, matching how
        # fix_frase_migration_v1.py corrected the 3 real decisions this exact bug already produced before
        # this fix (107218331, 108424102, 250178521 - already corrected in place, NOT re-touched by this
        # function: it only runs against decision_doc's it is given, never against human_decisions_v1's own
        # already-migrated store, so it cannot re-migrate or duplicate those 3 entries).
        if base_idx is not None and 0 <= base_idx + bars * BAR + beats < len(loc.times):
            corrected_idx = base_idx + bars * BAR + beats
            corrected_seconds = loc.times[corrected_idx] / 1000.0
        else:
            corrected_idx, corrected_seconds = base_idx or 0, old_cue0_ms / 1000.0
        hd.record(content_id, "frase", grid_beat_index=corrected_idx,
                  seconds=corrected_seconds, plan_origin=base_idx or 0,
                  question=f"global_shift legado (bars={bars}, beats={beats}) - "
                          "migrado sin verificación", answer="si", tipo="confirmacion_legacy_unverified",
                  grid_fingerprint_value=fp, source="review_decisions_migration_v1", directory=target_dir)
        n += 1
    if decision_doc.get("phase_offset_beats"):
        old_cue0_ms = live_cue_ms[0] if live_cue_ms else 0.0
        base_idx = loc.nearest_downbeat_index(old_cue0_ms)
        offset = int(decision_doc["phase_offset_beats"])
        # 2026-11-10 (F16, same bug pattern as global_shift just above - fixed the same way): the offset
        # itself was never added here either, only the base downbeat lookup got recorded. No real decision
        # ever had a nonzero phase_offset_beats (confirmed against data/review_decisions/*.json), so this
        # never produced a wrong migrated entry in practice - but the function itself had the same latent
        # bug, so it is fixed and tested the same way regardless.
        if base_idx is not None and 0 <= base_idx + offset < len(loc.times):
            corrected_idx = base_idx + offset
            corrected_seconds = loc.times[corrected_idx] / 1000.0
        else:
            corrected_idx, corrected_seconds = base_idx or 0, old_cue0_ms / 1000.0
        hd.record(content_id, "frase", grid_beat_index=corrected_idx,
                  seconds=corrected_seconds, plan_origin=base_idx or 0,
                  question=f"phase_offset_beats legado ({offset}) - migrado "
                          "sin verificación", answer="si", tipo="confirmacion_legacy_unverified",
                  grid_fingerprint_value=fp, source="review_decisions_migration_v1", directory=target_dir)
        n += 1
    return n


def run(target_dir: Path | None = None, vocal_answers_dir: Path | None = None,
       review_decisions_dir: Path | None = None, dry_run: bool = True) -> dict:
    """Entry point. dry_run=True (default) only REPORTS what it would migrate - no writes at all, not even
    to human_decisions_v1 - safe to call freely. dry_run=False actually writes (each record() call carries
    its own backup, per human_decisions_v1's own guarantee)."""
    import rekordbox_sync as rs
    db_path = rs.db_path_or_default(None)
    Rekordbox6Database, tables, get_rekordbox_pid = rs._db_modules()
    if get_rekordbox_pid():
        return {"error": "BLOCKED_REKORDBOX_OPEN"}
    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    report = {"vocal_answers": {}, "review_decisions": {}, "skipped_no_grid": []}
    try:
        va_dir = vq.answers_dir(vocal_answers_dir)
        for path in sorted(va_dir.glob("*.json")):
            content_id = path.stem
            doc = json.loads(path.read_text(encoding="utf-8"))
            grid = _grid_for(content_id, db)
            if grid is None:
                report["skipped_no_grid"].append(content_id)
                continue
            n_answers = len(doc.get("answers", []))
            if dry_run:
                report["vocal_answers"][content_id] = {"would_migrate": n_answers}
            else:
                n = migrate_vocal_answers(content_id, grid, doc, target_dir)
                report["vocal_answers"][content_id] = {"migrated": n}

        rd_dir = rd.decisions_dir(review_decisions_dir)
        for path in sorted(rd_dir.glob("*.json")):
            content_id = path.stem
            doc = json.loads(path.read_text(encoding="utf-8"))
            if not rd.has_edits(doc):
                continue
            grid = _grid_for(content_id, db)
            if grid is None:
                report["skipped_no_grid"].append(content_id)
                continue
            live_ms = _live_cue_times_ms(content_id, db)
            if dry_run:
                report["review_decisions"][content_id] = {
                    "would_migrate_cue_overrides": len(doc.get("cue_overrides") or {}),
                    "has_global_shift": bool((doc.get("global_shift") or {}).get("bars")
                                             or (doc.get("global_shift") or {}).get("beats")),
                    "has_phase_offset": bool(doc.get("phase_offset_beats")),
                    "live_cue_count": len(live_ms)}
            else:
                n = migrate_review_decisions(content_id, grid, doc, live_ms, target_dir)
                report["review_decisions"][content_id] = {"migrated": n}
    finally:
        db.session.close()
    return report


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="actually migrate (default: dry run, report only)")
    args = parser.parse_args()
    result = run(dry_run=not args.write)
    print(json.dumps(result, indent=2, ensure_ascii=False))
