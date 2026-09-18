"""Read-only export: real beat grid for New Official Library tracks, in
the exact shape trainer/beatGridData.ts already fetches
(frontend/public/beatgrid/<track_id>.json, {"beat_times_seconds": [...]})
- generalized from the legacy PQTZ-based export.

For New Official Library tracks there is no Rekordbox PQTZ data (no
Rekordbox entry exists for a Bandcamp import) and none is used here - the
"real beat" is simply the same Anchor V2 beat_times array already cached
by scripts/analyze_new_library_track_v1.py at
data/new_library_analysis/<track_id>/beat_clock.json. Pure reshape, no
recomputation, no ANLZ/master.db access.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ANALYSIS_DIR = ROOT / "data" / "new_library_analysis"
OUT_DIR = ROOT / "frontend" / "public" / "beatgrid"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--track-id", required=True)
    args = parser.parse_args()

    beat_clock_path = ANALYSIS_DIR / args.track_id / "beat_clock.json"
    if not beat_clock_path.is_file():
        raise FileNotFoundError(f"No cached beat_clock.json for track_id={args.track_id} at {beat_clock_path}")
    beat_clock = json.loads(beat_clock_path.read_text(encoding="utf-8"))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"{args.track_id}.json"
    out_path.write_text(json.dumps({"beat_times_seconds": beat_clock["beat_times"]}), encoding="utf-8")
    print(f"{args.track_id}: {len(beat_clock['beat_times'])} beats -> {out_path}")


if __name__ == "__main__":
    main()
