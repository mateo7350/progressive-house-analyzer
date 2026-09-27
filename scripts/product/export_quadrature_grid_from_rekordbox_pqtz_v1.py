"""Read-only export: real 32-beat quadrature grid -> JSON, for any track
already registered in the Track Registry with a real Rekordbox beat grid
export (frontend/public/beatgrid/<track_id>.json, written by
export_beatgrid_from_rekordbox_pqtz_v1.py - run that first). No dependency
on data/new_library_analysis/ - unlike export_quadrature_grid_for_new_library_v1.py,
this works for old-library tracks too, as long as they're imported into
Rekordbox.

Reuses run_bass_quality_diagnostic_v1.analyze_quadrature UNCHANGED (same
broadband_dbfs formula, no new signal/model) - identical approach to
export_quadrature_grid_for_new_library_v1.py, just sourcing beat_times from
the real Rekordbox PQTZ beat grid (via its own already-exported JSON) rather
than Anchor V2's beat_clock.json. Runs under the librosa venv (.venv) - it
never touches pyrekordbox/master.db directly, which is why it reads the
beat grid from its own already-exported JSON instead of querying Rekordbox
itself (that would need pyrekordbox, only installed in
.venv-rekordbox-audit, which does not have librosa).

Writes to frontend/public/quadrature-grid/<track_id>.json - same shape
gameData.ts's fetchQuadratureGridOnce() already parses (Games 1/2).

Usage:
    python scripts/product/export_quadrature_grid_from_rekordbox_pqtz_v1.py --track-id <track_id>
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
OUT_DIR = ROOT / "frontend" / "public" / "quadrature-grid"
QUADRATURE_BEATS = 32  # frozen - matches the legacy export's quadrature length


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

    # Same "only complete 32-beat quadratures" rule as the frozen legacy
    # export. A quadrature's END needs an actual beat_times entry too, so
    # when n_beats is an exact multiple of 32 the last window is excluded.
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
        "source": "quadrature_grid_from_rekordbox_pqtz_v1",
        "provenance": f"{beatgrid_path} (beat_times_seconds) + {audio_path}",
        "n": len(quadratures),
        "quadratures": quadratures,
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
    print(f"{args.track_id}: {payload['n']} quadratures -> {out_path}")


if __name__ == "__main__":
    main()
