"""Read and compare Rekordbox beat grids for offline validation only."""

from __future__ import annotations

import struct

import numpy as np


def parse_pqtz_section(section: bytes):
    """Decode a complete PQTZ section using the documented big-endian layout."""
    if section[:4] != b"PQTZ" or len(section) < 24:
        raise ValueError("not a complete PQTZ section")
    header_size, section_size = struct.unpack_from(">II", section, 4)
    if header_size != 24 or section_size != len(section):
        raise ValueError("invalid PQTZ section dimensions")
    beat_count = struct.unpack_from(">I", section, 20)[0]
    if header_size + beat_count * 8 != section_size:
        raise ValueError("PQTZ beat count does not match section size")
    rows = []
    for index in range(beat_count):
        beat_in_bar, tempo_x100, time_ms = struct.unpack_from(">HHI", section, header_size + index * 8)
        if beat_in_bar not in (1, 2, 3, 4):
            raise ValueError(f"invalid PQTZ beat-in-bar value {beat_in_bar}")
        rows.append({
            "rekordbox_beat_index": index,
            "timestamp": time_ms / 1000.0,
            "time_ms": time_ms,
            "beat_in_bar": beat_in_bar,
            "bpm": tempo_x100 / 100.0,
            "tempo_x100": tempo_x100,
        })
    return rows


def match_beat_grids(our_rows, rekordbox_rows, tolerance_seconds=0.25):
    """Greedily form one-to-one nearest temporal matches within a tolerance."""
    if our_rows and "beat_index" not in our_rows[0]:
        raise ValueError(f"our grid lacks beat_index; fields={list(our_rows[0])}")
    candidates = []
    for our_index, our in enumerate(our_rows):
        our_time = float(our["beat_time"])
        for rb_index in np.searchsorted(
            [row["timestamp"] for row in rekordbox_rows],
            [our_time - tolerance_seconds, our_time + tolerance_seconds],
        ):
            start = max(0, int(rb_index) - 1)
            end = min(len(rekordbox_rows), int(rb_index) + 1)
            for candidate in range(start, end):
                delta = our_time - float(rekordbox_rows[candidate]["timestamp"])
                if abs(delta) <= tolerance_seconds:
                    candidates.append((abs(delta), our_index, candidate, delta, our, rekordbox_rows[candidate]))
    used_our, used_rb, matches = set(), set(), []
    for _, our_index, rb_index, delta, our, rb in sorted(candidates, key=lambda item: item[:4]):
        if our_index in used_our or rb_index in used_rb:
            continue
        used_our.add(our_index)
        used_rb.add(rb_index)
        if "beat_index" not in our:
            raise ValueError(f"candidate source row fields={list(our)}; our_index={our_index}; rb_index={rb_index}")
        matches.append({
            "our_beat_index": int(our["beat_index"]),
            "rekordbox_beat_index": int(rb["rekordbox_beat_index"]),
            "our_timestamp": float(our["beat_time"]),
            "rekordbox_timestamp": float(rb["timestamp"]),
            "difference_ms": float(delta * 1000.0),
            "absolute_difference_ms": float(abs(delta) * 1000.0),
            "our_beat_in_bar": int(our["beat_in_bar"]),
            "rekordbox_beat_in_bar": int(rb["beat_in_bar"]),
            "phase_match": int(our["beat_in_bar"]) == int(rb["beat_in_bar"]),
        })
    return sorted(matches, key=lambda row: row["our_beat_index"]), sorted(set(range(len(our_rows))) - used_our), sorted(set(range(len(rekordbox_rows))) - used_rb)


def summarize_matches(matches):
    errors = np.asarray([row["absolute_difference_ms"] for row in matches], dtype=float)
    signed = np.asarray([row["difference_ms"] for row in matches], dtype=float)
    if not errors.size:
        raise ValueError("no beat matches to summarize")
    return {
        "matched_beats": int(errors.size),
        "mean_absolute_error_ms": float(np.mean(errors)),
        "median_absolute_error_ms": float(np.median(errors)),
        "p95_absolute_error_ms": float(np.percentile(errors, 95)),
        "maximum_absolute_error_ms": float(np.max(errors)),
        "within_10ms_percent": float(np.mean(errors <= 10) * 100),
        "within_20ms_percent": float(np.mean(errors <= 20) * 100),
        "within_50ms_percent": float(np.mean(errors <= 50) * 100),
        "beat_in_bar_accuracy_percent": float(np.mean([row["phase_match"] for row in matches]) * 100),
        "signed_error_first_ms": float(signed[0]),
        "signed_error_last_ms": float(signed[-1]),
        "signed_drift_ms": float(signed[-1] - signed[0]),
    }
