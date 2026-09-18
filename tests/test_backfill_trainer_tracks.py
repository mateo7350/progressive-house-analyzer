import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from src.track_registry import TrackRegistry  # noqa: E402
import backfill_trainer_tracks_track_registry_v1 as backfill_mod  # noqa: E402


class BackfillTrainerTracksTestCase(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp_root = Path(self._tmpdir.name)
        self.registry_path = self.tmp_root / "track_registry.json"

        # Fixture audio files that genuinely exist (never real product audio).
        self.audio_a = self.tmp_root / "track_a.mp3"
        self.audio_a.write_bytes(b"fixture")
        self.audio_b = self.tmp_root / "track_b.mp3"
        self.audio_b.write_bytes(b"fixture")

        # Fixture rekordbox-data export (real shape, fake content) - the
        # only file this script reads for metadata.
        self.rekordbox_data_dir = self.tmp_root / "rekordbox-data"
        self.rekordbox_data_dir.mkdir()
        self._write_rekordbox_export("track_a", {"title": "Track A", "artist": "Artist A", "bpm": 120.0, "key": "Am", "duration_seconds": 300.0})
        self._write_rekordbox_export("track_b", {"title": "Track B", "artist": "Artist B", "bpm": 128.0, "key": "Cm", "duration_seconds": 250.0})

        self._orig_dir = backfill_mod.REKORDBOX_DATA_DIR
        self._orig_tracks = backfill_mod.TRACKS_TO_REGISTER
        backfill_mod.REKORDBOX_DATA_DIR = self.rekordbox_data_dir
        backfill_mod.TRACKS_TO_REGISTER = {"track_a": str(self.audio_a), "track_b": str(self.audio_b)}
        self.addCleanup(self._restore_module_state)

    def _restore_module_state(self):
        backfill_mod.REKORDBOX_DATA_DIR = self._orig_dir
        backfill_mod.TRACKS_TO_REGISTER = self._orig_tracks

    def _write_rekordbox_export(self, slug: str, meta: dict) -> None:
        with open(self.rekordbox_data_dir / f"{slug}.json", "w", encoding="utf-8") as f:
            json.dump({"meta": meta, "provenance": {}}, f)

    def _fresh_registry(self) -> TrackRegistry:
        return TrackRegistry.load(self.registry_path)


class TargetedBackfillTests(BackfillTrainerTracksTestCase):
    def test_apply_registers_exactly_the_two_configured_tracks(self):
        registry = self._fresh_registry()
        for slug, audio_path in backfill_mod.TRACKS_TO_REGISTER.items():
            report, created = backfill_mod.backfill_one(registry, slug, audio_path, apply=True)
            self.assertTrue(created)
            self.assertEqual(report["action"], "CREATED")

        self.assertEqual(len(registry.list_tracks()), 2)
        track_a = registry.find_by_analysis_track_id("track_a")
        self.assertIsNotNone(track_a)
        self.assertEqual(track_a.metadata.title, "Track A")
        self.assertEqual(track_a.metadata.artist, "Artist A")
        self.assertEqual(track_a.metadata.bpm, 120.0)
        self.assertEqual(track_a.analysis.status.value, "READY")
        self.assertEqual(track_a.analysis.track_id, "track_a")
        self.assertIsNone(track_a.analysis.artifact_dir, "legacy tracks have no New Library artifact dir")
        self.assertIn("legacy", track_a.notes.lower())

    def test_registry_track_id_is_a_fresh_uuid4_not_the_slug(self):
        registry = self._fresh_registry()
        report, _ = backfill_mod.backfill_one(registry, "track_a", str(self.audio_a), apply=True)
        self.assertNotEqual(report["registryTrackId"], "track_a")
        import uuid

        parsed = uuid.UUID(report["registryTrackId"])
        self.assertEqual(parsed.version, 4)

    def test_dry_run_writes_nothing(self):
        registry = self._fresh_registry()
        report, created = backfill_mod.backfill_one(registry, "track_a", str(self.audio_a), apply=False)
        self.assertFalse(created)
        self.assertIn("WOULD_CREATE", report["action"])
        self.assertFalse(self.registry_path.exists())


# 8. duplicate backfill idempotent
class DuplicateBackfillIdempotentTests(BackfillTrainerTracksTestCase):
    def test_running_backfill_twice_does_not_duplicate(self):
        registry = self._fresh_registry()
        first_ids = {}
        for slug, audio_path in backfill_mod.TRACKS_TO_REGISTER.items():
            report, _ = backfill_mod.backfill_one(registry, slug, audio_path, apply=True)
            first_ids[slug] = report["registryTrackId"]

        registry2 = TrackRegistry.load(self.registry_path)
        for slug, audio_path in backfill_mod.TRACKS_TO_REGISTER.items():
            report, created = backfill_mod.backfill_one(registry2, slug, audio_path, apply=True)
            self.assertFalse(created)
            self.assertEqual(report["action"], "ALREADY_REGISTERED")
            self.assertEqual(report["registryTrackId"], first_ids[slug])

        self.assertEqual(len(TrackRegistry.load(self.registry_path).list_tracks()), 2)


class MissingRealDataFailsClearlyTests(BackfillTrainerTracksTestCase):
    def test_missing_rekordbox_export_raises_not_invented(self):
        registry = self._fresh_registry()
        with self.assertRaises(FileNotFoundError):
            backfill_mod.backfill_one(registry, "nonexistent_slug", "C:/nowhere.mp3", apply=True)
        self.assertEqual(len(registry.list_tracks()), 0)


if __name__ == "__main__":
    unittest.main()
