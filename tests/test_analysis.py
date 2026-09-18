import json
import struct
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

import numpy as np

from src.audio_loader import load_audio
from src.frontend_export import export_frontend_analysis
from src.features import (
    build_multidimensional_features,
    calculate_duration,
    compute_bass_energy,
    compute_density_proxy,
    compute_drive,
    compute_energy_movement,
    compute_onset_strength,
    compute_percussiveness,
    compute_pulse_clarity,
    compute_pulse_clarity_components,
    compute_local_energy_from_features,
    compute_track_energy_analysis,
    compute_track_energy_score,
    compute_track_energy_v3,
    compute_windowed_rhythm_audit,
    compute_rhythmic_activity,
    compute_rhythmic_regularity,
    compute_rms,
    compute_spectral_centroid,
    compute_spectral_entropy,
    compute_spectral_flux,
    compute_baseline_energy_score,
    detect_beats,
    detect_bpm,
    energy_v2,
    normalize_feature,
    smooth_rms,
    tempo_arousal_factor,
)
from src.loudness import loudness_normalize_for_analysis
from src.beatgrid_validation import match_beat_grids, parse_pqtz_section, summarize_matches
from src.beat_anchor import refine_anchor, select_frozen_shift
from src.phrase_analysis import BEATS_PER_BAR, BEATS_PER_PHRASE, build_phrase_grid, infer_downbeat_phase
from main import export_window_summary_csv, select_metric_changes, select_metric_extremes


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

    def test_track_energy_v3_reuses_legacy_formula_after_preprocessing(self):
        sample_rate = 8000
        duration = 3.0
        t = np.arange(int(sample_rate * duration)) / sample_rate
        audio = 0.10 * np.sin(2 * np.pi * 90.0 * t)
        for event_time in np.arange(0.25, duration, 0.5):
            index = int(event_time * sample_rate)
            audio[index:index + 20] += np.hanning(20)
        audio = np.asarray(audio, dtype=np.float32)

        v3 = compute_track_energy_v3(audio, sample_rate, hop_length=256)
        normalized, _ = loudness_normalize_for_analysis(audio, sample_rate)
        bpm = detect_bpm(normalized, sample_rate)
        features = build_multidimensional_features(normalized, sample_rate, hop_length=256, bpm=bpm)
        legacy_after_preprocessing = compute_track_energy_analysis(
            normalized, sample_rate, bpm=bpm, hop_length=256, features=features
        )

        self.assertAlmostEqual(v3["track_energy_v3"], legacy_after_preprocessing["track_energy_score"], places=12)
        self.assertEqual(v3["track_energy_v3_components"], legacy_after_preprocessing["components"])
        self.assertTrue(np.isfinite(v3["track_energy_v3"]))
        self.assertGreaterEqual(v3["track_energy_v3"], 0.0)
        self.assertLessEqual(v3["track_energy_v3"], 1.0)
        repeated = compute_track_energy_v3(audio, sample_rate, hop_length=256)
        self.assertAlmostEqual(v3["track_energy_v3"], repeated["track_energy_v3"], places=12)

    def test_load_audio_returns_audio_and_sample_rate(self):
        audio, sample_rate = load_audio("audio/test.wav")
        self.assertIsInstance(audio, object)
        self.assertIsInstance(sample_rate, int)
        self.assertGreater(len(audio), 0)

    def test_duration_is_positive(self):
        audio, sample_rate = load_audio("audio/test.wav")
        duration = calculate_duration(audio, sample_rate)
        self.assertGreater(duration, 0)

    def test_bpm_and_beats_are_detected(self):
        audio, sample_rate = load_audio("audio/test.wav")
        tempo = detect_bpm(audio, sample_rate)
        beat_frames = detect_beats(audio, sample_rate)

        self.assertGreater(tempo, 0)
        self.assertGreater(len(beat_frames), 0)

    def test_rms_and_smoothing_run(self):
        audio, sample_rate = load_audio("audio/test.wav")
        rms = compute_rms(audio, hop_length=512)
        smoothed = smooth_rms(rms, window_size=11)

        self.assertEqual(len(rms), len(smoothed))
        self.assertGreater(len(rms), 0)

    def test_normalize_feature_handles_constant_and_regular_values(self):
        constant_values = np.full(10, 5.0)
        normalized_constant = normalize_feature(constant_values)
        self.assertTrue(np.all(np.isfinite(normalized_constant)))
        self.assertTrue(np.all(normalized_constant == 0.0))

        varying_values = np.array([0.0, 1.0, 2.0, 3.0], dtype=float)
        normalized_values = normalize_feature(varying_values)
        self.assertTrue(np.all(np.isfinite(normalized_values)))
        self.assertGreaterEqual(np.min(normalized_values), 0.0)
        self.assertLessEqual(np.max(normalized_values), 1.0)

    def test_baseline_energy_score_is_finite_and_in_range(self):
        rms = np.array([0.1, 0.4, 0.7, 0.9], dtype=float)
        onset = np.array([0.2, 0.3, 0.5, 0.8], dtype=float)
        bass = np.array([0.0, 0.5, 0.8, 1.0], dtype=float)
        spectral = np.array([0.1, 0.2, 0.6, 0.9], dtype=float)

        energy = compute_baseline_energy_score(rms, onset, bass, spectral)

        self.assertTrue(np.all(np.isfinite(energy)))
        self.assertGreaterEqual(np.min(energy), 0.0)
        self.assertLessEqual(np.max(energy), 1.0)

    def test_bass_energy_detects_low_frequency_sine_wave(self):
        sample_rate = 44100
        duration_seconds = 1.0
        time_axis = np.linspace(0.0, duration_seconds, int(sample_rate * duration_seconds), endpoint=False)
        signal = np.sin(2 * np.pi * 60.0 * time_axis)

        bass = compute_bass_energy(signal, sample_rate, hop_length=256, fmin=20, fmax=150)

        self.assertGreater(len(bass), 0)
        self.assertTrue(np.all(np.isfinite(bass)))
        self.assertGreater(np.max(bass), 0.0)

    def test_spectral_features_run_without_nan(self):
        audio, sample_rate = load_audio("audio/test.wav")

        spectral_flux = compute_spectral_flux(audio, sample_rate, hop_length=512)
        spectral_entropy = compute_spectral_entropy(audio, sample_rate, hop_length=512)
        percussive = compute_percussiveness(audio, sample_rate, hop_length=512)
        rhythmic = compute_rhythmic_activity(audio, sample_rate, bpm=120, hop_length=512)
        density = compute_density_proxy(percussive, spectral_flux, percussive, rhythmic)
        drive = compute_drive(percussive, percussive, rhythmic)
        movement = compute_energy_movement(np.linspace(0.0, 1.0, 50))

        for feature in [spectral_flux, spectral_entropy, percussive, rhythmic, density, drive, movement]:
            self.assertTrue(np.all(np.isfinite(feature)))
            self.assertGreater(len(feature), 0)

    def test_constant_signal_is_handled_safely(self):
        constant_signal = np.zeros(4096, dtype=float)
        spectral_flux = compute_spectral_flux(constant_signal, 44100, hop_length=512)
        spectral_entropy = compute_spectral_entropy(constant_signal, 44100, hop_length=512)
        percussive = compute_percussiveness(constant_signal, 44100, hop_length=512)
        rhythmic = compute_rhythmic_activity(constant_signal, 44100, bpm=120, hop_length=512)
        movement = compute_energy_movement(np.zeros(20))

        for feature in [spectral_flux, spectral_entropy, percussive, rhythmic, movement]:
            self.assertTrue(np.all(np.isfinite(feature)))

    def test_new_dimensions_run_on_audio(self):
        audio, sample_rate = load_audio("audio/test.wav")
        rms = compute_rms(audio, hop_length=512)
        onset = compute_onset_strength(audio, sample_rate, hop_length=512)
        bass = compute_bass_energy(audio, sample_rate, hop_length=512)
        centroid = compute_spectral_centroid(audio, sample_rate, hop_length=512)
        flux = compute_spectral_flux(audio, sample_rate, hop_length=512)
        entropy = compute_spectral_entropy(audio, sample_rate, hop_length=512)
        percussive = compute_percussiveness(audio, sample_rate, hop_length=512)
        rhythmic = compute_rhythmic_activity(audio, sample_rate, bpm=120, hop_length=512)
        density = compute_density_proxy(percussive, flux, bass, rhythmic)
        drive = compute_drive(bass, percussive, rhythmic)
        movement = compute_energy_movement(np.linspace(0.0, 1.0, 100))

        self.assertGreater(len(rms), 0)
        self.assertGreater(len(onset), 0)
        self.assertGreater(len(bass), 0)
        self.assertGreater(len(centroid), 0)
        self.assertGreater(len(flux), 0)
        self.assertGreater(len(entropy), 0)
        self.assertGreater(len(percussive), 0)
        self.assertGreater(len(rhythmic), 0)
        self.assertGreater(len(density), 0)
        self.assertGreater(len(drive), 0)
        self.assertGreater(len(movement), 0)

    def test_pulse_clarity_sorts_periodic_better_than_jittered_irregular(self):
        sample_rate = 44100
        duration = 4.0
        t = np.linspace(0.0, duration, int(sample_rate * duration), endpoint=False)

        def click_train(times, width=12):
            signal = np.zeros_like(t)
            for beat in times:
                idx = int(beat * sample_rate)
                start = max(0, idx - width)
                end = min(len(signal), idx + width + 1)
                signal[start:end] = 1.0
            return signal

        regular_times = np.arange(0.25, duration, 0.25)
        jittered = np.array([0.25 + i * 0.25 + (0.02 if i % 2 == 0 else -0.02) for i in range(len(regular_times))])
        irregular_times = np.array([0.20, 0.42, 0.78, 0.95, 1.25, 1.52, 1.74, 2.01, 2.35, 2.60, 2.93, 3.19])
        noise = np.random.default_rng(0).normal(0.0, 1.0, size=t.shape[0])
        silence = np.zeros_like(t)
        sine = np.sin(2 * np.pi * 2.0 * t)
        high_sine = np.sin(2 * np.pi * 440.0 * t)

        regular_score = compute_pulse_clarity(click_train(regular_times), sample_rate, bpm=120, hop_length=256)
        jittered_score = compute_pulse_clarity(click_train(jittered), sample_rate, bpm=120, hop_length=256)
        irregular_score = compute_pulse_clarity(click_train(irregular_times), sample_rate, bpm=120, hop_length=256)
        noise_score = compute_pulse_clarity(noise, sample_rate, bpm=120, hop_length=256)
        sine_score = compute_pulse_clarity(sine, sample_rate, bpm=120, hop_length=256)
        high_sine_score = compute_pulse_clarity(high_sine, sample_rate, bpm=120, hop_length=256)
        silence_score = compute_pulse_clarity(silence, sample_rate, bpm=120, hop_length=256)

        self.assertGreater(regular_score, jittered_score)
        self.assertGreater(jittered_score, irregular_score)
        self.assertGreater(irregular_score, noise_score)
        self.assertGreater(irregular_score, sine_score)
        self.assertGreater(irregular_score, high_sine_score)
        self.assertGreaterEqual(sine_score, silence_score)
        self.assertTrue(np.isfinite(regular_score))
        self.assertLessEqual(np.max([regular_score, jittered_score, irregular_score, noise_score, sine_score, silence_score]), 1.0)

    def test_pulse_clarity_requires_periodicity_and_transient_evidence(self):
        sample_rate = 44100
        duration = 4.0
        t = np.linspace(0.0, duration, int(sample_rate * duration), endpoint=False)
        clicks = np.zeros_like(t)
        for beat in np.arange(0.25, duration, 0.25):
            index = int(beat * sample_rate)
            clicks[index:index + 24] = 1.0

        click_components = compute_pulse_clarity_components(clicks, sample_rate, bpm=120, hop_length=256)
        sine_components = compute_pulse_clarity_components(
            np.sin(2 * np.pi * 2.0 * t), sample_rate, bpm=120, hop_length=256
        )

        self.assertGreater(click_components["transient_evidence"], sine_components["transient_evidence"])
        self.assertGreater(click_components["pulse_clarity"], sine_components["pulse_clarity"])
        for components in [click_components, sine_components]:
            self.assertAlmostEqual(
                components["pulse_clarity"],
                components["periodicity_score"] * components["transient_evidence"],
            )

    def test_rhythmic_regularity_sorts_regular_grid_above_jittered_and_irregular(self):
        sample_rate = 44100
        duration = 4.0
        t = np.linspace(0.0, duration, int(sample_rate * duration), endpoint=False)

        def click_train(times, width=10):
            signal = np.zeros_like(t)
            for beat in times:
                idx = int(beat * sample_rate)
                start = max(0, idx - width)
                end = min(len(signal), idx + width + 1)
                signal[start:end] = 1.0
            return signal

        regular = np.arange(0.25, duration, 0.25)
        jittered = np.array([0.25 + i * 0.25 + (0.02 if i % 3 == 0 else -0.01) for i in range(len(regular))])
        irregular = np.array([0.20, 0.42, 0.78, 0.95, 1.25, 1.52, 1.74, 2.01, 2.35, 2.60, 2.93, 3.19])
        regular_pattern = click_train(regular)
        jittered_pattern = click_train(jittered)
        irregular_pattern = click_train(irregular)

        regular_score = compute_rhythmic_regularity(regular_pattern, sample_rate, bpm=120, hop_length=256)
        jittered_score = compute_rhythmic_regularity(jittered_pattern, sample_rate, bpm=120, hop_length=256)
        irregular_score = compute_rhythmic_regularity(irregular_pattern, sample_rate, bpm=120, hop_length=256)

        self.assertGreater(regular_score, jittered_score)
        self.assertGreater(jittered_score, irregular_score)
        self.assertTrue(np.isfinite(regular_score))
        self.assertTrue(np.isfinite(jittered_score))
        self.assertTrue(np.isfinite(irregular_score))

    def test_tempo_arousal_factor_is_monotonic_at_relevant_bpm_ranges(self):
        values = [tempo_arousal_factor(bpm) for bpm in [60, 90, 110, 128, 150, 180]]
        self.assertTrue(np.all(np.diff(values) >= 0.0))
        self.assertGreater(values[-1], values[0])
        self.assertTrue(np.all(np.isfinite(values)))

    def test_energy_v2_is_finite_and_non_negative(self):
        sample_rate = 44100
        duration = 2.0
        t = np.linspace(0.0, duration, int(sample_rate * duration), endpoint=False)
        signal = 0.6 * np.sin(2 * np.pi * 80 * t) + 0.4 * np.sin(2 * np.pi * 220 * t)
        result = energy_v2(signal, sample_rate, bpm=128, hop_length=512)

        self.assertTrue(np.all(np.isfinite(result)))
        self.assertGreater(len(result), 0)
        self.assertGreaterEqual(np.min(result), 0.0)
        self.assertLessEqual(np.max(result), 1.0)

    def test_energy_v2_handles_silence_and_constant_signals(self):
        sample_rate = 44100
        silent = np.zeros(4096, dtype=float)
        constant = np.ones(4096, dtype=float)

        for signal in [silent, constant]:
            result = energy_v2(signal, sample_rate, bpm=120, hop_length=512)
            self.assertTrue(np.all(np.isfinite(result)))
            self.assertGreater(len(result), 0)
            self.assertGreaterEqual(np.min(result), 0.0)
            self.assertLessEqual(np.max(result), 1.0)

    def test_window_summary_exports_expected_columns_and_supports_rankings(self):
        sample_rate = 8000
        hop_length = 256
        duration = 2.0
        audio = np.zeros(int(sample_rate * duration), dtype=float)
        for event_time in np.arange(0.25, duration, 0.5):
            index = int(event_time * sample_rate)
            audio[index:index + 16] = 1.0

        frame_count = len(compute_rms(audio, hop_length=hop_length))
        ramp = np.linspace(0.0, 1.0, frame_count)
        features = {
            "rms": ramp,
            "intensity": ramp,
            "bass_presence": ramp,
            "percussive_activity": ramp,
            "spectral_activity": ramp,
            "brightness": ramp,
            "density_proxy": ramp,
            "drive": ramp,
            "rhythmic_activity": ramp,
            "baseline_energy_score": ramp,
            "energy_v2": ramp,
            "local_energy_curve": ramp,
        }
        windows = compute_windowed_rhythm_audit(
            audio,
            sample_rate,
            bpm=120,
            hop_length=hop_length,
            window_seconds=1.0,
            step_seconds=1.0,
            features=features,
            energy_v2_movement=np.gradient(ramp),
        )

        self.assertEqual(len(windows), 2)
        self.assertEqual(windows[0]["end_time"], 1.0)
        self.assertGreater(windows[1]["energy_v2"], windows[0]["energy_v2"])
        lowest, highest = select_metric_extremes(windows, "energy_v2", count=1)
        decreases, increases = select_metric_changes(windows, "energy_v2", count=1)
        self.assertEqual(lowest[0]["start_time"], 0.0)
        self.assertEqual(highest[0]["start_time"], 1.0)
        self.assertEqual(len(decreases), 1)
        self.assertGreater(increases[0]["change"], 0.0)

        with TemporaryDirectory() as directory:
            csv_path = Path(directory) / "windows.csv"
            export_window_summary_csv(windows, csv_path)
            header = csv_path.read_text(encoding="utf-8").splitlines()[0]
            self.assertIn("start_time,end_time,intensity", header)
            self.assertIn("energy_v2_movement", header)

    def test_frontend_export_uses_real_window_metrics(self):
        audio = np.array([-0.5, 0.25, 0.75, -0.1], dtype=float)
        metric_values = {
            "intensity": 0.1, "bass_presence": 0.2, "percussive_activity": 0.3,
            "spectral_activity": 0.4, "brightness": 0.5, "density_proxy": 0.6,
            "drive": 0.7, "pulse_clarity": 0.8, "rhythmic_regularity": 0.9,
            "rhythmic_activity": 0.4, "baseline_energy_score": 0.35,
            "energy_v2": 0.65, "energy_v2_movement": 0.01,
            "local_energy_curve": 0.72,
        }
        windows = [{"start_time": 0.0, "end_time": 1.0, **metric_values}]
        with TemporaryDirectory() as directory:
            json_path = Path(directory) / "analysis.json"
            export_frontend_analysis(
                json_path,
                track_name="test.wav",
                audio_url="/audio/test.wav",
                audio=audio,
                sample_rate=4,
                bpm=123.0,
                windows=windows,
            )
            contents = json_path.read_text(encoding="utf-8")
            self.assertIn('"energy_v2":0.65', contents)
            self.assertIn('"duration":1.0', contents)
            self.assertIn('"waveform_peaks"', contents)
            payload = json.loads(contents)
            self.assertEqual(payload["analysis"]["waveform"]["bands_hz"], [20.0, 250.0, 4000.0, 20000.0])
            spectral_bands = payload["analysis"]["waveform"]["spectral_bands"]
            self.assertEqual(len(spectral_bands), len(audio))
            self.assertTrue(all(len(frame) == 3 for frame in spectral_bands))

    def test_local_energy_rewards_stronger_local_activity(self):
        quiet = np.full(24, 0.08)
        active = np.full(24, 0.82)
        low_curve = compute_local_energy_from_features(quiet, quiet, quiet, quiet, quiet, quiet, quiet)
        high_curve = compute_local_energy_from_features(
            np.r_[quiet, active], np.r_[quiet, active], np.r_[quiet, active],
            np.r_[quiet, active], np.r_[quiet, active], np.r_[quiet, active],
            np.r_[quiet, active],
        )
        self.assertGreater(np.mean(high_curve[24:]), np.mean(high_curve[:24]))
        self.assertTrue(np.allclose(low_curve, 0.0))

    def test_local_energy_follows_bass_and_percussion_drop_without_false_motion(self):
        stable = np.full(60, 0.5)
        bass = np.r_[np.full(30, 0.8), np.full(30, 0.1)]
        percussion = np.r_[np.full(30, 0.75), np.full(30, 0.05)]
        curve = compute_local_energy_from_features(
            stable, bass, percussion, stable, stable, stable, stable
        )
        self.assertGreater(np.mean(curve[:30]), np.mean(curve[30:]))
        constant_curve = compute_local_energy_from_features(
            stable, stable, stable, stable, stable, stable, stable
        )
        self.assertLess(np.max(np.abs(np.diff(constant_curve))), 1e-12)

    def test_new_energy_outputs_handle_silence_and_track_level_gain(self):
        sample_rate = 8000
        silence = np.zeros(sample_rate, dtype=float)
        t = np.arange(sample_rate * 2) / sample_rate
        quiet = 0.04 * np.sin(2 * np.pi * 60 * t)
        loud = 0.6 * np.sin(2 * np.pi * 60 * t)

        silent_features = build_multidimensional_features(silence, sample_rate, bpm=120, hop_length=256)
        silent_track_score = compute_track_energy_score(silence, sample_rate, bpm=120, hop_length=256)
        quiet_score = compute_track_energy_score(quiet, sample_rate, bpm=120, hop_length=256)
        loud_score = compute_track_energy_score(loud, sample_rate, bpm=120, hop_length=256)

        self.assertTrue(np.all(np.isfinite(silent_features["local_energy_curve"])))
        self.assertTrue(np.isfinite(silent_track_score))
        self.assertLessEqual(silent_track_score, quiet_score)
        self.assertGreater(loud_score, quiet_score)

    def test_track_energy_diagnostics_preserve_score_and_contributions(self):
        sample_rate = 8000
        t = np.arange(sample_rate * 2) / sample_rate
        audio = 0.3 * np.sin(2 * np.pi * 90 * t)
        diagnostics = compute_track_energy_analysis(audio, sample_rate, bpm=124, hop_length=256)
        score = compute_track_energy_score(audio, sample_rate, bpm=124, hop_length=256)

        self.assertAlmostEqual(diagnostics["track_energy_score"], score)
        self.assertAlmostEqual(sum(diagnostics["weighted_contributions"].values()), score)
        self.assertEqual(set(diagnostics["components"]), set(diagnostics["weighted_contributions"]))


if __name__ == "__main__":
    unittest.main()
