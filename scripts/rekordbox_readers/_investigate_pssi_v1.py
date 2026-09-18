"""Read-only investigation of the PSSI (Song Structure) ANLZ tag: does it
carry usable structural boundaries for the Mix Trainer? Does not modify
any ANLZ/DB6 file, does not touch pyrekordbox, does not implement anything
productive - diagnostic only."""
import json
import os
from pathlib import Path

from pyrekordbox.anlz import AnlzFile

BASE = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "share"

TRACKS = {
    "running_in_circles": "918/6af82-c292-4643-9ec0-c56c2b15283f",
    "escape_velocity": "765/20df4-afd1-45ea-8fe0-e06116ec15e2",
}

ROOT = Path(__file__).resolve().parents[2]


def load_quadratures(track_id):
    payload = json.loads((ROOT / "output" / "bass_quality_diagnostic_v1" / "timelines" / f"{track_id}.json").read_text(encoding="utf-8"))
    return [q["start_seconds"] for q in payload["quadratures"]]


for track_id, sub in TRACKS.items():
    d = BASE / "PIONEER" / "USBANLZ" / sub
    ext = AnlzFile.parse_file(str(d / "ANLZ0000.EXT"))
    dat = AnlzFile.parse_file(str(d / "ANLZ0000.DAT"))

    pqtz = dat.get_tag("PQTZ")
    beat_times = pqtz.get_times()  # seconds, one per beat, index 0 = beat 1
    print(f"=== {track_id} ===")
    print(f"  PQTZ: {len(beat_times)} beats, first few times: {beat_times[:5].tolist()}")

    pssi_tag = ext.get_tag("PSSI")
    c = pssi_tag.content
    print(f"  PSSI header: mood={c.mood} end_beat={c.end_beat} bank={c.bank} len_entries={c.len_entries}")
    entries = c.entries
    print(f"  PSSI entries: {len(entries)}")

    quad_starts = load_quadratures(track_id)
    quad_period = quad_starts[1] - quad_starts[0] if len(quad_starts) > 1 else None

    kinds_seen = set()
    rows = []
    for e in entries:
        beat_1indexed = e.beat
        beat_idx0 = beat_1indexed - 1
        if 0 <= beat_idx0 < len(beat_times):
            t = float(beat_times[beat_idx0])
        else:
            t = None
        kinds_seen.add(int(e.kind))
        # distance to nearest quadrature start, in beats (using our own quadrature grid + bpm)
        nearest_err_sec = None
        nearest_err_beats = None
        if t is not None and quad_starts:
            diffs = [abs(t - qs) for qs in quad_starts]
            nearest_err_sec = min(diffs)
            if quad_period:
                nearest_err_beats = nearest_err_sec / quad_period * 32
        rows.append({
            "index": int(e.index), "beat": beat_1indexed, "kind": int(e.kind),
            "b": int(e.b), "fill": int(e.fill),
            "time_s": t, "nearest_quad_err_s": nearest_err_sec, "nearest_quad_err_beats": nearest_err_beats,
        })

    print(f"  kind values observed: {sorted(kinds_seen)}")
    for r in rows:
        print(f"    idx={r['index']:>2} beat={r['beat']:>5} kind={r['kind']:>3} b={r['b']} fill={r['fill']} "
              f"t={r['time_s']!s:>8} nearest_quad_err_s={r['nearest_quad_err_sec'] if False else r['nearest_quad_err_s']!s:>8} "
              f"err_beats={r['nearest_quad_err_beats']!s:>8}")
    print()
