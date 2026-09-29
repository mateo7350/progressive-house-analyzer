"""Rhythm bit ("jump" rule) - the ONE implementation shared by the New Library analyzer
(analyze_new_library_track_v1.stage_timeline) and the app (vocal_questions.with_rhythm_rule).

User decision 2026-09-29, after a library-wide audit: the frozen fixed threshold (R = 1 if RHYTHM_ACTIVITY >= 3.3125
events/beat) left ~42% of the proposed cues hanging on values within 0.3 of it. The same continuous signal
(rhythm_activity, unchanged) now gives the bit through:
  - a per-track threshold T = 0.85 x the track's own 90th percentile of rhythm_activity, kept inside
    (2.65625, 3.3125] - the range where all 8 human calibration labels (rhythm_loaded_final_calibration.json)
    are still classified right - so dense tracks keep T = 3.3125 exactly as before;
  - a "jump" condition: R only changes when the step from the previous quadrature is >= 0.5 or the value is
    >= 0.35 away from T; otherwise it keeps the previous quadrature's R (a big jump flips right there, no delay).
"""
from __future__ import annotations

import numpy as np

RHYTHM_RULE = "jump_v1"
RHYTHM_FIXED_THRESHOLD = 3.3125
RHYTHM_MIN_THRESHOLD = 2.65625 + 0.01
RHYTHM_TRACK_FACTOR, RHYTHM_TRACK_PERCENTILE = 0.85, 90
RHYTHM_MIN_JUMP, RHYTHM_MIN_DISTANCE = 0.5, 0.35


def rhythm_threshold(activity: list[float]) -> float:
    p = float(np.percentile(activity, RHYTHM_TRACK_PERCENTILE))
    return min(RHYTHM_FIXED_THRESHOLD, max(RHYTHM_MIN_THRESHOLD, RHYTHM_TRACK_FACTOR * p))


def rhythm_bits(activity: list[float]) -> list[int]:
    if not activity:
        return []
    t = rhythm_threshold(activity)
    out = [int(activity[0] >= t)]
    for prev, x in zip(activity, activity[1:]):
        out.append(int(x >= t) if abs(x - prev) >= RHYTHM_MIN_JUMP or abs(x - t) >= RHYTHM_MIN_DISTANCE else out[-1])
    return out
