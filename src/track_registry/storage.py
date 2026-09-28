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

Concurrency: every mutation runs inside registry_lock() - an exclusive
``<registry>.lock`` file created with O_EXCL - and re-reads the registry from
disk inside the lock before applying its change (see api.TrackRegistry), so
two writers (the library backfill job, a delete, the devserver via
scripts/product/track_registry_cli.py) can never overwrite each other's
changes with a stale copy.
"""
from __future__ import annotations

import contextlib
import json
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .errors import RegistryCorruptionError, RegistryLockTimeoutError, RegistryValidationError
from .schema import SCHEMA_VERSION, TrackRegistryEntry

# A writer holds the lock only for read-modify-write (milliseconds), never across slow work, so a lock file older
# than this belongs to a process that died mid-write and may be broken.
STALE_LOCK_SECONDS = 30.0
LOCK_TIMEOUT_SECONDS = 20.0
_LOCK_POLL_SECONDS = 0.05
_REPLACE_RETRIES = 20  # Windows refuses os.replace while another process has the file open for reading
_ON_WINDOWS = os.name == "nt"  # access denied on the lock file means "busy" only there (see registry_lock)


def lock_path_for(path: Path) -> Path:
    return path.with_name(path.name + ".lock")


@contextlib.contextmanager
def registry_lock(path: Path, *, timeout: float | None = None, stale_after: float | None = None) -> Iterator[None]:
    """Exclusive, cross-process write lock for the registry at ``path``.

    Acquired by atomically creating ``<registry>.lock`` (O_CREAT | O_EXCL); released by deleting it. A lock older
    than ``stale_after`` seconds is treated as left behind by a crashed writer: it is first renamed to a unique
    name (only one waiter can win that rename) and then deleted. Raises RegistryLockTimeoutError after
    ``timeout`` seconds of waiting on a fresh lock - nothing is written in that case.
    """
    timeout = LOCK_TIMEOUT_SECONDS if timeout is None else timeout  # module values read at call time
    stale_after = STALE_LOCK_SECONDS if stale_after is None else stale_after
    lock = lock_path_for(Path(path))
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                age = time.time() - lock.stat().st_mtime
            except FileNotFoundError:
                continue  # released between our attempt and the stat: just retry
            if age > stale_after:
                stale = lock.with_name(f"{lock.name}.stale.{os.getpid()}.{time.time_ns()}")
                try:
                    os.rename(lock, stale)
                    stale.unlink(missing_ok=True)
                except OSError:
                    pass  # another waiter broke it first
                continue
            if time.monotonic() >= deadline:
                raise RegistryLockTimeoutError(
                    f"could not acquire {lock} within {timeout:.0f}s (held by another writer for {age:.1f}s); "
                    "nothing was written"
                )
            time.sleep(_LOCK_POLL_SECONDS)
            continue
        except PermissionError as exc:
            # Windows: right after the holder deletes the lock file, the name can stay "delete pending" for a moment,
            # and creating it again fails with access denied instead of "exists". That is "busy": retry within the
            # same timeout. Elsewhere access denied is a real permission problem and still raises at once.
            if not _ON_WINDOWS:
                raise
            if time.monotonic() >= deadline:
                raise RegistryLockTimeoutError(
                    f"could not acquire {lock} within {timeout:.0f}s (access denied while another writer held or was "
                    "releasing it); nothing was written"
                ) from exc
            time.sleep(_LOCK_POLL_SECONDS)
            continue
        try:
            os.write(fd, json.dumps({"pid": os.getpid(), "acquired_at": datetime.now(timezone.utc).isoformat()}).encode())
        finally:
            os.close(fd)
        break
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def _replace_with_retry(src: Path, dst: Path) -> None:
    for attempt in range(_REPLACE_RETRIES):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == _REPLACE_RETRIES - 1:
                raise
            time.sleep(0.05)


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

        _replace_with_retry(tmp_path, path)  # atomic on both POSIX and Windows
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
        _replace_with_retry(tmp_path, dst)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
