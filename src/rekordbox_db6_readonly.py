"""Fail-closed, read-only DB6 resolution helpers for the Rekordbox pipeline."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from pyrekordbox import Rekordbox6Database
from pyrekordbox.db6 import tables


def normalize_folder_path(path: str | Path) -> str:
    """Return an absolute Windows path in Rekordbox's slash form."""
    return Path(path).resolve(strict=False).as_posix()


def default_master_db() -> Path:
    return Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "master.db"


class RekordboxDb6ReadOnly:
    """Exact FolderPath reader. This class never adds, updates, deletes, or commits."""

    def __init__(self, master_db: str | Path | None = None):
        self.path = Path(master_db) if master_db is not None else default_master_db()
        self.db: Rekordbox6Database | None = None

    def __enter__(self) -> "RekordboxDb6ReadOnly":
        if not self.path.is_file():
            raise FileNotFoundError(self.path)
        self.db = Rekordbox6Database(path=self.path, db_dir=self.path.parent)
        self.db.session.autoflush = False
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        if self.db is not None:
            self.db.session.close()
            self.db = None

    def resolve_track(self, folder_path: str | Path) -> dict[str, Any]:
        """Return MATCH_NOT_FOUND, MATCH_AMBIGUOUS, or an exact MATCH_OK record."""
        if self.db is None:
            raise RuntimeError("Reader is not open")
        normalized = normalize_folder_path(folder_path)
        matches = self.db.session.query(tables.DjmdContent).filter_by(FolderPath=normalized).all()
        if len(matches) == 0:
            return {"status": "MATCH_NOT_FOUND", "folder_path": normalized, "match_count": 0}
        if len(matches) > 1:
            return {"status": "MATCH_AMBIGUOUS", "folder_path": normalized, "match_count": len(matches)}
        track = matches[0]
        return {"status": "MATCH_OK", "folder_path": normalized, "match_count": 1,
                "content_id": str(track.ID), "title": track.Title, "artist": track.ArtistName,
                "current_rating": int(track.Rating)}

    def read_track_state(self, content_id: str | int) -> dict[str, Any]:
        """Read the current Rating and memory-cue count for an existing ContentID."""
        if self.db is None:
            raise RuntimeError("Reader is not open")
        track = self.db.session.query(tables.DjmdContent).filter_by(ID=str(content_id)).one()
        cues = self.db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all()
        return {"content_id": str(track.ID), "current_rating": int(track.Rating),
                "current_memory_cues": sum(int(cue.Kind) == 0 for cue in cues)}

    def resolve_named_playlist(self, name: str) -> dict[str, Any]:
        """Read one normal playlist and its ordered content rows, never mutating DB6."""
        if self.db is None:
            raise RuntimeError("Reader is not open")
        playlists = self.db.session.query(tables.DjmdPlaylist).filter_by(Name=name).all()
        if len(playlists) != 1:
            return {"status": "PLAYLIST_NOT_FOUND" if not playlists else "PLAYLIST_AMBIGUOUS",
                    "playlist_name": name, "match_count": len(playlists), "entries": []}
        playlist = playlists[0]
        links = (self.db.session.query(tables.DjmdSongPlaylist)
                 .filter_by(PlaylistID=playlist.ID)
                 .order_by(tables.DjmdSongPlaylist.TrackNo, tables.DjmdSongPlaylist.ID).all())
        entries = []
        for link in links:
            tracks = self.db.session.query(tables.DjmdContent).filter_by(ID=link.ContentID).all()
            if len(tracks) != 1:
                entries.append({"status": "CONTENT_NOT_FOUND" if not tracks else "CONTENT_AMBIGUOUS",
                                "playlist_track_no": int(link.TrackNo), "content_id": str(link.ContentID)})
                continue
            track = tracks[0]
            folder_path = str(track.FolderPath)
            entries.append({"status": "ENTRY_OK", "playlist_track_no": int(link.TrackNo),
                            "content_id": str(track.ID), "title": str(track.Title or ""),
                            "artist": str(track.ArtistName or ""), "folder_path": folder_path,
                            "path_exists": Path(folder_path).is_file()})
        return {"status": "PLAYLIST_OK", "playlist_name": name, "playlist_id": str(playlist.ID),
                "match_count": 1, "entries": entries}
