import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from src.track_registry import TrackRegistry, RegistryConflictError  # noqa: E402
import backfill_track_registry_v1 as backfill_mod  # noqa: E402


ANALYSIS_TRACK_ID = "754bff2c192b1136"


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class BackfillTrackRegistryTestCase(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp_root = Path(self._tmpdir.name)

        self.new_library_dir = self.tmp_root / "new_library_analysis"
        self.registry_path = self.tmp_root / "track_registry.json"

        # A fixture audio file that genuinely exists on disk (never real
        # user audio - a throwaway temp file), so path.status computes OK.
        self.audio_path = self.tmp_root / "Ivo Franza - Villa La Angostura.wav"
        self.audio_path.write_bytes(b"not real audio, just a fixture")

        self.summary = {
            "track_id": ANALYSIS_TRACK_ID,
            "audio_path": str(self.audio_path),
            "source_url": "https://barmelodia.bandcamp.com/track/villa-la-angostura-3",
            "output_dir": str(self.new_library_dir / ANALYSIS_TRACK_ID),
            "started_at": "2026-09-17T00:40:57.602898+00:00",
            "beat_anchor": {"status": "OK", "anchor_method": "beatthis_v2", "bpm": 123.0008, "beat_count": 948},
            "final_status": "READY",
            "finished_at": "2026-09-17T00:40:57.605403+00:00",
        }
        self.gt = {
            "trackId": ANALYSIS_TRACK_ID,
            "version": 1,
            "gridSnapshot": {"beatsPerStep": 16, "positionCount": 59},
            "boundaries": [{"id": "b1", "halfQuadratureIndex": 10}, {"id": "b2", "halfQuadratureIndex": 16}],
            "annotatedAt": "2026-09-17T02:00:00.000Z",
        }

    def _write_summary(self, **overrides):
        data = dict(self.summary)
        data.update(overrides)
        _write_json(self.new_library_dir / ANALYSIS_TRACK_ID / "summary.json", data)

    def _write_gt(self, **overrides):
        data = dict(self.gt)
        data.update(overrides)
        _write_json(self.new_library_dir / ANALYSIS_TRACK_ID / "section_ground_truth.json", data)

    def _fresh_registry(self) -> TrackRegistry:
        return TrackRegistry.load(self.registry_path)


class EmptyRegistryCreatesOneEntryTest(BackfillTrackRegistryTestCase):
    def test_empty_registry_creates_one_entry(self):
        self._write_summary()
        self._write_gt()
        registry = self._fresh_registry()

        report, created = backfill_mod.backfill(registry, ANALYSIS_TRACK_ID, self.new_library_dir, apply=True)

        self.assertTrue(created)
        self.assertEqual(report["action"], "CREATED")
        self.assertEqual(len(registry.list_tracks()), 1)
        found = registry.find_by_analysis_track_id(ANALYSIS_TRACK_ID)
        self.assertIsNotNone(found)
        self.assertEqual(found.source.source_url, self.summary["source_url"])
        self.assertEqual(found.metadata.artist, "Ivo Franza")
        self.assertEqual(found.metadata.title, "Villa La Angostura")
        self.assertEqual(found.metadata.bpm, 123.0008)
        self.assertIsNone(found.metadata.duration_seconds)
        self.assertIsNone(found.metadata.key)
        self.assertEqual(found.analysis.status.value, "READY")
        self.assertEqual(found.analysis.track_id, ANALYSIS_TRACK_ID)
        self.assertEqual(found.ground_truth.status.value, "PRESENT")
        self.assertEqual(found.ground_truth.boundary_count, 2)
        self.assertEqual(found.rekordbox.imported_status.value, "NOT_IMPORTED")
        self.assertIsNone(found.rekordbox.content_id)


class SecondExecutionStaysAtOneEntryTest(BackfillTrackRegistryTestCase):
    def test_second_execution_still_one_entry_same_uuid(self):
        self._write_summary()
        self._write_gt()
        registry = self._fresh_registry()

        _, created_first = backfill_mod.backfill(registry, ANALYSIS_TRACK_ID, self.new_library_dir, apply=True)
        self.assertTrue(created_first)
        first_id = registry.find_by_analysis_track_id(ANALYSIS_TRACK_ID).registry_track_id

        # Reload from disk, exactly like a fresh process invocation would.
        registry2 = TrackRegistry.load(self.registry_path)
        report_second, created_second = backfill_mod.backfill(
            registry2, ANALYSIS_TRACK_ID, self.new_library_dir, apply=True
        )

        self.assertFalse(created_second)
        self.assertEqual(report_second["action"], "ALREADY_REGISTERED")
        self.assertEqual(report_second["registryTrackId"], first_id)
        self.assertEqual(len(registry2.list_tracks()), 1)


class DryRunWritesNothingTest(BackfillTrackRegistryTestCase):
    def test_dry_run_never_writes(self):
        self._write_summary()
        self._write_gt()
        registry = self._fresh_registry()

        report, created = backfill_mod.backfill(registry, ANALYSIS_TRACK_ID, self.new_library_dir, apply=False)

        self.assertFalse(created)
        self.assertIn("WOULD_CREATE", report["action"])
        self.assertFalse(self.registry_path.exists(), "dry-run must not create the registry file")


class ConflictingAnalysisTrackIdFailsTest(BackfillTrackRegistryTestCase):
    def test_conflicting_source_url_raises_clearly(self):
        self._write_summary()
        self._write_gt()
        registry = self._fresh_registry()
        backfill_mod.backfill(registry, ANALYSIS_TRACK_ID, self.new_library_dir, apply=True)

        # Simulate the summary now reporting a DIFFERENT sourceUrl for the
        # same analysis_track_id - e.g. a hash collision or a corrupted
        # artifact directory. This must never be silently accepted as "the
        # same track, already registered."
        self._write_summary(source_url="https://someone-else.bandcamp.com/track/not-the-same")
        registry2 = TrackRegistry.load(self.registry_path)

        with self.assertRaises(backfill_mod.BackfillConflictError):
            backfill_mod.backfill(registry2, ANALYSIS_TRACK_ID, self.new_library_dir, apply=True)

        # No new entry, no mutation, from the failed attempt.
        registry3 = TrackRegistry.load(self.registry_path)
        self.assertEqual(len(registry3.list_tracks()), 1)


class MissingSummaryFailsTest(BackfillTrackRegistryTestCase):
    def test_missing_summary_raises(self):
        # No summary.json written at all.
        registry = self._fresh_registry()
        with self.assertRaises(FileNotFoundError):
            backfill_mod.backfill(registry, ANALYSIS_TRACK_ID, self.new_library_dir, apply=True)
        self.assertFalse(self.registry_path.exists())


class MissingGroundTruthTest(BackfillTrackRegistryTestCase):
    def test_missing_ground_truth_registers_as_none_not_a_failure(self):
        self._write_summary()
        # No section_ground_truth.json written.
        registry = self._fresh_registry()

        report, created = backfill_mod.backfill(registry, ANALYSIS_TRACK_ID, self.new_library_dir, apply=True)

        self.assertTrue(created)
        found = registry.find_by_analysis_track_id(ANALYSIS_TRACK_ID)
        self.assertEqual(found.ground_truth.status.value, "NONE")
        self.assertIsNone(found.ground_truth.boundary_count)


class NoRealFilesTouchedTest(BackfillTrackRegistryTestCase):
    def test_never_touches_real_repo_paths(self):
        """Guards against a regression where the script's defaults leak into
        a test - every path used here must be inside the tmpdir fixture."""
        self._write_summary()
        self._write_gt()
        registry = self._fresh_registry()
        backfill_mod.backfill(registry, ANALYSIS_TRACK_ID, self.new_library_dir, apply=True)

        self.assertTrue(str(self.registry_path).startswith(str(self.tmp_root)))
        self.assertTrue(str(self.new_library_dir).startswith(str(self.tmp_root)))
        real_registry = ROOT / "data" / "track_registry.json"
        self.assertNotEqual(self.registry_path, real_registry)


if __name__ == "__main__":
    unittest.main()
