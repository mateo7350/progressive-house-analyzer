"""Read-only RIFF LIST/INFO tag reader for WAV files (IART=Artist, INAM=Title) - the Python-side read-only
counterpart of frontend/devserver/wavMetadata.ts (which WRITES these same tags when a track is tagged on
import). Used by send_to_rekordbox_v1.py (2026-10-07) to source Title/Artist from the actual WAV tags rather
than the registry's own (possibly stale) metadata.title - never writes anything, never raises on a malformed
or non-WAV file (returns {} instead, same tolerant contract as playlists_readonly.read_registry_playlist_names).
"""
from __future__ import annotations

from pathlib import Path


def read_wav_info_tags(path: Path | str) -> dict[str, str]:
    """{'IART': ..., 'INAM': ...} (only the keys actually present) for the WAV's RIFF LIST/INFO chunk, or {} if
    the file isn't a WAV, has no INFO chunk, or can't be parsed."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return {}
    if len(data) < 12 or data[0:4] != b"RIFF" or data[8:12] != b"WAVE":
        return {}
    out: dict[str, str] = {}
    pos = 12
    n = len(data)
    while pos + 8 <= n:
        chunk_id = data[pos:pos + 4]
        size = int.from_bytes(data[pos + 4:pos + 8], "little")
        body_start = pos + 8
        body_end = body_start + size
        if body_end > n:
            break
        if chunk_id == b"LIST" and size >= 4 and data[body_start:body_start + 4] == b"INFO":
            out.update(_read_info_fields(data, body_start + 4, body_end))
        pos = body_end + (size & 1)  # odd-sized chunks have one pad byte
    return out


def _read_info_fields(data: bytes, start: int, end: int) -> dict[str, str]:
    fields: dict[str, str] = {}
    pos = start
    while pos + 8 <= end:
        field_id = data[pos:pos + 4]
        size = int.from_bytes(data[pos + 4:pos + 8], "little")
        val_start = pos + 8
        val_end = val_start + size
        if val_end > end:
            break
        raw = data[val_start:val_end].split(b"\x00", 1)[0]  # NUL-terminated per RIFF INFO
        try:
            fields[field_id.decode("ascii")] = raw.decode("utf-8")
        except (UnicodeDecodeError, ValueError):
            pass
        pos = val_end + (size & 1)
    return fields
