from __future__ import annotations

import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "research_archive"))
import run_rhythmic_energy_batch_v1 as runner  # noqa: E402
from src.rhythmic_energy_v1 import CacheStore, apply_library_ratings, deduplicate_paths, rating_for_percentile, sha256_file  # noqa: E402


class RhythmicEnergyBatchV1Tests(unittest.TestCase):
    def test_sha_deduplication_uses_audio_content_not_filename(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            first, duplicate, other = root / "a.wav", root / "renamed.mp3", root / "b.wav"
            first.write_bytes(b"same audio bytes")
            duplicate.write_bytes(b"same audio bytes")
            other.write_bytes(b"other audio bytes")
            unique, duplicates, failures = deduplicate_paths([first, duplicate, other])
        self.assertEqual(len(unique), 2)
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(duplicates[0]["status"], "DUPLICATE_AUDIO_EXCLUDED")
        self.assertFalse(failures)

    def test_tie_aware_percentile_and_rating_boundaries(self) -> None:
        records = [{"audio_sha256": key, "rhythmic_energy_raw": value}
                   for key, value in (("a", 1.0), ("b", 2.0), ("c", 2.0), ("d", 3.0))]
        ranked = apply_library_ratings(records)
        self.assertEqual([row["percentile"] for row in ranked], [0.0, 50.0, 50.0, 100.0])
        self.assertEqual(rating_for_percentile(0.0, 25)[:2], (1, 51))
        self.assertEqual(rating_for_percentile(20.0, 25)[:2], (2, 102))
        self.assertEqual(rating_for_percentile(40.0, 25)[:2], (3, 153))
        self.assertEqual(rating_for_percentile(60.0, 25)[:2], (4, 204))
        self.assertEqual(rating_for_percentile(80.0, 25)[:2], (5, 255))

    def test_under_25_uses_neutral_fallback(self) -> None:
        ranked = apply_library_ratings([{"audio_sha256": str(index), "rhythmic_energy_raw": float(index)} for index in range(5)])
        self.assertTrue(all(row["rating_stars"] == 3 and row["rekordbox_rating_value"] == 153 and
                            row["rating_status"] == "NEUTRAL_INSUFFICIENT_LIBRARY" for row in ranked))

    def test_failure_exclusion_is_achieved_by_ranking_successes_only(self) -> None:
        successes = [{"audio_sha256": "ok1", "rhythmic_energy_raw": 1.0}, {"audio_sha256": "ok2", "rhythmic_energy_raw": 4.0}]
        ranked = apply_library_ratings(successes)
        self.assertEqual(len(ranked), 2)
        self.assertEqual([row["audio_sha256"] for row in ranked], ["ok1", "ok2"])

    def test_cache_reuse_requires_matching_sha_and_signature(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            cache = CacheStore(Path(raw), "signature")
            artifact = {"analysis_status": "SUCCESS", "audio_sha256": "a" * 64, "pipeline_signature": "signature",
                        "quadratures": [{"quadrature": 1}], "rhythmic_energy_raw": 2.5}
            cache.save(artifact)
            self.assertEqual(cache.load("a" * 64)["rhythmic_energy_raw"], 2.5)
            self.assertIsNone(cache.load("b" * 64))
            self.assertIsNone(CacheStore(Path(raw), "different").load("a" * 64))

    def test_incomplete_or_temporary_artifact_is_never_a_cache_hit(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            cache = CacheStore(Path(raw), "signature")
            digest = "c" * 64
            path = cache.path_for(digest)
            path.parent.mkdir(parents=True)
            # Interrupted writes leave a .tmp file; no final JSON exists.
            path.with_suffix(".tmp").write_text('{"analysis_status":"SUCCESS"}', encoding="utf-8")
            self.assertIsNone(cache.load(digest))
            # A malformed/incomplete final artifact is also rejected.
            path.write_text(json.dumps({"analysis_status": "SUCCESS", "audio_sha256": digest,
                                        "pipeline_signature": "signature", "rhythmic_energy_raw": 2.0}), encoding="utf-8")
            self.assertIsNone(cache.load(digest))

    def test_historical_fixtures_keep_frozen_raw_values(self) -> None:
        expected = {"rezident": 2.461956522, "lane8": 2.75, "mos": 3.223379630,
                    "yashar": 4.001116071, "dixieland": 3.854910714}
        for track_id, reference in expected.items():
            payload = json.loads((ROOT / "output" / "rhythm_loaded_poc_v2" / track_id / "evidence.json").read_text(encoding="utf-8"))
            raw = math.fsum(float(row["rhythm_activity"]) for row in payload["quadratures"]) / len(payload["quadratures"])
            self.assertAlmostEqual(raw, reference, places=8, msg=track_id)

    def test_runner_smoke_writes_artifacts_and_reuses_cache(self) -> None:
        """Small execution-path smoke: discovery -> SHA -> cache -> rankings."""
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            input_dir, output_dir = root / "audio", root / "output"
            input_dir.mkdir()
            (input_dir / "one.wav").write_bytes(b"first fixture")
            (input_dir / "duplicate.mp3").write_bytes(b"first fixture")
            (input_dir / "two.wav").write_bytes(b"second fixture")

            calls = []
            def fake_analyze(path, signature):
                calls.append(Path(path).name)
                digest = sha256_file(path)
                value = 1.0 if Path(path).name == "one.wav" else 3.0
                return {"analysis_status": "SUCCESS", "audio_sha256": digest, "pipeline_signature": signature,
                        "quadratures": [{"quadrature": 1, "rhythm_activity": value}],
                        "complete_quadrature_count": 1, "rhythmic_energy_raw": value}

            with mock.patch.object(runner, "pipeline_signature", return_value="smoke-signature"), \
                 mock.patch.object(runner, "analyze_audio", side_effect=fake_analyze), \
                 mock.patch.object(sys, "argv", ["runner", str(input_dir), "--output-root", str(output_dir), "--run-id", "one"]):
                runner.main()
            # Canonical duplicate selection is deterministic path order; it
            # need not prefer a filename or extension.
            self.assertEqual(sorted(calls), ["duplicate.mp3", "two.wav"])
            first = output_dir / "one"
            self.assertTrue((first / "summary.json").is_file())
            self.assertEqual(len((first / "ranked_tracks.csv").read_text(encoding="utf-8").splitlines()), 3)
            self.assertIn("DUPLICATE_AUDIO_EXCLUDED", (first / "duplicates.csv").read_text(encoding="utf-8"))

            with mock.patch.object(runner, "pipeline_signature", return_value="smoke-signature"), \
                 mock.patch.object(runner, "analyze_audio", side_effect=AssertionError("cache should be reused")), \
                 mock.patch.object(sys, "argv", ["runner", str(input_dir), "--output-root", str(output_dir), "--run-id", "two"]):
                runner.main()
            second = json.loads((output_dir / "two" / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual((second["cache_hits"], second["cache_misses"]), (2, 0))


if __name__ == "__main__":
    unittest.main()
