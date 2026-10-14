import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.track_registry import storage
from src.track_registry import (
    AnalysisStatus,
    GroundTruthStatus,
    RegistryConflictError,
    RegistryCorruptionError,
    RegistryDuplicateTrackError,
    RegistryLockTimeoutError,
    RegistryValidationError,
    RekordboxImportedStatus,
    SCHEMA_VERSION,
    TrackRegistry,
    strip_artist_prefix,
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


class StripArtistPrefixTests(unittest.TestCase):
    """Pure function, no registry involved - the Python-side twin of
    frontend/devserver/downloadFinalize.ts's stripArtistPrefix (same cases covered there)."""

    def test_strips_one_leading_artist_prefix(self):
        self.assertEqual(strip_artist_prefix("Agustin Buttini - Joggen", "Agustin Buttini"), "Joggen")

    def test_title_with_no_artist_prefix_is_unchanged(self):
        self.assertEqual(strip_artist_prefix("Joggen", "Agustin Buttini"), "Joggen")

    def test_a_dash_elsewhere_in_the_title_is_never_touched(self):
        self.assertEqual(strip_artist_prefix("Joggen - Dub Mix", "Agustin Buttini"), "Joggen - Dub Mix")

    def test_case_insensitive_match(self):
        self.assertEqual(strip_artist_prefix("agustin buttini - Joggen", "Agustin Buttini"), "Joggen")

    def test_empty_artist_or_title_is_unchanged(self):
        self.assertEqual(strip_artist_prefix("Agustin Buttini - Joggen", ""), "Agustin Buttini - Joggen")
        self.assertEqual(strip_artist_prefix("", "Agustin Buttini"), "")
        self.assertIsNone(strip_artist_prefix(None, "Agustin Buttini"))

    def test_only_one_prefix_is_stripped_even_if_doubled(self):
        self.assertEqual(strip_artist_prefix("Agustin Buttini - Agustin Buttini - Joggen", "Agustin Buttini"), "Agustin Buttini - Joggen")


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
            source_platform="manual", ingest_method="manual_add", current_audio_path="C:/one/path/other.wav"
        )
        # Ids are freshly generated uuid4s - the id never derives from the path.
        self.assertNotEqual(entry_a.registry_track_id, entry_b.registry_track_id)

        # Simulate a rename/move: the entry's own id must not change when its
        # path field is updated in place.
        original_id = entry_a.registry_track_id
        registry._entries[original_id].path.current_audio_path = "D:/moved/elsewhere/track.wav"
        registry.save()
        reloaded = TrackRegistry.load(self.registry_path)
        self.assertIn(original_id, [t.registry_track_id for t in reloaded.list_tracks()])

    def test_same_audio_file_cannot_be_registered_twice_whatever_the_slashes_or_case(self):
        registry = self._fresh_registry()
        first = registry.register_track(
            source_platform="manual", ingest_method="manual_add", current_audio_path="C:/Music/Tanda/Track A.wav"
        )
        for spelling in ("C:/Music/Tanda/Track A.wav", "C:\\Music\\Tanda\\Track A.wav", "c:\\MUSIC/tanda\\track a.WAV"):
            with self.assertRaises(RegistryDuplicateTrackError) as cm:
                registry.register_track(source_platform="rekordbox_existing", ingest_method="rekordbox_scan",
                                        current_audio_path=spelling)
            self.assertEqual(cm.exception.existing.registry_track_id, first.registry_track_id)
        self.assertEqual(len(TrackRegistry.load(self.registry_path).list_tracks()), 1)
        self.assertEqual(registry.find_by_audio_path("C:\\MUSIC\\Tanda\\track a.wav").registry_track_id, first.registry_track_id)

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

    def test_set_metadata_title_touches_only_the_title(self):
        """2026-10-07 (Joggen fix): the one-off corrector used by fix_joggen_title_v1.py."""
        registry = self._fresh_registry()
        entry = registry.register_track(source_platform="bandcamp", ingest_method="bandcamp_import",
                                         current_audio_path="C:/DJ Library/a.wav", source_url="u")
        registry.set_notes(entry.registry_track_id, "pre-existing, must survive")
        updated = registry.set_metadata_title(entry.registry_track_id, "Joggen")
        self.assertEqual(updated.metadata.title, "Joggen")
        self.assertEqual(updated.notes, "pre-existing, must survive")
        reloaded = TrackRegistry.load(self.registry_path)
        self.assertEqual(reloaded.get_track(entry.registry_track_id).metadata.title, "Joggen")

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


class ConcurrentWriterTests(TrackRegistryTestCase):
    """The registry write lock + re-read-before-write: no writer can erase another writer's change."""

    def test_a_stale_in_memory_registry_never_erases_a_newer_change(self):
        first = self._fresh_registry()
        entry = self._register_sample(first)
        stale = TrackRegistry.load(self.registry_path)   # loaded BEFORE the other writer's change
        other = TrackRegistry.load(self.registry_path)
        newer = other.register_track(source_platform="manual", ingest_method="manual_add", current_audio_path="C:/new.wav")
        stale.set_notes(entry.registry_track_id, "written by the stale object")
        on_disk = TrackRegistry.load(self.registry_path)
        self.assertIsNotNone(on_disk.get_track(newer.registry_track_id))  # not erased by the stale writer
        self.assertEqual(on_disk.get_track(entry.registry_track_id).notes, "written by the stale object")

    def test_parallel_processes_never_lose_an_entry(self):
        import subprocess
        import sys
        root = str(Path(__file__).resolve().parents[1])
        code = (
            "import sys; sys.path.insert(0, sys.argv[1]);"
            "from pathlib import Path; from src.track_registry import TrackRegistry;"
            "r = TrackRegistry.load(Path(sys.argv[2]));"
            "[r.register_track(source_platform='manual', ingest_method='manual_add',"
            " current_audio_path=f'C:/p{sys.argv[3]}/t{i}.wav') for i in range(15)]"
        )
        procs = [subprocess.Popen([sys.executable, "-c", code, root, str(self.registry_path), str(n)]) for n in range(3)]
        self.assertEqual([p.wait(timeout=120) for p in procs], [0, 0, 0])
        self.assertEqual(len(TrackRegistry.load(self.registry_path).list_tracks()), 45)
        self.assertFalse(storage.lock_path_for(self.registry_path).exists())

    def test_a_fresh_lock_held_by_someone_else_times_out_and_writes_nothing(self):
        registry = self._fresh_registry()
        self._register_sample(registry)
        before = self.registry_path.read_bytes()
        lock = storage.lock_path_for(self.registry_path)
        lock.write_text("held")
        self.addCleanup(lock.unlink, missing_ok=True)
        with mock.patch.object(storage, "LOCK_TIMEOUT_SECONDS", 0.3):
            with self.assertRaises(RegistryLockTimeoutError):
                registry.register_track(source_platform="manual", ingest_method="manual_add", current_audio_path="C:/x.wav")
        self.assertEqual(self.registry_path.read_bytes(), before)
        self.assertEqual(len(registry.list_tracks()), 1)  # no phantom in memory either

    def test_a_stale_lock_left_by_a_crashed_writer_is_broken(self):
        import os
        import time
        registry = self._fresh_registry()
        lock = storage.lock_path_for(self.registry_path)
        lock.write_text("left behind by a crashed process")
        old = time.time() - storage.STALE_LOCK_SECONDS - 5
        os.utime(lock, (old, old))
        self._register_sample(registry)
        self.assertEqual(len(TrackRegistry.load(self.registry_path).list_tracks()), 1)
        self.assertFalse(lock.exists())
        self.assertEqual([p.name for p in self.registry_path.parent.iterdir() if ".stale." in p.name], [])

    def test_the_lock_is_released_after_a_failed_write(self):
        registry = self._fresh_registry()
        with mock.patch("os.fsync", side_effect=OSError("simulated disk failure")):
            with self.assertRaises(OSError):
                self._register_sample(registry)
        self.assertFalse(storage.lock_path_for(self.registry_path).exists())
        self._register_sample(registry)  # and the next write is not blocked


class LockAccessDeniedTests(TrackRegistryTestCase):
    """Windows: right after the holder deletes the lock, creating it again can fail with access denied (the name is
    still "delete pending") instead of "exists". That is a busy lock - wait and retry - never a crash."""

    def _deny_lock_creation(self, times):
        """os.open raising Windows' access denied for the lock file ``times`` times (None = always), then the real one."""
        import os
        real_open = os.open
        calls = {"denied": 0}

        def fake_open(path, flags, *args, **kwargs):
            if str(path).endswith(".lock") and (times is None or calls["denied"] < times):
                calls["denied"] += 1
                raise PermissionError(13, "Permission denied", str(path))
            return real_open(path, flags, *args, **kwargs)
        return mock.patch.object(storage.os, "open", side_effect=fake_open), calls

    @unittest.skipUnless(__import__("os").name == "nt", "access denied means 'busy' only on Windows")
    def test_access_denied_while_the_lock_is_being_released_is_retried(self):
        registry = self._fresh_registry()
        patch, calls = self._deny_lock_creation(times=3)
        with patch:
            entry = self._register_sample(registry)
        self.assertEqual(calls["denied"], 3)
        self.assertIsNotNone(TrackRegistry.load(self.registry_path).get_track(entry.registry_track_id))
        self.assertFalse(storage.lock_path_for(self.registry_path).exists())

    @unittest.skipUnless(__import__("os").name == "nt", "access denied means 'busy' only on Windows")
    def test_access_denied_that_never_clears_times_out_like_a_held_lock_and_writes_nothing(self):
        registry = self._fresh_registry()
        self._register_sample(registry)
        before = self.registry_path.read_bytes()
        patch, calls = self._deny_lock_creation(times=None)
        with mock.patch.object(storage, "LOCK_TIMEOUT_SECONDS", 0.3), patch:
            with self.assertRaises(RegistryLockTimeoutError) as ctx:
                registry.register_track(source_platform="manual", ingest_method="manual_add", current_audio_path="C:/x.wav")
        self.assertIsInstance(ctx.exception.__cause__, PermissionError)
        self.assertGreater(calls["denied"], 1)
        self.assertEqual(self.registry_path.read_bytes(), before)

    def test_access_denied_is_still_an_immediate_error_outside_windows(self):
        registry = self._fresh_registry()
        patch, calls = self._deny_lock_creation(times=None)
        with mock.patch.object(storage, "_ON_WINDOWS", False), patch:
            with self.assertRaises(PermissionError):
                self._register_sample(registry)
        self.assertEqual(calls["denied"], 1)


if __name__ == "__main__":
    unittest.main()
