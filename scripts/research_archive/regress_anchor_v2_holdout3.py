"""Compare production Anchor V2 numerically with frozen HOLDOUT3 predictions."""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from src.beat_anchor import _beat_this_probabilities, select_frozen_shift

BLIND = ROOT / "output/anchor_holdout3/blind"


def main():
    frozen = json.loads((BLIND / "summary.json").read_text(encoding="utf-8"))
    rows = []
    for prediction in frozen["tracks"]:
        track = prediction["track"]
        with (BLIND / Path(track).stem / "beats.csv").open(newline="", encoding="utf-8") as handle:
            beats = np.array([float(row["timestamp"]) for row in csv.DictReader(handle)])
        probabilities = _beat_this_probabilities(ROOT / prediction["audio_path"])
        shift, _, _ = select_frozen_shift(beats, prediction["frozen_period_seconds"], probabilities)
        expected = prediction["beatthis_predicted_shift_ms"]
        actual = shift * 1000
        difference = abs(actual - expected)
        rows.append({"track": track, "expected_shift_ms": expected, "production_shift_ms": actual, "absolute_difference_ms": difference, "matches": difference <= 1e-9})
        print(json.dumps(rows[-1]), flush=True)
    result = {"tracks": len(rows), "matches": sum(row["matches"] for row in rows), "tolerance_ms": 1e-9, "max_absolute_difference_ms": max(row["absolute_difference_ms"] for row in rows), "results": rows}
    target = ROOT / "output/anchor_holdout3/production_regression.json"
    target.write_text(json.dumps(result, indent=2), encoding="utf-8")
    if result["matches"] != result["tracks"]:
        raise RuntimeError(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
