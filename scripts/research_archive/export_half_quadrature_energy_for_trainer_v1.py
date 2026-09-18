"""Read-only export: HALF-QUADRATURE (16-beat) pivot grid + ENERGY
CONTINUITY windows for the Mix Trainer's GAME 3 (Free Pivot / Energy
Continuity).

Scope / guardrails:
    - Read-only. Never writes to master.db, any ANLZ file, or any file
      under src/. Does not modify run_bass_quality_diagnostic_v1.py -
      imports its `analyze_quadrature`/`rms`/`db` helpers UNCHANGED and
      calls them on different (real, beat-grid-derived) window boundaries.
      Same broadband_dbfs formula, no new signal/model.
    - Does NOT re-run Anchor V2 (no beatthis/torch subprocess, no new beat
      detection). Reuses the exact real beat_times array Anchor V2 already
      produced and cached to disk during the original bass-quality
      diagnostic run, at
      output/bass_quality_diagnostic_v1/_work/<track_id>/v2_result.json
      (falls back to that same directory's v1_clock.json if V2's own
      result is missing/not ok - the same fallback contract the original
      pipeline already uses). This is the SAME beat grid the existing
      32-beat quadrature-grid export is built from - confirmed by
      beat_times[0] == quadrature[1].start_seconds.
    - Every exported pivot position is a real timestamp from that beat
      array (beat_times[16*k]) - never a linear interpolation of
      quadrature start/end, never an invented timestamp.
    - Scope: GAME 3 only. Does not touch quadrature-grid export (Game 1/2),
      pivotMatchEngine.ts, or any other frozen file.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import librosa
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
WORK_DIR = ROOT / "output" / "bass_quality_diagnostic_v1" / "_work"
AUDIO_DIR = ROOT / "audio" / "bass"
OUT_DIR = ROOT / "frontend" / "public" / "half-quadrature-grid"

HALF_QUADRATURE_BEATS = 16  # 4 bars, per this export's confirmed spec

TRACKS = {
    "running_in_circles": "running_in_circles__dion_paola_aus_remix_.mp3",
    "escape_velocity": "escape_velocity__ezequiel_arias_remix___free_download_.mp3",
}


def _load_diagnostic_module():
    """Imports run_bass_quality_diagnostic_v1.py as a module (unmodified)
    to reuse its analyze_quadrature/rms/db helpers verbatim - without
    executing its own main() (guarded by __name__ == '__main__')."""
    spec = importlib.util.spec_from_file_location(
        "run_bass_quality_diagnostic_v1", ROOT / "scripts" / "run_bass_quality_diagnostic_v1.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_cached_beat_times(track_id: str) -> list[float]:
    work_dir = WORK_DIR / track_id
    v2_path = work_dir / "v2_result.json"
    if v2_path.is_file():
        payload = json.loads(v2_path.read_text(encoding="utf-8"))
        if payload.get("ok") and payload.get("result", {}).get("beat_times"):
            return [float(t) for t in payload["result"]["beat_times"]]
    v1_path = work_dir / "v1_clock.json"
    if v1_path.is_file():
        payload = json.loads(v1_path.read_text(encoding="utf-8"))
        if payload.get("beat_times"):
            return [float(t) for t in payload["beat_times"]]
    raise FileNotFoundError(f"No cached Anchor V1/V2 beat_times found for {track_id} under {work_dir}")


def export_track(track_id: str, audio_file: str, bqd) -> dict:
    beat_times = load_cached_beat_times(track_id)
    n_beats = len(beat_times)
    # Match build_quadratures()'s own "only complete 32-beat quadratures"
    # rule exactly (n_full = n_beats // 32, same as run_bass_quality_
    # diagnostic_v1.py) - this is what the existing 32-beat quadrature-grid
    # export already uses, confirmed to match its own `n` for both tracks.
    # Deriving n_steps from n_beats // 16 directly would overshoot into a
    # trailing, incomplete 32-beat quadrature that the official grid never
    # counted (e.g. escape_velocity has 820 beats: 820//16=51 half-steps,
    # but only 820//32=25 quadratures are complete -> 50 valid half-steps).
    n_full_quadratures = n_beats // 32
    n_steps = n_full_quadratures * 2  # number of complete 16-beat steps

    audio_path = AUDIO_DIR / audio_file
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

        # quadrature_index/half mirror the existing 32-beat quadrature-grid
        # export's 1-indexed numbering, so the frontend can cross-reference
        # if ever needed: beat_index 0 -> quadrature 1 start, beat_index 16
        # -> quadrature 1 half, beat_index 32 -> quadrature 2 start, etc.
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
        "source": "half_quadrature_energy_v1",
        "provenance": f"output/bass_quality_diagnostic_v1/_work/{track_id}/v2_result.json (beat_times) + audio/bass/{audio_file}",
        "beats_per_step": HALF_QUADRATURE_BEATS,
        "n_positions": len(positions),
        "positions": positions,
    }


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    bqd = _load_diagnostic_module()
    for track_id, audio_file in TRACKS.items():
        payload = export_track(track_id, audio_file, bqd)
        out_path = OUT_DIR / f"{track_id}.json"
        out_path.write_text(json.dumps(payload), encoding="utf-8")
        print(f"{track_id}: {payload['n_positions']} half-quadrature positions -> {out_path}")


if __name__ == "__main__":
    main()
