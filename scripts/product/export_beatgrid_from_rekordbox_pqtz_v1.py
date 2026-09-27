"""Read-only export: real Rekordbox beat grid (PQTZ absolute-ms beat
timestamps) -> JSON, generalized from
scripts/research_archive/export_beatgrid_for_trainer_v1.py (hardcoded to
the two legacy Trainer tracks) to work for any track registered in the
Track Registry, resolved by its own path.currentAudioPath - no dependency
on data/new_library_analysis/ (unlike the *_for_new_library_v1.py family),
so this works for old-library tracks that never went through that pipeline
too, as long as they're actually imported into Rekordbox.

Scope / guardrails (identical to the legacy script):
    - Read-only. Never writes to master.db or any ANLZ file.
    - Reuses the exact same PQTZ read (pqtz.get_times()) - does not
      recompute or interpolate beat positions from BPM.

Usage:
    python scripts/product/export_beatgrid_from_rekordbox_pqtz_v1.py --track-id <analysis_track_id>
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.rekordbox_db6_readonly import normalize_folder_path  # noqa: E402
from src.track_registry import DEFAULT_REGISTRY_PATH, TrackRegistry  # noqa: E402

OUT_DIR = ROOT / "frontend" / "public" / "beatgrid"


def anlz_dat_path(analysis_data_path: str, share_root: Path) -> Path:
    relative = analysis_data_path.lstrip("/")
    return (share_root / relative).with_suffix(".DAT")


def load_analysis_data_path(folder_path: str) -> str:
    import os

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
    import os

    from pyrekordbox.anlz import AnlzFile

    share_root = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "share"
    analysis_data_path = load_analysis_data_path(folder_path)
    dat = AnlzFile.parse_file(str(anlz_dat_path(analysis_data_path, share_root)))
    pqtz = dat.get_tag("PQTZ")
    beat_times = [float(t) for t in pqtz.get_times()]
    return {"track_id": track_id, "source": "pqtz_beat_grid", "n_beats": len(beat_times), "beat_times_seconds": beat_times}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--track-id", required=True, help="analysis.trackId (Track Registry key), not registryTrackId.")
    parser.add_argument("--registry-path", default=str(DEFAULT_REGISTRY_PATH), type=Path)
    args = parser.parse_args()

    registry = TrackRegistry.load(args.registry_path)
    entry = registry.find_by_analysis_track_id(args.track_id)
    if entry is None:
        raise FileNotFoundError(f"No Track Registry entry with analysis.trackId={args.track_id!r} - register it first.")
    folder_path = normalize_folder_path(entry.path.current_audio_path)

    payload = export_track(args.track_id, folder_path)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"{args.track_id}.json"
    out_path.write_text(json.dumps(payload), encoding="utf-8")
    print(f"{args.track_id}: {payload['n_beats']} beats -> {out_path}")


if __name__ == "__main__":
    main()
