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
        self.adapter = ra.FakeRekordboxAdapter()

    def test_track_with_no_vigente_plan_is_pendiente_never_crashes(self):
        results = hr.write(["999"], self.store_dir, adapter=self.adapter)
        self.assertEqual(results["999"]["status"], "PENDIENTE_DE_ANALISIS")

    def test_only_writes_what_is_vigente_in_a_mixed_batch(self):
        import track_fingerprint_v1 as tf
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(b"x")
            path = f.name
        try:
            fp = tf.compute_fingerprints("1", path, GRID)
            hps.save_plan("1", VALID_PLAN, fp, self.store_dir)
            results = hr.write(["1", "2"], self.store_dir, adapter=self.adapter)
            self.assertEqual(results["1"]["status"], "WOULD_WRITE")
            self.assertEqual(results["2"]["status"], "PENDIENTE_DE_ANALISIS")
        finally:
            Path(path).unlink()


if __name__ == "__main__":
    unittest.main()
