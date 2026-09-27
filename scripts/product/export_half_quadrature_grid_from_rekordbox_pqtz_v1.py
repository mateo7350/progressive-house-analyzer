"""Read-only export: HALF-QUADRATURE (16-beat) grid -> JSON, for any track
already registered in the Track Registry with a real Rekordbox beat grid
export (frontend/public/beatgrid/<track_id>.json, written by
export_beatgrid_from_rekordbox_pqtz_v1.py - run that first). No dependency
on data/new_library_analysis/ - unlike
export_half_quadrature_grid_for_new_library_v1.py, this works for
old-library tracks too, as long as they're imported into Rekordbox.

Reuses run_bass_quality_diagnostic_v1.analyze_quadrature UNCHANGED, same
approach as export_half_quadrature_grid_for_new_library_v1.py - only the
beat_times source differs (real Rekordbox PQTZ via its own already-exported
JSON, not Anchor V2's beat_clock.json). Runs under the librosa venv (.venv)
- never touches pyrekordbox/master.db directly (see
export_quadrature_grid_from_rekordbox_pqtz_v1.py's docstring for why).

Writes to frontend/public/half-quadrature-grid/<track_id>.json - the SAME
path Game 3/4's frozen halfQuadratureGridData.ts already fetches from.

Usage:
    python scripts/product/export_half_quadrature_grid_from_rekordbox_pqtz_v1.py --track-id <track_id>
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
sys.path.insert(0, str(ROOT))

from src.track_registry import DEFAULT_REGISTRY_PATH, TrackRegistry  # noqa: E402

BEATGRID_DIR = ROOT / "frontend" / "public" / "beatgrid"
OUT_DIR = ROOT / "frontend" / "public" / "half-quadrature-grid"
HALF_QUADRATURE_BEATS = 16  # 4 bars - frozen, matches Game 3's export


def _load_diagnostic_module():
    spec = importlib.util.spec_from_file_location(
        "run_bass_quality_diagnostic_v1", ROOT / "scripts" / "product" / "run_bass_quality_diagnostic_v1.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def export_track(track_id: str, audio_path: Path, bqd) -> dict:
    beatgrid_path = BEATGRID_DIR / f"{track_id}.json"
    if not beatgrid_path.is_file():
        raise FileNotFoundError(
            f"No beatgrid export for track_id={track_id!r} at {beatgrid_path} - "
            "run export_beatgrid_from_rekordbox_pqtz_v1.py for this track first."
        )
    beat_times = [float(t) for t in json.loads(beatgrid_path.read_text(encoding="utf-8"))["beat_times_seconds"]]
    n_beats = len(beat_times)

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
        "source": "half_quadrature_energy_from_rekordbox_pqtz_v1",
        "provenance": f"{beatgrid_path} (beat_times_seconds) + {audio_path}",
        "beats_per_step": HALF_QUADRATURE_BEATS,
        "n_positions": len(positions),
        "positions": positions,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--track-id", required=True, help="analysis.trackId (Track Registry key), not registryTrackId.")
    parser.add_argument("--registry-path", default=str(DEFAULT_REGISTRY_PATH), type=Path)
    args = parser.parse_args()

    registry = TrackRegistry.load(args.registry_path)
    entry = registry.find_by_analysis_track_id(args.track_id)
    if entry is None:
        raise FileNotFoundError(f"No Track Registry entry with analysis.trackId={args.track_id!r} - register it first.")
    audio_path = Path(entry.path.current_audio_path)

    bqd = _load_diagnostic_module()
    payload = export_track(args.track_id, audio_path, bqd)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"{args.track_id}.json"
    out_path.write_text(json.dumps(payload), encoding="utf-8")
    print(f"{args.track_id}: {payload['n_positions']} half-quadrature positions -> {out_path}")


if __name__ == "__main__":
    main()
