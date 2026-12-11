"""harm_grid_export_v1 (2026-11-04, Bloque D9 - venv bridge, pyrekordbox side).

No single venv in this repo has both pyrekordbox and librosa (review_cli_v1.py already documented this
gap under "Scope, stated plainly"). build_harm_plan() needs librosa; the real Rekordbox beat grid needs
pyrekordbox. This script is the pyrekordbox half of the bridge: for every track review_api.py's own
cmd_review_list would show (same dedupe, same known_tracks() - reusing review_api.py directly rather than
re-deriving its dedupe/priority rule a second time, which is exactly the kind of parallel-logic risk this
project has been eliminating all session), it exports:
  - the REAL PQTZ beat grid (src.rekordbox_pqtz.parse_pqtz's own shape: beat_index/beat_in_bar/
    tempo_x100/time_ms - not just beat_times_seconds, unlike export_beatgrid_from_rekordbox_pqtz_v1.py,
    because build_harm_plan() needs beat_in_bar for rb_bar_residue()), and
  - the earliest LIVE PHA memory cue already in Rekordbox for that track (if any) - build_harm_plan()'s
    cue0_ms fallback reference (only used when inicio_anchor() finds no real audio anchor).

harm_library_batch_v1.py (run under .venv, the librosa side) reads what this writes under
data/harm_grid_cache/ - it never touches pyrekordbox itself. Read-only: never touches master.db.

Usage:
    ".venv-rekordbox-audit/Scripts/python.exe" scripts/product/harm_grid_export_v1.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import rekordbox_adapter_v1 as ra  # noqa: E402
# review_api/forgotten_tracks are only needed by export_all() (the full-library batch) - imported lazily
# there, never at module load, so review_api.py can import export_one()/export_single() (the single-track
# "corregí la grilla" path, 2026-11-10) without a circular import.

CACHE_DIR = ROOT / "data" / "harm_grid_cache"


def _earliest_pha_cue_ms(adapter, content_id: str) -> float | None:
    cues = ra.pha_memory_cues(content_id, adapter)
    return min((float(c["in_ms"]) for c in cues), default=None)


def export_one(content_id: str, db, tables, adapter, grid_cache_dir: Path | None = None) -> dict:
    """One track, real DB session already open (caller's responsibility to close it) - extracted from
    export_all()'s own loop body (2026-11-10, Bloque C8's "corregí la grilla" path) so a single-track
    re-export is the exact same code as the batch one, never a second, slightly-different copy. Returns
    {"hasGrid": bool, "reason": str|None} - never raises for the expected "no grid yet" case, only for a
    real, unexpected exception (left to the caller to handle/log, same as export_all()'s own "errors")."""
    tr = db.session.query(tables.DjmdContent).filter_by(ID=str(content_id)).one_or_none()
    if tr is None:
        return {"hasGrid": False, "reason": "NOT_IN_REKORDBOX"}
    import rekordbox_sync as sync
    grid, gerr = sync.load_grid(tr)
    if grid is None:
        return {"hasGrid": False, "reason": gerr or "NO_GRID"}
    first_pha_cue_ms = _earliest_pha_cue_ms(adapter, content_id)
    cache_dir = grid_cache_dir or CACHE_DIR
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / f"{content_id}.json").write_text(
        json.dumps({"content_id": content_id, "grid": grid, "first_pha_cue_ms": first_pha_cue_ms,
                   "exported_at": datetime.now().isoformat(timespec="seconds")},
                   ensure_ascii=False), encoding="utf-8")
    return {"hasGrid": True, "reason": None}


def export_single(content_id: str, grid_cache_dir: Path | None = None) -> dict:
    """export_one(), opening and closing its own short-lived DB session - for a single track, outside the
    full-library batch (Bloque C8's "corregí la grilla" path). Read-only, same as export_all()."""
    import rekordbox_sync as sync

    db_path = sync.db_path_or_default(None)
    Rekordbox6Database, tables, _ = sync._db_modules()
    db = Rekordbox6Database(path=str(db_path), db_dir=str(db_path.parent))
    adapter = ra.RealRekordboxAdapter()
    try:
        return export_one(content_id, db, tables, adapter, grid_cache_dir)
    finally:
        db.session.close()
        engine = getattr(db, "engine", None)
        if engine is not None:
            engine.dispose()


def export_all() -> dict:
    """Exports the grid (+ earliest PHA cue) for every known track with a real content_id. Returns
    {"exported": n, "no_grid": n, "no_content_id": n, "errors": [...]} - "errors" is for REAL unexpected
    exceptions only (D12: never mixed with the expected "no grid yet" case)."""
    import rekordbox_sync as sync
    import review_api as api
    import forgotten_tracks as ft

    db_path = sync.db_path_or_default(None)
    Rekordbox6Database, tables, _ = sync._db_modules()
    db = Rekordbox6Database(path=str(db_path), db_dir=str(db_path.parent))
    known = api.hrv.known_tracks(sync, ft.forgotten_keys(), api._dedupe_by_path,
                                 content_id_by_path=api.hrv.content_ids_by_path(db.session, tables))
    adapter = ra.RealRekordboxAdapter()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    index, exported, no_grid, no_content_id, errors = [], 0, 0, 0, []
    try:
        for t in known:
            content_id, path, track, source = t["content_id"], t["path"], t["track"], t["source"]
            row = {"content_id": content_id, "track": track, "path": path, "source": source}
            if not content_id:
                no_content_id += 1
                row.update(hasGrid=False, reason="NOT_IN_REKORDBOX")
                index.append(row)
                continue
            try:
                result = export_one(content_id, db, tables, adapter)
                if result["hasGrid"]:
                    exported += 1
                else:
                    no_grid += 1
                row.update(hasGrid=result["hasGrid"], reason=result["reason"])
                index.append(row)
            except Exception as exc:  # noqa: BLE001 - D12: a real bug, never silently swallowed
                errors.append({"content_id": content_id, "track": track, "error": f"{type(exc).__name__}: {exc}"})
                row.update(hasGrid=False, reason="EXPORT_ERROR")
                index.append(row)
    finally:
        db.session.close()
        engine = getattr(db, "engine", None)
        if engine is not None:
            engine.dispose()
    (CACHE_DIR / "index.json").write_text(
        json.dumps({"generated_at": datetime.now().isoformat(timespec="seconds"), "tracks": index},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    return {"exported": exported, "no_grid": no_grid, "no_content_id": no_content_id, "errors": errors}


def main() -> int:
    result = export_all()
    print(f"Grillas exportadas: {result['exported']}")
    print(f"Sin grilla (ya marcadas en index.json, no son errores): {result['no_grid']}")
    print(f"Sin content_id (no están en Rekordbox): {result['no_content_id']}")
    if result["errors"]:
        print(f"\n{len(result['errors'])} ERRORES REALES durante la exportación:")
        for e in result["errors"]:
            print(f"  {e['track']} ({e['content_id']}): {e['error']}")
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
