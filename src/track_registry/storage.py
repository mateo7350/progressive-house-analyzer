"""Atomic JSON persistence for the Track Registry.

Write pattern (per docs/TRACK_REGISTRY_V1_DESIGN.md section 15/19):
1. write full content to a temp file in the same directory
2. fsync it
3. copy the existing real file to a .bak (only if a real file already exists)
4. atomically replace the real path with the temp file (os.replace)

Load pattern: parse the primary file; on a JSON parse failure, fall back to
the .bak; if both fail (or both are absent/invalid), raise
RegistryCorruptionError rather than silently starting empty or repairing
anything.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .errors import RegistryCorruptionError, RegistryValidationError
from .schema import SCHEMA_VERSION, TrackRegistryEntry


def backup_path_for(path: Path) -> Path:
    return path.with_name(path.name + ".bak")


def _parse_json_file(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def read_raw(path: Path) -> dict:
    """Read and JSON-parse the registry file, falling back to .bak on corruption.

    Raises RegistryCorruptionError if neither the primary file nor its backup
    can be parsed. Does not validate schema - see validate_raw().
    """
    primary_error: Exception | None = None
    if path.exists():
        try:
            return _parse_json_file(path)
        except json.JSONDecodeError as exc:
            primary_error = exc

    bak = backup_path_for(path)
    if primary_error is not None and bak.exists():
        try:
            return _parse_json_file(bak)
        except json.JSONDecodeError as bak_exc:
            raise RegistryCorruptionError(
                f"Registry file {path} is corrupt ({primary_error}); "
                f"backup {bak} is also corrupt ({bak_exc}). Manual recovery required - "
                "see docs/TRACK_REGISTRY_V1_DESIGN.md section 15 (rebuild from "
                "data/new_library_analysis/*/summary.json)."
            ) from bak_exc

    if primary_error is not None:
        raise RegistryCorruptionError(
            f"Registry file {path} is corrupt ({primary_error}) and no usable backup "
            f"exists at {bak}. Manual recovery required - see "
            "docs/TRACK_REGISTRY_V1_DESIGN.md section 15."
        ) from primary_error

    raise FileNotFoundError(path)


def validate_raw(data: Any) -> dict:
    """Structural validation of the top-level registry document. Fails loudly,
    never silently repairs. Returns the same dict on success (for chaining)."""
    if not isinstance(data, dict):
        raise RegistryValidationError(f"registry root must be a JSON object, got {type(data).__name__}")

    if "schemaVersion" not in data:
        raise RegistryValidationError("registry root is missing 'schemaVersion'")
    if data["schemaVersion"] != SCHEMA_VERSION:
        raise RegistryValidationError(
            f"registry schemaVersion={data['schemaVersion']!r} is not supported "
            f"(expected {SCHEMA_VERSION}); no automatic migration exists in R1"
        )

    if "tracks" not in data:
        raise RegistryValidationError("registry root is missing 'tracks'")
    if not isinstance(data["tracks"], dict):
        raise RegistryValidationError(f"registry 'tracks' must be an object, got {type(data['tracks']).__name__}")

    # Full per-entry validation (enum values, required fields, key/id match)
    # happens via TrackRegistryEntry.from_dict, invoked by the caller so
    # entry-shaped errors can name which track id failed.
    return data


def parse_entries(data: dict) -> dict[str, TrackRegistryEntry]:
    entries: dict[str, TrackRegistryEntry] = {}
    for key, raw_entry in data["tracks"].items():
        entries[key] = TrackRegistryEntry.from_dict(key, raw_entry)
    return entries


def write_raw(path: Path, schema_version: int, entries: dict[str, TrackRegistryEntry]) -> None:
    """Atomically write the registry to disk. See module docstring for the pattern."""
    document = {
        "schemaVersion": schema_version,
        "tracks": {track_id: entry.to_dict() for track_id, entry in entries.items()},
    }
    payload = json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8")

    path.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=path.name + ".", suffix=".tmp"
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())

        if path.exists():
            bak = backup_path_for(path)
            _copy_file(path, bak)

        os.replace(tmp_path, path)  # atomic on both POSIX and Windows
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _copy_file(src: Path, dst: Path) -> None:
    with open(src, "rb") as rf:
        content = rf.read()
    fd, tmp_name = tempfile.mkstemp(dir=str(dst.parent), prefix=dst.name + ".", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as wf:
            wf.write(content)
            wf.flush()
            os.fsync(wf.fileno())
        os.replace(tmp_path, dst)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
