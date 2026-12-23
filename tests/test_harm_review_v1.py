"""harm_review_v1 (2026-11-02, Paso a): the new listing/preview/write logic, HARM-only, no old-path
dependency. Tested entirely against fakes - no real master.db, no real audio."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import harm_review_v1 as hr  # noqa: E402
import harm_plan_store_v1 as hps  # noqa: E402
import rekordbox_adapter_v1 as ra  # noqa: E402

GRID = [{"time_ms": i * 500, "beat_in_bar": i % 4 + 1} for i in range(40)]

VALID_PLAN = {"blocked": False, "unified_phase": {"production_delta": 0, "origin": 0, "severity": "ninguna"},
             "windows": [], "projected_cues": [{"start_seconds": 0.0, "state_bits": "100", "state_scheme": "HARM"}],
             "harm_review_flags": {}, "harm_compressed": False, "vocal_meta": [], "human_vocal_conflicts": []}


class KnownTracksTests(unittest.TestCase):
    def test_dedupes_and_excludes_forgotten(self):
        class FakeSync:
            NEW_LIBRARY = Path("/does/not/exist")

            @staticmethod
            def plans_from_old_library_all():
                return [{"content_id": "1", "track": "A", "path": "/a.wav", "source": "old"},
                        {"content_id": "2", "track": "B", "path": "/b.wav", "source": "old"}]

            @staticmethod
            def plans_from_dev_projection():
                return []

        result = hr.known_tracks(FakeSync, forgotten_keys={"2"}, dedupe_by_path=lambda plans: plans)
        self.assertEqual([t["content_id"] for t in result], ["1"])

    def test_the_same_audio_at_two_different_paths_collapses_to_one_canonical_track(self):
        """2026-11-11 (Opus checkpoint 2, point 2): Review (path-based dedupe only) and the batch (no
        dedupe at all) used to disagree on the real universe (202 vs 203) - a genuine duplicate, the same
        audio imported twice at two different paths/content_ids, could hide forever on one side or be
        double-processed on the other. Real bytes, real temp files - not a path-string fixture."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path_a = Path(tmp.name) / "a.wav"
        path_b = Path(tmp.name) / "copy_of_a.wav"
        path_a.write_bytes(b"identical audio bytes")
        path_b.write_bytes(b"identical audio bytes")

        class FakeSync:
            NEW_LIBRARY = Path("/does/not/exist")

            @staticmethod
            def plans_from_old_library_all():
                return [{"content_id": "2", "track": "Dup (copy)", "path": str(path_b), "source": "old"},
                        {"content_id": "1", "track": "Dup (original)", "path": str(path_a), "source": "old"}]

            @staticmethod
            def plans_from_dev_projection():
                return []

        result = hr.known_tracks(FakeSync, forgotten_keys=set(), dedupe_by_path=lambda plans: plans)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["content_id"], "1")  # lowest content_id wins, deterministic

    def test_dedupe_by_audio_identity_can_be_skipped_for_tests_that_use_fake_paths(self):
        class FakeSync:
            NEW_LIBRARY = Path("/does/not/exist")

            @staticmethod
            def plans_from_old_library_all():
                return [{"content_id": "1", "track": "A", "path": "/does/not/exist/a.wav", "source": "old"}]

            @staticmethod
            def plans_from_dev_projection():
                return []

        result = hr.known_tracks(FakeSync, forgotten_keys=set(), dedupe_by_path=lambda plans: plans,
                                 audio_identity_dedupe=False)
        self.assertEqual(len(result), 1)


class TracksAlreadyInRekordboxTests(unittest.TestCase):
    """A track PHA analysed before Rekordbox had it arrives with no content_id. Rekordbox having it now (same
    path) makes it that Rekordbox track - it must not stay "not imported" (the screen sent mate to import tracks
    that were already in the "Nuevos" playlist, analysed, and the batch skipped them for good)."""

    class FakeSync:
        NEW_LIBRARY = Path("/does/not/exist")

        @staticmethod
        def plans_from_old_library_all():
            return [{"content_id": "1", "track": "Old", "path": "C:/m/old.wav", "source": "old"},
                    {"content_id": None, "track": "New", "path": "C:\\M\\New.wav", "track_id": "abc", "source": "new"},
                    {"content_id": None, "track": "Missing", "path": "C:/m/missing.wav", "track_id": "def", "source": "new"}]

        @staticmethod
        def plans_from_dev_projection():
            return []

    def known(self, mapping, forgotten=frozenset()):
        return hr.known_tracks(self.FakeSync, set(forgotten), lambda plans: plans, audio_identity_dedupe=False, content_id_by_path=mapping)

    def test_a_new_track_that_rekordbox_has_gets_its_content_id_and_the_rest_do_not(self):
        got = {t["track"]: t["content_id"] for t in self.known({"c:/m/new.wav": "77"})}
        self.assertEqual(got, {"Old": "1", "New": "77", "Missing": None})

    def test_without_the_mapping_nothing_changes(self):
        self.assertEqual({t["track"]: t["content_id"] for t in self.known(None)}, {"Old": "1", "New": None, "Missing": None})

    def test_the_same_rekordbox_track_never_appears_twice(self):
        got = self.known({"c:/m/new.wav": "1"})
        self.assertEqual([t["track"] for t in got], ["Old", "Missing"])

    def test_a_forgotten_track_stays_forgotten_before_and_after_it_gets_its_id(self):
        self.assertNotIn("New", [t["track"] for t in self.known({"c:/m/new.wav": "77"}, forgotten={"pha_abc"})])
        self.assertNotIn("New", [t["track"] for t in self.known({"c:/m/new.wav": "77"}, forgotten={"77"})])

    def test_ids_by_path_skip_deleted_rows_and_paths_two_rows_claim(self):
        rows = [type("R", (), {"ID": i, "FolderPath": p, "rb_local_deleted": d}) for i, p, d in
                [("1", "C:\\M\\A.wav", 0), ("2", "c:/m/b.wav", 0), ("3", "C:/M/b.WAV", 0), ("4", "c:/m/c.wav", 1)]]

        class Q:
            def all(self):
                return rows

        class S:
            def query(self, _):
                return Q()

        tables = type("T", (), {"DjmdContent": object})
        self.assertEqual(hr.content_ids_by_path(S(), tables), {"c:/m/a.wav": "1"})


class TrackEntryTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name) / "store"
        self.decisions_dir = Path(self._tmp.name) / "decisions"
        self.snapshot_dir = Path(self._tmp.name) / "snapshots"
        self.adapter = ra.FakeRekordboxAdapter()

    def test_no_grid_is_pendiente_without_crashing(self):
        entry = hr.track_entry("1", "Track", "/no/such/file.wav", None, self.adapter, self.store_dir,
                               self.decisions_dir, self.snapshot_dir)
        self.assertEqual(entry["status"], hps.PENDIENTE)
        self.assertFalse(entry["eligible"])

    def test_no_plan_saved_is_pendiente(self):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"x")
            path = f.name
        try:
            entry = hr.track_entry("1", "Track", path, GRID, self.adapter, self.store_dir,
                                   self.decisions_dir, self.snapshot_dir)
            self.assertEqual(entry["status"], hps.PENDIENTE)
        finally:
            Path(path).unlink()

    def test_non_vigente_entry_still_carries_summary_too(self):
        # 2026-11-13 (second real crash, same round): entry.summary.auto_eligible is read unconditionally
        # by TrackReviewActions for ANY selected track - a non-VIGENTE entry (the early-return branch)
        # used to omit "summary" entirely alongside the already-fixed decision/proposedCues/etc.
        entry = hr.track_entry("1", "Track", "/no/such/file.wav", None, self.adapter, self.store_dir,
                               self.decisions_dir, self.snapshot_dir)
        self.assertEqual(entry["status"], hps.PENDIENTE)
        self.assertEqual(entry["summary"], {"blockers": [], "reviews": [], "auto_eligible": False, "doubt_score": 0})

    def test_bloqueado_is_a_real_question_not_a_fallo(self):
        # 2026-11-04 (Bloque D point 1b): compás sin resolver must surface as BLOQUEADO with the real
        # candidates, never as FALLO (reserved for an actual system error).
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"x")
            path = f.name
        try:
            import track_fingerprint_v1 as tf
            fp = tf.compute_fingerprints("1", path, GRID, self.decisions_dir)
            up = {"bar_status": "insuficiente", "message": "escuchá y confirmá",
                 "support": {"bar_candidate_rb": 1, "bar_candidate_anchor": 3}}
            hps.save_blocked("1", up, fp, self.store_dir)
            entry = hr.track_entry("1", "Track", path, GRID, self.adapter, self.store_dir,
                                   self.decisions_dir, self.snapshot_dir)
            self.assertEqual(entry["status"], hps.BLOQUEADO)
            self.assertNotEqual(entry["status"], hps.FALLO)
            self.assertIn("escuchá y confirmá", entry["eligibilityReason"])
            self.assertEqual(entry["blockedInfo"]["support"]["bar_candidate_anchor"], 3)
            self.assertFalse(entry["eligible"])
        finally:
            Path(path).unlink()

    def test_vigente_plan_computes_real_flags_and_eligibility(self):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"x")
            path = f.name
        try:
            import track_fingerprint_v1 as tf
            fp = tf.compute_fingerprints("1", path, GRID, self.decisions_dir)
            hps.save_plan("1", VALID_PLAN, fp, self.store_dir)
            entry = hr.track_entry("1", "Track", path, GRID, self.adapter, self.store_dir,
                                   self.decisions_dir, self.snapshot_dir)
            self.assertEqual(entry["status"], hps.VIGENTE)
            self.assertTrue(entry["eligible"])
            self.assertFalse(entry["manualEdit"])
        finally:
            Path(path).unlink()

    def _entry_with_snapshot_grid(self, stamped):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"x")
            path = f.name
        self.addCleanup(Path(path).unlink)
        import track_fingerprint_v1 as tf
        fp = tf.compute_fingerprints("1", path, GRID, self.decisions_dir)
        hps.save_plan("1", VALID_PLAN, fp, self.store_dir)
        ra.save_write_snapshot("1", [], self.snapshot_dir)
        if stamped is not None:
            ra.stamp_snapshot_grid("1", fp["grid_fingerprint"] if stamped == "same" else "another-grid", self.snapshot_dir)
        return hr.track_entry("1", "Track", path, GRID, self.adapter, self.store_dir, self.decisions_dir, self.snapshot_dir)

    def test_a_track_written_on_another_grid_says_the_grid_changed(self):
        entry = self._entry_with_snapshot_grid("other")
        self.assertTrue(any("La grilla cambió" in n for n in entry["padNotes"]), entry["padNotes"])

    def test_the_same_grid_or_an_old_snapshot_without_it_says_nothing(self):
        for stamped in ("same", None):
            entry = self._entry_with_snapshot_grid(stamped)
            self.assertFalse(any("La grilla cambió" in n for n in entry["padNotes"]), (stamped, entry["padNotes"]))

    def test_a_voice_answer_the_plan_did_not_apply_is_a_note_on_the_track(self):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"x")
            path = f.name
        try:
            import track_fingerprint_v1 as tf
            fp = tf.compute_fingerprints("1", path, GRID, self.decisions_dir)
            conflict = {"start_seconds": 0.0, "end_seconds": 16.0, "automatic_vocal": 0,
                        "touching_answers": [{"start": 8.0, "end": 24.0, "vocal": 1}]}
            hps.save_plan("1", {**VALID_PLAN, "human_vocal_conflicts": [conflict]}, fp, self.store_dir)
            entry = hr.track_entry("1", "Track", path, GRID, self.adapter, self.store_dir,
                                   self.decisions_dir, self.snapshot_dir)
            self.assertEqual(len(entry["padNotes"]), 1)
            self.assertIn("«hay voz» (0:08–0:24) no se aplicó en 0:00–0:16", entry["padNotes"][0])
        finally:
            Path(path).unlink()

    def test_vigente_entry_carries_the_fields_reviewentry_needs(self):
        # 2026-11-13 (contract fix): decision/proposedCues/stale/dbMatchesDecision/stateHash/trackId used
        # to be entirely missing - the real cause of "Para revisar" and Library crashing on every real
        # render (entry.decision.status with no optional-chaining anywhere in the frontend).
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"x")
            path = f.name
        try:
            import track_fingerprint_v1 as tf
            fp = tf.compute_fingerprints("1", path, GRID, self.decisions_dir)
            hps.save_plan("1", VALID_PLAN, fp, self.store_dir)
            entry = hr.track_entry("1", "Track", path, GRID, self.adapter, self.store_dir,
                                   self.decisions_dir, self.snapshot_dir)
            self.assertEqual(entry["trackId"], "1")
            self.assertEqual(entry["proposedCues"], 1)
            self.assertIsInstance(entry["stateHash"], str)
            self.assertEqual(entry["decision"]["status"], "pending")
            self.assertFalse(entry["stale"])
            self.assertFalse(entry["dbMatchesDecision"])  # no live cues seeded - the plan would still write
        finally:
            Path(path).unlink()

    def test_db_matches_decision_stays_none_in_the_bulk_list(self):
        # 2026-11-13 (real perf regression found running the app for real): track_entry() used to also
        # call adapter.get_memory_cues() + hw.dry_run() per track here, a second live-DB read on top of
        # what detect_manual_edit_with_bootstrap() already does - measured at ~84s uncontended for the
        # real 203-track library, over pythonWorker.ts's own 120s budget under any real concurrent load
        # (the actual cause of review-list hanging/500ing). dbMatchesDecision is None in the BULK list now
        # (same value a non-VIGENTE entry already carries) - the real, accurate comparison still runs,
        # unchanged, in preview() for one track at a time (see PreviewTests below).
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"x")
            path = f.name
        try:
            import track_fingerprint_v1 as tf
            fp = tf.compute_fingerprints("1", path, GRID, self.decisions_dir)
            hps.save_plan("1", VALID_PLAN, fp, self.store_dir)
            self.adapter.seed_cues("1", [{"in_ms": 0, "color": 1, "comment": "PHA 100"}])
            entry = hr.track_entry("1", "Track", path, GRID, self.adapter, self.store_dir,
                                   self.decisions_dir, self.snapshot_dir)
            self.assertIsNone(entry["dbMatchesDecision"])
        finally:
            Path(path).unlink()

    def test_would_write_says_whether_writing_would_change_rekordbox(self):
        """"Listos para escribir" counts tracks with something to write: Rekordbox already holding exactly the plan's cues is NOT ready."""
        import harm_write_v1 as hw
        import track_fingerprint_v1 as tf
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"x")
            path = f.name
        try:
            fp = tf.compute_fingerprints("1", path, GRID, self.decisions_dir)
            hps.save_plan("1", VALID_PLAN, fp, self.store_dir)
            entry = lambda: hr.track_entry("1", "Track", path, GRID, self.adapter, self.store_dir, self.decisions_dir, self.snapshot_dir)
            self.assertTrue(entry()["wouldWrite"])                                      # nothing in Rekordbox yet
            plan_cues = hw.plan_to_cues(VALID_PLAN, [])
            ra.save_write_snapshot("1", plan_cues, self.snapshot_dir)                    # what PHA wrote last time...
            self.adapter.seed_cues("1", plan_cues)                                       # ...and what Rekordbox holds now
            self.assertFalse(entry()["wouldWrite"])                                     # already current: not ready to write
        finally:
            Path(path).unlink()

    def _written(self, plan=VALID_PLAN):
        """A track with a current plan that PHA has already written: (audio path, the cues Rekordbox holds)."""
        import harm_write_v1 as hw
        import track_fingerprint_v1 as tf
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"x")
            path = f.name
        self.addCleanup(Path(path).unlink)
        hps.save_plan("1", plan, tf.compute_fingerprints("1", path, GRID, self.decisions_dir), self.store_dir)
        cues = hw.plan_to_cues(plan, [])
        ra.save_write_snapshot("1", cues, self.snapshot_dir)
        self.adapter.seed_cues("1", cues)
        return path

    def _entry(self, path):
        return hr.track_entry("1", "Track", path, GRID, self.adapter, self.store_dir, self.decisions_dir, self.snapshot_dir)

    def _make_stale(self):
        doc = hps.load("1", self.store_dir)
        hps.save_plan("1", doc["plan"], dict(doc["fingerprints"], code_fingerprint="another-version"), self.store_dir)

    def test_a_stale_plan_rekordbox_already_holds_stays_written(self):
        path = self._written()
        self._make_stale()
        entry = self._entry(path)
        self.assertEqual((entry["status"], entry["writtenMatches"], entry["wouldWrite"]), (hps.DESACTUALIZADO, True, None))

    def test_a_stale_plan_rekordbox_does_not_hold_is_not_written(self):
        path = self._written()
        self.adapter.seed_cues("1", [])
        ra.save_write_snapshot("1", [], self.snapshot_dir)
        self._make_stale()
        self.assertFalse(self._entry(path)["writtenMatches"])

    def test_a_written_track_says_why_it_is_ready_to_write_again(self):
        path = self._written()
        self.assertIsNone(self._entry(path)["writeReason"])
        doc = hps.load("1", self.store_dir)
        moved = {**VALID_PLAN, "projected_cues": [{"start_seconds": 4.0, "state_bits": "100", "state_scheme": "HARM"}]}
        hps.save_plan("1", moved, doc["fingerprints"], self.store_dir)
        entry = self._entry(path)
        self.assertEqual((entry["wouldWrite"], entry["writeReason"]), (True, "Ya estaba escrito: se mueve 1 cue."))

    def test_a_track_never_written_needs_no_reason(self):
        path = self._written()
        self.adapter.seed_cues("1", [])
        ra.save_write_snapshot("1", [], self.snapshot_dir)
        entry = self._entry(path)
        self.assertEqual((entry["wouldWrite"], entry["writeReason"]), (True, None))

    def test_only_music_planned_after_the_list_was_written_recalculates_on_its_own(self):
        import recalc_baseline_v1 as rcb
        path = self._written()
        self.assertFalse(self._entry(path)["autoRecalc"])  # no list yet: nothing on its own
        self.assertEqual(rcb.ensure(self.store_dir), {"1"})
        hps.save_plan("2", VALID_PLAN, {"content_id": "2"}, self.store_dir)
        self.assertEqual(rcb.ensure(self.store_dir), {"1"})  # written once
        self.assertFalse(self._entry(path)["autoRecalc"])
        self.assertTrue(rcb.recalculates_alone("2", rcb.load(self.store_dir)))

    def test_would_write_is_unknown_when_there_is_no_vigente_plan(self):
        entry = hr.track_entry("1", "Track", "/no/such/file.wav", None, self.adapter, self.store_dir, self.decisions_dir, self.snapshot_dir)
        self.assertIsNone(entry["wouldWrite"])

    def test_manual_edit_makes_the_track_ineligible(self):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"x")
            path = f.name
        try:
            import track_fingerprint_v1 as tf
            fp = tf.compute_fingerprints("1", path, GRID, self.decisions_dir)
            hps.save_plan("1", VALID_PLAN, fp, self.store_dir)
            ra.save_write_snapshot("1", [{"in_ms": 1000, "color": 1, "comment": "PHA 100"}], self.snapshot_dir)
            self.adapter.seed_cues("1", [{"in_ms": 9999, "color": 1, "comment": "PHA 100"}])  # hand-moved
            entry = hr.track_entry("1", "Track", path, GRID, self.adapter, self.store_dir,
                                   self.decisions_dir, self.snapshot_dir)
            self.assertTrue(entry["manualEdit"])
            self.assertFalse(entry["eligible"])
        finally:
            Path(path).unlink()


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name) / "store"
        self.decisions_dir = Path(self._tmp.name) / "decisions"
        self.snapshot_dir = Path(self._tmp.name) / "snapshots"
        self.adapter = ra.FakeRekordboxAdapter()

    def test_pendiente_track_preview_never_crashes(self):
        preview = hr.preview("1", "Track", "/no/such/file.wav", None, self.adapter, self.store_dir,
                             self.decisions_dir, self.snapshot_dir)
        self.assertEqual(preview["writePreview"]["status"], "PENDIENTE_DE_ANALISIS")

    def test_vigente_preview_uses_the_same_dry_run_as_write(self):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"x")
            path = f.name
        try:
            import track_fingerprint_v1 as tf
            fp = tf.compute_fingerprints("1", path, GRID, self.decisions_dir)
            hps.save_plan("1", VALID_PLAN, fp, self.store_dir)
            preview_result = hr.preview("1", "Track", path, GRID, self.adapter, self.store_dir,
                                        self.decisions_dir, self.snapshot_dir)
            write_result = hr.write(["1"], self.store_dir, self.decisions_dir, self.snapshot_dir, self.adapter)
            self.assertEqual(preview_result["writePreview"], write_result["1"])
        finally:
            Path(path).unlink()


class WriteTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name) / "store"
        # 2026-11-10 (real leak found this round): hr.write() -> detect_manual_edit_with_bootstrap() now
        # always bootstraps (the per-cue rule), so leaving snapshot_dir at its real default here would
        # write real files for these fake content_ids too - isolated, even though harmless in content.
        self.snapshot_dir = Path(self._tmp.name) / "snapshot"
        self.adapter = ra.FakeRekordboxAdapter()

    def test_track_with_no_vigente_plan_is_pendiente_never_crashes(self):
        results = hr.write(["999"], self.store_dir, snapshot_dir=self.snapshot_dir, adapter=self.adapter)
        self.assertEqual(results["999"]["status"], "PENDIENTE_DE_ANALISIS")

    def test_only_writes_what_is_vigente_in_a_mixed_batch(self):
        import track_fingerprint_v1 as tf
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"x")
            path = f.name
        try:
            fp = tf.compute_fingerprints("1", path, GRID)
            hps.save_plan("1", VALID_PLAN, fp, self.store_dir)
            results = hr.write(["1", "2"], self.store_dir, snapshot_dir=self.snapshot_dir, adapter=self.adapter)
            self.assertEqual(results["1"]["status"], "WOULD_WRITE")
            self.assertEqual(results["2"]["status"], "PENDIENTE_DE_ANALISIS")
        finally:
            Path(path).unlink()


if __name__ == "__main__":
    unittest.main()
