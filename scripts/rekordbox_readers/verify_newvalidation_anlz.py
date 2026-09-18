"""Read-only verification of copied Rekordbox newvalidation ANLZ sets."""

from __future__ import annotations

import argparse
import json
import struct
from pathlib import Path


def tags(path: Path) -> list[dict]:
    data = path.read_bytes()
    if data[:4] != b"PMAI":
        raise ValueError(f"{path} is not a PMAI ANLZ file")
    declared_size = struct.unpack_from(">I", data, 8)[0]
    if declared_size != len(data):
        raise ValueError(f"{path}: declared size mismatch")
    offset = struct.unpack_from(">I", data, 4)[0]
    result = []
    while offset < len(data):
        name = data[offset : offset + 4].decode("ascii", errors="replace")
        header_size, size = struct.unpack_from(">II", data, offset + 4)
        if header_size < 12 or size < header_size or offset + size > len(data):
            raise ValueError(f"{path}: invalid tag at 0x{offset:x}")
        item = {"name": name, "offset": offset, "size": size}
        if name == "PQTZ":
            item["beat_count"] = struct.unpack_from(">I", data, offset + 20)[0]
        result.append(item)
        offset += size
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "root",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parents[2] / "reference/rekordbox/newvalidation",
    )
    args = parser.parse_args()
    report = {}
    for track_dir in sorted(path for path in args.root.iterdir() if path.is_dir()):
        files = {}
        for path in sorted(track_dir.glob("ANLZ0000.*")):
            try:
                parsed = tags(path)
                pqtz = [tag for tag in parsed if tag["name"] == "PQTZ"]
                files[path.name] = {
                    "container": "PMAI",
                    "size_bytes": path.stat().st_size,
                    "contains_pqtz": bool(pqtz),
                    "pqtz_beat_count": pqtz[0]["beat_count"] if pqtz else None,
                }
            except ValueError as error:
                files[path.name] = {
                    "container": "not_parseable_as_PMAI",
                    "size_bytes": path.stat().st_size,
                    "contains_pqtz": None,
                    "pqtz_beat_count": None,
                    "note": str(error),
                }
        report[track_dir.name] = files
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
