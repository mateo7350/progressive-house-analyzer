"""Thin unittest wrapper so `python -m unittest discover -s tests` picks up the pytest-style
test_pair_risk_v1.py spec (same pattern as the other Opus-spec discoverable wrappers this session).
Does not duplicate test bodies - just attaches them as methods."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_pair_risk_v1 as spec  # noqa: E402


class PairRiskSpecTests(unittest.TestCase):
    def test_voice_vs_voice_is_risk(self):
        spec.test_voice_vs_voice_is_risk()

    def test_far_arcs_are_risk_near_arcs_ok(self):
        spec.test_far_arcs_are_risk_near_arcs_ok()

    def test_voice_with_measurable_far_arc_is_risk(self):
        spec.test_voice_with_measurable_far_arc_is_risk()

    def test_voice_without_measurable_pitch_is_unknown_not_risk(self):
        spec.test_voice_without_measurable_pitch_is_unknown_not_risk()

    def test_never_compatible_without_evidence_on_both_sides(self):
        spec.test_never_compatible_without_evidence_on_both_sides()

    def test_ranking_never_puts_risk_above_no_risk(self):
        spec.test_ranking_never_puts_risk_above_no_risk()

    def test_best_window_is_found_and_described(self):
        spec.test_best_window_is_found_and_described()


if __name__ == "__main__":
    unittest.main()
