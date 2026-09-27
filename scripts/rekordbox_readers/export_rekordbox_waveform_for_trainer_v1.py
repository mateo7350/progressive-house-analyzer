"""Read-only export: Rekordbox ANLZ waveform + track metadata -> JSON for the
CDJ Mix Trainer POC frontend.

Scope / guardrails:
    - Read-only. Never writes to master.db, never writes/modifies any ANLZ
      file. Only reads DjmdContent columns and parses .EXT/.DAT files with
      pyrekordbox's own tag parsers.
    - Does not import or modify src/rekordbox_db6_readonly.py (frozen) - it
      opens its own short-lived read-only session with the same
      no-autoflush, no-commit discipline, because it needs a few extra
      DjmdContent columns (BPM/KeyName/Length/AnalysisDataPath) that the
      frozen helper does not expose.
    - Only exports tags that are real, decoded Rekordbox data:
        PWV5 (color detail, ~150 Hz, RGB + height) -> "rgb" waveform
        PWV3 (mono detail, same ~150 Hz grid, height + brightness) -> "blue" waveform
        PWV4 (color preview, 1200 fixed buckets) -> overview
        PWV7 (.2EX, 3-band detail, ~150 Hz, 3 bytes/entry) -> "3band" detail waveform
        PWV6 (.2EX, 3-band preview, 1200 fixed buckets, 3 bytes/entry) -> "3band" overview
      PWV5's red/green/blue channels are exported as-is (labeled r/g/b) and
      are NOT reinterpreted as high/mid/low. The 3-band channels come only
      from PWV6/PWV7's own raw entry bytes, one byte each per column in
      [low, mid, high] order - this order and the 3-bytes-per-entry layout
      are read directly from pyrekordbox's own PWV6/PWV7 Construct structs
      (len_entry_bytes == 3), cross-checked against Deep Symmetry's
      published analysis and rekordcrate's frequency-sweep-tested Rust
      parser (see docs/... audit from this session). pyrekordbox itself is
      not modified: PWV6AnlzTag/PWV7AnlzTag have no .get() implemented, so
      this reads their already-parsed raw `.content["entries"]` bytes
      directly (the same Construct-parsed container pyrekordbox always
      produces) rather than adding a decoder into the library.
    - Output is plain JSON consumed by the frontend at runtime (fetch), not
      compiled into the JS bundle.

Usage: run once per track pair to (re)generate
frontend/public/rekordbox-data/<track_id>.json.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from pyrekordbox import Rekordbox6Database
from pyrekordbox.anlz import AnlzFile
from pyrekordbox.db6 import tables

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "frontend" / "public" / "rekordbox-data"
SHARE_ROOT = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "share"

# The TRUE, format-mandated sample rate of the "detail" waveform tags (PWV3/PWV5/PWV7) - not a measurement, a
# constant baked into the ANLZ format itself: pyrekordbox's own Construct definitions for PWV3 and PWV7 both
# require a fixed header field `Const(0x00960000, Int32ub)` (0x0096 = 150) for the file to even parse - i.e. every
# real PWV3/PWV7 tag Rekordbox ever writes is defined to be exactly 150 samples/second, independent of the track's
# length. Previously this was back-derived as `len(entries) / duration_seconds` using DjmdContent.Length, which
# Rekordbox stores rounded to a whole second - a track that's actually 453.9s long but has Length=453 got a
# resolution_hz ~0.2% too high, which is invisible for a cue near the start but compounds to a THIRD OF A SECOND
# of drift between the drawn waveform and the real beat grid by seven-plus minutes in (the exact "arranca bien
# pero se desfasa hacia el final" symptom - the memory cues themselves were always correct, only this waveform's
# own time axis was silently stretched). See structs.py's PWV3/PWV7 Struct definitions for the Const field.
PWV_DETAIL_HZ = 150.0

TRACKS_TO_EXPORT = {
    "running_in_circles": "C:/DJ_Ingestion/running_in_circles__dion_paola_aus_remix_.mp3",
    "escape_velocity": "C:/DJ_Ingestion/escape_velocity__ezequiel_arias_remix___free_download_.mp3",
}


def default_master_db() -> Path:
    return Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "master.db"


def anlz_ext_path(analysis_data_path: str) -> Path:
    # AnalysisDataPath is stored like "/PIONEER/USBANLZ/.../ANLZ0000.DAT"
    relative = analysis_data_path.lstrip("/")
    dat_path = SHARE_ROOT / relative
    return dat_path.with_suffix(".EXT")


def anlz_2ex_path(analysis_data_path: str) -> Path:
    relative = analysis_data_path.lstrip("/")
    dat_path = SHARE_ROOT / relative
    return dat_path.with_suffix(".2EX")


def read_3band_entries(entries_bytes: bytes) -> tuple[list[int], list[int], list[int]]:
    """Split raw PWV6/PWV7 entry bytes into low/mid/high one-byte-each columns.

    3 bytes per entry, order [low, mid, high] - read directly from the
    already-parsed raw bytes pyrekordbox's own PWV6/PWV7 Construct structs
    produce (len_entry_bytes == 3 in both, verified against our own files).
    No bit-shifting/masking is needed; this is a plain byte split.
    """
    n = len(entries_bytes) // 3
    low = [entries_bytes[i * 3] for i in range(n)]
    mid = [entries_bytes[i * 3 + 1] for i in range(n)]
    high = [entries_bytes[i * 3 + 2] for i in range(n)]
    return low, mid, high


def export_track(track_id: str, folder_path: str, db) -> dict:
    matches = db.session.query(tables.DjmdContent).filter_by(FolderPath=folder_path).all()
    if len(matches) != 1:
        raise RuntimeError(f"expected exactly one DjmdContent match for {folder_path!r}, got {len(matches)}")
    row = matches[0]

    ext_path = anlz_ext_path(str(row.AnalysisDataPath))
    if not ext_path.is_file():
        raise FileNotFoundError(ext_path)
    ext_file = AnlzFile.parse_file(str(ext_path))

    pwv3 = ext_file.get_tag("PWV3")
    pwv4 = ext_file.get_tag("PWV4")
    pwv5 = ext_file.get_tag("PWV5")

    blue_height, blue_brightness = pwv3.get()  # each 0..31 / 0..7 (raw pyrekordbox scale)
    color_heights, colors = pwv5.get()  # heights already normalized 0..1; colors raw 0..14 (see below)
    preview_heights, preview_colors, _preview_blues = pwv4.get()  # heights (n,2) [front, back]; colors (n,2,3)

    ex2_path = anlz_2ex_path(str(row.AnalysisDataPath))
    if not ex2_path.is_file():
        raise FileNotFoundError(ex2_path)
    ex2_file = AnlzFile.parse_file(str(ex2_path))
    pwv7 = ex2_file.get_tag("PWV7")  # 3-band detail, ~150 Hz
    pwv6 = ex2_file.get_tag("PWV6")  # 3-band preview, 1200 fixed buckets
    detail_low, detail_mid, detail_high = read_3band_entries(bytes(pwv7.content["entries"]))
    preview3_low, preview3_mid, preview3_high = read_3band_entries(bytes(pwv6.content["entries"]))

    duration_seconds = float(row.Length)
    bpm = float(row.BPM) / 100.0
    resolution_hz = PWV_DETAIL_HZ

    payload = {
        "track_id": track_id,
        "source": "rekordbox_anlz",
        "provenance": {
            "folder_path": folder_path,
            "content_id": str(row.ID),
            "analysis_data_path": str(row.AnalysisDataPath),
            "anlz_ext_file": str(ext_path),
            "anlz_2ex_file": str(ex2_path),
        },
        "meta": {
            "title": str(row.Title or ""),
            "artist": str(row.ArtistName or ""),
            "bpm": bpm,
            "key": str(row.KeyName or ""),
            "duration_seconds": duration_seconds,
        },
        "waveform_rgb_detail": {
            "tag": "PWV5",
            "resolution_hz": resolution_hz,
            "n": len(colors),
            "height": color_heights.tolist(),  # 0..1, real Rekordbox data
            "color_raw": colors.tolist(),  # [r,g,b] per column, 0..14 raw scale from pyrekordbox (3-bit fields, even-valued)
            "color_raw_max": 14,
        },
        "waveform_blue_detail": {
            "tag": "PWV3",
            "resolution_hz": resolution_hz,
            "n": len(blue_height),
            "height_raw": blue_height.tolist(),  # 0..31 raw scale
            "height_raw_max": 31,
            "brightness_raw": blue_brightness.tolist(),  # 0..7 raw scale
            "brightness_raw_max": 7,
        },
        "overview_preview": {
            "tag": "PWV4",
            "n": int(preview_heights.shape[0]),
            "front_height_raw": preview_heights[:, 0].tolist(),
            "back_height_raw": preview_heights[:, 1].tolist(),
            "front_color_raw": preview_colors[:, 0, :].tolist(),
            "back_color_raw": preview_colors[:, 1, :].tolist(),
            "note": "PWV4 is a fixed 1200-bucket preview spanning the full track, per Rekordbox's own analysis.",
        },
        "waveform_3band_detail": {
            "tag": "PWV7",
            "resolution_hz": PWV_DETAIL_HZ,
            "n": len(detail_low),
            "low": detail_low,
            "mid": detail_mid,
            "high": detail_high,
            "channel_max": 255,
            "note": "Raw one-byte-per-band columns from PWV7 (.2EX), order [low, mid, high]. Not derived from PWV5.",
        },
        "overview_3band_preview": {
            "tag": "PWV6",
            "n": len(preview3_low),
            "low": preview3_low,
            "mid": preview3_mid,
            "high": preview3_high,
            "channel_max": 255,
            "note": "Raw one-byte-per-band columns from PWV6 (.2EX), 1200 fixed buckets, order [low, mid, high].",
        },
    }
    return payload


def validate_3band(track_id: str, payload: dict) -> None:
    """Minimal read-only sanity check, per this pass's scope: confirm real
    variation, spot-check a few timestamps, and rule out a stuck channel or
    an obviously wrong byte order. Not a new research pass."""
    import statistics

    detail = payload["waveform_3band_detail"]
    for band in ("low", "mid", "high"):
        values = detail[band]
        mean = statistics.fmean(values)
        stdev = statistics.pstdev(values)
        vmin, vmax = min(values), max(values)
        flat = stdev < 1.0
        print(f"  [{track_id}] PWV7 {band}: mean={mean:.1f} stdev={stdev:.1f} min={vmin} max={vmax} {'*** FLAT/STUCK ***' if flat else ''}")

    n = detail["n"]
    sample_idx = [int(n * f) for f in (0.05, 0.25, 0.5, 0.75, 0.95)]
    print(f"  [{track_id}] PWV7 sample columns (low,mid,high) at 5/25/50/75/95%:")
    for i in sample_idx:
        print(f"    idx={i:>7} t={i / detail['resolution_hz']:.1f}s -> ({detail['low'][i]}, {detail['mid'][i]}, {detail['high'][i]})")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    db = Rekordbox6Database(path=str(default_master_db()), db_dir=str(default_master_db().parent))
    db.session.autoflush = False
    try:
        for track_id, folder_path in TRACKS_TO_EXPORT.items():
            payload = export_track(track_id, folder_path, db)
            out_path = OUT_DIR / f"{track_id}.json"
            out_path.write_text(json.dumps(payload), encoding="utf-8")
            print(f"{track_id}: wrote {out_path} ({out_path.stat().st_size} bytes), "
                  f"bpm={payload['meta']['bpm']}, key={payload['meta']['key']}, "
                  f"duration={payload['meta']['duration_seconds']}s, "
                  f"pwv5_n={payload['waveform_rgb_detail']['n']}, "
                  f"resolution_hz={payload['waveform_rgb_detail']['resolution_hz']:.3f}")
            validate_3band(track_id, payload)
    finally:
        db.session.close()


if __name__ == "__main__":
    main()
