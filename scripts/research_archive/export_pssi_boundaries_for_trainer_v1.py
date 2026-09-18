"""Read-only export: PSSI (Rekordbox Song Structure) phrase boundaries,
snapped to our real quadrature grid, for the Mix Trainer's EASY/MEDIUM
Quadrature Count questions.

Scope / guardrails:
    - Read-only. Never writes to master.db or any ANLZ file.
    - Does not modify pyrekordbox; reads PSSI's already-parsed raw
      Construct content directly (same technique as the PWV6/PWV7 read
      in this project - pyrekordbox has no .get() decoder for PSSI).
    - Does NOT correct or nudge PSSI data. A boundary is only used if it
      already lands within 2 beats of one of our own real quadrature
      starts (LF Clock V1 + Anchor V2); otherwise it is discarded, not
      snapped-and-kept.
    - kind -> phrase label mapping is exactly the table documented by
      Deep Symmetry (djl-analysis.deepsymmetry.org/rekordbox-export-
      analysis/anlz.html, "Phrase labels in each mood"), explicitly
      flagged there as reverse-engineered/best-guess, not an official
      Pioneer specification. Unmapped combinations are labeled "Unknown".
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from pyrekordbox.anlz import AnlzFile

ROOT = Path(__file__).resolve().parents[2]
SHARE_ROOT = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "share"
TIMELINES_DIR = ROOT / "output" / "bass_quality_diagnostic_v1" / "timelines"
OUT_DIR = ROOT / "frontend" / "public" / "pssi-boundaries"

MAX_SNAP_BEATS = 2.0

TRACKS = {
    "running_in_circles": "C:/DJ_Ingestion/running_in_circles__dion_paola_aus_remix_.mp3",
    "escape_velocity": "C:/DJ_Ingestion/escape_velocity__ezequiel_arias_remix___free_download_.mp3",
}

# Deep Symmetry's documented "Phrase labels in each mood" table (best-guess,
# not an official Pioneer spec). Phrase ID -> label, per mood bank.
PHRASE_LABELS = {
    1: {1: "Intro", 2: "Verse 1", 3: "Verse 1", 4: "Verse 1", 5: "Verse 2", 6: "Verse 2", 7: "Verse 2", 8: "Bridge", 9: "Chorus", 10: "Outro"},  # Low
    2: {1: "Intro", 2: "Verse 1", 3: "Verse 2", 4: "Verse 3", 5: "Verse 4", 6: "Verse 5", 7: "Verse 6", 8: "Bridge", 9: "Chorus", 10: "Outro"},  # Mid
    3: {1: "Intro", 2: "Up", 3: "Down", 5: "Chorus", 6: "Outro"},  # High (mood value 3 per pyrekordbox's own "High=1,Mid=2,Low=3"? see note below)
}
# NOTE on mood numbering: pyrekordbox's file.py comment says "Mood: High=1,
# Mid=2, Low=3" (the order it uses for its own garbled-tag sanity check),
# which is what this script follows: mood 1 -> High bank, 2 -> Mid, 3 -> Low.
MOOD_TO_BANK = {1: "high", 2: "mid", 3: "low"}
BANK_TO_TABLE = {"high": PHRASE_LABELS[3], "mid": PHRASE_LABELS[2], "low": PHRASE_LABELS[1]}


def anlz_dat_path(analysis_data_path: str) -> Path:
    relative = analysis_data_path.lstrip("/")
    return (SHARE_ROOT / relative).with_suffix(".DAT")


def anlz_ext_path(analysis_data_path: str) -> Path:
    relative = analysis_data_path.lstrip("/")
    return (SHARE_ROOT / relative).with_suffix(".EXT")


def load_analysis_data_path(folder_path: str) -> str:
    from pyrekordbox import Rekordbox6Database
    from pyrekordbox.db6 import tables

    master_db = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "master.db"
    db = Rekordbox6Database(path=str(master_db), db_dir=str(master_db.parent))
    db.session.autoflush = False
    try:
        row = db.session.query(tables.DjmdContent).filter_by(FolderPath=folder_path).one()
        return str(row.AnalysisDataPath)
    finally:
        db.session.close()


def load_quadrature_starts(track_id: str) -> list[float]:
    payload = json.loads((TIMELINES_DIR / f"{track_id}.json").read_text(encoding="utf-8"))
    return [q["start_seconds"] for q in payload["quadratures"]]


def export_track(track_id: str, folder_path: str) -> dict:
    analysis_data_path = load_analysis_data_path(folder_path)
    dat = AnlzFile.parse_file(str(anlz_dat_path(analysis_data_path)))
    ext = AnlzFile.parse_file(str(anlz_ext_path(analysis_data_path)))

    pqtz = dat.get_tag("PQTZ")
    beat_times = pqtz.get_times()

    pssi = ext.get_tag("PSSI")
    c = pssi.content
    mood = int(c.mood)
    bank = MOOD_TO_BANK.get(mood, "unknown")
    label_table = BANK_TO_TABLE.get(bank, {})

    quad_starts = load_quadrature_starts(track_id)
    quad_period = quad_starts[1] - quad_starts[0] if len(quad_starts) > 1 else None
    bpm_beat_seconds = None
    if len(beat_times) > 1:
        bpm_beat_seconds = float((beat_times[-1] - beat_times[0]) / (len(beat_times) - 1))

    boundaries = []
    discarded = []
    for entry in c.entries:
        beat_1indexed = int(entry.beat)
        beat_idx0 = beat_1indexed - 1
        if not (0 <= beat_idx0 < len(beat_times)):
            discarded.append({"index": int(entry.index), "reason": "beat_out_of_range"})
            continue
        t = float(beat_times[beat_idx0])
        if not quad_starts or bpm_beat_seconds is None:
            discarded.append({"index": int(entry.index), "reason": "no_quadrature_grid"})
            continue
        diffs = [abs(t - qs) for qs in quad_starts]
        nearest_i = min(range(len(quad_starts)), key=lambda i: diffs[i])
        nearest_err_beats = diffs[nearest_i] / bpm_beat_seconds
        kind = int(entry.kind)
        if nearest_err_beats <= MAX_SNAP_BEATS:
            boundaries.append({
                "pssi_index": int(entry.index),
                "quadrature_index": nearest_i + 1,  # 1-indexed, matches quadrature-grid export
                "snapped_time_seconds": quad_starts[nearest_i],
                "pssi_time_seconds": t,
                "snap_error_beats": nearest_err_beats,
                "kind": kind,
                "label": label_table.get(kind, "Unknown"),
            })
        else:
            discarded.append({
                "index": int(entry.index), "reason": "beyond_max_snap_beats",
                "snap_error_beats": nearest_err_beats, "kind": kind,
            })

    return {
        "track_id": track_id,
        "source": "pssi_snapped_to_quadrature_grid",
        "mood": mood,
        "mood_bank": bank,
        "max_snap_beats": MAX_SNAP_BEATS,
        "total_pssi_entries": len(c.entries),
        "valid_boundaries": boundaries,
        "discarded": discarded,
    }


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for track_id, folder_path in TRACKS.items():
        payload = export_track(track_id, folder_path)
        out_path = OUT_DIR / f"{track_id}.json"
        out_path.write_text(json.dumps(payload), encoding="utf-8")
        print(f"{track_id}: {len(payload['valid_boundaries'])}/{payload['total_pssi_entries']} valid boundaries -> {out_path}")


if __name__ == "__main__":
    main()
