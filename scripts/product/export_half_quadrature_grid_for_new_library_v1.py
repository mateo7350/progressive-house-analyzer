"""Read-only export: HALF-QUADRATURE (16-beat) grid for New Official
Library tracks (Section Ground Truth editor + future Game 4), generalized
from the frozen 2-track POC export.

Scope / guardrails (mirrors scripts/export_half_quadrature_energy_for_trainer_v1.py
exactly, generalized to an arbitrary track_id instead of a hardcoded pair):
    - Read-only. Never writes to master.db, any ANLZ file, or any file
      under src/. Imports run_bass_quality_diagnostic_v1.analyze_quadrature
      UNCHANGED - same broadband_dbfs formula, no new signal/model.
    - Does NOT re-run Anchor V2. Reuses the exact real beat_times array
      already cached by scripts/analyze_new_library_track_v1.py at
      data/new_library_analysis/<track_id>/beat_clock.json - the same
      beat grid that track's 32-beat quadratures.json is built from.
    - Writes to frontend/public/half-quadrature-grid/<track_id>.json -
      the SAME path convention Game 3's frozen halfQuadratureGridData.ts
      already fetches from, so that loader works unmodified for New
      Official Library tracks too. Never touches the existing
      running_in_circles.json / escape_velocity.json files.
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
OUT_DIR = ROOT / "frontend" / "public" / "half-quadrature-grid"
HALF_QUADRATURE_BEATS = 16  # 4 bars - frozen, matches Game 3's export


def _load_diagnostic_module():
    """Imports run_bass_quality_diagnostic_v1.py as a module (unmodified)
    to reuse its analyze_quadrature/rms/db helpers verbatim - without
    executing its own main() (guarded by __name__ == '__main__')."""
    spec = importlib.util.spec_from_file_location("run_bass_quality_diagnostic_v1", ROOT / "scripts" / "product" / "run_bass_quality_diagnostic_v1.py")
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

    # Same "only complete 32-beat quadratures" rule as the frozen export -
    # matches the track's own quadratures.json count exactly.
    n_full_quadratures = n_beats // 32
    n_steps = n_full_quadratures * 2

    stereo, sr = librosa.load(str(audio_path), sr=None, mono=False)
    if stereo.ndim == 1:
        stereo = np.stack([stereo, stereo], axis=0)

    positions = []
    for step in range(n_steps + 1):  # inclusive of the final boundary
        beat_index = step * HALF_QUADRATURE_BEATS
        if beat_index >= n_beats:
            break
        time_seconds = beat_times[beat_index]

        before16_dbfs = None
        if beat_index - HALF_QUADRATURE_BEATS >= 0:
            window_start = beat_times[beat_index - HALF_QUADRATURE_BEATS]
            features = bqd.analyze_quadrature(stereo, sr, window_start, time_seconds)
            if features is not None:
                before16_dbfs = features["broadband_dbfs"]

        after16_dbfs = None
        if beat_index + HALF_QUADRATURE_BEATS < n_beats:
            window_end = beat_times[beat_index + HALF_QUADRATURE_BEATS]
            features = bqd.analyze_quadrature(stereo, sr, time_seconds, window_end)
            if features is not None:
                after16_dbfs = features["broadband_dbfs"]

        positions.append(
            {
                "beat_index": beat_index,
                "time_seconds": float(time_seconds),
                "quadrature_index": beat_index // 32 + 1,
                "is_half": bool((beat_index // 16) % 2 == 1),
                "before_16beats_dbfs": before16_dbfs,
                "after_16beats_dbfs": after16_dbfs,
            }
        )

    return {
        "track_id": track_id,
        "source": "half_quadrature_energy_new_library_v1",
        "provenance": f"data/new_library_analysis/{track_id}/beat_clock.json (beat_times) + {audio_path}",
        "beats_per_step": HALF_QUADRATURE_BEATS,
        "n_positions": len(positions),
        "positions": positions,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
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
    print(f"{args.track_id}: {payload['n_positions']} half-quadrature positions -> {out_path}")


if __name__ == "__main__":
    main()
