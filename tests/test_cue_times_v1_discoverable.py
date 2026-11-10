"""Thin unittest wrapper so `python -m unittest discover -s tests` picks up the pytest-style
test_cue_times_v1.py spec (same pattern as the other Opus-spec discoverable wrappers this session).
Does not duplicate test bodies - just attaches them as methods."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_cue_times_v1 as spec  # noqa: E402
from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(spec._MISSING_DEP, ".venv (has pytest; not .venv-rekordbox-audit)")


class CueTimesSpecTests(unittest.TestCase):
    def test_groovejet_pha000_lands_on_first_beat(self):
        spec.test_groovejet_pha000_lands_on_first_beat()

    def test_groovejet_buggy_cue_is_detected_not_passed(self):
        spec.test_groovejet_buggy_cue_is_detected_not_passed()

    def test_origin_before_grid_start_never_gives_negative_time(self):
        spec.test_origin_before_grid_start_never_gives_negative_time()

    def test_derived_cues_always_pass_independent_check(self):
        spec.test_derived_cues_always_pass_independent_check()

    def test_checker_catches_phase_errors(self):
        for shift_beats in (-1, 1, 2):
            with self.subTest(shift_beats=shift_beats):
                spec.test_checker_catches_phase_errors(shift_beats)

    def test_checker_catches_off_grid_cue(self):
        spec.test_checker_catches_off_grid_cue()


if __name__ == "__main__":
    unittest.main()
