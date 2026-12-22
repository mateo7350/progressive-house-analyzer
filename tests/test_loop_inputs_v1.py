import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "product"))
try:
    import harmonic_compat_color_v1 as hc  # noqa: E402
    import loop_inputs_v1 as li  # noqa: E402
except ImportError as exc:  # librosa lives in .venv, not in .venv-rekordbox-audit
    raise unittest.SkipTest(f"needs librosa (.venv): {exc}")


def fit(scores):
    best = max(range(6), key=lambda i: scores[i])
    near = sum(1 for s in scores if s >= scores[best] * hc.NEAR_TIE_FRACTION)
    return hc.ArcFit(best, scores[best], near, hc.confidence_tier(near, scores[best]) == "confident", None, list(scores))


class ExplainFitTests(unittest.TestCase):
    def test_ring_distance_is_circular(self):
        self.assertEqual(li.ring_dist(0, 5), 1)
        self.assertEqual(li.ring_dist(0, 3), 3)
        self.assertEqual(li.ring_dist(1, 5), 2)

    def test_confident_fit_has_no_cause(self):
        r = li.explain_fit(fit([0.5, 0.1, 0.1, 0.1, 0.1, 0.1]), empty=False)
        self.assertIsNone(r["cause"])
        self.assertEqual(r["tier"], "confident")

    def test_no_energy_or_flat_is_sin_armonia(self):
        self.assertEqual(li.explain_fit(fit([0, 0, 0, 0, 0, 0]), empty=True)["cause"], li.SIN_ARMONIA)
        self.assertEqual(li.explain_fit(fit([0.04, 0.01, 0.01, 0.01, 0.01, 0.01]), empty=False)["cause"], li.SIN_ARMONIA)

    def test_weak_score_is_confianza_baja_with_the_best_arc(self):
        r = li.explain_fit(fit([0.07, 0.01, 0.01, 0.01, 0.01, 0.01]), empty=False)
        self.assertEqual((r["cause"], r["doubt_arcs"]), (li.CONFIANZA_BAJA, [0]))

    def test_tie_lists_every_tied_arc_and_flags_far_ones(self):
        far = li.explain_fit(fit([0.5, 0.01, 0.5, 0.01, 0.01, 0.01]), empty=False)
        self.assertEqual((far["cause"], far["doubt_arcs"], far["tie_far"]), (li.EMPATE, [0, 2], True))
        near = li.explain_fit(fit([0.5, 0.5, 0.01, 0.01, 0.01, 0.01]), empty=False)
        self.assertEqual((near["doubt_arcs"], near["tie_far"]), ([0, 1], False))

    def test_tie_arcs_are_deterministic_order(self):
        self.assertEqual(li.tied_arcs(fit([0.5, 0.5, 0.5, 0.01, 0.01, 0.01])), [0, 1, 2])


class QuadratureInputsTests(unittest.TestCase):
    """A synthetic track: 4 frames per quadrature, chroma set per band; the colour comes from the real decision."""

    def track(self, mid_chroma, low_chroma=None, mid_energy=1.0):
        import numpy as np
        t = np.arange(8) * 4.0  # frames at 0, 4, ... 28 s

        def band(chroma, energy):
            return {"chroma": np.tile(np.array(chroma, dtype=float).reshape(12, 1), (1, 8)),
                    "frame_times": t, "frame_energy": np.full(8, energy)}
        low = low_chroma if low_chroma is not None else [0.0] * 12
        track = type("T", (), {})()
        track.band_chroma = {"midhigh": band(mid_chroma, mid_energy), "low": band(low, 0.0 if low_chroma is None else 1.0)}
        return track

    C_MAJOR = [1, 0, 1, 0, 1, 1, 0, 1, 0, 1, 0, 1]

    def test_a_clear_scale_is_a_colour_with_its_arc(self):
        rec = li.quadrature_inputs(self.track(self.C_MAJOR), 1, 0.0, 16.0, False)
        self.assertEqual((rec["kind"], rec["arc"], rec["reliable"]), ("color", 5, True))  # F/C is arc 5 (Rojo)

    def test_the_same_music_under_voice_gives_the_arc_underneath(self):
        rec = li.quadrature_inputs(self.track(self.C_MAJOR), 1, 0.0, 16.0, True)
        self.assertEqual((rec["kind"], rec["under_arc"], rec["reliable"]), ("voice", 5, True))

    def test_no_energy_is_a_green_without_harmony(self):
        rec = li.quadrature_inputs(self.track([0.0] * 12, mid_energy=0.0), 2, 0.0, 16.0, False)
        self.assertEqual((rec["kind"], rec["cause"], rec["doubt_arcs"]), ("green", li.SIN_ARMONIA, []))

    def test_flat_chroma_is_a_green_without_harmony_and_carries_the_energy(self):
        rec = li.quadrature_inputs(self.track([1.0] * 12, mid_energy=2.0), 3, 0.0, 16.0, False)
        self.assertEqual((rec["kind"], rec["cause"]), ("green", li.SIN_ARMONIA))
        self.assertGreater(rec["energy"]["midhigh_per_s"], 0)

    def test_a_tie_carries_what_the_halves_rule_needs_and_a_clear_colour_does_not(self):
        import numpy as np
        shifted = [self.C_MAJOR[(i - 6) % 12] for i in range(12)]  # a scale a tritone away: the two halves disagree
        ch = np.zeros((12, 8))
        for f in range(8):
            ch[:, f] = self.C_MAJOR if f < 4 else shifted
        track = self.track(self.C_MAJOR)
        track.band_chroma["midhigh"]["chroma"] = ch
        rec = li.quadrature_inputs(track, 1, 0.0, 32.0, False)
        self.assertEqual((rec["kind"], rec["cause"]), ("green", li.EMPATE))
        self.assertEqual(len(rec["arc_scores"]), 6)
        self.assertEqual([len(h) for h in rec["half_scores"]], [6, 6])
        self.assertEqual(rec["thresholds"], {"tie_fraction": 0.95, "confidence": 0.10})
        self.assertAlmostEqual(rec["half_start_seconds"], 16.0)
        self.assertNotIn("half_scores", li.quadrature_inputs(self.track(self.C_MAJOR), 1, 0.0, 16.0, False))


if __name__ == "__main__":
    unittest.main()
