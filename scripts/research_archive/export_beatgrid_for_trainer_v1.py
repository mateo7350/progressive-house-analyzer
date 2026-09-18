"""Read-only export: real Rekordbox beat grid (PQTZ absolute-ms beat
timestamps) -> JSON, for the Mix Trainer's Pivot Match game (GAME 2).

Scope / guardrails:
    - Read-only. Never writes to master.db or any ANLZ file.
    - Reuses the exact same PQTZ read already used by
      export_pssi_boundaries_for_trainer_v1.py (pqtz.get_times()); does not
      recompute or interpolate beat positions from BPM.
    - Purpose: let the frontend snap a free-form overview click to the
      nearest REAL beat of Track A, instead of being limited by the
      overview canvas's pixel resolution.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from pyrekordbox.anlz import AnlzFile

ROOT = Path(__file__).resolve().parents[2]
SHARE_ROOT = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "share"
OUT_DIR = ROOT / "frontend" / "public" / "beatgrid"

TRACKS = {
    "running_in_circles": "C:/DJ_Ingestion/running_in_circles__dion_paola_aus_remix_.mp3",
    "escape_velocity": "C:/DJ_Ingestion/escape_velocity__ezequiel_arias_remix___free_download_.mp3",
}


def anlz_dat_path(analysis_data_path: str) -> Path:
    relative = analysis_data_path.lstrip("/")
    return (SHARE_ROOT / relative).with_suffix(".DAT")


def load_analysis_data_path(folder_path: str) -> str:
    from pyrekordbox import Rekordbox6Database
    from pyrekordbox.db6 import tables

    master_db = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "master.db"
    db = Rekordbox6Database(path=str(master_db), db_dir=str(master_db.parent))
    db.session.autoflush = False
    try:
        row = db.session.query(tables.DjmdContent).filter_by(FolderPath=folder_path).one()
        return str(row.AnalysisDataPath)
    finally:
        db.session.close()


def export_track(track_id: str, folder_path: str) -> dict:
    analysis_data_path = load_analysis_data_path(folder_path)
    dat = AnlzFile.parse_file(str(anlz_dat_path(analysis_data_path)))
    pqtz = dat.get_tag("PQTZ")
    beat_times = [float(t) for t in pqtz.get_times()]
    return {
        "track_id": track_id,
        "source": "pqtz_beat_grid",
        "n_beats": len(beat_times),
        "beat_times_seconds": beat_times,
    }


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for track_id, folder_path in TRACKS.items():
        payload = export_track(track_id, folder_path)
        out_path = OUT_DIR / f"{track_id}.json"
        out_path.write_text(json.dumps(payload), encoding="utf-8")
        print(f"{track_id}: {payload['n_beats']} beats -> {out_path}")


if __name__ == "__main__":
    main()
