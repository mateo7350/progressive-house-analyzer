"""Compare production LF clock V1 with frozen HOLDOUT3 baseline lattices."""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from src.audio_loader import load_audio
from src.beat_clock import build_frozen_lf_lattice

BLIND = ROOT / "output/anchor_holdout3/blind"


def main():
    frozen = json.loads((BLIND / "summary.json").read_text(encoding="utf-8"))
    rows = []
    for prediction in frozen["tracks"]:
        audio, sample_rate = load_audio(str(ROOT / prediction["audio_path"]))
        clock = build_frozen_lf_lattice(audio, sample_rate)
        with (BLIND / Path(prediction["track"]).stem / "beats.csv").open(newline="", encoding="utf-8") as handle:
            expected_beats = np.array([float(row["timestamp"]) for row in csv.DictReader(handle)])
        count_matches = len(clock["beat_times"]) == len(expected_beats)
        max_difference = float(np.max(np.abs(clock["beat_times"] - expected_beats))) if count_matches else None
        row = {
            "track": prediction["track"],
            "bpm_difference": abs(clock["bpm"] - prediction["frozen_bpm"]),
            "period_difference_seconds": abs(clock["period_seconds"] - prediction["frozen_period_seconds"]),
            "count_matches": count_matches,
            "max_beat_difference_seconds": max_difference,
        }
        row["matches"] = row["bpm_difference"] <= 1e-12 and row["period_difference_seconds"] <= 1e-12 and count_matches and max_difference <= 5.1e-10
        rows.append(row)
        print(json.dumps(row), flush=True)
    result = {"tracks": len(rows), "matches": sum(row["matches"] for row in rows), "results": rows}
    (ROOT / "output/anchor_holdout3/production_v1_regression.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    if result["matches"] != result["tracks"]:
        raise RuntimeError(json.dumps(result, indent=2))
    print(json.dumps({"tracks": result["tracks"], "matches": result["matches"]}))


if __name__ == "__main__":
    main()
