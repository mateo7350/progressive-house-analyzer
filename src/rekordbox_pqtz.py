"""Read-only Rekordbox PQTZ beat-grid parsing and fail-closed snapping."""
from __future__ import annotations

import bisect
import struct
import warnings
from pathlib import Path

MAX_OFFSET_DISPERSION_MS = 10.0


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


def snap_cues_to_pqtz(cue_ms_list: list[float], grid: list[dict[str, int]]) -> list[dict]:
    """Snap every cue of ONE track to its nearest PQTZ beat, by time.

    Analyzer beat indices are never assumed to equal PQTZ indices. Raises
    ValueError (nothing is returned, so nothing may be written) when the grid is
    empty/malformed, a cue is >= half a beat interval from its nearest beat or two
    cues land on one beat. UserWarning (no raise): signed offsets (cue - PQTZ)
    spread by more than MAX_OFFSET_DISPERSION_MS, or a cue is not on
    beat_in_bar == 1 (``off_downbeat=True``).
    """
    if not grid:
        raise ValueError("PQTZ grid empty or missing")
    try:
        beats = sorted(({"beat_index": i, "beat_in_bar": int(r["beat_in_bar"]), "time_ms": int(r["time_ms"])}
                        for i, r in enumerate(grid)), key=lambda r: r["time_ms"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"malformed PQTZ grid: {exc}") from exc
    if len(beats) < 2:
        raise ValueError("PQTZ grid needs at least two beats")
    times = [b["time_ms"] for b in beats]
    result = []
    for cue_ms in cue_ms_list:
        cue_ms = float(cue_ms)
        pos = bisect.bisect_left(times, cue_ms)
        candidates = [i for i in (pos - 1, pos) if 0 <= i < len(beats)]
        i = min(candidates, key=lambda k: (abs(times[k] - cue_ms), k))
        intervals = []
        if i > 0:
            intervals.append(times[i] - times[i - 1])
        if i + 1 < len(times):
            intervals.append(times[i + 1] - times[i])
        if any(x <= 0 for x in intervals):
            raise ValueError("PQTZ grid has non-increasing beat times")
        distance = abs(times[i] - cue_ms)
        if distance >= min(intervals) / 2:
            raise ValueError(f"cue {cue_ms:.1f} ms is {distance:.1f} ms from nearest PQTZ beat (>= half interval)")
        result.append({"input_ms": cue_ms, "pqtz_ms": times[i], "offset_ms": cue_ms - times[i],
                       "beat_index": beats[i]["beat_index"], "beat_in_bar": beats[i]["beat_in_bar"],
                       "off_downbeat": beats[i]["beat_in_bar"] != 1})
    if len({r["pqtz_ms"] for r in result}) != len(result):
        raise ValueError("two cues snap to the same PQTZ beat")
    if result:
        offsets = [r["offset_ms"] for r in result]
        if max(offsets) - min(offsets) > MAX_OFFSET_DISPERSION_MS:
            warnings.warn(f"inconsistent cue offsets vs PQTZ: spread {max(offsets) - min(offsets):.1f} ms > {MAX_OFFSET_DISPERSION_MS} ms",
                          UserWarning, stacklevel=2)
    bad = [r["input_ms"] for r in result if r["off_downbeat"]]
    if bad:
        warnings.warn(f"{len(bad)} cue(s) not on beat_in_bar==1", UserWarning, stacklevel=2)
    return result


MAX_PHASE_SHIFT_BEATS = 2


def snap_cues_to_downbeat(cue_ms_list: list[float], grid: list[dict[str, int]]) -> dict:
    """Downbeat mode: send each cue to the nearest-in-time PQTZ beat with beat_in_bar == 1.

    First runs the simple snap (same raises: empty grid, >= half interval, two
    cues on one beat) and records per cue ``shift_beats`` = downbeat position -
    simple-snap position in the time-sorted grid. The track is
    ``phase_consistent`` only if every cue has the same shift and it is within
    +-MAX_PHASE_SHIFT_BEATS; only then are the downbeat targets meant to be
    applied. Otherwise callers must leave the track's cues where they are.
    Warnings from the simple snap are returned (not emitted) in ``warnings``.
    """
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        simple = snap_cues_to_pqtz(cue_ms_list, grid)
    beats = sorted(({"beat_index": i, "beat_in_bar": int(r["beat_in_bar"]), "time_ms": int(r["time_ms"])}
                    for i, r in enumerate(grid)), key=lambda r: r["time_ms"])
    pos_by_time = {b["time_ms"]: p for p, b in enumerate(beats)}
    downs = [p for p, b in enumerate(beats) if b["beat_in_bar"] == 1]
    if not downs:
        raise ValueError("PQTZ grid has no beat_in_bar==1")
    down_times = [beats[p]["time_ms"] for p in downs]
    cues = []
    for s in simple:
        j = bisect.bisect_left(down_times, s["input_ms"])
        cand = [k for k in (j - 1, j) if 0 <= k < len(downs)]
        k = min(cand, key=lambda q: (abs(down_times[q] - s["input_ms"]), q))
        target = beats[downs[k]]
        cues.append({"input_ms": s["input_ms"], "simple_ms": s["pqtz_ms"], "beat_in_bar_simple": s["beat_in_bar"],
                     "pqtz_ms": target["time_ms"], "beat_in_bar": 1, "offset_ms": s["offset_ms"],
                     "shift_beats": downs[k] - pos_by_time[s["pqtz_ms"]]})
    shifts = [c["shift_beats"] for c in cues]
    consistent = bool(shifts) and len(set(shifts)) == 1 and abs(shifts[0]) <= MAX_PHASE_SHIFT_BEATS
    if consistent and len({c["pqtz_ms"] for c in cues}) != len(cues):
        raise ValueError("two cues snap to the same downbeat")
    return {"cues": cues, "shifts": shifts, "phase_consistent": consistent,
            "constant_shift": shifts[0] if consistent else None,
            "warnings": [str(w.message) for w in caught]}
