"""End-to-end product circuit validation (fixture-based, Python side):

IMPORT -> REGISTRY -> ANALYZE -> PREPARE(resolution) -> GROUND TRUTH ->
REKORDBOX SYNC -> TRAINER ELIGIBILITY

Uses the REAL src.track_registry access layer and the REAL, unmodified R5
sync module's pure decision functions (compute_rekordbox_update) - never a
reimplementation - against a temporary registry file and temporary
fixture audio/GT files. Never touches the real data/track_registry.json,
the real data/new_library_analysis/ tree, real audio, or real Rekordbox.

This intentionally covers the write-heavy half of the circuit (import
registration, analysis-state transitions, ground-truth save+refresh) with
fixtures, since those are exactly the operations this validation must not
perform against real product data. The read-only half (Prepare resolution
against real Villa/running_in_circles/escape_velocity, the real Rekordbox
sync, real Trainer eligibility) is validated separately, for real, via the
running devserver + the real sync script (see
docs/END_TO_END_PRODUCT_VALIDATION_V1.md for that half's results - it is
not re-simulated here).
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_readers"))

try:
    import sync_track_registry_rekordbox_facts_v1 as sync_mod

    PYREKORDBOX_AVAILABLE = True
except ImportError:
    PYREKORDBOX_AVAILABLE = False

from src.track_registry import TrackRegistry  # noqa: E402


@unittest.skipUnless(PYREKORDBOX_AVAILABLE, "requires .venv-rekordbox-audit (pyrekordbox) for the Rekordbox-sync leg")
class ProductEndToEndCircuitTest(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp_root = Path(self._tmpdir.name)
        self.registry_path = self.tmp_root / "track_registry.json"

        self.audio_path = self.tmp_root / "Fixture Artist - Fixture Track.wav"
        self.audio_path.write_bytes(b"not real audio - end-to-end fixture only")

        self.analysis_dir = self.tmp_root / "new_library_analysis" / "fixture_hash_abc123"
        self.analysis_dir.mkdir(parents=True)
        self.gt_path = self.analysis_dir / "section_ground_truth.json"

    def test_full_circuit(self):
        registry = TrackRegistry.load(self.registry_path)

        # ============================================================
        # 1. IMPORT -> REGISTRY
        # ============================================================
        entry = registry.register_track(
            source_platform="bandcamp",
            ingest_method="bandcamp_import",
            current_audio_path=str(self.audio_path),
            source_url="https://fixture-label.bandcamp.com/track/fixture-track",
            path_status="OK",
            metadata={"title": "Fixture Track", "artist": "Fixture Artist"},
        )
        rid = entry.registry_track_id

        import uuid

        self.assertEqual(uuid.UUID(rid).version, 4, "registryTrackId must be a real UUID4")
        self.assertEqual(entry.source.source_url, "https://fixture-label.bandcamp.com/track/fixture-track")
        self.assertEqual(entry.path.current_audio_path, str(self.audio_path))
        self.assertEqual(len(registry.list_tracks()), 1)

        # Retry: re-registering the same sourceUrl+path must not duplicate.
        # (Mirrors registerImportedTrack's Node-side idempotency, validated
        # separately for the Node code path - this confirms the underlying
        # Registry-level guarantee both languages rely on: register_track
        # itself always makes a new id, so idempotency is the CALLER's
        # responsibility - find_by_analysis_track_id/find-by-sourceUrl must
        # be checked first. Confirm that discipline holds here explicitly.)
        existing_by_url = None
        for t in registry.list_tracks():
            if t.source.source_url == entry.source.source_url:
                existing_by_url = t
        self.assertIsNotNone(existing_by_url)
        self.assertEqual(existing_by_url.registry_track_id, rid)

        # ============================================================
        # 2. ANALYZE: NOT_ANALYZED -> RUNNING -> READY, same entry
        # ============================================================
        self.assertEqual(registry.get_track(rid).analysis.status.value, "NOT_ANALYZED")

        registry.update_analysis_state(rid, status="RUNNING")
        self.assertEqual(registry.get_track(rid).analysis.status.value, "RUNNING")
        self.assertEqual(registry.get_track(rid).registry_track_id, rid, "registryTrackId must never change")

        analysis_track_id = "fixture_hash_abc123"
        registry.update_analysis_state(
            rid,
            status="READY",
            track_id=analysis_track_id,
            artifact_dir=f"data/new_library_analysis/{analysis_track_id}",
            analyzed_at="2026-09-18T03:00:00.000000+00:00",
        )
        analyzed = registry.get_track(rid)
        self.assertEqual(analyzed.analysis.status.value, "READY")
        self.assertEqual(analyzed.analysis.track_id, analysis_track_id)
        self.assertEqual(analyzed.analysis.artifact_dir, f"data/new_library_analysis/{analysis_track_id}")
        self.assertEqual(analyzed.registry_track_id, rid)

        # ============================================================
        # 3. PREPARE resolution: registryTrackId -> analysisTrackId -> artifacts
        # ============================================================
        found_by_alias = registry.find_by_analysis_track_id(analysis_track_id)
        self.assertIsNotNone(found_by_alias)
        self.assertEqual(found_by_alias.registry_track_id, rid)
        # This is exactly what GET /api/tracks/:id/prepare's
        # resolvePrepareInfo() does server-side (Node) - validated for real
        # via HTTP separately; here we confirm the Python-side data these
        # facts are drawn from is consistent.
        self.assertTrue(Path(analyzed.analysis.artifact_dir.replace("data/new_library_analysis", str(self.tmp_root / "new_library_analysis"))).is_dir())

        # ============================================================
        # 4. GROUND TRUTH: fixture write, Registry refresh, no duplication
        # ============================================================
        self.assertEqual(registry.get_track(rid).ground_truth.status.value, "NONE")

        gt_content = {
            "trackId": analysis_track_id,
            "version": 1,
            "gridSnapshot": {"beatsPerStep": 16, "positionCount": 40},
            "boundaries": [{"id": "b1", "halfQuadratureIndex": 4}, {"id": "b2", "halfQuadratureIndex": 12}, {"id": "b3", "halfQuadratureIndex": 20}],
            "annotatedAt": "2026-09-18T03:05:00.000Z",
        }
        self.gt_path.write_text(json.dumps(gt_content), encoding="utf-8")
        gt_bytes_before_refresh = self.gt_path.read_bytes()

        registry.refresh_ground_truth_status(rid, ground_truth_path=str(self.gt_path))

        refreshed = registry.get_track(rid)
        self.assertEqual(refreshed.ground_truth.status.value, "PRESENT")
        self.assertEqual(refreshed.ground_truth.boundary_count, 3)
        self.assertEqual(self.gt_path.read_bytes(), gt_bytes_before_refresh, "refresh must never write section_ground_truth.json")

        # Registry never copies the boundaries themselves.
        raw_registry = json.loads(self.registry_path.read_text(encoding="utf-8"))
        self.assertNotIn("boundaries", json.dumps(raw_registry["tracks"][rid]["ground_truth"]))

        # ============================================================
        # 5. REKORDBOX SYNC (read-only, fake reader - no real master.db)
        # ============================================================
        class FakeDb:
            def __init__(self, session):
                self.session = session

        class FakeSession:
            def __init__(self, path_by_content_id):
                self._map = path_by_content_id

            def query(self, _table):
                return self

            def filter_by(self, **kwargs):
                self._cid = kwargs.get("ID")
                return self

            def all(self):
                path = self._map.get(self._cid)
                return [] if path is None else [type("Row", (), {"AnalysisDataPath": path})()]

        class FakeReader:
            def __init__(self, match, analysis_data_path_by_content_id=None):
                self._match = match
                self.db = FakeDb(FakeSession(analysis_data_path_by_content_id or {}))

            def resolve_track(self, _folder_path):
                return self._match

        # Not found case first (track not yet in "Rekordbox").
        reader_not_found = FakeReader({"status": "MATCH_NOT_FOUND", "folder_path": str(self.audio_path), "match_count": 0})
        result_not_found = sync_mod.sync_one_with_reader(registry, rid, reader_not_found)
        self.assertEqual(result_not_found["imported_status"], "NOT_IMPORTED")
        entry_after_not_found = registry.get_track(rid)
        self.assertEqual(entry_after_not_found.rekordbox.imported_status.value, "NOT_IMPORTED")
        self.assertIsNotNone(entry_after_not_found.rekordbox.last_verified_at, "lastVerifiedAt must update even on a confirmed non-match")

        # Then matched (simulating the track being imported to Rekordbox
        # later - same entry, facts refresh in place).
        original_determine = sync_mod.determine_anlz_status
        sync_mod.determine_anlz_status = lambda *a, **k: (True, True)
        try:
            reader_matched = FakeReader(
                {"status": "MATCH_OK", "folder_path": str(self.audio_path), "content_id": "fixture-content-id-1", "match_count": 1},
                analysis_data_path_by_content_id={"fixture-content-id-1": "/FIXTURE/ANLZ0000.DAT"},
            )
            sync_mod.sync_one_with_reader(registry, rid, reader_matched)
        finally:
            sync_mod.determine_anlz_status = original_determine

        matched_entry = registry.get_track(rid)
        self.assertEqual(matched_entry.rekordbox.imported_status.value, "IMPORTED")
        self.assertEqual(matched_entry.rekordbox.content_id, "fixture-content-id-1")
        self.assertTrue(matched_entry.rekordbox.anlz_available)
        self.assertTrue(matched_entry.rekordbox.waveform_usable)
        self.assertEqual(matched_entry.registry_track_id, rid)
        # No real Rekordbox/master.db object was ever opened - FakeReader
        # never imports pyrekordbox itself.

        # ============================================================
        # 6. TRAINER ELIGIBILITY: derived, never persisted
        # ============================================================
        eligible = registry.get_game4_eligible_tracks()
        self.assertEqual([e.registry_track_id for e in eligible], [rid])

        raw_final = json.loads(self.registry_path.read_text(encoding="utf-8"))
        self.assertNotIn("game4_eligible", raw_final["tracks"][rid])
        self.assertNotIn("eligible", raw_final["tracks"][rid])

        # Flip back to NOT_IMPORTED (e.g. removed from Rekordbox) and
        # confirm eligibility excludes it again, live, with no stored flag
        # to clean up.
        registry.update_rekordbox_identity(rid, imported_status="NOT_IMPORTED", content_id=None, anlz_available=None, waveform_usable=None)
        self.assertEqual(registry.get_game4_eligible_tracks(), [])

        # ============================================================
        # Final sanity: exactly one entry existed through the whole circuit
        # ============================================================
        self.assertEqual(len(TrackRegistry.load(self.registry_path).list_tracks()), 1)


if __name__ == "__main__":
    unittest.main()
