"""R6: targeted, explicit Track Registry backfill for the real Mix Trainer
tracks (running_in_circles, escape_velocity) ONLY - not a general Rekordbox
library migration (see docs/TRACK_REGISTRY_V1_DESIGN.md section 16's
explicit "V1 does NOT need to migrate the whole Old Library" non-goal,
which this script deliberately respects).

Scope contract:
    - Registers exactly the two tracks below - the real audio these two
      already-shipped Trainer export pipelines (quadrature-grid,
      beatgrid, half-quadrature-grid, pssi-boundaries, rekordbox-data
      under frontend/public/) were built from. The two (slug ->
      real Rekordbox FolderPath) pairs are copied verbatim from
      scripts/rekordbox_readers/export_rekordbox_waveform_for_trainer_v1.py's
      own TRACKS_TO_EXPORT constant - kept identical on purpose, never
      diverged, so both scripts describe the same two tracks.
    - Reads ONLY frontend/public/rekordbox-data/<slug>.json for real,
      already-decoded metadata (title/artist/bpm/key/duration) - never
      re-reads Rekordbox itself. Populating rekordbox.importedStatus/
      contentId/anlzAvailable/waveformUsable is NOT this script's job -
      that is scripts/rekordbox_readers/sync_track_registry_rekordbox_facts_v1.py
      (R5), reused as-is, run separately (see this script's own
      instructions printed on completion).
    - These two tracks have no New Official Library analysis artifact
      (they predate that pipeline entirely) - analysis.trackId is set to
      the Trainer export slug itself (the identity every real Trainer
      loader already fetches JSON by), NOT a sha256 hash, and
      analysis.artifactDir is left null (there is no
      data/new_library_analysis/<slug>/ directory - the slug resolves
      frontend/public/*/<slug>.json exports instead, which this Registry
      entry's `notes` field records explicitly for future readers).
      analysis.status = READY is a recorded FACT (these exports already
      exist and are already used by the shipped app), never a re-run of
      any analysis - this script performs zero computation.
    - registryTrackId is always a fresh uuid4 (via the standard
      register_track()) - never the slug, never reused as identity.
    - Idempotent by analysis.trackId (find_by_analysis_track_id), same
      discipline as scripts/product/backfill_track_registry_v1.py (R2).

Usage:
    python scripts/product/backfill_trainer_tracks_track_registry_v1.py --dry-run
    python scripts/product/backfill_trainer_tracks_track_registry_v1.py --apply

Default is --dry-run if neither flag is given.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.track_registry import DEFAULT_REGISTRY_PATH, TrackRegistry  # noqa: E402

# Copied verbatim from
# scripts/rekordbox_readers/export_rekordbox_waveform_for_trainer_v1.py's
# own TRACKS_TO_EXPORT - the real Rekordbox FolderPath for each track,
# confirmed to still exist on disk (Test-Path, this turn).
TRACKS_TO_REGISTER = {
    "running_in_circles": "C:/DJ_Ingestion/running_in_circles__dion_paola_aus_remix_.mp3",
    "escape_velocity": "C:/DJ_Ingestion/escape_velocity__ezequiel_arias_remix___free_download_.mp3",
}

REKORDBOX_DATA_DIR = ROOT / "frontend" / "public" / "rekordbox-data"

LEGACY_PIPELINE_NOTE = (
    "R6 legacy Trainer backfill: this track predates the New Official "
    "Library / Track Registry pipeline entirely. analysis.trackId is the "
    "Trainer static-export slug (frontend/public/{quadrature-grid,beatgrid,"
    "half-quadrature-grid,pssi-boundaries,rekordbox-data}/<slug>.json), not "
    "a New Library sha256 hash - there is no data/new_library_analysis/ "
    "artifact directory for it. analysis.status=READY records that these "
    "real exports already exist and are already used by the shipped app - "
    "no analysis was run or re-run to produce this entry."
)


class BackfillConflictError(RuntimeError):
    pass


@dataclass
class ComputedFacts:
    slug: str
    current_audio_path: str
    audio_exists: bool
    title: Optional[str]
    artist: Optional[str]
    bpm: Optional[float]
    key: Optional[str]
    duration_seconds: Optional[float]


def compute_facts(slug: str, audio_path: str) -> ComputedFacts:
    rekordbox_data_path = REKORDBOX_DATA_DIR / f"{slug}.json"
    if not rekordbox_data_path.exists():
        raise FileNotFoundError(
            f"No real Rekordbox export found for slug={slug!r} at {rekordbox_data_path} - "
            "cannot backfill a track with no existing real data."
        )
    with open(rekordbox_data_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    meta = data.get("meta", {})

    return ComputedFacts(
        slug=slug,
        current_audio_path=audio_path,
        audio_exists=Path(audio_path).exists(),
        title=meta.get("title"),
        artist=meta.get("artist"),
        bpm=meta.get("bpm"),
        key=meta.get("key"),
        duration_seconds=meta.get("duration_seconds"),
    )


def _facts_as_dict(facts: ComputedFacts) -> dict:
    return {
        "registryTrackId": "<not yet assigned - generated by register_track()>",
        "analysis.trackId": facts.slug,
        "source.sourcePlatform": "rekordbox_existing",
        "source.ingestMethod": "rekordbox_scan",
        "path.currentAudioPath": facts.current_audio_path,
        "path.status": "OK" if facts.audio_exists else "MISSING",
        "metadata.title": facts.title,
        "metadata.artist": facts.artist,
        "metadata.bpm": facts.bpm,
        "metadata.key": facts.key,
        "metadata.durationSeconds": facts.duration_seconds,
        "analysis.status": "READY",
        "analysis.artifactDir": None,
        "groundTruth.status": "NONE",
        "rekordbox.importedStatus": "UNKNOWN (populate via R5 sync separately)",
    }


def _validate_existing_matches(existing, facts: ComputedFacts) -> None:
    if existing.path.current_audio_path != facts.current_audio_path:
        raise BackfillConflictError(
            f"Existing Registry entry {existing.registry_track_id!r} has analysis.trackId="
            f"{facts.slug!r} but path {existing.path.current_audio_path!r}, which does not "
            f"match this run's real FolderPath ({facts.current_audio_path!r}). Refusing to "
            "treat this as the same track."
        )


def backfill_one(registry: TrackRegistry, slug: str, audio_path: str, *, apply: bool) -> tuple[dict, bool]:
    facts = compute_facts(slug, audio_path)

    existing = registry.find_by_analysis_track_id(slug)
    if existing is not None:
        _validate_existing_matches(existing, facts)
        return ({"action": "ALREADY_REGISTERED", "registryTrackId": existing.registry_track_id, "slug": slug}, False)

    same_audio = registry.find_by_audio_path(facts.current_audio_path)  # the one identity rule (normalized path)
    if same_audio is not None:
        return ({"action": "ALREADY_REGISTERED_SAME_AUDIO", "registryTrackId": same_audio.registry_track_id, "slug": slug,
                 "existingAnalysisTrackId": same_audio.analysis.track_id}, False)

    if not apply:
        report = _facts_as_dict(facts)
        report["action"] = "WOULD_CREATE (dry-run, nothing written)"
        return report, False

    entry = registry.register_track(
        source_platform="rekordbox_existing",
        ingest_method="rekordbox_scan",
        current_audio_path=facts.current_audio_path,
        source_url=None,
        original_audio_path=facts.current_audio_path,
        path_status="OK" if facts.audio_exists else "MISSING",
        metadata={
            "title": facts.title,
            "artist": facts.artist,
            "duration_seconds": facts.duration_seconds,
            "bpm": facts.bpm,
            "key": facts.key,
        },
    )
    registry.update_analysis_state(entry.registry_track_id, status="READY", track_id=facts.slug, artifact_dir=None)
    registry.set_notes(entry.registry_track_id, LEGACY_PIPELINE_NOTE)

    final_entry = registry.get_track(entry.registry_track_id)
    return (
        {"action": "CREATED", "registryTrackId": final_entry.registry_track_id, "slug": slug, "entry": final_entry.to_dict()},
        True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry-path", default=str(DEFAULT_REGISTRY_PATH), type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Default. Compute and print, write nothing.")
    mode.add_argument("--apply", action="store_true", help="Actually create the Registry entries.")
    args = parser.parse_args()

    apply = bool(args.apply) and not args.dry_run

    registry = TrackRegistry.load(args.registry_path)
    reports = []
    for slug, audio_path in TRACKS_TO_REGISTER.items():
        try:
            report, created = backfill_one(registry, slug, audio_path, apply=apply)
        except (FileNotFoundError, BackfillConflictError) as exc:
            report, created = {"action": "ERROR", "slug": slug, "error": str(exc)}, False
        reports.append(report)

    print(json.dumps(reports, indent=2, default=str))
    if not apply:
        print("\n(dry-run - no changes written; re-run with --apply to persist)")
    else:
        print(
            "\nNext step (separate, not run by this script): sync real Rekordbox facts for these "
            "entries with scripts/rekordbox_readers/sync_track_registry_rekordbox_facts_v1.py --all "
            "(run under .venv-rekordbox-audit)."
        )


if __name__ == "__main__":
    main()
