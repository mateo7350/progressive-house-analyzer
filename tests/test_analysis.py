import struct
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from src.audio_loader import load_audio
    from src.loudness import loudness_normalize_for_analysis
    from src.beatgrid_validation import match_beat_grids, parse_pqtz_section, summarize_matches
    from src.beat_anchor import refine_anchor, select_frozen_shift
    from src.phrase_analysis import BEATS_PER_BAR, BEATS_PER_PHRASE, build_phrase_grid, infer_downbeat_phase
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv (not .venv-rekordbox-audit)")


class AnalysisFunctionsTest(unittest.TestCase):
    def test_anchor_v2_changes_only_global_phase(self):
        period = 0.5
        beats = np.arange(0.25, 120.0, period)
        probabilities = np.zeros(6000)
        for timestamp in beats + 0.02:
            probabilities[int(round(timestamp * 50))] = 1.0
        v1 = {"bpm": 120.0, "period_seconds": period, "anchor_seconds": 0.25, "beat_times": beats, "beat_count": len(beats), "anchor_method": "lf_clock_v1"}
        result = refine_anchor("unused.wav", v1, activation_provider=lambda _: probabilities)
        self.assertEqual(result["anchor_method"], "beatthis_v2")
        self.assertEqual(result["bpm"], v1["bpm"])
        self.assertEqual(result["period_seconds"], period)
        self.assertEqual(result["beat_count"], len(beats))
        self.assertTrue(np.allclose(np.diff(result["beat_times"]), np.diff(beats)))
        self.assertTrue(np.allclose(result["beat_times"] - beats, result["anchor_shift_seconds"]))

    def test_anchor_v2_falls_back_to_unchanged_v1(self):
        beats = np.arange(0.1, 10.0, 0.5)
        v1 = {"bpm": 120.0, "period_seconds": 0.5, "anchor_seconds": 0.1, "beat_times": beats, "beat_count": len(beats), "anchor_method": "lf_clock_v1"}
        def unavailable(_):
            raise RuntimeError("not available")
        result = refine_anchor("unused.wav", v1, activation_provider=unavailable)
        self.assertEqual(result["anchor_method"], "lf_clock_v1")
        self.assertEqual(result["anchor_shift_seconds"], 0.0)
        self.assertTrue(np.array_equal(result["beat_times"], beats))

    def test_anchor_v2_is_reproducible(self):
        beats = np.arange(0.3, 120.0, 0.5)
        probabilities = np.random.default_rng(123).random(6000)
        first = select_frozen_shift(beats, 0.5, probabilities)
        second = select_frozen_shift(beats, 0.5, probabilities)
        self.assertEqual(first[0], second[0])
        self.assertTrue(np.array_equal(first[1], second[1]))
        self.assertTrue(np.array_equal(first[2], second[2]))

    def test_anchor_v2_has_no_reference_data_dependency(self):
        source = (Path(__file__).parents[1] / "src" / "beat_anchor.py").read_text(encoding="utf-8").casefold()
        self.assertNotIn("beatgrid_validation", source)
        self.assertNotIn("reference/rekordbox", source)

    def test_pqtz_parser_decodes_documented_fields(self):
        entries = struct.pack(">HHIHHI", 1, 12300, 21, 2, 12300, 509)
        section = b"PQTZ" + struct.pack(">IIIII", 24, 24 + len(entries), 0, 0x00080000, 2) + entries
        rows = parse_pqtz_section(section)
        self.assertEqual([row["beat_in_bar"] for row in rows], [1, 2])
        self.assertEqual(rows[0]["timestamp"], 0.021)
        self.assertEqual(rows[1]["bpm"], 123.0)

    def test_beat_matching_is_one_to_one_and_summarizes_phase(self):
        ours = [
            {"beat_index": 0, "beat_time": .02, "beat_in_bar": 1},
            {"beat_index": 1, "beat_time": .51, "beat_in_bar": 2},
        ]
        rekordbox = [
            {"rekordbox_beat_index": 0, "timestamp": .021, "beat_in_bar": 1},
            {"rekordbox_beat_index": 1, "timestamp": .509, "beat_in_bar": 2},
        ]
        matches, unmatched_ours, unmatched_rb = match_beat_grids(ours, rekordbox)
        summary = summarize_matches(matches)
        self.assertEqual(len(matches), 2)
        self.assertEqual(unmatched_ours, [])
        self.assertEqual(unmatched_rb, [])
        self.assertEqual(summary["beat_in_bar_accuracy_percent"], 100.0)
        self.assertAlmostEqual(summary["mean_absolute_error_ms"], 1.0)

    def test_phrase_grid_uses_four_beat_bars_and_32_beat_phrases(self):
        beat_times = np.arange(70, dtype=float) * 0.5
        beat_rows, phrases = build_phrase_grid(beat_times, duration=35.5, downbeat_offset=2)

        complete = [phrase for phrase in phrases if phrase["is_complete"]]
        self.assertEqual(BEATS_PER_BAR, 4)
        self.assertEqual(BEATS_PER_PHRASE, 32)
        self.assertEqual(len(complete), 2)
        self.assertTrue(all(phrase["beat_count"] == 32 for phrase in complete))
        self.assertEqual([row["beat_in_bar"] for row in beat_rows[2:6]], [1, 2, 3, 4])

    def test_phrase_grid_is_monotonic_non_overlapping_and_keeps_partials(self):
        beat_times = np.arange(38, dtype=float) * 0.5 + 0.25
        beat_rows, phrases = build_phrase_grid(beat_times, duration=20.0, downbeat_offset=3)

        self.assertTrue(np.all(np.diff([row["beat_time"] for row in beat_rows]) > 0))
        self.assertEqual(phrases[0]["partial_position"], "initial")
        self.assertEqual(phrases[-1]["partial_position"], "final")
        for previous, current in zip(phrases, phrases[1:]):
            self.assertLessEqual(previous["end_time"], current["start_time"] + 1e-12)
        self.assertTrue(all(np.isfinite([phrase["start_time"], phrase["end_time"]]).all() for phrase in phrases))

    def test_downbeat_phase_heuristic_is_finite_and_reproducible(self):
        beat_frames = np.arange(40) * 10
        size = int(beat_frames[-1] + 1)
        onset = np.ones(size)
        bass = np.ones(size)
        flux = np.ones(size)
        accented = beat_frames[np.arange(len(beat_frames)) % 4 == 1]
        onset[accented], bass[accented], flux[accented] = 8.0, 6.0, 5.0

        first = infer_downbeat_phase(beat_frames, onset, bass, flux)
        second = infer_downbeat_phase(beat_frames, onset, bass, flux)

        self.assertEqual(first, second)
        self.assertEqual(first[0], 1)
        self.assertTrue(np.isfinite(first[1]))
        self.assertTrue(np.all(np.isfinite(first[2])))

    def test_loudness_normalization_is_in_memory_and_reports_metadata(self):
        sample_rate = 8000
        t = np.arange(sample_rate * 2) / sample_rate
        audio = (0.08 * np.sin(2 * np.pi * 220.0 * t)).astype(np.float32)
        original = audio.copy()

        normalized, metadata = loudness_normalize_for_analysis(audio, sample_rate)

        self.assertTrue(np.array_equal(audio, original))
        self.assertIsNot(normalized, audio)
        self.assertAlmostEqual(metadata["effective_target_lufs"], -14.0, places=4)
        self.assertAlmostEqual(metadata["target_lufs"], -14.0)
        for key in (
            "original_lufs", "gain_db", "original_peak_dbfs",
            "normalized_peak_dbfs", "clipping_prevented",
        ):
            self.assertIn(key, metadata)

    def test_loudness_normalization_handles_silence(self):
        silence = np.zeros(8000, dtype=np.float32)
        normalized, metadata = loudness_normalize_for_analysis(silence, 8000)

        self.assertTrue(np.array_equal(normalized, silence))
        self.assertEqual(metadata["status"], "silence")
        self.assertEqual(metadata["gain_db"], 0.0)
        self.assertIsNone(metadata["original_lufs"])
        self.assertIsNone(metadata["effective_target_lufs"])

    def test_load_audio_returns_audio_and_sample_rate(self):
        audio, sample_rate = load_audio("audio/test.wav")
        self.assertIsInstance(audio, object)
        self.assertIsInstance(sample_rate, int)
        self.assertGreater(len(audio), 0)


if __name__ == "__main__":
    unittest.main()
