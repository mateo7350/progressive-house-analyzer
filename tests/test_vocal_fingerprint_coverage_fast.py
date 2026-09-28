"""The optimized vocal fingerprint and real_coverage must match the original logic exactly.

vocal_questions.fingerprint is stored with every vocal answer (data/vocal_answers, _forgotten.json): a single
different character would silently turn those answers stale. post_vocal_v2.real_coverage decides V bits for the
review list and for new-track analysis. Both originals are kept verbatim below and compared on synthetic in-memory
tracks - rounding edges, string/int values, overlapping frames, gaps, a score exactly at the threshold, windows
touching frame edges, empty tracks - through both real_coverage paths (with and without precomputed arrays). No file
is read or written, so data/ can never be touched."""
import bisect
import hashlib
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


def reference_fingerprint(ctx: dict) -> str:
    """Original implementation, verbatim: one hash update per frame."""
    h = hashlib.sha256()
    h.update(str(ctx.get("audio_sha256")).encode())
    for f in vq.native_of(ctx):
        h.update(f"{float(f['time_start']):.3f}:{float(f['vocal_score']):.4f};".encode())
    for q in ctx["quadratures"]:
        h.update(f"{q['quadrature']}:{float(q['start_seconds']):.3f}-{float(q['end_seconds']):.3f};".encode())
    return h.hexdigest()


def reference_real_coverage(native, start, end, threshold=v2.THRESHOLD, starts=None):
    """Original implementation, verbatim: converts each frame's fields while walking the window."""
    if end <= start or not native:
        return 0.0
    starts = starts if starts is not None else v2.frame_starts(native)
    i = max(0, bisect.bisect_left(starts, start) - 2)
    covered = above = 0.0
    while i < len(native):
        f = native[i]
        a, b = float(f["time_start"]), float(f["time_end"])
        if a >= end:
            break
        overlap = min(b, end) - max(a, start)
        if overlap > 0:
            covered += overlap
            if float(f["vocal_score"]) >= threshold:
                above += overlap
        i += 1
    return above / covered if covered > 0 else 0.0


def frames(n, hop=0.05, length=0.05, seed=0):
    rng = random.Random(seed)
    return [{"time_start": round(i * hop, 3), "time_end": round(i * hop + length, 3), "vocal_score": rng.random()} for i in range(n)]


def ctx(native, quadratures=(), audio_sha256="abc"):
    return {"content_id": "T", "track_id": None, "track": "T", "path": "x.wav", "source": "old", "audio_sha256": audio_sha256,
            "quadratures": list(quadratures), "native": native}


def quads(edges):
    return [{"quadrature": i + 1, "start_seconds": a, "end_seconds": b, "vocal": i % 2, "harmonic": 1, "rhythm_loaded": 1}
            for i, (a, b) in enumerate(edges)]


def arrays(native):
    return v2.frame_starts(native), [float(f["time_end"]) for f in native], [float(f["vocal_score"]) for f in native]


class FingerprintTests(unittest.TestCase):
    def check(self, c):
        self.assertEqual(vq.fingerprint(c), reference_fingerprint(c))

    def test_regular_track(self):
        self.check(ctx(frames(4000), quads([(i * 15.7, (i + 1) * 15.7) for i in range(12)])))

    def test_rounding_edges_negative_large_and_non_float_values(self):
        native = [{"time_start": t, "time_end": t, "vocal_score": s} for t, s in (
            (0.0005, 0.00005), (0.0015, 0.99995), (2.675, 0.12345), ("1.5", "0.5"), (3, 1), (-0.0004, -0.00004),
            (123456.7895, 0.55444890260696), (1e-9, 1e-9), (0.1 + 0.2, 1 / 3))]
        self.check(ctx(native, quads([(0.0, 1.0)])))

    def test_empty_track_missing_sha_and_no_quadratures(self):
        self.check(ctx([], []))
        self.check(ctx(frames(10), [], audio_sha256=None))
        c = ctx(frames(10)); c.pop("audio_sha256"); self.check(c)

    def test_randomized_tracks(self):
        rng = random.Random(3)
        for seed in range(20):
            native = [{"time_start": rng.uniform(0, 500), "time_end": 0, "vocal_score": rng.uniform(-1, 2)} for _ in range(rng.randint(0, 300))]
            self.check(ctx(native, quads([(rng.uniform(0, 50), rng.uniform(50, 100))]), audio_sha256=str(seed)))


class RealCoverageTests(unittest.TestCase):
    def check(self, native, windows, threshold=v2.THRESHOLD):
        starts, ends, scores = arrays(native)
        for s, e in windows:
            expected = reference_real_coverage(native, s, e, threshold)
            self.assertEqual(v2.real_coverage(native, s, e, threshold), expected, (s, e))  # path without arrays
            self.assertEqual(v2.real_coverage(native, s, e, threshold, starts=starts, ends=ends, scores=scores), expected, (s, e))

    def test_windows_on_frame_edges_outside_the_track_and_degenerate(self):
        native = frames(400)
        self.check(native, [(1.0, 2.0), (1.05, 1.95), (1.025, 1.975), (-5.0, 0.0), (-5.0, 0.01), (19.99, 20.0),
                            (20.0, 30.0), (3.0, 2.0), (5.0, 5.0), (0.0, 20.0)])

    def test_overlapping_frames_gaps_and_a_score_exactly_at_the_threshold(self):
        overlapping = frames(500, length=0.12, seed=1)
        gappy = frames(500, hop=0.2, seed=2)
        at_threshold = [{**f, "vocal_score": v2.THRESHOLD if i % 3 == 0 else f["vocal_score"]} for i, f in enumerate(frames(300, seed=4))]
        for native in (overlapping, gappy, at_threshold):
            self.check(native, [(i * 3.3, i * 3.3 + 4.1) for i in range(30)])

    def test_string_values_other_thresholds_and_empty_track(self):
        native = [{"time_start": str(f["time_start"]), "time_end": str(f["time_end"]), "vocal_score": str(f["vocal_score"])} for f in frames(200)]
        self.check(native, [(0.5, 3.0), (2.0, 9.0)], threshold=0.0)
        self.check(native, [(0.5, 3.0)], threshold=1.1)
        self.check([], [(0.0, 10.0)])

    def test_randomized_windows(self):
        rng = random.Random(42)
        native = frames(3000, seed=5)
        self.check(native, [tuple(sorted((rng.uniform(-5, 160), rng.uniform(-5, 160)))) for _ in range(300)])


class QuadratureFactsAgainstFullOriginalTests(unittest.TestCase):
    def test_facts_match_the_original_coverage_and_scan(self):
        native = frames(4000, seed=11)
        c = ctx(native, quads([(i * 15.7, (i + 1) * 15.7) for i in range(12)] + [(0.0, 0.05), (199.9, 250.0)]))
        v2_real = v2.real_coverage
        try:
            # the original ignores precomputed arrays: it re-reads every frame from `native`
            v2.real_coverage = lambda n, s, e, threshold=v2.THRESHOLD, starts=None, ends=None, scores=None: \
                reference_real_coverage(n, s, e, threshold, starts)
            expected = [dict(f) for f in vq.quadrature_facts({**c, "native": [dict(x) for x in native]})]
        finally:
            v2.real_coverage = v2_real
        self.assertEqual(vq.quadrature_facts(c), expected)


if __name__ == "__main__":
    unittest.main()
