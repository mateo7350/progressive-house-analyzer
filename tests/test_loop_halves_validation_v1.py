import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "dev"))
sys.path.insert(0, str(ROOT / "scripts" / "product"))
import loop_halves_validation_v1 as v  # noqa: E402


def colour(arc, kind="color"):
    return {"kind": kind, "arc": arc}


def stretch(whole, h1, h2, q=10):
    return {"quadrature": q, "arc_scores": whole, "half_scores": [h1, h2], "thresholds": {"tie_fraction": 0.95, "confidence": 0.10}}


def sc(**by):
    s = [0.0] * 6
    for k, x in by.items():
        s[int(k[1:])] = x
    return s


class NeighbourTests(unittest.TestCase):
    def test_nearest_confident_colour_within_two_positions_skipping_greens_and_voice(self):
        by_q = {9: {"kind": "green"}, 8: colour(2), 11: {"kind": "voice", "arc": 4}, 12: colour(5), 13: colour(1)}
        self.assertEqual(v.neighbour(by_q, 10, -1)["arc"], 2)
        self.assertEqual(v.neighbour(by_q, 10, +1)["arc"], 5)

    def test_nothing_within_reach_is_no_neighbour(self):
        self.assertIsNone(v.neighbour({7: colour(1)}, 10, -1))


class JudgeTests(unittest.TestCase):
    def test_compatible_is_confirmed_when_both_neighbours_are_in_the_family(self):
        s = stretch(sc(a0=0.5, a3=0.5), sc(a0=0.5, a3=0.5), sc(a0=0.5, a3=0.5))
        self.assertEqual(v.judge(s, colour(1), colour(5), 0), ("compatible", "confirma"))
        self.assertEqual(v.judge(s, colour(1), colour(3), 0), ("compatible", "contradice"))
        self.assertEqual(v.judge(s, None, None, 0), ("compatible", "sin_vecinas"))

    def test_a_real_mix_is_confirmed_when_each_half_agrees_with_its_neighbour(self):
        s = stretch(sc(a0=0.5, a3=0.5), sc(a0=0.6), sc(a3=0.6, a0=0.2))
        self.assertEqual(v.judge(s, colour(0), colour(3), 0), ("mezcla", "confirma"))
        self.assertEqual(v.judge(s, colour(3), colour(0), 0), ("mezcla", "contradice"))

    def test_the_tolerance_reading_accepts_a_tied_half_the_strict_one_does_not(self):
        s = stretch(sc(a0=0.5, a3=0.5), sc(a0=0.6), sc(a3=0.6, a0=0.2))
        s["half_scores"][0] = sc(a0=0.60, a3=0.59)  # arc 3 is within the tolerance of the winner
        self.assertTrue(v.agrees(s["half_scores"][0], 3, 0.95, strict=False))
        self.assertFalse(v.agrees(s["half_scores"][0], 3, 0.95, strict=True))


if __name__ == "__main__":
    unittest.main()
