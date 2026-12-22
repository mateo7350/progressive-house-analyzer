"""grid_offset_review_v1: where the real kicks fall against the Rekordbox grid, and what kind of problem that is.
Synthetic tracks: a 122 BPM grid and kicks made from it, so every expectation is exact."""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import grid_offset_review_v1 as gor  # noqa: E402

BEAT_S = 60.0 / 122.0
N = 600
GRID = [{"beat_index": i, "beat_in_bar": i % 4 + 1, "tempo_x100": 12200, "time_ms": round((0.115 + i * BEAT_S) * 1000)} for i in range(N)]
BEATS = np.array([g["time_ms"] for g in GRID]) / 1000.0


def kicks(shift_ms=0.0, tempo_ratio=1.0, lag_ms=gor.DETECTOR_BIAS_MS):
    """One kick per beat, `shift_ms` after the grid beat (negative = before) plus the detector's own lag."""
    return (BEATS[0] + (BEATS - BEATS[0]) * tempo_ratio) + (shift_ms + lag_ms) / 1000.0


def run(shift_ms=0.0, delay_ms=0.0, **kw):
    return gor.review_track(kicks(shift_ms, **kw), GRID, delay_ms)


class WhatIsFlagged(unittest.TestCase):
    def test_a_60ms_shift_is_flagged_in_either_direction_and_30ms_is_not(self):
        for s in (60.0, -60.0):
            self.assertTrue(run(s)["flagged"], s)
        for s in (30.0, -30.0, 0.0):
            self.assertFalse(run(s)["flagged"], s)

    def test_the_detectors_own_lag_is_subtracted(self):
        self.assertAlmostEqual(run(0.0)["calibrated_ms"], 0.0, places=1)

    def test_nothing_to_measure_is_unmeasurable_not_flagged(self):
        r = gor.review_track([], GRID, 0.0)
        self.assertEqual((r["unmeasurable"], r["why"]), (True, "sin_kicks_regulares"))
        self.assertNotIn("flagged", r)

    def test_a_short_grid_is_unmeasurable(self):
        self.assertEqual(gor.review_track(kicks(), GRID[:10], 0.0)["why"], "grilla_corta")


class DecoderDelay(unittest.TestCase):
    def test_an_mp3_is_measured_with_its_encoder_delay_put_back(self):
        # Real library, 2026-12-22: MP3 files read ~25 ms earlier than WAV against Rekordbox's grid. The same kicks (-25 ms)
        # are a flaw in a WAV and nothing in an MP3.
        self.assertAlmostEqual(gor.decoder_delay_ms("a.MP3", 44100), 1105 / 44100 * 1000, places=6)
        mp3 = run(-25.06, delay_ms=gor.decoder_delay_ms("a.mp3", 44100))
        self.assertAlmostEqual(mp3["calibrated_ms"], 0.0, places=1)
        self.assertFalse(run(-60.0, delay_ms=gor.decoder_delay_ms("a.mp3", 44100))["flagged"])      # -60 + 25 = -35: under the cut

    def test_a_wav_has_no_delay_and_an_unknown_format_is_not_measured(self):
        self.assertEqual(gor.decoder_delay_ms("a.wav", 44100), 0.0)
        self.assertEqual(gor.decoder_delay_ms("a.flac", 48000), 0.0)
        self.assertIsNone(gor.decoder_delay_ms("a.m4a", 44100))
        self.assertEqual(gor.review_track(kicks(), GRID, None), {"unmeasurable": True, "why": "formato_sin_medir"})


class WhatKindOfProblem(unittest.TestCase):
    def test_a_constant_shift_is_fixable_and_says_where_the_first_beat_should_be(self):
        # The real pair (Melted Pot, Crossing Souls): first beat at 115 ms, kicks 115 ms before every beat.
        r = run(-115.0)
        self.assertEqual(r["kind"], gor.FIXABLE)
        self.assertAlmostEqual(r["calibrated_ms"], -115.0, places=1)
        self.assertEqual([s["name"] for s in r["segments"]], ["inicio", "medio", "fin"])
        self.assertLess(max(s["median_ms"] for s in r["segments"]) - min(s["median_ms"] for s in r["segments"]), 2.0)
        self.assertAlmostEqual(r["proposed_first_beat_ms"], 0.0, delta=1.5)
        self.assertEqual(r["first_beat_ms"], 115.0)

    def test_a_first_beat_that_would_fall_before_the_audio_starts_moves_to_the_next_beat(self):
        grid = [{**g, "time_ms": g["time_ms"] - 65} for g in GRID]           # first beat at 50 ms
        beats = np.array([g["time_ms"] for g in grid]) / 1000.0
        r = gor.review_track(beats - 0.115 + gor.DETECTOR_BIAS_MS / 1000, grid, 0.0)
        self.assertEqual(r["kind"], gor.FIXABLE)
        self.assertAlmostEqual(r["proposed_first_beat_ms"], 50 - 115 + 1000 * BEAT_S, delta=1.5)

    def test_a_tempo_that_does_not_follow_the_audio_is_another_problem_and_no_position_is_proposed(self):
        r = run(0.0, tempo_ratio=1.0 + 0.0003)        # 0.03 % slower: a ~175 ms drift by the end of 600 beats
        self.assertTrue(r["flagged"])
        self.assertEqual(r["kind"], gor.OTHER_PROBLEM)
        self.assertNotIn("proposed_first_beat_ms", r)

    def test_an_offset_near_half_a_beat_is_ambiguous_and_no_position_is_proposed(self):
        r = run(-212.0)                                # half a beat is ~246 ms; 0.4 of a beat is ~197 ms
        self.assertEqual(r["kind"], gor.AMBIGUOUS)
        self.assertNotIn("proposed_first_beat_ms", r)

    def test_a_track_that_is_fine_has_no_kind(self):
        self.assertNotIn("kind", run(5.0))


class RegularRuns(unittest.TestCase):
    def test_a_stray_kick_inside_a_run_drops_the_whole_run(self):
        k = kicks(0.0)
        stray = np.append(k[:40], BEATS[20] + 0.25)            # a kick between two beats, 250 ms off
        self.assertEqual(len(gor.regular_run_samples(np.sort(stray), BEATS)), 0)

    def test_a_run_shorter_than_eight_beats_is_not_counted(self):
        self.assertEqual(gor.regular_run_samples(kicks(0.0)[:7], BEATS), [])

    def test_a_break_between_two_runs_keeps_both(self):
        k = np.concatenate([kicks(0.0)[:20], kicks(0.0)[30:60]])
        self.assertEqual(len(gor.regular_run_samples(k, BEATS)), 50)


if __name__ == "__main__":
    unittest.main()
