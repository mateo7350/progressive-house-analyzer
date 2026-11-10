"""harm_feature_cache_v1 (2026-11-04, Bloque D point 1d): a cache hit must never call ``compute`` again,
a cache miss must call it exactly once and persist the result, and a corrupt entry must be treated as a
miss rather than crashing. No real audio, no real build_harm_plan() call - pure cache mechanics."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import harm_feature_cache_v1 as hfc  # noqa: E402

try:
    import librosa  # noqa: F401
    _HAVE_LIBROSA = True
except ImportError:
    _HAVE_LIBROSA = False
# hfc.track_key() lazily imports harmonic_compat_color_v1 (-> librosa) inside _track_params() - only the
# 2 tests below actually reach that path; everything else in this file is pure cache mechanics.
_NEEDS_LIBROSA = unittest.skipUnless(_HAVE_LIBROSA, "track_key() needs harmonic_compat_color_v1 -> librosa"
                                     " - run under .venv (not .venv-rekordbox-audit)")


class GetOrComputeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_a_miss_computes_once_and_persists(self):
        calls = {"n": 0}

        def compute():
            calls["n"] += 1
            return {"anchors": [1, 2, 3]}

        result, was_cached = hfc.get_or_compute("anchors", ("a", "b"), compute, self.directory)
        self.assertEqual(result, {"anchors": [1, 2, 3]})
        self.assertFalse(was_cached)
        self.assertEqual(calls["n"], 1)

    def test_a_hit_never_calls_compute_again(self):
        hfc.get_or_compute("anchors", ("a", "b"), lambda: {"x": 1}, self.directory)
        # if this were a miss, calling compute would raise - a hit must never even call it
        result, was_cached = hfc.get_or_compute(
            "anchors", ("a", "b"), lambda: (_ for _ in ()).throw(AssertionError("must not be called")),
            self.directory)
        self.assertEqual(result, {"x": 1})
        self.assertTrue(was_cached)

    def test_a_hit_returns_the_original_value_and_reports_cached(self):
        hfc.get_or_compute("track", ("sha",), lambda: {"chroma": [4, 5]}, self.directory)
        result, was_cached = hfc.get_or_compute("track", ("sha",), lambda: {"chroma": "never"}, self.directory)
        self.assertEqual(result, {"chroma": [4, 5]})
        self.assertTrue(was_cached)

    def test_different_keys_never_collide(self):
        hfc.get_or_compute("anchors", ("a",), lambda: "A", self.directory)
        hfc.get_or_compute("anchors", ("b",), lambda: "B", self.directory)
        r_a, _ = hfc.get_or_compute("anchors", ("a",), lambda: "unused", self.directory)
        r_b, _ = hfc.get_or_compute("anchors", ("b",), lambda: "unused", self.directory)
        self.assertEqual((r_a, r_b), ("A", "B"))

    def test_a_corrupt_cache_entry_is_a_miss_not_a_crash(self):
        path = hfc.cache_dir(self.directory) / f"anchors_{hfc._key(('a',))}.pkl"
        path.write_bytes(b"not a real pickle")
        calls = {"n": 0}

        def compute():
            calls["n"] += 1
            return "recomputed"

        result, was_cached = hfc.get_or_compute("anchors", ("a",), compute, self.directory)
        self.assertEqual(result, "recomputed")
        self.assertFalse(was_cached)
        self.assertEqual(calls["n"], 1)

    def test_anchors_key_rounds_floats_so_float_noise_still_hits(self):
        self.assertEqual(hfc.anchors_key("sha", "grid", 1000.0000001, 50.0),
                         hfc.anchors_key("sha", "grid", 1000.0, 50.0))

    def test_anchors_key_handles_no_first_audible(self):
        key = hfc.anchors_key("sha", "grid", 1000.0, None)
        self.assertIn(None, key)

    @_NEEDS_LIBROSA
    def test_track_key_varies_only_by_audio_never_by_unrelated_code(self):
        # 2026-11-10 (Opus correction): the key is audio + extractor version + the extractor's own real
        # parameters - NEVER the whole-codebase code_fingerprint harm_plan_store_v1 uses for a different
        # purpose. Same audio -> same key every time; different audio -> a different key.
        self.assertEqual(hfc.track_key("sha"), hfc.track_key("sha"))
        self.assertNotEqual(hfc.track_key("sha"), hfc.track_key("other-sha"))

    def test_anchors_key_includes_extractor_version_and_real_parameters(self):
        key = hfc.anchors_key("sha", "grid", 1000.0, 50.0)
        self.assertIn(hfc.ANCHORS_EXTRACTOR_VERSION, key)
        self.assertIn(hfc._anchors_params(), key)

    @_NEEDS_LIBROSA
    def test_track_key_includes_extractor_version_and_real_parameters(self):
        key = hfc.track_key("sha")
        self.assertIn(hfc.TRACK_EXTRACTOR_VERSION, key)
        self.assertIn(hfc._track_params(), key)


class CacheRoundTripIdentityTests(unittest.TestCase):
    """2026-11-10 (Opus request): the cache must never change a result, only save time computing it -
    this is the actual guarantee, checked with real numpy arrays (the real payload shape, not just plain
    dicts/strings) rather than assumed from the plain-value tests above."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_cached_numpy_arrays_are_bit_identical_to_fresh(self):
        import numpy as np

        fresh = {"chroma": np.random.RandomState(0).rand(12, 500).astype(np.float64),
                "frame_times": np.arange(500) * 0.023219954648526, "tuning": 0.0123456789}
        cached, was_cached = hfc.get_or_compute("track", ("x",), lambda: fresh, self.directory)
        self.assertFalse(was_cached)
        reread, was_cached = hfc.get_or_compute("track", ("x",), lambda: {"never": "called"}, self.directory)
        self.assertTrue(was_cached)
        self.assertTrue(np.array_equal(reread["chroma"], fresh["chroma"]))
        self.assertEqual(reread["chroma"].dtype, fresh["chroma"].dtype)
        self.assertTrue(np.array_equal(reread["frame_times"], fresh["frame_times"]))
        self.assertEqual(reread["tuning"], fresh["tuning"])


if __name__ == "__main__":
    unittest.main()
