"""Playlist groups for "Para revisar" and "Vocales" - READ-ONLY.

* Rekordbox playlists come from master.db (DjmdPlaylist + DjmdSongPlaylist, through a pyrekordbox session that is only
  ever queried, never flushed or committed). Folders give the path ("Carpeta > Playlist"); smart lists (no stored links)
  and folders themselves are not groups. This module NEVER writes playlists (or anything) to Rekordbox.
* Tracks not imported into Rekordbox yet are grouped by name, label "Sin importar a Rekordbox": first by the
  Registry's own discover_classification.playlist_name (2026-10-07, Discover "Fase 2" point 3 - the playlist
  chosen in Settings at import time, the one "Enviar a Rekordbox" would actually use); a track with no
  playlist_name there falls back to the OLD lookup (which PHA download .m3u8, under frontend/.local/playlists,
  it is listed in) - so a track registered before this feature existed, or imported with no playlist chosen,
  keeps showing up exactly as before. Never both at once for the same track.
* Everything else -> "Sin playlist". A track can be in several groups.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from pha_cue_identity_v1 import es_cue_de_pha

ROOT = Path(__file__).resolve().parents[2]
LOCAL_DIR = ROOT / "frontend" / ".local"
REGISTRY_PATH = ROOT / "data" / "track_registry.json"
NO_PLAYLIST = {"id": "none", "name": "Sin playlist", "kind": "none", "label": "Sin playlist"}
UNIMPORTED_LABEL = "Sin importar a Rekordbox"
PLAYLIST_ATTRIBUTE, FOLDER_ATTRIBUTE = 0, 1


def normalize_path(p: str | None) -> str:
    return str(p or "").replace("\\", "/").rstrip("/").lower()


def playlist_paths(session, tables) -> tuple[dict[str, str], dict[str, str]]:
    """({playlist id: path}, {folder id: path}) for every normal playlist, empty ones too, and every folder; the path
    is "Folder > Playlist". Smart lists are left out: nothing can be added to them. Query-only."""
    by_id = {str(r.ID): r for r in session.query(tables.DjmdPlaylist).all() if not getattr(r, "rb_local_deleted", 0)}

    def path_of(r) -> str:
        names, seen = [], set()
        while r is not None and str(r.ID) not in seen:
            seen.add(str(r.ID))
            names.append(str(r.Name))
            r = by_id.get(str(r.ParentID))
        return " > ".join(reversed(names))

    playlists = {i: path_of(r) for i, r in by_id.items() if int(r.Attribute) == PLAYLIST_ATTRIBUTE}
    folders = {i: path_of(r) for i, r in by_id.items() if int(r.Attribute) == FOLDER_ATTRIBUTE}
    return playlists, folders


def read_rekordbox_playlists(session, tables) -> list[dict]:
    """[{id, name, path, content_ids}] for every normal playlist that has tracks, in the playlist's own order.
    Query-only."""
    rows = session.query(tables.DjmdPlaylist).all()
    by_id = {str(r.ID): r for r in rows}

    def path_of(r) -> str:
        names, seen = [], set()
        while r is not None and str(r.ID) not in seen:
            seen.add(str(r.ID))
            names.append(str(r.Name))
            r = by_id.get(str(r.ParentID))
        return " > ".join(reversed(names))

    links: dict[str, list[str]] = {}
    for l in sorted(session.query(tables.DjmdSongPlaylist).all(), key=lambda l: int(getattr(l, "TrackNo", 0) or 0)):
        links.setdefault(str(l.PlaylistID), []).append(str(l.ContentID))
    out = []
    for r in sorted(rows, key=lambda r: (int(r.Seq or 0), str(r.Name))):
        if int(r.Attribute) == PLAYLIST_ATTRIBUTE and links.get(str(r.ID)):
            out.append({"id": str(r.ID), "name": str(r.Name), "path": path_of(r), "content_ids": links[str(r.ID)]})
    return out


CUE_COLOR_NAMES = ("pink", "red", "orange", "yellow", "green", "aqua", "blue", "purple")  # DjmdCue.Color 0-7
SMART_ATTRIBUTE = 4


def _alive(row) -> bool:
    return not getattr(row, "rb_local_deleted", 0)


def _number(value, low: int, high: int) -> int | None:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if low <= n <= high else None


def _date(value) -> str | None:
    """YYYY-MM-DD of a Rekordbox date field, or None when it is empty or not a date."""
    text = str(value or "")[:10]
    return text if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) else None


def read_playlist_view(session, tables, fix_text=lambda s: s) -> dict:
    """What the playlist screen shows, as Rekordbox has it. Query-only.

    ``tree``: every folder and playlist, siblings in Rekordbox's order, each playlist with its ContentIDs in TrackNo
    order (a smart playlist stores none). ``tracks``: {ContentID: data and memory cues} for the whole collection."""
    nodes = [r for r in session.query(tables.DjmdPlaylist).all() if _alive(r)]
    links: dict[str, list[str]] = {}
    for l in sorted(session.query(tables.DjmdSongPlaylist).all(), key=lambda l: int(l.TrackNo or 0)):
        if _alive(l):
            links.setdefault(str(l.PlaylistID), []).append(str(l.ContentID))
    cues: dict[str, list[dict]] = {}
    for c in session.query(tables.DjmdCue).filter(tables.DjmdCue.Kind == 0).order_by(tables.DjmdCue.InMsec).all():
        if _alive(c):
            index = _number(c.Color, 0, 7)
            comment = str(c.Comment or "")
            cues.setdefault(str(c.ContentID), []).append({"ms": int(c.InMsec), "color": None if index is None else CUE_COLOR_NAMES[index],
                                                          # PHA's own state code is not for reading on screen
                                                          "comment": "" if es_cue_de_pha(comment) else comment})
    tracks = {}
    for c in session.query(tables.DjmdContent).all():
        if not _alive(c):
            continue
        cid, color = str(c.ID), _number(c.ColorID, 1, 8)
        tracks[cid] = {
            "artist": fix_text(str(c.ArtistName or "")), "title": fix_text(str(c.Title or "")),
            "bpm": round(int(c.BPM) / 100, 2) if c.BPM else None, "key": str(c.KeyName) if c.KeyName else None,
            "rating": _number(c.Rating, 0, 5), "color": None if color is None else CUE_COLOR_NAMES[color - 1],
            "durationSeconds": int(c.Length) if c.Length else None, "path": str(c.FolderPath or ""),
            "cues": cues.get(cid, []),
            # StockDate is Rekordbox's own "added to the collection" day (the file's own date is DateCreated)
            "addedDate": _date(getattr(c, "StockDate", None)),
        }
    kinds = {FOLDER_ATTRIBUTE: "folder", SMART_ATTRIBUTE: "smart", PLAYLIST_ATTRIBUTE: "playlist"}
    known = {str(r.ID) for r in nodes}
    tree = [{"id": str(r.ID), "name": fix_text(str(r.Name)), "kind": kinds.get(int(r.Attribute), "playlist"),
             "parentId": str(r.ParentID) if str(r.ParentID) in known else None,
             "contentIds": [c for c in links.get(str(r.ID), []) if c in tracks]}
            for r in sorted(nodes, key=lambda r: (int(r.Seq or 0), str(r.Name)))]
    return {"tree": tree, "tracks": tracks}


def read_m3u8_playlists(directory: Path | None = None) -> dict[str, list[str]]:
    """{playlist name: [normalized audio paths]} from the .m3u8 files (comment lines skipped)."""
    directory = Path(directory) if directory else LOCAL_DIR / "playlists"
    out: dict[str, list[str]] = {}
    if directory.is_dir():
        for f in sorted(directory.glob("*.m3u8")):
            out[f.stem] = [normalize_path(l.strip()) for l in f.read_text(encoding="utf-8").splitlines() if l.strip() and not l.strip().startswith("#")]
    return out


def read_registry_playlist_names(registry_path: Path | None = None) -> dict[str, str]:
    """{normalized audio path: discover_classification.playlist_name} for every Registry entry that has one -
    read-only, tolerant of a missing/unreadable/pre-Fase-1 file (returns {}, never raises)."""
    p = Path(registry_path) if registry_path else REGISTRY_PATH
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for entry in doc.get("tracks", {}).values():
        name = (entry.get("discover_classification") or {}).get("playlist_name")
        path = (entry.get("path") or {}).get("current_audio_path")
        if name and path:
            out[normalize_path(path)] = name
    return out


def assign_groups(tracks: list[dict], rb_playlists: list[dict], m3u8: dict[str, list[str]],
                  registry_playlist_names: dict[str, str] | None = None) -> tuple[list[dict], dict[str, list[str]]]:
    """tracks: [{key, content_id, path, in_rekordbox}] -> (groups, {track key: [group ids]}).

    Group = {id, name, kind: rekordbox|registry|m3u8|none, label, total}. Order: Rekordbox playlists by path, then not-yet-imported
    groups (Registry playlist_name, or
    the old .m3u8 fallback), then "Sin playlist" last.

    ``registry_playlist_names``: {normalized audio path: playlist_name} (see read_registry_playlist_names) -
    checked BEFORE the .m3u8 lookup for a not-yet-imported track; a track with no entry there (or none at all)
    falls through to .m3u8 exactly as before 2026-10-07, so nothing already grouped there ever disappears.
    """
    by_content: dict[str, list[dict]] = {}
    for pl in rb_playlists:
        for cid in pl["content_ids"]:
            by_content.setdefault(str(cid), []).append(pl)
    membership: dict[str, list[str]] = {}
    groups: dict[str, dict] = {}

    def add(key: str, group: dict):
        g = groups.setdefault(group["id"], {**group, "total": 0})
        g["total"] += 1
        membership.setdefault(key, []).append(group["id"])

    for t in tracks:
        placed = False
        if t.get("in_rekordbox"):
            for pl in by_content.get(str(t.get("content_id")), []):
                add(t["key"], {"id": f"rb:{pl['id']}", "name": pl["path"], "kind": "rekordbox", "label": pl["path"]})
                placed = True
        else:
            p = normalize_path(t.get("path"))
            registry_name = (registry_playlist_names or {}).get(p)
            if registry_name:
                add(t["key"], {"id": f"registry:{registry_name}", "name": registry_name, "kind": "registry", "label": f"{registry_name} · {UNIMPORTED_LABEL}"})
                placed = True
            else:
                for name, paths in m3u8.items():
                    if p in paths:
                        add(t["key"], {"id": f"m3u8:{name}", "name": name, "kind": "m3u8", "label": f"{name} · {UNIMPORTED_LABEL}"})
                        placed = True
        if not placed:
            add(t["key"], dict(NO_PLAYLIST))
    for pl in rb_playlists:
        group = groups.get(f"rb:{pl['id']}")
        if group is not None:
            position = {str(cid): i for i, cid in enumerate(pl["content_ids"])}
            members = [t for t in tracks if t.get("in_rekordbox") and str(t.get("content_id")) in position]
            group["keys"] = [t["key"] for t in sorted(members, key=lambda t: position[str(t["content_id"])])]
            group["rekordboxTotal"] = len(position)
    rank = {"rekordbox": 1, "registry": 2, "m3u8": 2, "none": 3}
    ordered = sorted(groups.values(), key=lambda g: (rank[g["kind"]], g["name"].lower()))
    return ordered, membership
