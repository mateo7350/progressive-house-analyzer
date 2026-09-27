"""Registers ONE already-known real Rekordbox track into the Track
Registry, then syncs its real anlz_available/waveform_usable facts -
generalizing the "old library" registration path for a track that never
went through the New Official Library analysis pipeline (so
backfill_track_registry_v1.py / backfill_all_new_library_tracks_track_registry_v1.py,
both keyed by data/new_library_analysis/<id>/summary.json, don't apply).

Takes the track's facts as plain CLI arguments (content_id, folder_path,
title, artist) rather than re-resolving a whole playlist itself - the
caller (the Settings library-backfill job) already has these from a single
earlier list_playlists_v1.py --playlist-name call, and registers tracks one
at a time as it works through its queue.

Uses content_id (the real Rekordbox ContentID) as analysis.trackId - the
stable, unique-per-track identity every real Trainer loader fetches static
JSON by, playing the exact same role the Bandcamp pipeline's sha256 slug
does for New Official Library tracks.

Scope / guardrails:
    - Writes ONLY to data/track_registry.json, via TrackRegistry's own
      access layer. Never master.db, never any ANLZ file directly - the
      real anlz/waveform facts come from
      sync_track_registry_rekordbox_facts_v1.sync_registry_track()
      (imported, unmodified - same logic R5 already uses everywhere else).
    - Idempotent by analysis.trackId (content_id): an already-registered
      track is reported, not re-created (still gets a fresh facts sync).

Usage:
    python scripts/product/register_rekordbox_track_v1.py --content-id 41335539 \
        --folder-path "C:/MediaHuman/Segunda tanda/Santi Mossman.wav" --title "Exitz" --artist "Santi Mossman"
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.track_registry import DEFAULT_REGISTRY_PATH, RegistryDuplicateTrackError, TrackRegistry  # noqa: E402


def _load_sync_module():
    spec = importlib.util.spec_from_file_location(
        "sync_track_registry_rekordbox_facts_v1",
        ROOT / "scripts" / "rekordbox_readers" / "sync_track_registry_rekordbox_facts_v1.py",
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def register_one(
    registry_path: Path,
    *,
    content_id: str,
    folder_path: str,
    title: str | None,
    artist: str | None,
    path_exists: bool,
    playlist_name: str,
) -> dict:
    registry = TrackRegistry.load(registry_path)
    analysis_track_id = content_id

    # Already known either by this ContentID or - the one identity rule - by the same audio file (normalized path),
    # e.g. a New Library track analyzed under its own sha id. Never register the same file twice.
    existing = registry.find_by_analysis_track_id(analysis_track_id) or registry.find_by_audio_path(folder_path)
    entry = None
    if existing is None:
        try:
            entry = registry.register_track(
                source_platform="rekordbox_existing",
                ingest_method="rekordbox_scan",
                current_audio_path=folder_path,
                source_url=None,
                original_audio_path=folder_path,
                path_status="OK" if path_exists else "MISSING",
                metadata={"title": title, "artist": artist, "duration_seconds": None, "bpm": None, "key": None},
            )
        except RegistryDuplicateTrackError as dup:  # registered by another writer since our load()
            existing = dup.existing
    if entry is not None:
        registry.update_analysis_state(entry.registry_track_id, status="READY", track_id=analysis_track_id, artifact_dir=None)
        registry.set_notes(
            entry.registry_track_id,
            f"Old-library playlist backfill ({playlist_name!r}): analysis.trackId is the real Rekordbox "
            "ContentID, not a New Library sha256 hash - no data/new_library_analysis/ artifact exists for "
            "this track. analysis.status=READY records that this track's real audio + Rekordbox metadata "
            "are already usable, not that any PHA analysis pipeline ran.",
        )
        registry_track_id = entry.registry_track_id
        action = "CREATED"
    else:
        registry_track_id = existing.registry_track_id
        # The existing entry's own analysis id (the ContentID, a New Library sha id or a legacy Trainer slug): the
        # caller must export the Trainer artifacts under THIS id, the one the Trainer looks them up by.
        analysis_track_id = existing.analysis.track_id or analysis_track_id
        action = "ALREADY_REGISTERED"

    sync_mod = _load_sync_module()
    sync_report = sync_mod.sync_registry_track(registry_path, registry_track_id)

    return {
        "action": action,
        "registryTrackId": registry_track_id,
        "analysisTrackId": analysis_track_id,
        "title": title,
        "artist": artist,
        "rekordboxSync": sync_report,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--content-id", required=True)
    parser.add_argument("--folder-path", required=True)
    parser.add_argument("--title", default=None)
    parser.add_argument("--artist", default=None)
    parser.add_argument("--path-missing", action="store_true", help="Set if the caller already knows the audio file doesn't exist on disk.")
    parser.add_argument("--playlist-name", required=True)
    parser.add_argument("--registry-path", default=str(DEFAULT_REGISTRY_PATH), type=Path)
    args = parser.parse_args()

    report = register_one(
        args.registry_path,
        content_id=args.content_id,
        folder_path=args.folder_path,
        title=args.title,
        artist=args.artist,
        path_exists=not args.path_missing,
        playlist_name=args.playlist_name,
    )
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
