"""cue_plan_v1.py's own forced_cuts parameter (2026-11-11, Secciones de energía Fase 1): a human-marked
section boundary must start its own section, even with no color change on either side - never merged away
by the exact (C5) shortcut OR by the DP compression path. Kept in its own file - test_cue_plan_v1.py is
Opus's own executable spec and its existing test bodies are never modified, only this new, additive file
touches the new parameter."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from cue_plan_v1 import plan_cues  # noqa: E402


class ForcedCutsExactPathTests(unittest.TestCase):
    """K is large enough that no compression is needed at all - the forced cuts must still show up,
    proving requirement 1 ("un cue obligatorio en cada inicio de sección") holds even under budget."""

    def test_forced_cuts_split_an_otherwise_single_natural_section(self):
        seq = [0] * 12
        p = plan_cues(seq, K=10, forced_cuts={2, 4, 6, 8, 10})
        self.assertEqual(p["status"], "exacto")
        starts = sorted(i for i, _j, _lab in p["sections"])
        self.assertEqual(starts, [0, 2, 4, 6, 8, 10])
        for _i, _j, lab in p["sections"]:
            self.assertEqual(lab, 0)  # a forced cut never implies a color change

    def test_without_forced_cuts_the_same_sequence_is_one_section(self):
        seq = [0] * 12
        p = plan_cues(seq, K=10)
        self.assertEqual(p["status"], "exacto")
        self.assertEqual(len(p["sections"]), 1)

    def test_a_cut_exactly_at_a_natural_boundary_is_not_duplicated(self):
        seq = [0, 0, 0, 1, 1, 1]
        p = plan_cues(seq, K=10, forced_cuts={3})
        self.assertEqual(p["status"], "exacto")
        self.assertEqual([(i, j) for i, j, _ in p["sections"]], [(0, 3), (3, 6)])


class ForcedCutsCompressionPathTests(unittest.TestCase):
    """K is too small even for the forced cuts alone - must report 'irresoluble', never silently drop a
    forced cut to make the budget work, and never raise."""

    def test_too_many_forced_cuts_for_the_real_budget_is_irresoluble(self):
        seq = [0] * 12
        p = plan_cues(seq, K=3, forced_cuts={2, 4, 6, 8, 10})
        self.assertEqual(p["status"], "irresoluble")
        self.assertEqual(p["min_cues"], 6)

    def test_forced_cuts_that_do_fit_within_k_compress_correctly(self):
        seq = [0] * 20
        p = plan_cues(seq, K=5, forced_cuts={4, 8, 12, 16})
        self.assertIn(p["status"], ("exacto", "comprimido"))
        starts = sorted(i for i, _j, _lab in p["sections"])
        self.assertEqual(starts, [0, 4, 8, 12, 16])

    def test_forced_cut_never_crossed_even_when_compressing_real_color_changes(self):
        # Without the forced cut at 5, [0,0,0,0,0,1,1,1,1,1] would already be exact (2 sections, 0 and 1).
        # With a forced cut INSIDE the first run, it must come out as 3 sections, never 2.
        seq = [0, 0, 0, 0, 0, 1, 1, 1, 1, 1]
        p = plan_cues(seq, K=10, forced_cuts={2})
        starts = sorted(i for i, _j, _lab in p["sections"])
        self.assertEqual(starts, [0, 2, 5])


if __name__ == "__main__":
    unittest.main()
