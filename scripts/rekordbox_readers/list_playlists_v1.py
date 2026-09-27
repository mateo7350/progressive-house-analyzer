"""Read-only: list real Rekordbox playlists (name + track count), or
resolve one playlist's full ordered track list, for the Settings "import a
playlist into the Mix Trainer" picker.

Scope / guardrails:
    - Strictly read-only. Never writes to master.db.
    - Listing names/counts opens its own short-lived read-only session
      (does not modify src/rekordbox_db6_readonly.py, frozen) - same
      discipline as sync_track_registry_rekordbox_facts_v1.py (R5) and this
      session's other new exporters ("open your own extra query, don't
      touch the frozen reader"). Only lists real playlists
      (DjmdPlaylist.Attribute == 0) - excludes folders (Attribute == 1), so
      a folder like "Todo" never shows up as something pickable.
    - Resolving one playlist's entries reuses
      RekordboxDb6ReadOnly.resolve_named_playlist() (frozen, unmodified).

Usage:
    python scripts/rekordbox_readers/list_playlists_v1.py --json
    python scripts/rekordbox_readers/list_playlists_v1.py --playlist-name "Groove" --json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.rekordbox_db6_readonly import RekordboxDb6ReadOnly  # noqa: E402


def default_master_db() -> Path:
    return Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "master.db"


def list_playlists(master_db: Path) -> list[dict]:
    from pyrekordbox import Rekordbox6Database
    from pyrekordbox.db6 import tables

    db = Rekordbox6Database(path=str(master_db), db_dir=str(master_db.parent))
    db.session.autoflush = False
    try:
        rows = db.session.query(tables.DjmdPlaylist).filter_by(Attribute=0).all()
        out = []
        for row in rows:
            track_count = db.session.query(tables.DjmdSongPlaylist).filter_by(PlaylistID=row.ID).count()
            out.append({"name": str(row.Name), "trackCount": track_count})
        out.sort(key=lambda p: p["name"].lower())
        return out
    finally:
        db.session.close()


def resolve_playlist(playlist_name: str) -> dict:
    with RekordboxDb6ReadOnly() as reader:
        return reader.resolve_named_playlist(playlist_name)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--master-db", default=str(default_master_db()), type=Path)
    parser.add_argument("--playlist-name", default=None, help="If given, resolve this one playlist's full track list instead of listing all playlists.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON (default: human-readable).")
    args = parser.parse_args()

    if args.playlist_name:
        resolved = resolve_playlist(args.playlist_name)
        if args.json:
            print(json.dumps(resolved))
        else:
            print(f"{resolved['status']}: {len(resolved.get('entries', []))} entries")
            for e in resolved.get("entries", []):
                print(f"  {e}")
        return

    playlists = list_playlists(args.master_db)
    if args.json:
        print(json.dumps({"playlists": playlists}))
    else:
        for p in playlists:
            print(f"{p['name']}: {p['trackCount']} tracks")


if __name__ == "__main__":
    main()
