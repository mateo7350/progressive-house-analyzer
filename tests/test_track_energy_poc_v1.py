from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

from src.track_energy_poc_v1 import frame_candidates, quadrature_features, summarize_quadratures

sys.path.insert(0, str(Path(__file__).resolve().parent))
from venv_guard import skip_module_if_missing  # noqa: E402

try:
    import librosa  # noqa: F401
    _MISSING_DEP = None
except ImportError as e:
    # frame_candidates() only imports librosa lazily inside itself (src/track_energy_poc_v1.py:47), so the
    # module-level import above succeeds even here - this file checks directly instead.
    _MISSING_DEP = str(e)


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv (not .venv-rekordbox-audit)")


class TrackEnergyPocV1Tests(unittest.TestCase):
    def test_gain_invariance_and_determinism(self) -> None:
        sr = 44100
        time = np.arange(sr * 4) / sr
        signal = 0.12 * np.sin(2 * np.pi * 90 * time)
        signal[::2205] += 0.8
        quads = [{"quadrature": 1, "start_seconds": 0.0, "end_seconds": 4.0}]
        def values(audio):
            frames, features = frame_candidates(audio.astype(np.float32), sr)
            return summarize_quadratures(quadrature_features(frames, features, quads))
        base, boosted, repeated = values(signal), values(signal * 7.0), values(signal)
        self.assertEqual(base, repeated)
        for candidate in base:
            for percentile in base[candidate]:
                self.assertAlmostEqual(base[candidate][percentile], boosted[candidate][percentile], places=6)

    def test_silence_is_finite_and_fail_safe(self) -> None:
        sr = 44100
        frames, features = frame_candidates(np.zeros(sr * 2, dtype=np.float32), sr)
        rows = quadrature_features(frames, features, [{"quadrature": 1, "start_seconds": 0.0, "end_seconds": 2.0}])
        for value in rows[0].values():
            if isinstance(value, float): self.assertTrue(np.isfinite(value))
        self.assertEqual(rows[0]["transient_impact"], 0.0)


if __name__ == "__main__": unittest.main()
