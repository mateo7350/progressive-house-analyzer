"""R5: strictly read-only Rekordbox -> Track Registry fact sync.

Refreshes rekordbox.importedStatus / contentId / anlzAvailable /
waveformUsable / lastVerifiedAt on existing Track Registry entries by
reading the real Rekordbox master.db. Rekordbox remains the external
source of truth; the Registry only ever caches what this script observed,
timestamped.

Scope contract (all guardrails this script itself enforces or respects):
    - STRICTLY READ-ONLY. This file never calls session.add/add_all/merge/
      delete/commit/flush anywhere - verified both by not writing such a
      call anywhere in this module (grep-checkable) and by
      enforce_read_only(), which makes those calls raise on the open
      session if anything ever tried them, rather than relying on
      discipline alone. Writes ONLY ever go to data/track_registry.json,
      via src.track_registry's own access layer (update_rekordbox_identity)
      - never to master.db, never to any ANLZ/XML file, never a
      playlist/cue/writer helper of any kind.
    - Reuses the frozen src.rekordbox_db6_readonly.RekordboxDb6ReadOnly for
      path matching, unmodified - never a second, competing matching
      strategy. Matching is exact normalized FolderPath only (that class's
      own MATCH_OK/MATCH_NOT_FOUND/MATCH_AMBIGUOUS contract) - no fuzzy
      artist/title matching, ever. Ambiguous matches are reported as
      UNKNOWN, never guessed at.
    - Reads DjmdContent.AnalysisDataPath directly (the frozen reader
      doesn't expose it) via the SAME already-open read-only session,
      mirroring the "open your own extra query, don't touch the frozen
      reader" precedent already established in
      scripts/rekordbox_readers/export_rekordbox_waveform_for_trainer_v1.py.
    - Run this under .venv-rekordbox-audit (the only venv with pyrekordbox
      installed), same as every other script in scripts/rekordbox_readers/.

Usage:
    python scripts/rekordbox_readers/sync_track_registry_rekordbox_facts_v1.py --track-id <registryTrackId>
    python scripts/rekordbox_readers/sync_track_registry_rekordbox_facts_v1.py --all
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.rekordbox_db6_readonly import RekordboxDb6ReadOnly  # noqa: E402
from src.track_registry import DEFAULT_REGISTRY_PATH, TrackRegistry  # noqa: E402


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def share_root() -> Path:
    return Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "share"


def enforce_read_only(session) -> None:
    """Belt-and-suspenders: makes the given SQLAlchemy session raise if
    anything ever calls a write/flush method through it. This script's own
    code never calls any of these (verified by inspection) - this only
    guards against a future accidental call turning this into a writer."""

    def _forbidden(name: str):
        def _raise(*_args, **_kwargs):
            raise RuntimeError(f"read-only Rekordbox sync attempted session.{name}() - refusing")

        return _raise

    for name in ("commit", "flush", "add", "add_all", "delete", "merge"):
        setattr(session, name, _forbidden(name))


@dataclass
class MatchResult:
    status: str  # "MATCH_OK" | "MATCH_NOT_FOUND" | "MATCH_AMBIGUOUS"
    folder_path: str
    content_id: Optional[str] = None
    match_count: int = 0


def anlz_ext_path(analysis_data_path: str, share: Path) -> Path:
    relative = analysis_data_path.lstrip("/")
    return (share / relative).with_suffix(".EXT")


def anlz_2ex_path(analysis_data_path: str, share: Path) -> Path:
    relative = analysis_data_path.lstrip("/")
    return (share / relative).with_suffix(".2EX")


def determine_anlz_status(
    analysis_data_path: Optional[str],
    share: Path,
    parse_fn: Optional[Callable[[str], object]] = None,
) -> tuple[Optional[bool], Optional[bool]]:
    """Returns (anlz_available, waveform_usable). Never raises - a parse
    failure or missing tag means (True, False), not a crash; a missing
    file means (False, False); an unresolvable path means (None, None).
    parse_fn is injectable for tests (defaults to the real
    pyrekordbox.anlz.AnlzFile.parse_file).

    R6 correction: waveformUsable now checks the exact tag set the real
    frontend loader (frontend/src/data/realWaveformData.ts's fetchOnce)
    unconditionally reads - PWV3 (blue detail) + PWV4 (overview preview) +
    PWV5 (rgb detail) from the .EXT file, AND PWV6 (3-band preview) + PWV7
    (3-band detail) from the .2EX file. The original R5 version only
    checked PWV3+PWV5, understating what "usable" actually requires - that
    was an inaccurate reading of
    scripts/rekordbox_readers/export_rekordbox_waveform_for_trainer_v1.py's
    own real requirement (it reads all five tags, from both files, with no
    fallback for a missing one), caught and fixed in R6 per its explicit
    instruction to re-verify this exact criterion before reusing it for
    Trainer eligibility."""
    if not analysis_data_path:
        return None, None
    ext_path = anlz_ext_path(analysis_data_path, share)
    ex2_path = anlz_2ex_path(analysis_data_path, share)
    if not ext_path.is_file():
        return False, False

    if parse_fn is None:
        from pyrekordbox.anlz import AnlzFile

        parse_fn = AnlzFile.parse_file

    try:
        ext_file = parse_fn(str(ext_path))
        pwv3 = ext_file.get_tag("PWV3")
        pwv4 = ext_file.get_tag("PWV4")
        pwv5 = ext_file.get_tag("PWV5")
        has_ext_tags = pwv3 is not None and pwv4 is not None and pwv5 is not None

        has_2ex_tags = False
        if ex2_path.is_file():
            ex2_file = parse_fn(str(ex2_path))
            pwv6 = ex2_file.get_tag("PWV6")
            pwv7 = ex2_file.get_tag("PWV7")
            has_2ex_tags = pwv6 is not None and pwv7 is not None

        waveform_usable = has_ext_tags and has_2ex_tags
        return True, waveform_usable
    except Exception:
        # The file exists (checked above) but couldn't be parsed/read as
        # expected - present but not verifiably usable, not "absent."
        return True, False


def compute_rekordbox_update(match: MatchResult, anlz_available: Optional[bool], waveform_usable: Optional[bool]) -> dict:
    """Pure decision logic: given an already-resolved match (+ already-
    determined ANLZ facts for the MATCH_OK case), what should be written
    to the Registry. Kept separate from any DB/filesystem I/O so the actual
    judgment calls here are unit-testable without touching Rekordbox."""
    if match.status == "MATCH_NOT_FOUND":
        # No content_id/anlz/waveform preservation reason exists for a
        # confirmed non-match - null them rather than leave a stale IMPORTED
        # -era value asserting something no longer confirmed true.
        return {
            "imported_status": "NOT_IMPORTED",
            "content_id": None,
            "folder_path_at_verification": match.folder_path,
            "anlz_available": None,
            "waveform_usable": None,
        }
    if match.status == "MATCH_AMBIGUOUS":
        # Ambiguous is not a confirmed negative - never guess, never null
        # out a previously-cached content_id/anlz fact on ambiguity alone.
        return {"imported_status": "UNKNOWN", "folder_path_at_verification": match.folder_path}
    return {
        "imported_status": "IMPORTED",
        "content_id": match.content_id,
        "folder_path_at_verification": match.folder_path,
        "anlz_available": anlz_available,
        "waveform_usable": waveform_usable,
    }


def read_analysis_data_path(db, content_id: str) -> Optional[str]:
    from pyrekordbox.db6 import tables

    rows = db.session.query(tables.DjmdContent).filter_by(ID=str(content_id)).all()
    if len(rows) != 1:
        return None
    value = rows[0].AnalysisDataPath
    return str(value) if value else None


def sync_one_with_reader(registry: TrackRegistry, registry_track_id: str, reader: RekordboxDb6ReadOnly) -> dict:
    """Syncs exactly one Registry entry using an already-open reader.
    Never opens or closes the reader itself - callers control that scope
    so sync_all can share one open connection across every track."""
    entry = registry.get_track(registry_track_id)
    if entry is None:
        return {"registryTrackId": registry_track_id, "status": "NOT_FOUND_IN_REGISTRY"}

    resolved = reader.resolve_track(entry.path.current_audio_path)
    match = MatchResult(
        status=resolved["status"],
        folder_path=resolved["folder_path"],
        content_id=resolved.get("content_id"),
        match_count=resolved.get("match_count", 0),
    )

    anlz_available = waveform_usable = None
    if match.status == "MATCH_OK":
        analysis_data_path = read_analysis_data_path(reader.db, match.content_id)
        anlz_available, waveform_usable = determine_anlz_status(analysis_data_path, share_root())

    update_kwargs = compute_rekordbox_update(match, anlz_available, waveform_usable)
    registry.update_rekordbox_identity(registry_track_id, **update_kwargs)

    return {"registryTrackId": registry_track_id, "matchStatus": match.status, **update_kwargs}


def sync_registry_track(registry_path: Path, registry_track_id: str, master_db: Optional[Path] = None) -> dict:
    registry = TrackRegistry.load(registry_path)
    entry = registry.get_track(registry_track_id)
    if entry is None:
        return {"registryTrackId": registry_track_id, "status": "NOT_FOUND_IN_REGISTRY"}

    try:
        reader = RekordboxDb6ReadOnly(master_db)
        with reader as opened:
            enforce_read_only(opened.db.session)
            return sync_one_with_reader(registry, registry_track_id, opened)
    except FileNotFoundError:
        return {"registryTrackId": registry_track_id, "status": "DB_UNAVAILABLE"}
    except Exception as exc:  # noqa: BLE001 - any Rekordbox-open failure is DB_UNAVAILABLE, not a crash
        return {"registryTrackId": registry_track_id, "status": "DB_UNAVAILABLE", "detail": str(exc)}


def sync_all_registry_tracks(registry_path: Path, master_db: Optional[Path] = None) -> list[dict]:
    registry = TrackRegistry.load(registry_path)
    track_ids = [t.registry_track_id for t in registry.list_tracks()]

    try:
        reader = RekordboxDb6ReadOnly(master_db)
        with reader as opened:
            enforce_read_only(opened.db.session)
            return [sync_one_with_reader(registry, tid, opened) for tid in track_ids]
    except FileNotFoundError:
        return [{"registryTrackId": tid, "status": "DB_UNAVAILABLE"} for tid in track_ids]
    except Exception as exc:  # noqa: BLE001
        return [{"registryTrackId": tid, "status": "DB_UNAVAILABLE", "detail": str(exc)} for tid in track_ids]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--track-id", default=None, help="Sync exactly one registryTrackId.")
    parser.add_argument("--all", action="store_true", help="Sync every existing Registry entry.")
    parser.add_argument("--registry-path", default=str(DEFAULT_REGISTRY_PATH), type=Path)
    parser.add_argument("--master-db", default=None, type=Path)
    args = parser.parse_args()

    if not args.track_id and not args.all:
        parser.error("pass --track-id <id> or --all")

    if args.all:
        results = sync_all_registry_tracks(args.registry_path, args.master_db)
    else:
        results = [sync_registry_track(args.registry_path, args.track_id, args.master_db)]

    print(json.dumps(results, indent=2, default=str))


if __name__ == "__main__":
    main()
