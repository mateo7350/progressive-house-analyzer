"""One-off: merge Track Registry entries that point at the same audio file (the one identity rule,
src.track_registry.normalize_audio_path) into a single entry. Dry-run by default; --apply writes, in ONE locked
read-modify-write (TrackRegistry.mutate), after the caller has backed the registry up.

Which entry is kept (the base), in order:
  1. the one with a New Library analysis (analysis.artifact_dir set) - its artifacts, analyzed_at and ground-truth
     path belong to it;
  2. otherwise the one with more metadata filled in (title, artist, duration, bpm, key);
  3. otherwise the one registered first.
What is taken from the discarded entry:
  - any metadata / analysis / ground-truth / source / content field that is empty (None) on the base;
  - the whole rekordbox block when it was verified more recently (a newer check of the same Rekordbox facts);
  - the earlier registered_at (the track has been known since then).
The base keeps its own registry_track_id, analysis.track_id (the id its Trainer artifacts are exported under) and
audio path; its notes get a provenance line naming the merged entry.

Usage: python merge_registry_duplicates_v1.py [--registry-path P] [--apply]   (prints a JSON report)
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.track_registry import DEFAULT_REGISTRY_PATH, TrackRegistry, TrackRegistryEntry, normalize_audio_path  # noqa: E402

FILLABLE = {
    "metadata": ("title", "artist", "duration_seconds", "bpm", "key"),
    "analysis": ("pipeline_version", "artifact_dir", "analyzed_at"),
    "ground_truth": ("path", "boundary_count", "last_verified_at"),
    "source": ("source_url",),
    "content": ("audio_signature",),
}


def _metadata_filled(entry: TrackRegistryEntry) -> int:
    return sum(getattr(entry.metadata, f) is not None for f in FILLABLE["metadata"])


def choose_base(entries: list[TrackRegistryEntry]) -> TrackRegistryEntry:
    return sorted(entries, key=lambda e: (e.analysis.artifact_dir is None, -_metadata_filled(e), e.timestamps.registered_at))[0]


def base_reason(base: TrackRegistryEntry, other: TrackRegistryEntry) -> str:
    if base.analysis.artifact_dir and not other.analysis.artifact_dir:
        return "has the New Library analysis (artifact_dir, analyzed_at, ground-truth path)"
    if _metadata_filled(base) != _metadata_filled(other):
        return f"more complete metadata ({_metadata_filled(base)}/5 vs {_metadata_filled(other)}/5 fields)"
    return "registered first"


def merge_into(base: TrackRegistryEntry, other: TrackRegistryEntry, now: str) -> list[str]:
    taken = []
    for section, fields in FILLABLE.items():
        b, o = getattr(base, section), getattr(other, section)
        for field in fields:
            if getattr(b, field) is None and getattr(o, field) is not None:
                setattr(b, field, getattr(o, field))
                taken.append(f"{section}.{field}")
    if (other.rekordbox.last_verified_at or "") > (base.rekordbox.last_verified_at or ""):
        changed = [f.name for f in dataclasses.fields(base.rekordbox) if getattr(base.rekordbox, f.name) != getattr(other.rekordbox, f.name)]
        base.rekordbox = dataclasses.replace(other.rekordbox)
        taken.append("rekordbox (newer verification; differing fields: " + ", ".join(changed) + ")")
    if other.timestamps.registered_at < base.timestamps.registered_at:
        base.timestamps.registered_at = other.timestamps.registered_at
        taken.append("timestamps.registered_at (earlier)")
    note = (f"Merged duplicate entry {other.registry_track_id} (same audio file; {other.source.source_platform}/"
            f"{other.source.ingest_method}, analysis.trackId={other.analysis.track_id}) on {now[:10]} - "
            "scripts/product/merge_registry_duplicates_v1.py.")
    base.notes = f"{base.notes} | {note}" if base.notes else note
    base.timestamps.updated_at = now
    return taken


def plan_and_merge(entries: dict[str, TrackRegistryEntry], *, apply: bool) -> list[dict]:
    groups = defaultdict(list)
    for entry in entries.values():
        groups[normalize_audio_path(entry.path.current_audio_path)].append(entry)
    now = datetime.now(timezone.utc).isoformat()
    report = []
    for path, group in sorted(groups.items()):
        if len(group) < 2:
            continue
        base = choose_base(group)
        row = {"audio": path, "kept": base.registry_track_id, "kept_analysis_track_id": base.analysis.track_id, "discarded": []}
        for other in sorted((e for e in group if e is not base), key=lambda e: e.registry_track_id):
            reason = base_reason(base, other)
            taken = merge_into(base, other, now) if apply else "(dry-run)"
            if apply:
                del entries[other.registry_track_id]
            row["discarded"].append({"id": other.registry_track_id, "analysis_track_id": other.analysis.track_id,
                                     "source": f"{other.source.source_platform}/{other.source.ingest_method}",
                                     "why_kept_base": reason, "fields_taken": taken})
        report.append(row)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--registry-path", type=Path, default=DEFAULT_REGISTRY_PATH)
    parser.add_argument("--apply", action="store_true", help="write the merge (default: dry-run, nothing written)")
    args = parser.parse_args()
    registry = TrackRegistry.load(args.registry_path)
    if args.apply:
        report = registry.mutate(lambda entries: plan_and_merge(entries, apply=True))
    else:
        report = plan_and_merge({e.registry_track_id: e for e in registry.list_tracks()}, apply=False)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"applied": args.apply, "merged_groups": report}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
