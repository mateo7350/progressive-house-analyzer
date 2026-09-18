"""Read-only Rekordbox PQTZ beat-grid parsing and fail-closed snapping."""
from __future__ import annotations

import struct
from pathlib import Path


def parse_pqtz(path: str | Path) -> list[dict[str, int]]:
    """Return the one-millisecond beat grid stored in an ANLZ PQTZ tag."""
    data = Path(path).read_bytes()
    if data[:4] != b"PMAI":
        raise ValueError(f"not a PMAI ANLZ file: {path}")
    offset = 28
    while offset + 12 <= len(data):
        name = data[offset:offset + 4]
        header_size, section_size = struct.unpack_from(">II", data, offset + 4)
        if header_size < 12 or section_size < header_size or offset + section_size > len(data):
            raise ValueError(f"invalid ANLZ tag at {offset}")
        if name == b"PQTZ":
            if header_size != 24:
                raise ValueError(f"unexpected PQTZ header size: {header_size}")
            count = struct.unpack_from(">I", data, offset + 20)[0]
            if header_size + count * 8 != section_size:
                raise ValueError("PQTZ count/size mismatch")
            return [
                {"beat_index": index, "beat_in_bar": beat_in_bar,
                 "tempo_x100": tempo_x100, "time_ms": time_ms}
                for index, (beat_in_bar, tempo_x100, time_ms) in enumerate(
                    struct.unpack_from(">HHI", data, offset + header_size + index * 8)
                    for index in range(count)
                )
            ]
        offset += section_size
    raise ValueError("PQTZ tag not found")


def analysis_data_file(share_root: str | Path, analysis_data_path: str) -> Path:
    """Resolve DB6's `/PIONEER/...` reference beneath Rekordbox's share root."""
    relative = str(analysis_data_path or "").lstrip("/").replace("/", "\\")
    path = Path(share_root) / relative
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def snap_to_expected_pqtz_beat(*, analyzer_ms: float, beat_index: int, grid: list[dict[str, int]]) -> dict[str, int]:
    """Snap only when the nearest PQTZ beat is the planned lattice beat.

    The half-neighbour interval rule is structural rather than an arbitrary
    millisecond offset: a proposed Analyzer beat must remain unambiguously
    closer to its intended PQTZ beat than either adjacent grid marker.
    """
    if beat_index < 0 or beat_index >= len(grid):
        raise ValueError(f"planned beat index outside PQTZ: {beat_index}")
    expected = grid[beat_index]
    nearest = min(grid, key=lambda row: (abs(float(row["time_ms"]) - analyzer_ms), row["beat_index"]))
    if nearest["beat_index"] != beat_index:
        raise ValueError(f"nearest PQTZ beat {nearest['beat_index']} differs from intended {beat_index}")
    intervals = []
    if beat_index:
        intervals.append(expected["time_ms"] - grid[beat_index - 1]["time_ms"])
    if beat_index + 1 < len(grid):
        intervals.append(grid[beat_index + 1]["time_ms"] - expected["time_ms"])
    if not intervals or abs(float(expected["time_ms"]) - analyzer_ms) >= min(intervals) / 2:
        raise ValueError(f"anomalous Analyzer-to-PQTZ distance at beat {beat_index}")
    return expected
