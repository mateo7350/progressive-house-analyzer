"""Which audio a file holds, remembered while its size and date stay the same, so the list does not read every file.

``identity(path)`` is the value a plan stores as ``audio_sha256``:

* a file seen for the first time: the SHA-256 of the whole file (what every stored plan already holds);
* size or date changed: the file is read again. If only its tags changed (the sound data hashes the same), the
  identity stays, so editing a title never recalculates anything;
* ``identity(path, reread=True)`` reads the file whole whatever its size and date say: what runs before a write, for
  the one change the shortcut cannot see (same size, same date, other sound).

A file that cannot be read raises: the caller says "not found", never "changed".
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product"))
import pha_data_paths_v1 as paths  # noqa: E402
import perf_counters_v1 as perf  # noqa: E402

CACHE_NAME = "audio_identity_cache.json"
_loaded: dict | None = None
_loaded_from: tuple | None = None  # (path, size, mtime_ns) of the cache file as last read or written


def cache_path() -> Path:
    return paths._DATA_ROOT / CACHE_NAME


def _key(path: Path) -> str:
    return os.path.abspath(path).replace("\\", "/").casefold()


def _signature(path: Path) -> tuple | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (str(path), st.st_size, st.st_mtime_ns)


def _cache() -> dict:
    """The stored entries, re-read when another process has written them."""
    global _loaded, _loaded_from
    target = cache_path()
    now = _signature(target)
    if _loaded is None or now != _loaded_from:
        try:
            doc = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = {}
        _loaded = doc if isinstance(doc, dict) else {}
        _loaded_from = now
    return _loaded


def _save(key: str, entry: dict) -> None:
    global _loaded_from
    entries = _cache()
    entries[key] = entry
    target = cache_path()
    tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    for attempt in range(5):
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, target)
            break
        except OSError:  # Windows refuses the swap while another process reads; losing an entry only costs one read
            time.sleep(0.05 * (attempt + 1))
    _loaded_from = _signature(target)


# ------------------------------------------------------------------ the sound data of a file, without its tags
def _chunks(data: memoryview, start: int, size_order: str):
    """(tag, payload) of the chunks of a RIFF or AIFF container."""
    pos = start
    while pos + 8 <= len(data):
        tag = bytes(data[pos:pos + 4])
        size = int.from_bytes(data[pos + 4:pos + 8], size_order)
        yield tag, data[pos + 8:pos + 8 + size]
        pos += 8 + size + (size & 1)


def _mp4_boxes(data: memoryview):
    pos = 0
    while pos + 8 <= len(data):
        size, tag, head = int.from_bytes(data[pos:pos + 4], "big"), bytes(data[pos + 4:pos + 8]), 8
        if size == 1:
            size, head = int.from_bytes(data[pos + 8:pos + 16], "big"), 16
        elif size == 0:
            size = len(data) - pos
        if size < head:
            return
        yield tag, data[pos + head:pos + size]
        pos += size


def _synchsafe(b: bytes) -> int:
    return (b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3]


def _mpeg_body(data: memoryview) -> memoryview:
    start, end = 0, len(data)
    while bytes(data[start:start + 3]) == b"ID3" and start + 10 <= end:
        start += 10 + _synchsafe(bytes(data[start + 6:start + 10])) + (10 if data[start + 5] & 0x10 else 0)
    while True:
        if end - start >= 128 and bytes(data[end - 128:end - 125]) == b"TAG":
            end -= 128
            continue
        if end - start >= 32 and bytes(data[end - 32:end - 24]) == b"APETAGEX":
            size = int.from_bytes(data[end - 20:end - 16], "little")
            flags = int.from_bytes(data[end - 12:end - 8], "little")
            end = max(start, end - size - (32 if flags & 0x80000000 else 0))
            continue
        return data[start:end]


def _sound_parts(data: memoryview, suffix: str) -> list:
    """The pieces of the file that are sound. Empty = not understood: the whole file counts."""
    if bytes(data[:4]) == b"RIFF" and bytes(data[8:12]) == b"WAVE":
        found = [(t, p) for t, p in _chunks(data, 12, "little") if t in (b"fmt ", b"data")]
        return [p for _, p in found] if any(t == b"data" for t, _ in found) else []
    if bytes(data[:4]) == b"FORM" and bytes(data[8:12]) in (b"AIFF", b"AIFC"):
        found = [(t, p) for t, p in _chunks(data, 12, "big") if t in (b"COMM", b"SSND")]
        return [p for _, p in found] if any(t == b"SSND" for t, _ in found) else []
    if bytes(data[:4]) == b"fLaC":
        pos, parts = 4, []
        while pos + 4 <= len(data):
            head, size = data[pos], int.from_bytes(data[pos + 1:pos + 4], "big")
            if head & 0x7F == 0:
                parts.append(data[pos + 4:pos + 4 + size])  # STREAMINFO
            pos += 4 + size
            if head & 0x80:
                return [*parts, data[pos:]]
        return []
    if bytes(data[4:8]) == b"ftyp":
        return [p for t, p in _mp4_boxes(data) if t == b"mdat"]
    if suffix == ".mp3":
        return [_mpeg_body(data)]
    return []


def _hash(path: Path) -> tuple[str, str]:
    """(SHA-256 of the file, SHA-256 of its sound data) from one read."""
    data = memoryview(path.read_bytes())
    perf.count("audio_read")
    full = hashlib.sha256(data).hexdigest()
    parts = _sound_parts(data, path.suffix.lower())
    if not parts or not any(len(p) for p in parts):
        return full, full
    sound = hashlib.sha256()
    for p in parts:
        sound.update(p)
    return full, sound.hexdigest()


def identity(path: str | Path, reread: bool = False) -> str:
    path = Path(path)
    st = os.stat(path)
    key = _key(path)
    known = _cache().get(key)
    if known and not reread and known.get("size") == st.st_size and known.get("mtime_ns") == st.st_mtime_ns:
        return known["identity"]
    full, sound = _hash(path)
    # the same sound under this name keeps its identity; so does a file that was renamed or moved (the old one is gone).
    # Two files that both exist are never merged here: whether they are one track is decided by the whole file, as before.
    same = known if known and known.get("sound") == sound else next(
        (e for other, e in _cache().items() if e.get("sound") == sound and not os.path.exists(other)), None)
    value = same["identity"] if same else full
    _save(key, {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "sound": sound, "identity": value})
    return value
