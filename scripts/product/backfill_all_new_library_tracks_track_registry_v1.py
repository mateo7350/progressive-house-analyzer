"""Explicit, idempotent Track Registry backfill for EVERY already-analyzed
New Official Library track (every directory under data/new_library_analysis/
that has a summary.json), generalizing backfill_track_registry_v1.py (R2,
which is scoped to exactly one hardcoded track) into a loop - per that
script's own docstring: "A future, separately-approved phase may generalize
this into a full-library backfill loop."

Reuses backfill_track_registry_v1.compute_facts()/backfill() UNCHANGED (same
module, imported, not copied) - this script only adds the loop over track
directories. Same guardrails as R2 apply to each track:
    - Reads ONLY data/new_library_analysis/<id>/summary.json and
      section_ground_truth.json - never re-analyzes, never modifies them.
    - Never opens master.db, never imports pyrekordbox. rekordbox.* fields
      are always registered as NOT_IMPORTED/None/None/None here - only the
      separate, explicit R5 sync job (sync_track_registry_rekordbox_facts_v1.py)
      may ever populate them from a real Rekordbox lookup.
    - registryTrackId is always a fresh uuid4 (via register_track()).
    - Idempotent by analysis.trackId: a track already registered is
      reported, not re-created; a genuine fact mismatch (sourceUrl) is a
      hard error for that one track, not a silent skip - and does not abort
      the rest of the batch.

Usage:
    python scripts/product/backfill_all_new_library_tracks_track_registry_v1.py --dry-run
    python scripts/product/backfill_all_new_library_tracks_track_registry_v1.py --apply

Default is --dry-run if neither flag is given (never writes by accident).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.track_registry import DEFAULT_REGISTRY_PATH, TrackRegistry  # noqa: E402


def _load_backfill_module():
    """Imports backfill_track_registry_v1.py as a module (unmodified) to
    reuse its compute_facts()/backfill() verbatim, without executing its own
    main() (guarded by __name__ == '__main__')."""
    spec = importlib.util.spec_from_file_location(
        "backfill_track_registry_v1", ROOT / "scripts" / "product" / "backfill_track_registry_v1.py"
    )
    module = importlib.util.module_from_spec(spec)
    # Register before exec: the target module's @dataclass decorators look
    # themselves up via sys.modules[cls.__module__], which is None until the
    # module is registered - without this, dataclass construction crashes.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def discover_analysis_track_ids(new_library_dir: Path) -> list[str]:
    if not new_library_dir.is_dir():
        return []
    return sorted(
        p.name for p in new_library_dir.iterdir() if p.is_dir() and (p / "summary.json").exists()
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--new-library-dir", default=str(ROOT / "data" / "new_library_analysis"), type=Path)
    parser.add_argument("--registry-path", default=str(DEFAULT_REGISTRY_PATH), type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Default. Compute and print, write nothing.")
    mode.add_argument("--apply", action="store_true", help="Actually create the Registry entries.")
    args = parser.parse_args()

    apply = bool(args.apply) and not args.dry_run

    bf = _load_backfill_module()
    registry = TrackRegistry.load(args.registry_path)
    track_ids = discover_analysis_track_ids(args.new_library_dir)

    reports = []
    created_count = 0
    already_count = 0
    error_count = 0
    for analysis_track_id in track_ids:
        try:
            report, created = bf.backfill(registry, analysis_track_id, args.new_library_dir, apply=apply)
        except (FileNotFoundError, ValueError, bf.BackfillConflictError) as exc:
            reports.append({"action": "ERROR", "analysisTrackId": analysis_track_id, "error": str(exc)})
            error_count += 1
            continue
        reports.append(report)
        if created:
            created_count += 1
        elif report.get("action") == "ALREADY_REGISTERED":
            already_count += 1

    print(json.dumps(reports, indent=2, default=str))
    print(f"\n{len(track_ids)} candidate track(s) found under {args.new_library_dir}")
    if not apply:
        print(f"(dry-run - would create {sum(1 for r in reports if r.get('action', '').startswith('WOULD_CREATE'))}, "
              f"{already_count} already registered, {error_count} error(s); re-run with --apply to persist)")
    else:
        print(f"Created {created_count}, already registered {already_count}, {error_count} error(s).")
        print(
            "\nNext step (separate, not run by this script): sync real Rekordbox facts with "
            "scripts/rekordbox_readers/sync_track_registry_rekordbox_facts_v1.py --all "
            "(run under .venv-rekordbox-audit, with Rekordbox closed)."
        )


if __name__ == "__main__":
    main()
