"""The devserver's only way to WRITE data/track_registry.json.

frontend/devserver/registryWriter.ts runs this script (main .venv) instead of writing the JSON file itself, so all
registry rules - validation, the one identity rule (normalized audio path), the write lock and re-read-before-write -
live in one place: src/track_registry. The devserver still READS the file directly.

Usage: python track_registry_cli.py <command> [--registry-path P] [--new-library-dir D]   (JSON payload on stdin)

  register-import    {"sourcePlatform", "ingestMethod", "sourceUrl", "currentAudioPath", "title", "artist",
                      "rating"?, "color"?, "playlistName"?}
                     -> {"entry": {...}, "created": bool}
  attach-analysis    {"audioPath", "status", "trackId"?, "artifactDir"?, "analyzedAt"?}
                     (a missing key leaves that field alone, null clears it) -> {"entry": {...} | null}
  ground-truth-sync  {"registryTrackId"} -> {"groundTruth": {...}}

Output is one JSON object on stdout. Exit codes: 0 ok; 2 {"error": "conflict", "message"}; 3 {"error":
"not_found"}; 4 {"error": "not_analyzed"}; 1 unexpected failure (details on stderr, nothing half-written).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

from src.track_registry import (  # noqa: E402
    DEFAULT_REGISTRY_PATH,
    RegistryDuplicateTrackError,
    RegistrySourceConflictError,
    TrackRegistry,
)
import track_libraries as tl  # noqa: E402

NEW_LIBRARY_DIR = ROOT / "data" / "new_library_analysis"
EXIT_CONFLICT, EXIT_NOT_FOUND, EXIT_NOT_ANALYZED = 2, 3, 4


def register_import(registry: TrackRegistry, payload: dict) -> tuple[int, dict]:
    try:
        entry, created = registry.register_import(
            source_platform=payload["sourcePlatform"],
            ingest_method=payload["ingestMethod"],
            source_url=payload.get("sourceUrl") or None,
            current_audio_path=payload["currentAudioPath"],
            title=payload.get("title") or None,
            artist=payload.get("artist") or None,
            rating=payload.get("rating"),
            color=payload.get("color") or None,
            playlist_name=payload.get("playlistName") or None,
        )
    except (RegistrySourceConflictError, RegistryDuplicateTrackError) as exc:
        return EXIT_CONFLICT, {"error": "conflict", "message": str(exc)}
    return 0, {"entry": entry.to_dict(), "created": created}


def attach_analysis(registry: TrackRegistry, payload: dict, libraries_path: Path | None) -> tuple[int, dict]:
    patch = {name: payload[key] for key, name in (("trackId", "track_id"), ("artifactDir", "artifact_dir"),
                                                   ("analyzedAt", "analyzed_at")) if key in payload}
    entry = registry.attach_analysis_run(payload["audioPath"], status=payload["status"], **patch)
    # 2026-10-14: the track just got a real track_id (its first one, or re-analysis keeping the same one) - if the
    # user had already put its "sin analizar" row in a library, move that assignment onto the real decision_key()
    # now that one exists, instead of leaving it orphaned under the old registry_<id> key (see
    # track_libraries.migrate_registry_key's own docstring for why).
    track_id = patch.get("track_id")
    if entry is not None and track_id:
        tl.migrate_registry_key(entry.registry_track_id, f"pha_{track_id}", libraries_path)
    return 0, {"entry": entry.to_dict() if entry is not None else None}


def ground_truth_sync(registry: TrackRegistry, payload: dict, new_library_dir: Path) -> tuple[int, dict]:
    registry_track_id = payload["registryTrackId"]
    entry = registry.get_track(registry_track_id)
    if entry is None:
        return EXIT_NOT_FOUND, {"error": "not_found", "registryTrackId": registry_track_id}
    track_id = entry.analysis.track_id
    if not track_id:
        return EXIT_NOT_ANALYZED, {"error": "not_analyzed", "registryTrackId": registry_track_id}
    gt_file = new_library_dir / track_id / "section_ground_truth.json"
    exists = gt_file.is_file()
    boundary_count = None
    if exists:  # read-only: never writes the ground-truth file
        boundaries = json.loads(gt_file.read_text(encoding="utf-8")).get("boundaries")
        boundary_count = len(boundaries) if isinstance(boundaries, list) else 0
    updated = registry.refresh_ground_truth_status(
        registry_track_id,
        ground_truth_path=f"data/new_library_analysis/{track_id}/section_ground_truth.json",
        exists=exists,
        boundary_count=boundary_count,
    )
    return 0, {"groundTruth": updated.ground_truth.to_dict()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write data/track_registry.json on behalf of the devserver.")
    parser.add_argument("command", choices=("register-import", "attach-analysis", "ground-truth-sync"))
    parser.add_argument("--registry-path", type=Path, default=DEFAULT_REGISTRY_PATH)
    parser.add_argument("--new-library-dir", type=Path, default=NEW_LIBRARY_DIR)
    parser.add_argument("--libraries-path", type=Path, default=None, help="data/track_libraries.json override, tests only")
    args = parser.parse_args(argv)
    # UTF-8 both ways regardless of the Windows console code page (titles with accents/ñ must survive the pipe).
    sys.stdout.reconfigure(encoding="utf-8")
    payload = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    registry = TrackRegistry.load(args.registry_path)
    if args.command == "register-import":
        code, out = register_import(registry, payload)
    elif args.command == "attach-analysis":
        code, out = attach_analysis(registry, payload, args.libraries_path)
    else:
        code, out = ground_truth_sync(registry, payload, args.new_library_dir)
    sys.stdout.write(json.dumps(out, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
