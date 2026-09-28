"""vocal_questions.quadrature_facts finds the frames overlapping each quadrature by bisection (frames are sorted by
time) instead of scanning every frame of the track. This pins it to the original full-scan logic, kept verbatim below
as the reference, on synthetic tracks - including frames that touch a quadrature boundary exactly, overlapping frames,
gaps, windows outside the track, an empty track, and unsorted frames (which must take the full-scan fallback).
Pure in-memory contexts: no file is read or written, so data/ can never be touched."""
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import post_vocal_v2 as v2  # noqa: E402
import vocal_questions as vq  # noqa: E402


def reference_quadrature_facts(ctx: dict) -> list[dict]:
    """The pre-optimization implementation, unchanged: scans every frame for every quadrature."""
    native = vq.native_of(ctx)
    starts = v2.frame_starts(native)
    lo, hi = vq.DOUBT_BAND
    facts = []
    for q in ctx["quadratures"]:
        s, e = float(q["start_seconds"]), float(q["end_seconds"])
        cov = v2.real_coverage(native, s, e, starts=starts)
        scores = [float(f["vocal_score"]) for f in native if float(f["time_end"]) > s and float(f["time_start"]) < e]
        v1 = int(q["vocal"])
        v2_bit = int(cov >= v2.MIN_REAL_COVERAGE)
        in_band = lo <= cov <= hi
        reasons = (["Las dos reglas no coinciden."] if v1 != v2_bit else []) + (["La voz detectada es dudosa."] if in_band else [])
        facts.append({"quadrature": int(q["quadrature"]), "start_seconds": s, "end_seconds": e, "coverage": round(cov, 4), "v1": v1, "v2": v2_bit,
                      "mean_score": round(sum(scores) / len(scores), 4) if scores else 0.0, "max_score": round(max(scores), 4) if scores else 0.0,
                      "in_band": in_band, "doubtful": v1 != v2_bit or in_band, "reasons": reasons})
    return facts


def frames(n, hop=0.05, length=0.05, seed=0):
    rng = random.Random(seed)
    return [{"time_start": round(i * hop, 3), "time_end": round(i * hop + length, 3), "vocal_score": rng.random()} for i in range(n)]


def quads(edges, seed=0):
    rng = random.Random(seed)
    return [{"quadrature": i + 1, "start_seconds": a, "end_seconds": b, "vocal": rng.randint(0, 1), "harmonic": 1, "rhythm_loaded": 1}
            for i, (a, b) in enumerate(edges)]


def ctx(native, quadratures):
    return {"content_id": "T", "track_id": None, "track": "T", "path": "x.wav", "source": "old", "audio_sha256": "x",
            "quadratures": quadratures, "native": native}


class QuadratureFactsFastPathTests(unittest.TestCase):
    def assertSame(self, c):
        self.assertEqual(vq.quadrature_facts(c), reference_quadrature_facts(c))

    def test_regular_track_with_quadratures_on_and_off_frame_boundaries(self):
        native = frames(4000)  # 200 s, 50 ms hop, like the real SVAD output
        edges = [(i * 15.7, (i + 1) * 15.7) for i in range(12)] + [(0.0, 0.05), (0.05, 0.1), (10.0, 10.0), (199.9, 250.0)]
        self.assertSame(ctx(native, quads(edges)))

    def test_windows_that_touch_frame_edges_exactly_and_windows_outside_the_track(self):
        native = frames(200)
        edges = [(1.0, 2.0), (1.05, 1.95), (-5.0, 0.0), (-5.0, 0.01), (9.99, 10.0), (10.0, 20.0), (3.0, 2.0)]
        self.assertSame(ctx(native, quads(edges)))

    def test_overlapping_frames_and_gaps_between_frames(self):
        overlapping = frames(500, hop=0.05, length=0.12, seed=1)  # each frame overlaps the next two
        gappy = frames(500, hop=0.2, length=0.05, seed=2)  # silence between frames
        for native in (overlapping, gappy):
            self.assertSame(ctx(native, quads([(i * 3.3, i * 3.3 + 4.1) for i in range(30)], seed=3)))

    def test_randomized_windows(self):
        rng = random.Random(42)
        native = frames(3000, seed=5)
        edges = [tuple(sorted((round(rng.uniform(-5, 160), 3), round(rng.uniform(-5, 160), 3)))) for _ in range(300)]
        self.assertSame(ctx(native, quads(edges, seed=6)))

    def test_empty_track(self):
        self.assertSame(ctx([], quads([(0.0, 15.7), (15.7, 31.4)])))

    def test_unsorted_frames_take_the_full_scan_fallback(self):
        native = frames(300, seed=7)
        random.Random(8).shuffle(native)
        c = ctx(native, quads([(i * 1.5, i * 1.5 + 2.0) for i in range(10)], seed=9))
        # real_coverage itself assumes sorted frames; the point here is only that the scores part matches the scan
        self.assertEqual([(f["mean_score"], f["max_score"]) for f in vq.quadrature_facts(c)],
                         [(f["mean_score"], f["max_score"]) for f in reference_quadrature_facts(c)])


if __name__ == "__main__":
    unittest.main()
