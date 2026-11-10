"""grid_offset_review_v1 (2026-10-28): LARGE_OFFSET's real definition - kick onsets (regular, non-fill runs)
against the Rekordbox grid, calibrated against the detector's own measured bias. Mutation test: shifting a
synthetic track's kicks 60ms off the grid must flag; 30ms must not - proves the calibrated threshold detects
what it should, in either direction."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import grid_offset_review_v1 as gor  # noqa: E402
from review_flags import compute_flags  # noqa: E402

GRID = [{"beat_index": i, "beat_in_bar": i % 4 + 1, "tempo_x100": 12000, "time_ms": 1000 + 500 * i} for i in range(200)]


def plan(times_ms, bits="000", content_id="1"):
    return {"content_id": content_id, "track_id": None, "path": "x.wav", "track": "T",
            "cues": [{"start_seconds": t / 1000, "state_bits": bits, "color_label": "X"} for t in times_ms]}


class MutationTests(unittest.TestCase):
    def test_60ms_shift_triggers_the_flag_in_either_direction(self):
        self.assertTrue(gor.review([60.0] * 40)["flagged"])
        self.assertTrue(gor.review([-60.0] * 40)["flagged"])

    def test_30ms_shift_does_not_trigger_the_flag(self):
        self.assertFalse(gor.review([30.0] * 40)["flagged"])
        self.assertFalse(gor.review([-30.0] * 40)["flagged"])

    def test_calibration_bias_is_subtracted_before_thresholding(self):
        # Exactly the detector's own bias, uncalibrated, must NOT look like a real offset.
        self.assertFalse(gor.review([gor.DETECTOR_BIAS_MS] * 40)["flagged"])
        self.assertAlmostEqual(gor.review([gor.DETECTOR_BIAS_MS] * 40)["calibrated_ms"], 0.0, places=3)

    def test_no_offsets_is_unmeasurable_not_flagged(self):
        r = gor.review([])
        self.assertTrue(r["unmeasurable"])
        self.assertNotIn("flagged", r)

    def test_message_names_the_real_direction_kick_before_grid(self):
        # Real cases (Maze 28, Santi Mossman): kicks land BEFORE the grid's marked beat (negative offset) -
        # the grid itself is late, so it must say to move it backward, not just print a signed number.
        r = gor.review([-115.0] * 100)
        self.assertTrue(r["flagged"])
        self.assertIn("después", r["message"])
        self.assertIn("atrás", r["message"])

    def test_message_names_the_real_direction_kick_after_grid(self):
        r = gor.review([115.0] * 100)
        self.assertTrue(r["flagged"])
        self.assertIn("antes", r["message"])
        self.assertIn("adelante", r["message"])

    def test_high_dispersion_gets_the_drifting_message_not_a_direction(self):
        offsets = [60.0 + (i % 2) * 40 for i in range(40)]  # alternates 60/100 -> MAD well above 15ms
        r = gor.review(offsets)
        self.assertTrue(r["drifting"])
        self.assertIn("no sigue al audio", r["message"])


class ComputeFlagsIntegrationTests(unittest.TestCase):
    def test_compute_flags_never_moves_a_cue_position_regardless_of_grid_offset_review(self):
        # LARGE_OFFSET is purely an additional Review doubt - compute_flags() itself never resolves/moves a
        # cue position at all (2026-11-02, Paso b: that whole step was removed along with
        # resolve_cue_positions() - build_harm_plan()'s cues are already exact by construction), so every
        # other flag must be identical whether grid_offset_review is flagged, not flagged, or absent.
        base = plan([3000 + 12, 5000 + 12, 9000 + 12, 11000 + 12])
        no_review = compute_flags(base, GRID)
        flagged_plan = {**base, "grid_offset_review": {"unmeasurable": False, "flagged": True,
                        "calibrated_ms": -115.0, "mad_ms": 3.0, "n": 100, "message": "x"}}
        flagged = compute_flags(flagged_plan, GRID)
        self.assertEqual([c for c in no_review if c["code"] != "LARGE_OFFSET"],
                         [c for c in flagged if c["code"] != "LARGE_OFFSET"])
        self.assertNotIn("LARGE_OFFSET", [f["code"] for f in no_review])
        self.assertIn("LARGE_OFFSET", [f["code"] for f in flagged])


if __name__ == "__main__":
    unittest.main()
