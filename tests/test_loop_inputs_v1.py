import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "product"))
import harmonic_compat_color_v1 as hc  # noqa: E402
import loop_inputs_v1 as li  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
