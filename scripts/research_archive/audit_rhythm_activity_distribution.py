"""Read-only numeric distribution audit for the frozen RHYTHM_ACTIVITY V2 signal."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "rhythm_loaded_poc_v2"
TRACK_IDS = ("rezident", "lane8", "mos", "yashar", "dixieland")


def stats(values: np.ndarray) -> dict[str, float | int]:
    return {
        "min": float(np.min(values)), "p10": float(np.percentile(values, 10)),
        "p25": float(np.percentile(values, 25)), "median": float(np.median(values)),
        "p75": float(np.percentile(values, 75)), "p90": float(np.percentile(values, 90)),
        "max": float(np.max(values)), "mean": float(np.mean(values)),
        "std": float(np.std(values)), "quadratures": int(len(values)),
    }


def main() -> None:
    per_track, rows, all_values = [], [], []
    for track_id in TRACK_IDS:
        source = OUT / track_id / "evidence.json"
        data = json.loads(source.read_text(encoding="utf-8"))
        quadratures = data["quadratures"]
        values = np.asarray([q["rhythm_activity"] for q in quadratures], dtype=float)
        per_track.append({"track_id": track_id, "track": data["track"], **stats(values)})
        for q in quadratures:
            rows.append({"track_id": track_id, "track": data["track"], "quadrature": q["quadrature"], "event_count": q["event_count"], "events_per_beat": q["rhythm_activity"]})
        all_values.extend(values.tolist())
    result = {
        "status": "RHYTHM_SIGNAL_V2_PASS_CANDIDATE_DISTRIBUTION_ONLY",
        "frozen_signal": "MASTER -> HPSS percussive -> onset_strength -> onset_detect -> count(events per 32-beat quadrature)/32",
        "per_track": per_track,
        "global": stats(np.asarray(all_values, dtype=float)),
        "quadratures": rows,
        "threshold": None,
        "labels_used": None,
        "interpretation": "Distribution audit only. No loaded/simple state was inferred.",
    }
    target = OUT / "rhythm_activity_distribution.json"
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
