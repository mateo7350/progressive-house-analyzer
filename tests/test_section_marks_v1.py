"""section_marks_v1: marks go to the nearest bar-1 (never to the phrase grid); the phrase vote never moves a mark."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
import section_marks_v1 as sm  # noqa: E402


def fake_downbeat(seconds):  # 0.5 s per pulse, bar-1 every 4 pulses (every 2 s)
    return int(round(seconds / 2.0)) * 4


class SnapTests(unittest.TestCase):
    def test_marks_land_on_bar1_pulses_only(self):
        idx = sm.snap_marks_to_bar1([0.4, 9.2, 21.5], fake_downbeat)
        self.assertEqual(idx, [0, 20, 44])
        self.assertTrue(all(i % sm.BAR == 0 for i in idx))

    def test_snap_ignores_the_phrase_grid(self):
        # 8 s is bar-1 pulse 16 here; a mark at 6.1 s is nearest to bar-1 pulse 12 - NOT pushed to a phrase start (16)
        self.assertEqual(sm.snap_marks_to_bar1([6.1], fake_downbeat), [12])


class VoteTests(unittest.TestCase):
    def test_all_agree_defines_the_phrase_origin(self):
        v = sm.phrase_vote([8, 40, 88, 120])  # all = 8 mod 16
        self.assertEqual((v["status"], v["residue"], v["dissenters"]), ("agree", 8, []))

    def test_one_odd_mark_is_asked_never_moved(self):
        v = sm.phrase_vote([8, 40, 88 + 8, 120])  # third mark is 8+8 -> 0 mod 16: 2 compases away
        self.assertEqual((v["status"], v["residue"]), ("majority", 8))
        self.assertEqual(len(v["dissenters"]), 1)
        d = v["dissenters"][0]
        self.assertEqual((d["index"], d["beat_index"], d["bars_from_phrase_start"]), (2, 96, 2))
        self.assertIn("2 compases", d["question"])

    def test_one_bar_away_is_singular(self):
        v = sm.phrase_vote([8, 40, 88, 124])  # 124 % 16 = 12 -> 1 compas from 8
        self.assertIn("1 compás de", v["dissenters"][0]["question"])

    def test_no_majority_decides_nothing(self):
        v = sm.phrase_vote([0, 4, 8, 12])
        self.assertEqual((v["status"], v["residue"], v["dissenters"]), ("inconclusive", None, []))

    def test_two_marks_that_disagree_decide_nothing(self):
        self.assertEqual(sm.phrase_vote([0, 4])["status"], "inconclusive")

    def test_too_few_marks(self):
        self.assertEqual(sm.phrase_vote([8])["status"], "insufficient")
        self.assertEqual(sm.phrase_vote([])["status"], "insufficient")


if __name__ == "__main__":
    unittest.main()
