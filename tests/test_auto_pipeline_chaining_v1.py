"""2026-10-05: chaining Melody (melody_segnet_v1) and the other 3 percussion bands into
analyze_new_library_track_v1.py's own automatic pipeline, so a New Library track never needs a
separate manual script - and never fails silently when the chained stage itself fails (review_flags
MELODY_PENDING / RHYTHM_BANDS_PENDING, distinct from "este tema no tiene melodía", which has no flag
at all). Pure unit tests: no real audio, no torch, no master.db.
"""
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts" / "product", ROOT / "scripts" / "rekordbox_writers"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import analyze_new_library_track_v1 as anv1  # noqa: E402
import melody_rule_v1 as mrv1  # noqa: E402
import review_flags as rf  # noqa: E402
import vocal_questions as vq  # noqa: E402


def quadratures(n: int) -> list[dict]:
    return [{"quadrature": i + 1, "start_seconds": i * 32.0, "end_seconds": (i + 1) * 32.0} for i in range(n)]


class StageKickBarsOtherBandsTests(unittest.TestCase):
    """stage_kick_bars now also computes the 3 other percussion bands in the same pass - non-fatal."""

    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.out_dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_other_bands_merged_into_kick_bars_on_success(self):
        qs = quadratures(2)
        with patch.object(anv1, "kick_bar_db", return_value=[[1.0] * 8, [1.0] * 8]), \
             patch.object(anv1, "other_bands_bar_db", return_value={"snare": [[1.0] * 8] * 2, "hats": [[1.0] * 8] * 2, "shaker": [[1.0] * 8] * 2}):
            result, status = anv1.stage_kick_bars(self.out_dir, Path("fake.wav"), qs, force=False)
        self.assertEqual(status["status"], "OK")
        self.assertIn("other_bands_db", result)
        saved = json.loads((self.out_dir / "kick_bars.json").read_text(encoding="utf-8"))
        self.assertIn("other_bands_db", saved)

    def test_other_bands_failure_never_fails_kick_bars(self):
        qs = quadratures(2)
        with patch.object(anv1, "kick_bar_db", return_value=[[1.0] * 8, [1.0] * 8]), \
             patch.object(anv1, "other_bands_bar_db", side_effect=RuntimeError("boom")):
            result, status = anv1.stage_kick_bars(self.out_dir, Path("fake.wav"), qs, force=False)
        self.assertEqual(status["status"], "FAILED")
        self.assertIn("boom", status["error"])
        self.assertNotIn("other_bands_db", result)  # kick_db alone is still usable
        self.assertIn("kick_db", result)
        saved = json.loads((self.out_dir / "kick_bars.json").read_text(encoding="utf-8"))
        self.assertNotIn("other_bands_db", saved)

    def test_cache_with_other_bands_already_present_is_reused_without_recomputing(self):
        qs = quadratures(1)
        (self.out_dir / "kick_bars.json").write_text(json.dumps({
            "schema": "pha_kick_bars_v1", "quadrature_starts": [0.0], "kick_db": [[1.0] * 8], "other_bands_db": {"snare": [[1.0] * 8]},
        }), encoding="utf-8")
        with patch.object(anv1, "kick_bar_db", side_effect=AssertionError("must not recompute")), \
             patch.object(anv1, "other_bands_bar_db", side_effect=AssertionError("must not recompute")):
            result, status = anv1.stage_kick_bars(self.out_dir, Path("fake.wav"), qs, force=False)
        self.assertEqual(status["status"], "OK")
        self.assertIn("other_bands_db", result)

    def test_cache_without_other_bands_reports_failed_without_recomputing(self):
        qs = quadratures(1)
        (self.out_dir / "kick_bars.json").write_text(json.dumps({
            "schema": "pha_kick_bars_v1", "quadrature_starts": [0.0], "kick_db": [[1.0] * 8],
        }), encoding="utf-8")
        with patch.object(anv1, "kick_bar_db", side_effect=AssertionError("must not recompute")), \
             patch.object(anv1, "other_bands_bar_db", side_effect=AssertionError("must not recompute")):
            result, status = anv1.stage_kick_bars(self.out_dir, Path("fake.wav"), qs, force=False)
        self.assertEqual(status["status"], "FAILED")
        self.assertNotIn("other_bands_db", result)


class StageMelodyTests(unittest.TestCase):
    """stage_melody chains melody_segnet_v1 out-of-process (.venv-vocal-separation) - never fatal."""

    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.out_dir = Path(self._tmp.name)
        self._bars_tmp = TemporaryDirectory()
        self.bars_dir = Path(self._bars_tmp.name)

    def tearDown(self):
        self._tmp.cleanup()
        self._bars_tmp.cleanup()

    def test_missing_venv_reports_failed_without_raising(self):
        qs = quadratures(1)
        with patch.object(anv1, "MELODY_PYTHON", Path("Z:/does/not/exist/python.exe")):
            status = anv1.stage_melody(self.out_dir, Path("fake.wav"), qs, "abc123", force=False)
        self.assertEqual(status["status"], "FAILED")
        self.assertIn("does/not/exist", status["error"].replace("\\", "/"))

    def test_worker_success_writes_melody_bars_file(self):
        qs = quadratures(1)

        def fake_run(args, **kwargs):
            out_path = Path(args[4])
            out_path.write_text(json.dumps({"ok": True, "melody": {"schema": mrv1.MELODY_BARS_SCHEMA, "quadrature_starts": [0.0], "quadratures": [{"bars": [0.0] * 8}]}}), encoding="utf-8")
            return type("R", (), {"returncode": 0, "stderr": ""})()

        (self.out_dir / "quadratures.json").write_text(json.dumps({"quadratures": qs}), encoding="utf-8")
        with patch.object(anv1, "MELODY_PYTHON", Path(sys.executable)), \
             patch("subprocess.run", side_effect=fake_run), \
             patch.object(mrv1, "MELODY_BARS_DIR", self.bars_dir):
            status = anv1.stage_melody(self.out_dir, Path("fake.wav"), qs, "abc123", force=False)
        self.assertEqual(status, {"status": "OK"})
        self.assertTrue((self.bars_dir / "pha_abc123.json").is_file())

    def test_worker_reported_failure_is_non_fatal(self):
        qs = quadratures(1)

        def fake_run(args, **kwargs):
            out_path = Path(args[4])
            out_path.write_text(json.dumps({"ok": False, "error": "CFP crashed"}), encoding="utf-8")
            return type("R", (), {"returncode": 1, "stderr": "traceback..."})()

        (self.out_dir / "quadratures.json").write_text(json.dumps({"quadratures": qs}), encoding="utf-8")
        with patch.object(anv1, "MELODY_PYTHON", Path(sys.executable)), \
             patch("subprocess.run", side_effect=fake_run), \
             patch.object(mrv1, "MELODY_BARS_DIR", self.bars_dir):
            status = anv1.stage_melody(self.out_dir, Path("fake.wav"), qs, "abc123", force=False)
        self.assertEqual(status["status"], "FAILED")
        self.assertIn("CFP crashed", status["error"])
        self.assertFalse((self.bars_dir / "pha_abc123.json").is_file())

    def test_timeout_is_non_fatal(self):
        import subprocess
        qs = quadratures(1)
        (self.out_dir / "quadratures.json").write_text(json.dumps({"quadratures": qs}), encoding="utf-8")
        with patch.object(anv1, "MELODY_PYTHON", Path(sys.executable)), \
             patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="x", timeout=900)), \
             patch.object(mrv1, "MELODY_BARS_DIR", self.bars_dir):
            status = anv1.stage_melody(self.out_dir, Path("fake.wav"), qs, "abc123", force=False)
        self.assertEqual(status["status"], "FAILED")
        self.assertIn("timed out", status["error"])

    def test_already_cached_skips_the_worker_entirely(self):
        qs = quadratures(1)
        self.bars_dir.mkdir(parents=True, exist_ok=True)
        (self.bars_dir / "pha_abc123.json").write_text(json.dumps({
            "schema": mrv1.MELODY_BARS_SCHEMA, "quadrature_starts": [0.0], "quadratures": [{"bars": [0.0] * 8}],
        }), encoding="utf-8")
        with patch.object(mrv1, "MELODY_BARS_DIR", self.bars_dir), \
             patch("subprocess.run", side_effect=AssertionError("must not run the worker")):
            status = anv1.stage_melody(self.out_dir, Path("fake.wav"), qs, "abc123", force=False)
        self.assertEqual(status, {"status": "OK"})


class RunNeverFailsOnChainedStagesTests(unittest.TestCase):
    """run() never lets melody/other-bands failures turn final_status into FAILED - see run()'s source."""

    def test_melody_call_is_outside_the_core_pipeline_and_cannot_change_final_status(self):
        src = (ROOT / "scripts" / "product" / "analyze_new_library_track_v1.py").read_text(encoding="utf-8")
        self.assertIn('summary["melody"] = stage_melody(', src)
        # final_status is still derived from memory_cues only, computed BEFORE the melody line
        final_idx = src.index('summary["final_status"] = memory_cues["status"]')
        melody_idx = src.index('summary["melody"] = stage_melody(')
        self.assertLess(melody_idx, final_idx)
        self.assertNotIn('summary["final_status"] = summary["melody"]', src)

    def test_stage_melody_and_stage_kick_bars_never_raise_stage_failed(self):
        src = (ROOT / "scripts" / "product" / "analyze_new_library_track_v1.py").read_text(encoding="utf-8")
        melody_body = src[src.index("def stage_melody"):src.index("def stage_vocal")]
        self.assertNotIn("raise StageFailed", melody_body)
        kick_body = src[src.index("def stage_kick_bars"):src.index("def stage_vocal")]
        self.assertNotIn("raise StageFailed", kick_body)


class VocalQuestionsEvidenceStatusTests(unittest.TestCase):
    """new_contexts() exposes melody_evidence_status/other_bands_status read from THIS run's own summary.json -
    absent (None) for a track analysed before this feature existed, so its flags never change."""

    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _write_track(self, tid: str, extra_summary: dict):
        folder = self.root / tid
        folder.mkdir(parents=True)
        qs = [{"quadrature": 1, "start_seconds": 0.0, "end_seconds": 32.0, "harmonic": 1, "vocal": 0, "rhythm_loaded": 1, "state_bits": "101"}]
        (folder / "three_bit_timeline.json").write_text(json.dumps({"quadratures": qs}), encoding="utf-8")
        (folder / "vocal_native.json").write_text(json.dumps({"native": []}), encoding="utf-8")
        (folder / "summary.json").write_text(json.dumps({"track_id": tid, "audio_path": f"/x/{tid}.wav", **extra_summary}), encoding="utf-8")

    def test_failed_statuses_are_exposed(self):
        self._write_track("t1", {"melody": {"status": "FAILED", "error": "boom"}, "other_bands": {"status": "FAILED", "error": "boom2"}})
        ctxs = {c["track_id"]: c for c in vq.new_contexts(self.root)}
        self.assertEqual(ctxs["t1"]["melody_evidence_status"], "FAILED")
        self.assertEqual(ctxs["t1"]["other_bands_status"], "FAILED")

    def test_ok_statuses_are_exposed(self):
        self._write_track("t2", {"melody": {"status": "OK"}, "other_bands": {"status": "OK"}})
        ctxs = {c["track_id"]: c for c in vq.new_contexts(self.root)}
        self.assertEqual(ctxs["t2"]["melody_evidence_status"], "OK")
        self.assertEqual(ctxs["t2"]["other_bands_status"], "OK")

    def test_a_track_analysed_before_this_feature_has_no_status_at_all(self):
        self._write_track("t3", {})  # no "melody"/"other_bands" keys at all - the pre-2026-10-05 shape
        ctxs = {c["track_id"]: c for c in vq.new_contexts(self.root)}
        self.assertIsNone(ctxs["t3"]["melody_evidence_status"])
        self.assertIsNone(ctxs["t3"]["other_bands_status"])


class ReviewFlagsPendingTests(unittest.TestCase):
    """MELODY_PENDING / RHYTHM_BANDS_PENDING - never a blocker, never set unless the plan says so explicitly."""

    def test_melody_pending_flag(self):
        flags = rf.compute_flags({"cues": [{"start_seconds": 0.0, "state_bits": "000"}], "melody_pending": True}, grid=None, in_rekordbox=False)
        codes = {f["code"] for f in flags}
        self.assertIn("MELODY_PENDING", codes)
        self.assertEqual(next(f for f in flags if f["code"] == "MELODY_PENDING")["severity"], rf.REVIEW)

    def test_rhythm_bands_pending_flag(self):
        flags = rf.compute_flags({"cues": [{"start_seconds": 0.0, "state_bits": "000"}], "rhythm_bands_pending": True}, grid=None, in_rekordbox=False)
        self.assertIn("RHYTHM_BANDS_PENDING", {f["code"] for f in flags})

    def test_absent_by_default(self):
        flags = rf.compute_flags({"cues": [{"start_seconds": 0.0, "state_bits": "000"}]}, grid=None, in_rekordbox=False)
        codes = {f["code"] for f in flags}
        self.assertNotIn("MELODY_PENDING", codes)
        self.assertNotIn("RHYTHM_BANDS_PENDING", codes)


if __name__ == "__main__":
    unittest.main()
