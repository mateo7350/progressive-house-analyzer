"""Correcting the grid keeps each section mark in its bar; a mark that would land on another bar is asked again, never moved."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import human_decisions_v1 as hd  # noqa: E402
import review_questions_v1 as rqv  # noqa: E402


def _grid(first_ms: int = 0, first_beat_in_bar: int = 1, beats: int = 64) -> list[dict]:
    return [{"time_ms": first_ms + i * 500, "beat_in_bar": 1 + (first_beat_in_bar - 1 + i) % 4} for i in range(beats)]


class MarksAfterAGridFixTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _mark(self, seconds: float, grid):
        rqv.answer_section_question("1", "buildup_main", "marcado", seconds=seconds, grid=grid, decisions_dir=self.dir)

    def _standing(self):
        return hd.section_decisions("1", self.dir)["buildup_main"]

    def test_a_shifted_grid_keeps_the_mark_in_its_bar(self):
        self._mark(8.0, _grid())  # bar 1 at 8.0 s
        for fixed in (_grid(first_ms=180), _grid(first_ms=500)):  # a few ms off; bar 1 one beat later
            self.assertEqual(hd.flag_marks_moved_by_grid("1", fixed, True, self.dir), [])
            self.assertEqual(self._standing()["seconds"], 8.0)

    def test_a_mark_that_would_change_bar_is_asked_again_and_not_moved(self):
        self._mark(8.0, _grid())
        self._mark(8.0, _grid())  # answered twice: the older answer must not come back either
        fixed = _grid(first_beat_in_bar=3)  # bar 1 is now two beats away: 7.0 s or 9.0 s
        self.assertEqual(hd.flag_marks_moved_by_grid("1", fixed, True, self.dir), ["buildup_main"])
        self.assertIsNone(self._standing())
        self.assertIn("marcala de nuevo", hd.sections_to_remark("1", self.dir))
        self._mark(9.0, fixed)
        self.assertIsNone(hd.sections_to_remark("1", self.dir))
        self.assertEqual(hd.flag_marks_moved_by_grid("1", fixed, False, self.dir), [])

    def test_the_grid_it_was_made_on_never_asks_again(self):
        self._mark(9.0, _grid())  # not on a bar 1 (a hot cue taken where it was moved by hand)
        self.assertEqual(hd.flag_marks_moved_by_grid("1", _grid(), False, self.dir), [])


if __name__ == "__main__":
    unittest.main()
