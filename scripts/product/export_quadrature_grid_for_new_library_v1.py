"""Read-only export: real 32-beat quadrature grid -> JSON for New Official
Library tracks (Mix Trainer Games 1/2 - Quadrature Count, Pivot Match).

Generalizes the closed-research-only 2-track POC export
(scripts/research_archive/export_quadrature_grid_for_trainer_v1.py) the same
way export_half_quadrature_grid_for_new_library_v1.py already generalized
the 16-beat version:
    - Reuses run_bass_quality_diagnostic_v1.analyze_quadrature UNCHANGED
      (same broadband_dbfs formula, no new signal/model). broadband_dbfs is
      a generic per-window loudness measure, NOT one of the low-end-specific
      fields from the closed low-end-quality research.
    - Does NOT re-run Anchor V2. Reads the real beat_times array already
      cached by scripts/analyze_new_library_track_v1.py at
      data/new_library_analysis/<track_id>/beat_clock.json - the same beat
      grid the half-quadrature export already uses. Never reopens or
      re-reads output/bass_quality_diagnostic_v1/timelines/ (the CLOSED
      low-end-quality research byproduct the legacy 2-track export read
      from - that dependency is exactly what made the legacy export
      unable to generalize past its original 4 tracks).
    - Writes to frontend/public/quadrature-grid/<track_id>.json - the SAME
      shape frontend/src/mix-trainer/shared/gameData.ts's
      fetchQuadratureGridOnce() already parses, so Games 1/2 work unmodified
      for New Official Library tracks. Never touches the existing
      running_in_circles.json / escape_velocity.json files.

Usage:
    python scripts/product/export_quadrature_grid_for_new_library_v1.py --track-id <track_id>
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import librosa
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
ANALYSIS_DIR = ROOT / "data" / "new_library_analysis"
OUT_DIR = ROOT / "frontend" / "public" / "quadrature-grid"
QUADRATURE_BEATS = 32  # frozen - matches the legacy export's quadrature length


def _load_diagnostic_module():
    """Imports run_bass_quality_diagnostic_v1.py as a module (unmodified) to
    reuse its analyze_quadrature helper verbatim - without executing its own
    main() (guarded by __name__ == '__main__')."""
    spec = importlib.util.spec_from_file_location(
        "run_bass_quality_diagnostic_v1", ROOT / "scripts" / "product" / "run_bass_quality_diagnostic_v1.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def export_track(track_id: str, bqd) -> dict:
    track_dir = ANALYSIS_DIR / track_id
    beat_clock = json.loads((track_dir / "beat_clock.json").read_text(encoding="utf-8"))
    summary = json.loads((track_dir / "summary.json").read_text(encoding="utf-8"))
    beat_times = [float(t) for t in beat_clock["beat_times"]]
    audio_path = Path(summary["audio_path"])
    n_beats = len(beat_times)

    # Same "only complete 32-beat quadratures" rule as the frozen legacy
    # export. A quadrature's END needs an actual beat_times entry too, so
    # when n_beats is an exact multiple of 32 the last window is excluded
    # (its end beat index would be n_beats, out of range) rather than
    # producing a quadrature with no real end timestamp.
    n_full_quadratures = (n_beats - 1) // QUADRATURE_BEATS if n_beats > 0 else 0

    stereo, sr = librosa.load(str(audio_path), sr=None, mono=False)
    if stereo.ndim == 1:
        stereo = np.stack([stereo, stereo], axis=0)

    quadratures = []
    for i in range(n_full_quadratures):
        start_beat = i * QUADRATURE_BEATS
        end_beat = start_beat + QUADRATURE_BEATS
        start_seconds = beat_times[start_beat]
        end_seconds = beat_times[end_beat]
        features = bqd.analyze_quadrature(stereo, sr, start_seconds, end_seconds)
        quadratures.append(
            {
                "index": i + 1,
                "start_seconds": float(start_seconds),
                "end_seconds": float(end_seconds),
                "broadband_dbfs": features["broadband_dbfs"] if features is not None else None,
            }
        )

    return {
        "track_id": track_id,
        "source": "quadrature_grid_new_library_v1",
        "provenance": f"data/new_library_analysis/{track_id}/beat_clock.json (beat_times) + {audio_path}",
        "n": len(quadratures),
        "quadratures": quadratures,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--track-id", required=True)
    args = parser.parse_args()

    track_dir = ANALYSIS_DIR / args.track_id
    if not track_dir.is_dir():
        raise FileNotFoundError(f"No New Official Library analysis found for track_id={args.track_id} under {track_dir}")

    bqd = _load_diagnostic_module()
    payload = export_track(args.track_id, bqd)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"{args.track_id}.json"
    out_path.write_text(json.dumps(payload), encoding="utf-8")
    print(f"{args.track_id}: {payload['n']} quadratures -> {out_path}")


if __name__ == "__main__":
    main()
