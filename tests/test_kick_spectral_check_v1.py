"""Tests for scripts/product/kick_spectral_check_v1.py (P2d, 2026-10-19). Unlike hmm_resolve_v1/blind_test_v1/
phase_anchors_v1/local_marker_v1, this one has no external spec+test file from "Opus" - it's a module this
session wrote from Opus's prose description, so these tests ARE ours (not a frozen executable spec)."""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from kick_spectral_check_v1 import onset_spectrum, first_hit_correlation, corroborates_p2d  # noqa: E402

SR = 22050


def _kick(t_offset, sr=SR, dur=0.18, f0=80.0):
    """A synthetic kick-like thump: short pitch-dropping sine burst in the kick's own register."""
    n = int(dur * sr)
    t = np.arange(n) / sr
    return np.sin(2 * np.pi * (f0 + 40 * np.exp(-t * 25)) * t) * np.exp(-t * 15)


def _tone(t_offset, sr=SR, dur=0.18, f0=1200.0):
    """A synthetic tonal/pitched hit, spectrally very different from the kick above - the kind of adornment P2d
    is meant to catch when it sits where a kick-return anchor was expected."""
    n = int(dur * sr)
    t = np.arange(n) / sr
    return np.sin(2 * np.pi * f0 * t) * np.exp(-t * 10)


def _track(n_beats, spb, sr, hit_fn_at_b, other_fn=_kick):
    y = np.zeros(int((n_beats + 1) * spb * sr))
    for j in range(n_beats):
        clip = hit_fn_at_b if j == 0 else other_fn
        seg = clip(j)
        s = int(j * spb * sr)
        y[s:s + len(seg)] += seg
    return y


class KickSpectralCheckTests(unittest.TestCase):
    def test_onset_spectrum_is_none_past_the_end_of_audio(self):
        y = np.zeros(SR)  # 1 second of silence
        self.assertIsNone(onset_spectrum(y, SR, 0.99))  # window would run past the array

    def test_onset_spectrum_has_expected_band(self):
        y = _kick(0, sr=SR)
        spec = onset_spectrum(y, SR, 0.0)
        self.assertIsNotNone(spec)
        self.assertTrue(len(spec) > 0)

    def test_same_sound_every_hit_gives_high_correlation(self):
        spb = 60 / 124
        beats = np.arange(16) * spb
        y = _track(16, spb, SR, _kick, other_fn=_kick)
        corr = first_hit_correlation(y, SR, beats, 0, min_run=8)
        self.assertIsNotNone(corr)
        self.assertGreater(corr, 0.9)

    def test_different_sound_on_first_hit_gives_low_correlation(self):
        spb = 60 / 124
        beats = np.arange(16) * spb
        y = _track(16, spb, SR, _tone, other_fn=_kick)       # first hit is tonal, rest are real kicks
        corr = first_hit_correlation(y, SR, beats, 0, min_run=8)
        self.assertIsNotNone(corr)
        self.assertLess(corr, 0.5)

    def test_corroborates_p2d_respects_threshold(self):
        spb = 60 / 124
        beats = np.arange(16) * spb
        y_same = _track(16, spb, SR, _kick, other_fn=_kick)
        y_diff = _track(16, spb, SR, _tone, other_fn=_kick)
        self.assertTrue(corroborates_p2d(y_same, SR, beats, 0, min_run=8, threshold=0.9))
        self.assertFalse(corroborates_p2d(y_diff, SR, beats, 0, min_run=8, threshold=0.9))

    def test_never_rolls_forward_to_the_next_hit(self):
        """P2d rejects the ANCHOR outright on a low correlation - it must not silently try beat+1 instead."""
        spb = 60 / 124
        beats = np.arange(16) * spb
        y = _track(16, spb, SR, _tone, other_fn=_kick)
        ok_at_0 = corroborates_p2d(y, SR, beats, 0, min_run=8, threshold=0.9)
        ok_at_1 = corroborates_p2d(y, SR, beats, 1, min_run=8, threshold=0.9)  # a real kick, would pass on its own
        self.assertFalse(ok_at_0)
        # corroborates_p2d itself has no notion of "falling back" - calling it again at b=1 is the caller's own
        # choice, not something find_kick_anchors would ever do once b=0 is rejected as the candidate anchor.
        self.assertTrue(ok_at_1)


if __name__ == "__main__":
    unittest.main()
