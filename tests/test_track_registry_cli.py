"""scripts/product/track_registry_cli.py - the devserver's only way to write data/track_registry.json.

Covers the import/analysis/ground-truth rules that used to live in frontend/devserver/trackRegistryStore.ts
(resolveImportRegistration, applyAnalysisPatch, computeGroundTruthRefresh), now implemented once in
src/track_registry. Every case runs the real script as a subprocess against a temp registry, never data/.
"""
import json
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "product" / "track_registry_cli.py"
URL = "https://villa.bandcamp.com/track/one"


class TrackRegistryCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.registry = self.dir / "track_registry.json"
        self.new_library = self.dir / "new_library_analysis"
        self.libraries = self.dir / "track_libraries.json"
        self.audio = self.dir / "Villa - One.wav"
        self.audio.write_bytes(b"audio")

    def cli(self, command, payload):
        proc = subprocess.run(
            [sys.executable, str(CLI), command, "--registry-path", str(self.registry), "--new-library-dir", str(self.new_library),
             "--libraries-path", str(self.libraries)],
            input=json.dumps(payload).encode("utf-8"), capture_output=True, timeout=120)
        return proc.returncode, json.loads(proc.stdout.decode("utf-8"))

    def tracks(self):
        return json.loads(self.registry.read_text(encoding="utf-8"))["tracks"] if self.registry.exists() else {}

    def import_(self, path=None, url=URL, title="One", rating=None, color=None, playlist_name=None):
        payload = {"sourcePlatform": "bandcamp", "ingestMethod": "bandcamp_import", "sourceUrl": url,
                   "currentAudioPath": str(path or self.audio), "title": title, "artist": "Villa"}
        if rating is not None:
            payload["rating"] = rating
        if color is not None:
            payload["color"] = color
        if playlist_name is not None:
            payload["playlistName"] = playlist_name
        return self.cli("register-import", payload)

    # --- register-import
    def test_import_creates_one_entry_with_uuid4_and_the_source_url(self):
        code, out = self.import_(title="Mañana ñ")
        self.assertEqual(code, 0)
        self.assertTrue(out["created"])
        entry = out["entry"]
        self.assertEqual(uuid.UUID(entry["registry_track_id"]).version, 4)
        self.assertEqual(entry["source"]["source_url"], URL)
        self.assertEqual(entry["path"]["status"], "OK")
        self.assertEqual(entry["rekordbox"]["imported_status"], "NOT_IMPORTED")
        self.assertEqual(entry["analysis"]["status"], "NOT_ANALYZED")
        self.assertEqual(entry["metadata"]["title"], "Mañana ñ")  # non-ASCII survives the pipe
        self.assertEqual(len(self.tracks()), 1)

    def test_repeat_import_same_url_same_file_reuses_it_even_with_other_slashes_or_case(self):
        _, first = self.import_()
        other_spelling = str(self.audio).replace("\\", "/").upper()
        code, second = self.import_(path=other_spelling)
        self.assertEqual(code, 0)
        self.assertFalse(second["created"])
        self.assertEqual(second["entry"]["registry_track_id"], first["entry"]["registry_track_id"])
        self.assertEqual(len(self.tracks()), 1)

    def test_same_url_other_file_that_still_exists_is_a_conflict(self):
        self.import_()
        other = self.dir / "elsewhere.wav"
        other.write_bytes(b"x")
        before = self.registry.read_bytes()
        code, out = self.import_(path=other)
        self.assertEqual(code, 2)
        self.assertEqual(out["error"], "conflict")
        self.assertEqual(self.registry.read_bytes(), before)  # nothing written

    def test_same_url_whose_old_file_is_gone_is_repointed_keeping_its_id(self):
        _, first = self.import_()
        self.audio.unlink()
        moved = self.dir / "moved.wav"
        moved.write_bytes(b"audio")
        code, out = self.import_(path=moved)
        self.assertEqual(code, 0)
        self.assertFalse(out["created"])
        self.assertEqual(out["entry"]["registry_track_id"], first["entry"]["registry_track_id"])
        self.assertEqual(out["entry"]["path"]["current_audio_path"], str(moved))

    def test_an_audio_file_already_registered_from_another_source_is_reused(self):
        sys.path.insert(0, str(ROOT))
        from src.track_registry import TrackRegistry
        existing = TrackRegistry.load(self.registry).register_track(
            source_platform="rekordbox_existing", ingest_method="rekordbox_scan",
            current_audio_path=str(self.audio).replace("\\", "/"))
        code, out = self.import_()
        self.assertEqual(code, 0)
        self.assertFalse(out["created"])
        self.assertEqual(out["entry"]["registry_track_id"], existing.registry_track_id)
        self.assertEqual(len(self.tracks()), 1)

    # --- attach-analysis
    def test_analysis_progress_attaches_to_the_imported_entry_never_a_new_one(self):
        _, imported = self.import_()
        rid = imported["entry"]["registry_track_id"]
        code, running = self.cli("attach-analysis", {"audioPath": str(self.audio), "status": "RUNNING"})
        self.assertEqual((code, running["entry"]["analysis"]["status"]), (0, "RUNNING"))
        code, ready = self.cli("attach-analysis", {"audioPath": str(self.audio).replace("\\", "/"), "status": "READY",
                                                   "trackId": "754bff2c192b1136",
                                                   "artifactDir": "data/new_library_analysis/754bff2c192b1136",
                                                   "analyzedAt": "2026-09-18T03:00:00+00:00"})
        self.assertEqual(ready["entry"]["registry_track_id"], rid)
        self.assertEqual(ready["entry"]["analysis"]["track_id"], "754bff2c192b1136")
        self.assertEqual(ready["entry"]["analysis"]["artifact_dir"], "data/new_library_analysis/754bff2c192b1136")
        self.assertEqual(len(self.tracks()), 1)

    def test_failed_then_retry_keeps_the_same_entry_and_missing_keys_leave_fields_alone(self):
        _, imported = self.import_()
        self.cli("attach-analysis", {"audioPath": str(self.audio), "status": "RUNNING", "trackId": "abc"})
        _, failed = self.cli("attach-analysis", {"audioPath": str(self.audio), "status": "FAILED"})
        self.assertEqual(failed["entry"]["analysis"]["track_id"], "abc")  # key absent -> untouched
        _, cleared = self.cli("attach-analysis", {"audioPath": str(self.audio), "status": "RUNNING", "trackId": None})
        self.assertIsNone(cleared["entry"]["analysis"]["track_id"])  # explicit null -> cleared
        self.assertEqual(cleared["entry"]["registry_track_id"], imported["entry"]["registry_track_id"])
        self.assertEqual(len(self.tracks()), 1)

    def test_attach_analysis_ready_migrates_a_pending_library_assignment(self):
        """2026-10-14 bug: a library picked for a "sin analizar" row (registry_<registryTrackId>, see
        frontend/src/library/libraryUnanalyzedLogic.ts) must survive "Analizar" giving the track a real track_id,
        landing on pha_<trackId> instead of being orphaned under the old key."""
        sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
        import track_libraries as tl
        _, imported = self.import_()
        rid = imported["entry"]["registry_track_id"]
        lib = tl.create_library("Música actual", self.libraries)
        tl.assign([f"registry_{rid}"], lib["id"], self.libraries)
        self.cli("attach-analysis", {"audioPath": str(self.audio), "status": "READY", "trackId": "754bff2c192b1136"})
        doc = tl.list_libraries(self.libraries)
        self.assertEqual(doc["assignments"], {"pha_754bff2c192b1136": lib["id"]})

    def test_attach_analysis_without_a_prior_assignment_writes_no_libraries_file(self):
        _, imported = self.import_()
        self.cli("attach-analysis", {"audioPath": str(self.audio), "status": "READY", "trackId": "754bff2c192b1136"})
        self.assertFalse(self.libraries.exists())

    def test_attach_for_an_unregistered_file_returns_null_and_writes_nothing(self):
        self.import_()
        before = self.registry.read_bytes()
        code, out = self.cli("attach-analysis", {"audioPath": "C:/not/registered.wav", "status": "RUNNING"})
        self.assertEqual((code, out["entry"]), (0, None))
        self.assertEqual(self.registry.read_bytes(), before)

    # --- ground-truth-sync
    def test_ground_truth_sync_counts_boundaries_read_only(self):
        _, imported = self.import_()
        rid = imported["entry"]["registry_track_id"]
        self.cli("attach-analysis", {"audioPath": str(self.audio), "status": "READY", "trackId": "754bff2c192b1136"})
        gt_dir = self.new_library / "754bff2c192b1136"
        gt_dir.mkdir(parents=True)
        gt_file = gt_dir / "section_ground_truth.json"
        gt_file.write_text(json.dumps({"boundaries": [{"t": 1}, {"t": 2}, {"t": 3}]}), encoding="utf-8")
        gt_before = gt_file.read_bytes()
        code, out = self.cli("ground-truth-sync", {"registryTrackId": rid})
        self.assertEqual(code, 0)
        self.assertEqual(out["groundTruth"]["status"], "PRESENT")
        self.assertEqual(out["groundTruth"]["boundary_count"], 3)
        self.assertEqual(out["groundTruth"]["path"], "data/new_library_analysis/754bff2c192b1136/section_ground_truth.json")
        self.assertEqual(gt_file.read_bytes(), gt_before)
        gt_file.unlink()
        _, absent = self.cli("ground-truth-sync", {"registryTrackId": rid})
        self.assertEqual((absent["groundTruth"]["status"], absent["groundTruth"]["boundary_count"]), ("NONE", None))

    def test_ground_truth_sync_reports_not_found_and_not_analyzed(self):
        _, imported = self.import_()
        self.assertEqual(self.cli("ground-truth-sync", {"registryTrackId": "nope"})[0], 3)
        self.assertEqual(self.cli("ground-truth-sync", {"registryTrackId": imported["entry"]["registry_track_id"]})[0], 4)

    # --- discover_classification (2026-10-07, Discover "Fase 1": rating/color/playlist + rekordbox_status)
    def test_rating_color_playlist_are_stored_on_a_new_entry(self):
        code, out = self.import_(rating=3, color="green", playlist_name="PHA PRUEBA")
        self.assertEqual(code, 0)
        dc = out["entry"]["discover_classification"]
        self.assertEqual(dc, {"rating": 3, "color": "green", "playlist_name": "PHA PRUEBA", "rekordbox_status": "imported"})

    def test_no_rating_color_or_playlist_given_leaves_them_null(self):
        _, out = self.import_()
        dc = out["entry"]["discover_classification"]
        self.assertEqual(dc, {"rating": None, "color": None, "playlist_name": None, "rekordbox_status": "imported"})

    def test_an_out_of_range_rating_is_rejected_and_nothing_is_written(self):
        self.assertFalse(self.registry.exists())
        proc = subprocess.run(
            [sys.executable, str(CLI), "register-import", "--registry-path", str(self.registry), "--new-library-dir", str(self.new_library)],
            input=json.dumps({"sourcePlatform": "bandcamp", "ingestMethod": "bandcamp_import", "sourceUrl": URL,
                              "currentAudioPath": str(self.audio), "title": "One", "artist": "Villa", "rating": 6}).encode("utf-8"),
            capture_output=True, timeout=120)
        self.assertEqual(proc.returncode, 1)  # unexpected failure - nothing half-written, per the CLI's own contract
        self.assertFalse(self.registry.exists())

    # --- title stripping (2026-10-07: register_import()'s own strip_artist_prefix, the Python-side twin of
    # frontend/devserver/downloadFinalize.ts's stripArtistPrefix - defense in depth so metadata.title is clean
    # regardless of caller, even though Discover's Node import path already applies the same strip before this)
    def test_a_title_prefixed_with_the_artist_is_stored_clean(self):
        _, out = self.import_(title="Villa - One")  # artist is "Villa" (the import_ helper's default)
        self.assertEqual(out["entry"]["metadata"]["title"], "One")

    def test_a_title_with_no_artist_prefix_is_stored_unchanged(self):
        _, out = self.import_(title="One")
        self.assertEqual(out["entry"]["metadata"]["title"], "One")

    def test_a_title_with_a_dash_that_is_not_the_artist_is_stored_unchanged(self):
        _, out = self.import_(title="One - Dub Mix")
        self.assertEqual(out["entry"]["metadata"]["title"], "One - Dub Mix")

    def test_reusing_an_existing_entry_by_source_url_never_changes_its_classification(self):
        _, first = self.import_(rating=2, color="red", playlist_name="Old List")
        other_spelling = str(self.audio).replace("\\", "/").upper()
        code, second = self.import_(path=other_spelling, rating=5, color="blue", playlist_name="New List")
        self.assertEqual(code, 0)
        self.assertFalse(second["created"])
        self.assertEqual(second["entry"]["registry_track_id"], first["entry"]["registry_track_id"])
        # The reused entry keeps its ORIGINAL classification - "importing again" never changes it.
        self.assertEqual(second["entry"]["discover_classification"], first["entry"]["discover_classification"])

    def test_reimporting_an_entry_with_no_classification_yet_fills_it_in(self):
        """2026-10-07 ("Fase 1 fix", the real Joggen case): a track whose first import never attached a
        classification (no rating/color/playlist supplied, or imported before this feature existed) gets it
        filled in by a LATER reimport - same source_url, same path (the simplest reuse branch)."""
        _, first = self.import_()  # no rating/color/playlist at all
        self.assertEqual(first["entry"]["discover_classification"], {"rating": None, "color": None, "playlist_name": None, "rekordbox_status": "imported"})
        code, second = self.import_(rating=5, color="orange", playlist_name="PHA Nuevos")
        self.assertEqual(code, 0)
        self.assertFalse(second["created"])
        self.assertEqual(second["entry"]["registry_track_id"], first["entry"]["registry_track_id"])
        self.assertEqual(second["entry"]["discover_classification"],
                         {"rating": 5, "color": "orange", "playlist_name": "PHA Nuevos", "rekordbox_status": "imported"})
        self.assertEqual(len(self.tracks()), 1)  # still one entry, never a duplicate

    def test_reimporting_with_no_classification_offered_leaves_an_empty_one_still_empty(self):
        _, first = self.import_()
        code, second = self.import_()  # reimport again, still nothing to fill with
        self.assertEqual(code, 0)
        self.assertEqual(second["entry"]["discover_classification"], first["entry"]["discover_classification"])
        self.assertEqual(second["entry"]["discover_classification"],
                         {"rating": None, "color": None, "playlist_name": None, "rekordbox_status": "imported"})

    def test_repointing_a_moved_file_also_fills_an_empty_classification(self):
        """Same fill rule, but through the OTHER reuse branch: same source_url, old file gone from disk, path
        repointed to the new one (same registry_track_id)."""
        _, first = self.import_()
        self.audio.unlink()  # the old file is gone - triggers the repoint branch, not the simple same-path reuse
        new_audio = self.dir / "Villa - One (moved).wav"
        new_audio.write_bytes(b"audio")
        code, second = self.import_(path=new_audio, rating=4, color="aqua", playlist_name="Moved List")
        self.assertEqual(code, 0)
        self.assertFalse(second["created"])
        self.assertEqual(second["entry"]["registry_track_id"], first["entry"]["registry_track_id"])
        self.assertEqual(second["entry"]["path"]["current_audio_path"], str(new_audio))
        self.assertEqual(second["entry"]["discover_classification"],
                         {"rating": 4, "color": "aqua", "playlist_name": "Moved List", "rekordbox_status": "imported"})

    def test_an_entry_registered_before_this_feature_existed_reads_back_with_defaults(self):
        """A hand-crafted entry with no discover_classification section at all (every real entry before today) must
        still load and round-trip cleanly - no migration needed."""
        legacy = {
            "registry_track_id": "legacy-1", "entry_schema_version": 1,
            "source": {"source_platform": "manual", "ingest_method": "manual_add", "source_url": None, "original_audio_path": "C:/a.wav"},
            "content": {"audio_signature": None},
            "path": {"current_audio_path": "C:/a.wav", "status": "OK", "last_verified_at": None, "file_signature": None},
            "metadata": {"title": None, "artist": None, "duration_seconds": None, "bpm": None, "key": None},
            "analysis": {"status": "NOT_ANALYZED", "track_id": None, "pipeline_version": None, "artifact_dir": None, "analyzed_at": None},
            "ground_truth": {"status": "NONE", "path": None, "boundary_count": None, "last_verified_at": None},
            "rekordbox": {"imported_status": "UNKNOWN", "content_id": None, "folder_path_at_verification": None,
                          "anlz_available": None, "waveform_usable": None, "last_verified_at": None},
            "timestamps": {"registered_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00"},
            "notes": None,
        }
        self.registry.write_text(json.dumps({"schemaVersion": 1, "tracks": {"legacy-1": legacy}}), encoding="utf-8")
        code, out = self.cli("attach-analysis", {"audioPath": "C:/a.wav", "status": "RUNNING"})
        self.assertEqual(code, 0)
        self.assertEqual(out["entry"]["discover_classification"],
                         {"rating": None, "color": None, "playlist_name": None, "rekordbox_status": "imported"})


if __name__ == "__main__":
    unittest.main()
