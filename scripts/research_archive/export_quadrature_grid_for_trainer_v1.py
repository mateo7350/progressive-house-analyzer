"""Read-only export: real 32-beat quadrature grid -> JSON for the Mix
Trainer's Quadrature Count game.

Does not recompute anything - reuses the quadrature boundaries already
materialized by the frozen LF Clock V1 + Anchor V2 pipeline in
output/bass_quality_diagnostic_v1/timelines/<track_id>.json (built by
scripts/run_bass_quality_diagnostic_v1.py earlier this project). This
script only re-shapes that already-real data into the small schema the
trainer needs; it does not touch src/beat_clock.py, src/beat_anchor.py, or
any ANLZ/DB6 file.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TIMELINES_DIR = ROOT / "output" / "bass_quality_diagnostic_v1" / "timelines"
OUT_DIR = ROOT / "frontend" / "public" / "quadrature-grid"

TRACKS = ["running_in_circles", "escape_velocity"]


def export_track(track_id: str) -> dict:
    payload = json.loads((TIMELINES_DIR / f"{track_id}.json").read_text(encoding="utf-8"))
    quadratures = [
        {
            "index": q["quadrature"],
            "start_seconds": q["start_seconds"],
            "end_seconds": q["end_seconds"],
            # ENERGY CONTINUITY (Mix Trainer Game 3): broadband_dbfs is
            # already materialized per-quadrature in the same timelines
            # file - a generic loudness measure, NOT one of the low-end-
            # specific fields from the closed low-end-quality research.
            # Optional field: Game 1/Game 2's QuadratureGridEntry simply
            # ignores it, so this is backward-compatible.
            "broadband_dbfs": q.get("broadband_dbfs"),
        }
        for q in payload["quadratures"]
    ]
    return {
        "track_id": track_id,
        "source": "lf_clock_v1_anchor_v2_quadrature_grid",
        "provenance": "output/bass_quality_diagnostic_v1/timelines/" + track_id + ".json",
        "n": len(quadratures),
        "quadratures": quadratures,
    }


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for track_id in TRACKS:
        payload = export_track(track_id)
        out_path = OUT_DIR / f"{track_id}.json"
        out_path.write_text(json.dumps(payload), encoding="utf-8")
        print(f"{track_id}: {payload['n']} quadratures -> {out_path}")


if __name__ == "__main__":
    main()
