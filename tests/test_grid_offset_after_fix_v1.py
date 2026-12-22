"""«Corregí la grilla» for a shifted grid: what the answer says once the plan was recomputed with the grid Rekordbox has now.
review_api needs pyrekordbox, so these run in .venv-rekordbox-audit."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))


class AfterFix(unittest.TestCase):
    def setUp(self):
        try:
            import review_api as api
        except ImportError as exc:
            raise unittest.SkipTest(f"review_api needs .venv-rekordbox-audit ({exc})")
        self.api = api
        original = api.hps.load
        self.addCleanup(setattr, api.hps, "load", original)

    def _says(self, review):
        self.api.hps.load = lambda cid: {"plan": {"grid_offset_review": review}}
        return self.api._grid_offset_after_fix("1")

    def test_a_grid_that_now_lines_up_closes_it_and_says_so(self):
        r = self._says({"unmeasurable": False, "flagged": False, "calibrated_ms": 2.0})
        self.assertEqual(r["state"], "closed")
        self.assertIn("quedó bien", r["message"])

    def test_a_grid_still_shifted_says_how_much(self):
        r = self._says({"unmeasurable": False, "flagged": True, "kind": "corregible", "calibrated_ms": -112.0})
        self.assertEqual(r["state"], "still")
        self.assertIn("112 ms", r["message"])

    def test_a_grid_that_could_not_be_measured_is_never_called_fine(self):
        for review in ({"unmeasurable": True, "why": "formato_sin_medir"}, None):
            r = self._says(review)
            self.assertEqual(r["state"], "unknown")
            self.assertNotIn("quedó bien", r["message"])


if __name__ == "__main__":
    unittest.main()
