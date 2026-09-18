"""Out-of-process worker: runs the frozen keums/SVAD vocal specialist on an
arbitrary audio file and writes its raw native output to a JSON file.

Scope contract (same pattern as scripts/_bass_quality_anchor_worker_v1.py):
    - New file only. Reuses scripts/run_vocal_specialist_keums.py's
      build_model()/features()/predict_feature() exactly as frozen, via
      direct import. Neither that file nor any other frozen module is
      modified.
    - Runs inside .venv-svad-keums (tensorflow/keras) because that stack is
      not installed in the main .venv - called out-of-process by
      scripts/analyze_new_library_track_v1.py, mirroring how Anchor V2 is
      already called out-of-process into .venv-beatthis.
    - No thresholding here - "native" (raw per-frame vocal_score records)
      is written unmodified; scripts/build_v1_integrated_vm_poc.post_vocal()
      (frozen, threshold=0.5544489026069641) is applied by the caller in
      the main venv, exactly as scripts/build_three_bit_timeline_v1.py does.

Usage: <venv-svad-keums python> _analyze_new_track_vocal_worker_v1.py <audio_path> <output_json_path>
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "research_archive"))


def main() -> None:
    audio_path = Path(sys.argv[1])
    output_path = Path(sys.argv[2])
    try:
        from run_vocal_specialist_keums import build_model, features, predict_feature

        model = build_model()
        feature = features(audio_path)
        native = predict_feature(model, feature)
        output_path.write_text(json.dumps({"ok": True, "native": native}), encoding="utf-8")
    except Exception as error:  # noqa: BLE001 - report to caller, never crash silently
        output_path.write_text(
            json.dumps({"ok": False, "error": f"{type(error).__name__}: {error}", "traceback": traceback.format_exc()}),
            encoding="utf-8",
        )
        raise


if __name__ == "__main__":
    main()
