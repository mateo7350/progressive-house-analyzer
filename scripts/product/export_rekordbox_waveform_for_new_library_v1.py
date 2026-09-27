"""Read-only export: real Rekordbox ANLZ waveform + track metadata -> JSON,
generalized from export_rekordbox_waveform_for_trainer_v1.py (hardcoded to
the two legacy Trainer tracks) to work for any New Official Library track
that is registered in the Track Registry and actually imported into
Rekordbox.

Reuses export_track()/read_3band_entries()/validate_3band() from the legacy
script UNCHANGED (same module, imported, not copied/reimplemented) - same
PWV3/PWV4/PWV5/PWV6/PWV7 parsing, same output schema, so
frontend/src/data/realWaveformData.ts needs no changes. The only new logic
here is resolving which Rekordbox FolderPath to look up: instead of a
hardcoded {track_id: folder_path} dict, this reads the Track Registry entry
for the given --track-id (analysis.trackId) and normalizes its
path.currentAudioPath the SAME way sync_track_registry_rekordbox_facts_v1.py
(R5) does, via src.rekordbox_db6_readonly.normalize_folder_path - so a
track this script can export is exactly one the R5 sync already confirmed
MATCH_OK + anlzAvailable + waveformUsable for.

Scope / guardrails (identical to the legacy script):
    - Read-only. Never writes to master.db, never writes/modifies any ANLZ
      file. Only reads DjmdContent columns and parses .EXT/.DAT files with
      pyrekordbox's own tag parsers.
    - Opens its own short-lived read-only session (same no-autoflush,
      no-commit discipline as the legacy script and R5) - never imports or
      modifies src/rekordbox_db6_readonly.py itself.
    - Refuses (raises, does not guess) if the Registry has no entry for
      --track-id, or if FolderPath does not resolve to exactly one
      DjmdContent row - never falls back to a fuzzy match.

Usage:
    python scripts/product/export_rekordbox_waveform_for_new_library_v1.py --track-id <analysis_track_id>
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.rekordbox_db6_readonly import default_master_db, normalize_folder_path  # noqa: E402
from src.track_registry import DEFAULT_REGISTRY_PATH, TrackRegistry  # noqa: E402


def _load_legacy_exporter():
    """Imports export_rekordbox_waveform_for_trainer_v1.py as a module
    (unmodified) to reuse its export_track()/validate_3band() verbatim,
    without executing its own main() (guarded by __name__ == '__main__')."""
    spec = importlib.util.spec_from_file_location(
        "export_rekordbox_waveform_for_trainer_v1",
        ROOT / "scripts" / "rekordbox_readers" / "export_rekordbox_waveform_for_trainer_v1.py",
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--track-id", required=True, help="analysis.trackId (Track Registry key), not registryTrackId.")
    parser.add_argument("--registry-path", default=str(DEFAULT_REGISTRY_PATH), type=Path)
    args = parser.parse_args()

    legacy = _load_legacy_exporter()

    registry = TrackRegistry.load(args.registry_path)
    entry = registry.find_by_analysis_track_id(args.track_id)
    if entry is None:
        raise FileNotFoundError(f"No Track Registry entry with analysis.trackId={args.track_id!r} - register it first.")

    folder_path = normalize_folder_path(entry.path.current_audio_path)

    import pyrekordbox

    master_db = default_master_db()
    db = pyrekordbox.Rekordbox6Database(path=str(master_db), db_dir=str(master_db.parent))
    db.session.autoflush = False
    try:
        payload = legacy.export_track(args.track_id, folder_path, db)
    finally:
        db.session.close()

    legacy.OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = legacy.OUT_DIR / f"{args.track_id}.json"
    out_path.write_text(__import__("json").dumps(payload), encoding="utf-8")
    print(
        f"{args.track_id}: wrote {out_path} ({out_path.stat().st_size} bytes), "
        f"bpm={payload['meta']['bpm']}, key={payload['meta']['key']}, "
        f"duration={payload['meta']['duration_seconds']}s, "
        f"pwv5_n={payload['waveform_rgb_detail']['n']}, "
        f"resolution_hz={payload['waveform_rgb_detail']['resolution_hz']:.3f}"
    )
    legacy.validate_3band(args.track_id, payload)


if __name__ == "__main__":
    main()
