"""harm_plan_store_v1 (2026-11-02): the store review_api.py's new routes read, and Bloque D will populate."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import harm_plan_store_v1 as hps  # noqa: E402

FP_A = {"content_id": "1", "audio_sha256": "a", "grid_fingerprint": "g", "code_fingerprint": "c",
       "decisions_fingerprint": "d"}


class StatusTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_no_plan_saved_is_pendiente(self):
        result = hps.status("1", FP_A, self.directory)
        self.assertEqual(result["status"], hps.PENDIENTE)

    def test_no_fingerprints_computable_is_pendiente(self):
        result = hps.status("1", None, self.directory)
        self.assertEqual(result["status"], hps.PENDIENTE)

    def test_matching_fingerprints_is_vigente_and_returns_the_plan(self):
        hps.save_plan("1", {"blocked": False}, FP_A, self.directory)
        result = hps.status("1", dict(FP_A), self.directory)
        self.assertEqual(result["status"], hps.VIGENTE)
        self.assertEqual(result["plan"], {"blocked": False})

    def test_changed_audio_is_desactualizado(self):
        hps.save_plan("1", {"blocked": False}, FP_A, self.directory)
        current = dict(FP_A, audio_sha256="different")
        result = hps.status("1", current, self.directory)
        self.assertEqual(result["status"], hps.DESACTUALIZADO)
        self.assertIn("audio_sha256", result["detail"])

    def test_changed_code_is_desactualizado(self):
        hps.save_plan("1", {"blocked": False}, FP_A, self.directory)
        current = dict(FP_A, code_fingerprint="different")
        result = hps.status("1", current, self.directory)
        self.assertEqual(result["status"], hps.DESACTUALIZADO)

    def test_a_saved_failure_is_fallo_with_reason(self):
        hps.save_failure("1", "audio no legible", directory=self.directory)
        result = hps.status("1", FP_A, self.directory)
        self.assertEqual(result["status"], hps.FALLO)
        self.assertEqual(result["detail"], "audio no legible")

    def test_a_blocked_plan_is_bloqueado_with_candidates(self):
        # 2026-11-04 (Bloque D point 1b): compás sin resolver is a real, valid outcome - never FALLO.
        up = {"bar_status": "insuficiente", "message": "escuchá y confirmá",
              "support": {"bar_candidate_rb": 1, "bar_candidate_anchor": 3}}
        hps.save_blocked("1", up, FP_A, self.directory)
        result = hps.status("1", FP_A, self.directory)
        self.assertEqual(result["status"], hps.BLOQUEADO)
        self.assertEqual(result["detail"], "escuchá y confirmá")
        self.assertEqual(result["blocked_info"]["support"]["bar_candidate_anchor"], 3)

    def test_a_blocked_plan_goes_stale_like_any_other_when_fingerprints_change(self):
        up = {"bar_status": "conflicto", "message": "x", "support": {}}
        hps.save_blocked("1", up, FP_A, self.directory)
        current = dict(FP_A, audio_sha256="different")
        result = hps.status("1", current, self.directory)
        self.assertEqual(result["status"], hps.DESACTUALIZADO)

    def test_a_failure_goes_stale_too_when_fingerprints_are_known(self):
        hps.save_failure("1", "algo roto", fingerprints=FP_A, directory=self.directory)
        current = dict(FP_A, code_fingerprint="different")
        result = hps.status("1", current, self.directory)
        self.assertEqual(result["status"], hps.DESACTUALIZADO)

    def test_a_failure_without_fingerprints_never_claims_staleness(self):
        hps.save_failure("1", "audio no legible", directory=self.directory)  # fingerprints=None, as before
        result = hps.status("1", FP_A, self.directory)
        self.assertEqual(result["status"], hps.FALLO)

    def test_second_save_backs_up_the_first(self):
        hps.save_plan("1", {"blocked": False}, FP_A, self.directory)
        hps.save_plan("1", {"blocked": True}, FP_A, self.directory)
        backups = list(self.directory.glob("1.*.bak.json"))
        self.assertEqual(len(backups), 1)


if __name__ == "__main__":
    unittest.main()
