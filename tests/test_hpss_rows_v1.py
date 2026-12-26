"""Separating percussion/harmony only on the rows a band reads must give exactly what separating the whole spectrum
gives, and a corrected grid must not search for kicks again."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import librosa  # noqa: E402
import soundfile as sf  # noqa: E402

import build_harm_plan_v1 as bhp  # noqa: E402
import harmonic_compat_color_v1 as hc  # noqa: E402
import rhythm_kick_floor as kf  # noqa: E402


def _audio(sr: int, seconds: float = 6.0) -> np.ndarray:
    t = np.arange(int(sr * seconds)) / sr
    y = 0.02 * np.random.default_rng(7).standard_normal(t.size)
    for k in np.arange(0.25, seconds - 0.2, 0.5):  # a kick every half second
        i = int(k * sr)
        n = int(0.12 * sr)
        y[i:i + n] += 0.8 * np.exp(-np.linspace(0, 6, n)) * np.sin(2 * np.pi * 55 * t[:n])
    for f in (110.0, 440.0, 660.0, 1760.0, 5000.0):
        y += 0.08 * np.sin(2 * np.pi * f * t)
    return y.astype(np.float32)


class SeparatingFewerRowsTests(unittest.TestCase):
    def test_the_kick_band_is_the_same_bit_for_bit(self):
        for sr in (44100, 48000, 22050):
            with self.subTest(sr=sr), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "a.wav"
                sf.write(path, _audio(sr), sr, subtype="FLOAT")
                power, freqs, _t = kf._percussive_spectrum(path)  # the whole spectrum
                energy, _t2, got_sr = kf.kick_band_energy(path)
                self.assertEqual(got_sr, sr)
                self.assertTrue(np.array_equal(energy, power[freqs < kf.KICK_BAND_HZ].sum(axis=0)))

    def test_the_harmony_of_both_bands_is_the_same_bit_for_bit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.wav"
            sf.write(path, _audio(44100), 44100, subtype="FLOAT")
            y, sr = librosa.load(str(path), sr=None, mono=True)
            harm, _perc = librosa.decompose.hpss(librosa.stft(y, n_fft=hc.N_FFT, hop_length=hc.HOP))
            got = hc.analyze_track(str(path))
            for name, (lo, hi) in (("low", hc.LOW_BAND_HZ), ("midhigh", hc.MIDHIGH_BAND_HZ)):
                band = hc._band_filtered_waveform(harm, sr, lo, hi)
                tuning = float(librosa.estimate_tuning(y=band, sr=sr))
                chroma = librosa.feature.chroma_cqt(y=band, sr=sr, hop_length=hc.HOP, tuning=tuning, norm=None)
                self.assertTrue(np.array_equal(got.band_chroma[name]["chroma"], chroma), name)


class KicksAreFoundOnceTests(unittest.TestCase):
    def test_anchors_compare_the_kicks_they_are_given(self):
        grid = [{"time_ms": i * 500, "beat_in_bar": 1 + i % 4} for i in range(12)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.wav"
            sf.write(path, _audio(22050), 22050, subtype="FLOAT")
            found = bhp.kick_onsets(str(path))
            with patch.object(bhp, "_kick_onsets", side_effect=AssertionError("searched again")):
                given = bhp.compute_anchors(str(path), grid, 0.0, 0.0, kicks=found)
            searched = bhp.compute_anchors(str(path), grid, 0.0, 0.0)
        self.assertEqual(repr(given), repr(searched))


if __name__ == "__main__":
    unittest.main()
