"""Read-only source validation and 1001Tracklists alignment for Simon Vuarambon.

No audio features are calculated. Segment boundaries mean cue-to-next-cue only;
they do not claim isolated track audio in a DJ mix.
"""
from __future__ import annotations

import csv
import html as html_lib
import json
import re
from pathlib import Path

import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "audio" / "sets"
AUDIO = SOURCE / "Simon Vuarambon - Live at Stereo, Montreal - 21.09.2024.wav"
TRACKLIST = SOURCE / "Simon Vuarambon @ Stereo Montréal, Canada 2024-09-21.html"
OUT = ROOT / "output" / "set_intensity_study" / "simon_stereo_montreal_2024"
BASE_URL = "https://www.1001tracklists.com"


def time_text(seconds: float) -> str:
    seconds = int(round(seconds))
    return f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"


def metadata(block: str, key: str) -> str:
    match = re.search(rf'<meta\s+itemprop="{re.escape(key)}"\s+content="([^"]*)"', block, re.I)
    return html_lib.unescape(match.group(1)).strip() if match else ""


def parse_duration(value: str) -> int | str:
    match = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value)
    if not match:
        return ""
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def parse_tracklist(source: str) -> list[dict]:
    # A 1001Tracklists row with an unplaced ID has an explicit hidden cue value
    # of zero but no cueValuesEntry. Preserve it as a valid position with a
    # missing timestamp instead of inventing a time from neighbouring rows.
    cue_matches = re.findall(
        r"cueValuesEntry\.seconds\s*=\s*([0-9.]+);\s*cueValuesEntry\.number\s*=\s*'([0-9]+)'.*?cueValuesEntry\.ids\[0\]\s*=\s*'tlp([0-9]+)_content'",
        source,
        re.S,
    )
    if len(cue_matches) != 49:
        raise RuntimeError(f"expected 49 timestamped cue entries, found {len(cue_matches)}")
    if any(int(number) != int(content_index) + 1 for _seconds, number, content_index in cue_matches):
        raise RuntimeError("1001 cue number/content index mapping is inconsistent")
    cues = {int(content_index) + 1: float(seconds) for seconds, _number, content_index in cue_matches}
    content_matches = list(re.finditer(r'id="tlp(\d+)_content"', source, re.I))
    if len(content_matches) != 53:
        raise RuntimeError(f"expected 53 track content entries, found {len(content_matches)}")
    positions: list[dict] = []
    for position, match in enumerate(content_matches, 1):
        next_start = content_matches[position].start() if position < len(content_matches) else len(source)
        block = source[match.start():next_start]
        display = metadata(block, "name")
        artist = metadata(block, "byArtist")
        duration = parse_duration(metadata(block, "duration"))
        genre = metadata(block, "genre")
        url = metadata(block, "url")
        # 1001's unrecognized positions are structurally still valid entries.
        is_id = display.strip().casefold() == "id - id" or bool(re.search(r'class="trackValue[^>]*\bredTxt\b', block))
        if is_id:
            artist, title, identified = "ID", "ID", False
            display = "ID - ID"
        else:
            identified = True
            if artist and display.startswith(artist + " - "):
                title = display[len(artist) + 3:].strip()
            elif " - " in display:
                parsed_artist, title = display.split(" - ", 1)
                artist = artist or parsed_artist.strip()
                title = title.strip()
            else:
                title = display
            if not artist or not title:
                raise RuntimeError(f"unparseable identified position {position}: {display!r}")
        positions.append({
            "track_index": position, "cue_seconds": cues.get(position, ""),
            "cue_hhmmss": time_text(cues[position]) if position in cues else "",
            "artist": artist, "title": title, "display_name": display or "ID - ID", "identified": identified,
            "track_url": BASE_URL + url if url.startswith("/") else url,
            "genre": genre, "metadata_track_duration": duration,
        })
    return positions


def audio_audit(path: Path) -> dict:
    info = sf.info(path)
    read_frames = 0
    try:
        with sf.SoundFile(path, "r") as wav:
            for block in wav.blocks(blocksize=1_000_000, dtype="int16", always_2d=True):
                read_frames += len(block)
        readable = read_frames == info.frames
        error = ""
    except Exception as exc:  # no change to the source; retain exact failure
        readable, error = False, f"{type(exc).__name__}: {exc}"
    duration = info.frames / info.samplerate
    return {
        "path": str(path), "file_size_bytes": path.stat().st_size,
        "duration_seconds": duration, "duration_hhmmss": time_text(duration),
        "sample_rate_hz": int(info.samplerate), "channels": int(info.channels),
        "format": info.format, "subtype": info.subtype, "frames": int(info.frames),
        "readable_end_to_end": readable, "frames_read_in_validation": int(read_frames), "read_error": error,
    }


def csv_write(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader(); writer.writerows(rows)


def main() -> None:
    if not AUDIO.is_file() or not TRACKLIST.is_file():
        raise FileNotFoundError("required local WAV or HTML tracklist is missing")
    OUT.mkdir(parents=True, exist_ok=True)
    audit = audio_audit(AUDIO)
    source = TRACKLIST.read_text(encoding="utf-8")
    positions = parse_tracklist(source)
    duration = audit["duration_seconds"]
    segment_rows = []
    for index, position in enumerate(positions):
        start = position["cue_seconds"]
        end = positions[index + 1]["cue_seconds"] if index + 1 < len(positions) else duration
        available = isinstance(start, float) and isinstance(end, float)
        segment_rows.append({**position, "segment_start_seconds": start if available else "", "segment_end_seconds": end if available else "",
                             "segment_duration_seconds": end - start if available else "", "segment_definition": "cue_to_next_cue"})
    timestamped = [row for row in positions if isinstance(row["cue_seconds"], float)]
    intervals = [timestamped[i + 1]["cue_seconds"] - timestamped[i]["cue_seconds"] for i in range(len(timestamped) - 1)]
    suspicious = [{"from_track_index": timestamped[i]["track_index"], "to_track_index": timestamped[i + 1]["track_index"],
                   "seconds": interval, "hhmmss": time_text(interval),
                   "reason": "greater_than_15_minutes" if interval > 900 else "less_than_1_minute"}
                  for i, interval in enumerate(intervals) if interval > 900 or interval < 60]
    cues = [row["cue_seconds"] for row in timestamped]
    nonnegative_segments = all(row["segment_duration_seconds"] >= 0 for row in segment_rows if row["segment_duration_seconds"] != "")
    qc = {
        "source_html": str(TRACKLIST), "source_audio": str(AUDIO),
        "total_positions": len(positions), "identified_positions": sum(row["identified"] for row in positions),
        "id_id_positions": sum(not row["identified"] for row in positions),
        "positions_missing_direct_cue": [row["track_index"] for row in positions if row["cue_seconds"] == ""],
        "timestamped_positions": len(timestamped), "segments_with_direct_cue_to_next_cue": sum(row["segment_duration_seconds"] != "" for row in segment_rows),
        "cues_strictly_increasing": all(a < b for a, b in zip(cues, cues[1:])),
        "all_cues_within_audio_duration": all(0 <= cue <= duration for cue in cues),
        "no_negative_segments": nonnegative_segments,
        "first_cue_seconds": cues[0], "first_cue_hhmmss": time_text(cues[0]),
        "last_cue_seconds": cues[-1], "last_cue_hhmmss": time_text(cues[-1]),
        "audio_end_seconds": duration, "audio_end_hhmmss": time_text(duration),
        "coverage_from_first_cue_seconds": duration - cues[0],
        "last_cue_to_audio_end_seconds": duration - cues[-1],
        "cue_interval_seconds": {"median": sorted(intervals)[len(intervals) // 2] if len(intervals) % 2 else (sorted(intervals)[len(intervals)//2-1]+sorted(intervals)[len(intervals)//2])/2,
                                 "min": min(intervals), "max": max(intervals)},
        "suspicious_cue_intervals": suspicious,
    }
    qc["valid"] = bool(audit["readable_end_to_end"] and qc["cues_strictly_increasing"] and qc["all_cues_within_audio_duration"] and qc["no_negative_segments"] and not qc["positions_missing_direct_cue"])
    (OUT / "01_audio_audit.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    source_fields = ["track_index", "cue_seconds", "cue_hhmmss", "artist", "title", "display_name", "identified", "track_url", "genre", "metadata_track_duration"]
    csv_write(OUT / "02_tracklist_parsed.csv", positions, source_fields)
    main_fields = ["track_index", "cue_seconds", "cue_hhmmss", "segment_start_seconds", "segment_end_seconds", "segment_duration_seconds", "artist", "title", "display_name", "identified", "track_url", "genre", "metadata_track_duration", "segment_definition"]
    csv_write(OUT / "03_track_segments.csv", segment_rows, main_fields)
    (OUT / "04_alignment_qc.json").write_text(json.dumps(qc, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"audio": audit, "qc": qc}, indent=2))


if __name__ == "__main__":
    main()
