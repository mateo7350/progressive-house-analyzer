"""post_vocal_v2 - versioned Vocal-bit rule based on REAL coverage (rule R1 of vocal_rule_v2 protocol V1).

The frozen ``post_vocal`` (build_v1_integrated_vm_poc.py: score >= 0.5544, fuse gaps <= 2 s, regions >= 1 s) is NOT
modified. Why a new rule: the frozen one lets isolated 0.05-0.25 s peaks, chained by the 2 s gap fusion, become long
"regions", and then a quadrature is V=1 as soon as ONE instant (its start, or any of its beats) falls inside one
(Thoughts q18: 6 % covered; Hornbostel: 7 quadratures with region density 7-12 %).

R1: a quadrature is V=1 iff the REAL coverage - the fraction of its time whose native frame score is >= THRESHOLD,
WITHOUT gap fusion - is >= MIN_REAL_COVERAGE. The parameter was selected ONLY on the discovery half (8 Jamendo DEV
tracks) and the acceptance criteria were evaluated once on the retained half (4 HOLDOUT tracks): see
output/vocal_rule_v2_protocol_v1.md and output/vocal_rule_v2_protocol_v1_result.json.

Pure Python (no numpy, no model): it only reads already-computed native frame scores
[{"time_start", "time_end", "vocal_score"}, ...] (keums/SingingVoiceDetection, ~50 ms frames).
"""
from __future__ import annotations

import bisect

VOCAL_RULE_VERSION = "post_vocal_v2_r1_real_coverage"
LEGACY_VOCAL_RULE_VERSION = "post_vocal_v1_frozen_gap_fusion"

# Configuration switch: True -> new tracks use the real-coverage rule; False -> the frozen region rule (any beat in a region).
USE_VOCAL_RULE_V2 = True

THRESHOLD = 0.5544489026069641  # the SAME frozen native-score threshold (never changed)
MIN_REAL_COVERAGE = 0.40  # selected on the discovery half only (vocal_rule_v2 protocol V1)


def vocal_rule_version() -> str:
    return VOCAL_RULE_VERSION if USE_VOCAL_RULE_V2 else LEGACY_VOCAL_RULE_VERSION


def frame_starts(native: list[dict]) -> list[float]:
    """Frame start times (pass them to real_coverage(..., starts=...) when scoring many windows of one track)."""
    return [float(f["time_start"]) for f in native]


def real_coverage(native: list[dict], start: float, end: float, threshold: float = THRESHOLD, starts: list[float] | None = None,
                  ends: list[float] | None = None, scores: list[float] | None = None) -> float:
    """Fraction of the covered time inside [start, end) whose frame score is >= threshold (no fusion, no regions).

    Frames that only partly overlap the window count proportionally; time not covered by any frame is ignored.
    When scoring many windows of one track, pass the frames' starts/ends/scores already converted to floats once per
    track (see frame_starts); the arithmetic and its order are the same either way, so the result is identical.
    """
    if end <= start or not native:
        return 0.0
    starts = starts if starts is not None else frame_starts(native)  # frames are sorted by time; ~50 ms hop
    end_of = ends.__getitem__ if ends is not None else (lambda k: float(native[k]["time_end"]))
    score_of = scores.__getitem__ if scores is not None else (lambda k: float(native[k]["vocal_score"]))
    i = max(0, bisect.bisect_left(starts, start) - 2)
    covered = above = 0.0
    while i < len(native):
        a, b = starts[i], end_of(i)
        if a >= end:
            break
        overlap = min(b, end) - max(a, start)
        if overlap > 0:
            covered += overlap
            if score_of(i) >= threshold:
                above += overlap
        i += 1
    return above / covered if covered > 0 else 0.0


def post_vocal_v2(native: list[dict], quadratures: list[dict], *, min_coverage: float = MIN_REAL_COVERAGE) -> tuple[list[int], list[dict]]:
    """V bit per quadrature + evidence: ([0/1, ...], [{"quadrature", "real_coverage", "vocal"}, ...]).

    ``quadratures`` need only ``start_seconds`` / ``end_seconds`` (and ``quadrature`` if present).
    """
    bits, meta = [], []
    for i, q in enumerate(quadratures, 1):
        cov = real_coverage(native, float(q["start_seconds"]), float(q["end_seconds"]))
        bit = int(cov >= min_coverage)
        bits.append(bit)
        meta.append({"quadrature": q.get("quadrature", i), "real_coverage": round(cov, 4), "vocal": bit})
    return bits, meta
