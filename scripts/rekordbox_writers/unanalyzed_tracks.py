"""Tracks in Rekordbox that have no PHA analysis yet - READ-ONLY.

Compares every row of DjmdContent (the full Rekordbox library) against the paths already known
by PHA's own three plan sources (old library, dev fixtures, new library - review_api.all_plans()),
same normalize_path() playlists_readonly.py already uses for the same kind of path comparison.
Never writes anything; the caller (review_api.py) owns opening/closing the pyrekordbox session,
same convention as playlists_readonly.read_rekordbox_playlists.
"""
from __future__ import annotations

from pathlib import Path

from playlists_readonly import normalize_path

# Below this, it's a drum-kit/sampler one-shot or loop (Rekordbox's own bundled Sampler presets are ~2-10s),
# not a DJ track that makes sense to run through the memory-cue pipeline. A real progressive house track is
# several minutes; this threshold only needs to clear "obviously not a track", not be precise.
MIN_TRACK_SECONDS = 60


def find_unanalyzed_tracks(session, tables, known_paths: set[str]) -> list[dict]:
    """[{content_id, path, title, artist}] for every DjmdContent row whose FolderPath (normalized) is not in
    ``known_paths`` - excluding rows that plainly aren't an analyzable local track: no path, a streaming
    reference instead of a file (e.g. "soundcloud:tracks:...", confirmed present in this library - the analysis
    pipeline needs a real local audio file), a path that no longer resolves on disk, or under
    MIN_TRACK_SECONDS (Rekordbox's own bundled sampler one-shots, confirmed ~7s each, would otherwise show up
    here too). Sorted by artist/title so the frontend list reads predictably."""
    rows = session.query(tables.DjmdContent).all()
    out = []
    for r in rows:
        path = str(r.FolderPath or "")
        if not path or normalize_path(path) in known_paths:
            continue
        if (r.Length or 0) < MIN_TRACK_SECONDS:
            continue
        if not Path(path).is_file():
            continue
        artist = r.Artist.Name if r.Artist is not None else None
        out.append({"content_id": str(r.ID), "path": path, "title": str(r.Title or ""), "artist": artist})
    out.sort(key=lambda t: ((t["artist"] or "").lower(), t["title"].lower()))
    return out
