import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.track_registry import (
    AnalysisStatus,
    GroundTruthStatus,
    RegistryConflictError,
    RegistryCorruptionError,
    RegistryValidationError,
    RekordboxImportedStatus,
    SCHEMA_VERSION,
    TrackRegistry,
)


def _valid_raw_entry(registry_track_id: str) -> dict:
    """A minimal, fully valid entry dict, for hand-crafted raw-JSON tests
    (malformed/invalid-schema cases) that must not go through register_track."""
    return {
        "registry_track_id": registry_track_id,
        "entry_schema_version": 1,
        "source": {
            "source_platform": "manual",
            "ingest_method": "manual_add",
            "source_url": None,
            "original_audio_path": "C:/tracks/a.wav",
        },
        "content": {"audio_signature": None},
        "path": {
            "current_audio_path": "C:/tracks/a.wav",
            "status": "UNVERIFIED",
            "last_verified_at": None,
            "file_signature": None,
        },
        "metadata": {"title": None, "artist": None, "duration_seconds": None, "bpm": None, "key": None},
        "analysis": {
            "status": "NOT_ANALYZED",
            "track_id": None,
            "pipeline_version": None,
            "artifact_dir": None,
            "analyzed_at": None,
        },
        "ground_truth": {"status": "NONE", "path": None, "boundary_count": None, "last_verified_at": None},
        "rekordbox": {
            "imported_status": "UNKNOWN",
            "content_id": None,
            "folder_path_at_verification": None,
            "anlz_available": None,
            "waveform_usable": None,
            "last_verified_at": None,
        },
        "timestamps": {"registered_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00"},
        "notes": None,
    }


class TrackRegistryTestCase(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.registry_path = Path(self._tmpdir.name) / "track_registry.json"

    def _fresh_registry(self) -> TrackRegistry:
        return TrackRegistry.load(self.registry_path)

    def _register_sample(self, registry: TrackRegistry, *, audio_path="C:/DJ Library/a.wav", source_url=None):
        return registry.register_track(
            source_platform="manual" if source_url is None else "bandcamp",
            ingest_method="manual_add" if source_url is None else "bandcamp_import",
            current_audio_path=audio_path,
            source_url=source_url,
        )


class EmptyRegistryTests(TrackRegistryTestCase):
    def test_load_nonexistent_file_returns_empty_registry_without_writing(self):
        registry = self._fresh_registry()
        self.assertEqual(registry.schema_version, SCHEMA_VERSION)
        self.assertEqual(registry.list_tracks(), [])
        self.assertFalse(self.registry_path.exists(), "load() must not write to disk")

    def test_save_then_reload_round_trips_empty_registry(self):
        registry = self._fresh_registry()
        registry.save()
        self.assertTrue(self.registry_path.exists())
        reloaded = TrackRegistry.load(self.registry_path)
        self.assertEqual(reloaded.list_tracks(), [])


class RegisterTrackIdentityTests(TrackRegistryTestCase):
    def test_register_track_generates_uuid4(self):
        import uuid

        registry = self._fresh_registry()
        entry = self._register_sample(registry)
        # str(uuid.uuid4()) round-trips through UUID() only for valid v4 UUIDs.
        parsed = uuid.UUID(entry.registry_track_id)
        self.assertEqual(parsed.version, 4)

    def test_id_independent_from_audio_path(self):
        registry = self._fresh_registry()
        entry_a = registry.register_track(
            source_platform="manual", ingest_method="manual_add", current_audio_path="C:/one/path/track.wav"
        )
        entry_b = registry.register_track(
            source_platform="manual", ingest_method="manual_add", current_audio_path="C:/one/path/track.wav"
        )
        # Same path registered twice (no dedup in R1, per instruction) still
        # gets two independently generated ids - the id never derives from path.
        self.assertNotEqual(entry_a.registry_track_id, entry_b.registry_track_id)

        # Simulate a rename/move: the entry's own id must not change when its
        # path field is updated in place.
        original_id = entry_a.registry_track_id
        registry._entries[original_id].path.current_audio_path = "D:/moved/elsewhere/track.wav"
        registry.save()
        reloaded = TrackRegistry.load(self.registry_path)
        self.assertIn(original_id, [t.registry_track_id for t in reloaded.list_tracks()])

    def test_id_independent_from_source_url(self):
        registry = self._fresh_registry()
        entry_a = registry.register_track(
            source_platform="bandcamp",
            ingest_method="bandcamp_import",
            current_audio_path="C:/a.wav",
            source_url="https://x.bandcamp.com/track/one",
        )
        entry_b = registry.register_track(
            source_platform="bandcamp",
            ingest_method="bandcamp_import",
            current_audio_path="C:/b.wav",
            source_url="https://x.bandcamp.com/track/one",  # same URL, different entry
        )
        self.assertNotEqual(entry_a.registry_track_id, entry_b.registry_track_id)
        self.assertEqual(entry_a.source.source_url, entry_b.source.source_url)

    def test_register_track_never_reuses_an_existing_registry_track_id(self):
        registry = self._fresh_registry()
        entry = self._register_sample(registry)
        with mock.patch("uuid.uuid4", side_effect=[uuid_obj(entry.registry_track_id), uuid_obj("11111111-1111-4111-8111-111111111111")]):
            new_entry = registry.register_track(
                source_platform="manual", ingest_method="manual_add", current_audio_path="C:/other.wav"
            )
        self.assertNotEqual(new_entry.registry_track_id, entry.registry_track_id)


def uuid_obj(text):
    import uuid

    return uuid.UUID(text)


class ReadOperationTests(TrackRegistryTestCase):
    def test_get_track(self):
        registry = self._fresh_registry()
        entry = self._register_sample(registry)
        self.assertEqual(registry.get_track(entry.registry_track_id).registry_track_id, entry.registry_track_id)
        self.assertIsNone(registry.get_track("does-not-exist"))

    def test_list_tracks_filters(self):
        registry = self._fresh_registry()
        a = self._register_sample(registry, audio_path="C:/a.wav")
        b = self._register_sample(registry, audio_path="C:/b.wav", source_url="https://x.bandcamp.com/track/b")
        registry.update_analysis_state(a.registry_track_id, status="READY")

        ready = registry.list_tracks(analysis_status="READY")
        self.assertEqual([e.registry_track_id for e in ready], [a.registry_track_id])

        bandcamp = registry.list_tracks(source_platform="bandcamp")
        self.assertEqual([e.registry_track_id for e in bandcamp], [b.registry_track_id])

    def test_find_by_analysis_track_id(self):
        registry = self._fresh_registry()
        entry = self._register_sample(registry)
        self.assertIsNone(registry.find_by_analysis_track_id("754bff2c192b1136"))

        registry.update_analysis_state(entry.registry_track_id, status="READY", track_id="754bff2c192b1136")
        found = registry.find_by_analysis_track_id("754bff2c192b1136")
        self.assertIsNotNone(found)
        self.assertEqual(found.registry_track_id, entry.registry_track_id)


class DuplicateAnalysisTrackIdPolicyTests(TrackRegistryTestCase):
    def test_duplicate_analysis_track_id_is_not_enforced_in_r1(self):
        """Per docs/TRACK_REGISTRY_V1_DESIGN.md section 4.2/16: real duplicate
        detection (content hashing, sourceUrl-based merge-on-register) is an
        explicit non-goal in V1/R1. Two registry entries ending up pointing at
        the same analysis.trackId must not raise - it is a known, accepted
        limitation, not a validation error."""
        registry = self._fresh_registry()
        a = self._register_sample(registry, audio_path="C:/a.wav")
        b = self._register_sample(registry, audio_path="C:/b.wav")

        registry.update_analysis_state(a.registry_track_id, status="READY", track_id="754bff2c192b1136")
        registry.update_analysis_state(b.registry_track_id, status="READY", track_id="754bff2c192b1136")

        found = registry.find_by_analysis_track_id("754bff2c192b1136")
        self.assertIn(found.registry_track_id, {a.registry_track_id, b.registry_track_id})


class UpdateOperationTests(TrackRegistryTestCase):
    def test_update_analysis_state(self):
        registry = self._fresh_registry()
        entry = self._register_sample(registry)
        self.assertEqual(entry.analysis.status, AnalysisStatus.NOT_ANALYZED)

        updated = registry.update_analysis_state(
            entry.registry_track_id,
            status="READY",
            analyzed_at="2026-09-17T00:00:00+00:00",
            track_id="754bff2c192b1136",
            artifact_dir="data/new_library_analysis/754bff2c192b1136",
        )
        self.assertEqual(updated.analysis.status, AnalysisStatus.READY)
        self.assertEqual(updated.analysis.track_id, "754bff2c192b1136")
        self.assertNotEqual(updated.timestamps.updated_at, updated.timestamps.registered_at)

        reloaded = TrackRegistry.load(self.registry_path)
        self.assertEqual(reloaded.get_track(entry.registry_track_id).analysis.status, AnalysisStatus.READY)

    def test_update_analysis_state_unknown_id_raises(self):
        registry = self._fresh_registry()
        with self.assertRaises(RegistryConflictError):
            registry.update_analysis_state("nonexistent-id", status="READY")

    def test_update_rekordbox_identity_only_touches_registry_fields(self):
        registry = self._fresh_registry()
        entry = self._register_sample(registry)
        self.assertEqual(entry.rekordbox.imported_status, RekordboxImportedStatus.UNKNOWN)

        updated = registry.update_rekordbox_identity(
            entry.registry_track_id,
            imported_status="IMPORTED",
            content_id="12345",
            anlz_available=True,
            waveform_usable=True,
        )
        self.assertEqual(updated.rekordbox.imported_status, RekordboxImportedStatus.IMPORTED)
        self.assertEqual(updated.rekordbox.content_id, "12345")
        self.assertTrue(updated.rekordbox.anlz_available)
        self.assertIsNotNone(updated.rekordbox.last_verified_at)


class GroundTruthStatusTests(TrackRegistryTestCase):
    def test_ground_truth_none_when_no_file(self):
        registry = self._fresh_registry()
        entry = self._register_sample(registry)
        updated = registry.refresh_ground_truth_status(
            entry.registry_track_id, ground_truth_path=str(Path(self._tmpdir.name) / "missing_gt.json")
        )
        self.assertEqual(updated.ground_truth.status, GroundTruthStatus.NONE)
        self.assertIsNone(updated.ground_truth.boundary_count)

    def test_ground_truth_present_reads_boundary_count_read_only(self):
        registry = self._fresh_registry()
        entry = self._register_sample(registry)

        gt_path = Path(self._tmpdir.name) / "section_ground_truth.json"
        gt_content = {"trackId": "x", "version": 1, "boundaries": [{"id": "1"}, {"id": "2"}, {"id": "3"}]}
        gt_path.write_text(json.dumps(gt_content), encoding="utf-8")
        original_bytes = gt_path.read_bytes()

        updated = registry.refresh_ground_truth_status(entry.registry_track_id, ground_truth_path=str(gt_path))

        self.assertEqual(updated.ground_truth.status, GroundTruthStatus.PRESENT)
        self.assertEqual(updated.ground_truth.boundary_count, 3)
        self.assertEqual(gt_path.read_bytes(), original_bytes, "refresh_ground_truth_status must never write the GT file")

    def test_ground_truth_explicit_override_skips_disk_read(self):
        registry = self._fresh_registry()
        entry = self._register_sample(registry)
        updated = registry.refresh_ground_truth_status(entry.registry_track_id, exists=True, boundary_count=7)
        self.assertEqual(updated.ground_truth.status, GroundTruthStatus.PRESENT)
        self.assertEqual(updated.ground_truth.boundary_count, 7)


class Game4EligibilityTests(TrackRegistryTestCase):
    def test_eligibility_is_derived_never_persisted(self):
        registry = self._fresh_registry()
        entry = self._register_sample(registry)

        self.assertEqual(registry.get_game4_eligible_tracks(), [])

        registry.update_analysis_state(entry.registry_track_id, status="READY")
        self.assertEqual(registry.get_game4_eligible_tracks(), [])  # not imported yet

        registry.update_rekordbox_identity(entry.registry_track_id, imported_status="IMPORTED", anlz_available=True)
        self.assertEqual(registry.get_game4_eligible_tracks(), [], "waveform_usable is still unset (not True)")

        registry.update_rekordbox_identity(entry.registry_track_id, waveform_usable=True)
        eligible = registry.get_game4_eligible_tracks()
        self.assertEqual([e.registry_track_id for e in eligible], [entry.registry_track_id])

        # Confirm eligibility is not a stored field on the entry itself.
        raw = json.loads(self.registry_path.read_text(encoding="utf-8"))
        entry_dict = raw["tracks"][entry.registry_track_id]
        self.assertNotIn("game4_eligible", entry_dict)
        self.assertNotIn("eligibility", entry_dict)

        registry.update_rekordbox_identity(entry.registry_track_id, anlz_available=False)
        self.assertEqual(registry.get_game4_eligible_tracks(), [])


class AtomicWriteTests(TrackRegistryTestCase):
    def test_atomic_write_survives_simulated_failure(self):
        registry = self._fresh_registry()
        entry = self._register_sample(registry)
        good_bytes = self.registry_path.read_bytes()

        with mock.patch("os.fsync", side_effect=OSError("simulated disk failure")):
            with self.assertRaises(OSError):
                registry.register_track(
                    source_platform="manual", ingest_method="manual_add", current_audio_path="C:/should-not-persist.wav"
                )

        # The real file on disk must be untouched by the failed write attempt.
        self.assertEqual(self.registry_path.read_bytes(), good_bytes)

        # No leftover .tmp files in the directory.
        leftovers = [p for p in self.registry_path.parent.iterdir() if p.suffix == ".tmp"]
        self.assertEqual(leftovers, [])

        reloaded = TrackRegistry.load(self.registry_path)
        self.assertEqual([e.registry_track_id for e in reloaded.list_tracks()], [entry.registry_track_id])

    def test_write_creates_bak_of_previous_version(self):
        registry = self._fresh_registry()
        self._register_sample(registry, audio_path="C:/a.wav")
        first_bytes = self.registry_path.read_bytes()

        self._register_sample(registry, audio_path="C:/b.wav")

        bak_path = self.registry_path.with_name(self.registry_path.name + ".bak")
        self.assertTrue(bak_path.exists())
        self.assertEqual(bak_path.read_bytes(), first_bytes)


class ValidationTests(TrackRegistryTestCase):
    def test_malformed_json_rejected(self):
        self.registry_path.write_text("{ this is not valid json", encoding="utf-8")
        with self.assertRaises(RegistryCorruptionError):
            TrackRegistry.load(self.registry_path)

    def test_invalid_schema_version_rejected(self):
        self.registry_path.write_text(json.dumps({"schemaVersion": 99, "tracks": {}}), encoding="utf-8")
        with self.assertRaises(RegistryValidationError):
            TrackRegistry.load(self.registry_path)

    def test_registry_key_id_mismatch_rejected(self):
        entry = _valid_raw_entry("11111111-1111-4111-8111-111111111111")
        doc = {"schemaVersion": SCHEMA_VERSION, "tracks": {"22222222-2222-4222-8222-222222222222": entry}}
        self.registry_path.write_text(json.dumps(doc), encoding="utf-8")
        with self.assertRaises(RegistryValidationError):
            TrackRegistry.load(self.registry_path)

    def test_missing_required_field_rejected(self):
        entry = _valid_raw_entry("11111111-1111-4111-8111-111111111111")
        del entry["rekordbox"]
        doc = {"schemaVersion": SCHEMA_VERSION, "tracks": {"11111111-1111-4111-8111-111111111111": entry}}
        self.registry_path.write_text(json.dumps(doc), encoding="utf-8")
        with self.assertRaises(RegistryValidationError):
            TrackRegistry.load(self.registry_path)

    def test_invalid_enum_value_rejected(self):
        entry = _valid_raw_entry("11111111-1111-4111-8111-111111111111")
        entry["analysis"]["status"] = "SUPER_READY"
        doc = {"schemaVersion": SCHEMA_VERSION, "tracks": {"11111111-1111-4111-8111-111111111111": entry}}
        self.registry_path.write_text(json.dumps(doc), encoding="utf-8")
        with self.assertRaises(RegistryValidationError):
            TrackRegistry.load(self.registry_path)

    def test_valid_minimal_document_loads(self):
        entry = _valid_raw_entry("11111111-1111-4111-8111-111111111111")
        doc = {"schemaVersion": SCHEMA_VERSION, "tracks": {"11111111-1111-4111-8111-111111111111": entry}}
        self.registry_path.write_text(json.dumps(doc), encoding="utf-8")
        registry = TrackRegistry.load(self.registry_path)
        self.assertEqual(len(registry.list_tracks()), 1)


if __name__ == "__main__":
    unittest.main()
