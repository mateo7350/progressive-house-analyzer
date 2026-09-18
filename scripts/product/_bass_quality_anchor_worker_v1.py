"""Isolated subprocess worker: run frozen Anchor V2 (Beat This) on one track.

Read-only reuse of src/beat_anchor.py. This file does not modify any
frozen component; it only exists because Anchor V2's dependency (beat-this
+ torch, in .venv-beatthis) and the rest of the bass-quality diagnostic
(librosa, in the root .venv) are not installed together in any single
tracked environment in this repo. Invoked by
scripts/run_bass_quality_diagnostic_v1.py via subprocess.

Contract: args are <audio_path> <v1_clock_json_path> <out_json_path>.
Always writes out_json_path, even on failure, and always exits 0 so the
caller can inspect the JSON rather than parse a non-zero exit code.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _native(value):
    import numpy as np

    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, dict):
        return {key: _native(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_native(item) for item in value]
    return value


def main():
    audio_path, v1_clock_path, out_path = sys.argv[1:4]
    out_path = Path(out_path)
    try:
        import numpy as np

        sys.path.insert(0, str(ROOT))
        from src.beat_anchor import refine_anchor

        v1_clock_raw = json.loads(Path(v1_clock_path).read_text(encoding="utf-8"))
        v1_clock = dict(v1_clock_raw)
        v1_clock["beat_times"] = np.asarray(v1_clock_raw["beat_times"], dtype=float)

        result = refine_anchor(audio_path, v1_clock)
        payload = {"ok": True, "result": _native(result)}
    except Exception as error:  # noqa: BLE001 - worker boundary must always report, never raise
        payload = {"ok": False, "error": f"{type(error).__name__}: {error}"}
    out_path.write_text(json.dumps(payload), encoding="utf-8")


if __name__ == "__main__":
    main()
