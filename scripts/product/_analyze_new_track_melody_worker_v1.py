"""Out-of-process worker: runs Melody V1 (Melodic SegNet, melody_segnet_v1.payload)
on an arbitrary audio file and writes the melody evidence JSON for one track.

Scope contract (same pattern as _analyze_new_track_vocal_worker_v1.py):
    - New file only. Reuses melody_segnet_v1.payload() exactly as frozen, via
      direct import. melody_segnet_v1.py itself is not modified.
    - Runs inside .venv-vocal-separation (torch/CFP) because that stack is
      not installed in the main .venv - called out-of-process by
      scripts/product/analyze_new_library_track_v1.py, mirroring how vocal
      evidence is already called out-of-process into .venv-svad-keums.

Usage: <venv-vocal-separation python> _analyze_new_track_melody_worker_v1.py
       <audio_path> <quadratures_json_path> <output_json_path>

``quadratures_json_path`` is analyze_new_library_track_v1.py's own
quadratures.json ({"quadratures": [{"quadrature":.., "start_seconds":..,
"end_seconds":..}, ...]}) - never a bespoke format, so the caller never has
to serialize quadratures twice.
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))


def main() -> None:
    audio_path = Path(sys.argv[1])
    quadratures_path = Path(sys.argv[2])
    output_path = Path(sys.argv[3])
    try:
        import melody_segnet_v1 as msv1

        rows = json.loads(quadratures_path.read_text(encoding="utf-8"))["quadratures"]
        quads = [{"start_seconds": q["start_seconds"], "end_seconds": q["end_seconds"]} for q in rows]
        doc = msv1.payload(str(audio_path), quads)
        output_path.write_text(json.dumps({"ok": True, "melody": doc}), encoding="utf-8")
    except Exception as error:  # noqa: BLE001 - report to caller, never crash silently
        output_path.write_text(
            json.dumps({"ok": False, "error": f"{type(error).__name__}: {error}", "traceback": traceback.format_exc()}),
            encoding="utf-8",
        )
        raise


if __name__ == "__main__":
    main()
