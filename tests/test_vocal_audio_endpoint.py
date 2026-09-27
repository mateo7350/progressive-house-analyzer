"""cmd_vocal_audio_info / cmd_vocal_answer / cmd_vocal_undo input handling: only a track registered in the library
(old_contexts()/new_contexts()) can ever be named, and only an existing audio file is ever resolved - never an
arbitrary client-given path. No master.db, no Rekordbox, no real filesystem scan (contexts are monkeypatched)."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITERS = ROOT / "scripts" / "rekordbox_writers"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WRITERS))

import review_api as api  # noqa: E402
import vocal_questions as vq  # noqa: E402


def isolate_answers_dir(test: unittest.TestCase, directory: Path) -> None:
    """Points vq.ANSWERS_DIR at ``directory`` for this test. vocal_questions resolves the folder at call time, so every
    read and write - including the export_labels() the review_api handlers run after each answer - lands there and
    never in the real data/vocal_answers/."""
    original = vq.ANSWERS_DIR
    vq.ANSWERS_DIR = Path(directory)
    test.addCleanup(lambda: setattr(vq, "ANSWERS_DIR", original))


def make_wav(path: Path) -> None:
    import wave
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * 8000)


class VocalAudioEndpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        isolate_answers_dir(self, Path(self.tmp.name) / "vocal_answers")
        self.wav = Path(self.tmp.name) / "track.wav"
        make_wav(self.wav)
        native = [{"time_start": round(i * 0.05, 3), "time_end": round(i * 0.05 + 0.05, 3), "vocal_score": 0.0} for i in range(400)]
        self.ctx = {"content_id": "REG1", "track_id": None, "track": "Registered Track", "path": str(self.wav), "source": "old",
                    "audio_sha256": "x", "quadratures": [{"quadrature": 1, "start_seconds": 1.0, "end_seconds": 5.0, "harmonic": 1, "rhythm_loaded": 1, "vocal": 0}],
                    "native": native}
        self._orig = (vq.old_contexts, vq.new_contexts)
        vq.old_contexts = lambda *a, **k: [self.ctx]
        vq.new_contexts = lambda *a, **k: []
        self.addCleanup(lambda: setattr(vq, "old_contexts", self._orig[0]))
        self.addCleanup(lambda: setattr(vq, "new_contexts", self._orig[1]))

    def test_registered_track_resolves_to_its_own_real_path(self):
        info = api.cmd_vocal_audio_info({"contentId": "REG1", "quadrature": 1, "pad": 2})
        self.assertTrue(info["ok"])
        self.assertEqual(info["path"], str(self.wav))
        self.assertAlmostEqual(info["startSeconds"], 0.0, places=3)  # 1.0 - 2.0 pad, clamped to 0
        self.assertAlmostEqual(info["quadStartOffset"], 1.0, places=3)

    def test_unregistered_content_id_is_rejected(self):
        with self.assertRaises(api.ApiError) as cm:
            api.cmd_vocal_audio_info({"contentId": "NOT_REGISTERED", "quadrature": 1})
        self.assertEqual(cm.exception.code, "UNKNOWN_TRACK")

    def test_path_traversal_style_content_id_is_rejected_before_any_lookup(self):
        # '/', '\\' and ':' are outside the safe-key charset, so these never even reach the context lookup
        for bad in ("../../etc/passwd", "..\\..\\Windows\\System32", "C:/Windows/System32/cmd.exe"):
            with self.assertRaises(api.ApiError) as cm:
                api.cmd_vocal_audio_info({"contentId": bad, "quadrature": 1})
            self.assertEqual(cm.exception.code, "BAD_KEY")

    def test_safe_charset_but_unregistered_content_id_is_unknown_track(self):
        with self.assertRaises(api.ApiError) as cm:
            api.cmd_vocal_audio_info({"contentId": "some-other-track-id", "quadrature": 1})
        self.assertEqual(cm.exception.code, "UNKNOWN_TRACK")

    def test_nonexistent_quadrature_is_rejected(self):
        with self.assertRaises(api.ApiError) as cm:
            api.cmd_vocal_audio_info({"contentId": "REG1", "quadrature": 99})
        self.assertEqual(cm.exception.code, "BAD_QUADRATURE")

    def test_registered_track_whose_file_is_missing_is_rejected(self):
        self.wav.unlink()
        with self.assertRaises(api.ApiError) as cm:
            api.cmd_vocal_audio_info({"contentId": "REG1", "quadrature": 1})
        self.assertEqual(cm.exception.code, "NO_AUDIO")

    def test_registered_track_with_a_non_audio_extension_is_rejected(self):
        self.ctx["path"] = str(Path(self.tmp.name) / "track.txt")
        Path(self.ctx["path"]).write_text("not audio", encoding="utf-8")
        with self.assertRaises(api.ApiError) as cm:
            api.cmd_vocal_audio_info({"contentId": "REG1", "quadrature": 1})
        self.assertEqual(cm.exception.code, "NO_AUDIO")

    def test_pad_is_clamped_to_0_10_seconds(self):
        info = api.cmd_vocal_audio_info({"contentId": "REG1", "quadrature": 1, "pad": 999})
        self.assertAlmostEqual(info["startSeconds"], 0.0, places=3)  # 1.0 - 10 (clamped), clamped again to 0

    def test_full_streams_the_whole_track_from_zero_ignoring_pad(self):
        info = api.cmd_vocal_audio_info({"contentId": "REG1", "quadrature": 1, "pad": 2, "full": True})
        self.assertTrue(info["ok"])
        self.assertEqual(info["path"], str(self.wav))
        self.assertEqual(info["startSeconds"], 0.0)
        self.assertGreater(info["durationSeconds"], 3600)  # generous upper bound - ffmpeg just stops at EOF
        self.assertAlmostEqual(info["quadStartOffset"], 1.0, places=3)  # still reports where the quadrature falls

    def test_full_false_or_absent_keeps_the_normal_pad_bounded_clip(self):
        for payload in ({"contentId": "REG1", "quadrature": 1}, {"contentId": "REG1", "quadrature": 1, "full": False}):
            info = api.cmd_vocal_audio_info(payload)
            self.assertLess(info["durationSeconds"], 3600)

    def test_path_never_taken_from_the_request_itself(self):
        info = api.cmd_vocal_audio_info({"contentId": "REG1", "quadrature": 1, "path": "C:/evil.wav"})
        self.assertEqual(info["path"], str(self.wav))  # the "path" field in the request body is simply ignored


class VocalAnswerEndpointRejectsUnregisteredTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        isolate_answers_dir(self, Path(self.tmp.name))
        self._orig = (vq.old_contexts, vq.new_contexts)
        vq.old_contexts = lambda *a, **k: []
        vq.new_contexts = lambda *a, **k: []
        self.addCleanup(lambda: setattr(vq, "old_contexts", self._orig[0]))
        self.addCleanup(lambda: setattr(vq, "new_contexts", self._orig[1]))

    def test_answer_for_unregistered_track_is_rejected(self):
        with self.assertRaises(api.ApiError) as cm:
            api.cmd_vocal_answer({"contentId": "GHOST", "quadrature": 1, "respuesta": "si"})
        self.assertEqual(cm.exception.code, "UNKNOWN_TRACK")

    def test_undo_for_unregistered_track_is_rejected(self):
        with self.assertRaises(api.ApiError) as cm:
            api.cmd_vocal_undo({"contentId": "GHOST", "quadrature": 1})
        self.assertEqual(cm.exception.code, "UNKNOWN_TRACK")


class VocalBatchEndpointTests(unittest.TestCase):
    """cmd_vocal_batch_answer/undo apply ONLY the exact quadratures given - they never discover siblings themselves;
    that is strictly the frontend's job, after the user has seen the list and confirmed it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        native = [{"time_start": round(i * 0.05, 3), "time_end": round(i * 0.05 + 0.05, 3), "vocal_score": 0.0} for i in range(2000)]
        self.ctx = {"content_id": "BATCH1", "track_id": None, "track": "Batch Track", "path": "x.wav", "source": "old", "audio_sha256": "x",
                    "quadratures": [{"quadrature": i + 1, "start_seconds": i * 15.7, "end_seconds": (i + 1) * 15.7, "harmonic": 1, "rhythm_loaded": 1, "vocal": 0} for i in range(5)],
                    "native": native}
        self._orig = (vq.old_contexts, vq.new_contexts)
        vq.old_contexts = lambda *a, **k: [self.ctx]
        vq.new_contexts = lambda *a, **k: []

        def restore():
            vq.old_contexts, vq.new_contexts = self._orig[0], self._orig[1]

        self.addCleanup(restore)
        isolate_answers_dir(self, self.dir)

    def test_batch_answer_applies_exactly_the_given_list_no_more_no_less(self):
        result = api.cmd_vocal_batch_answer({"contentId": "BATCH1", "quadratures": [1, 3], "respuesta": "si"})
        self.assertTrue(result["ok"])
        self.assertEqual(sorted(result["quadratures"]), [1, 3])
        doc = vq.load_answers("BATCH1", self.dir)
        self.assertEqual({a["quadrature"] for a in doc["answers"]}, {1, 3})  # quadratures 2, 4, 5 untouched

    def test_batch_answer_rejects_a_quadrature_that_does_not_exist_on_this_track(self):
        with self.assertRaises(api.ApiError) as cm:
            api.cmd_vocal_batch_answer({"contentId": "BATCH1", "quadratures": [1, 999], "respuesta": "si"})
        self.assertEqual(cm.exception.code, "BAD_QUADRATURE")
        self.assertEqual(vq.load_answers("BATCH1", self.dir)["answers"], [])  # all-or-nothing: quadrature 1 was NOT saved either

    def test_batch_answer_rejects_missing_or_empty_list(self):
        for bad in ({"contentId": "BATCH1", "respuesta": "si"}, {"contentId": "BATCH1", "quadratures": [], "respuesta": "si"}):
            with self.assertRaises(api.ApiError) as cm:
                api.cmd_vocal_batch_answer(bad)
            self.assertEqual(cm.exception.code, "BAD_QUADRATURE")

    def test_batch_undo_undoes_only_the_given_quadratures(self):
        api.cmd_vocal_batch_answer({"contentId": "BATCH1", "quadratures": [1, 2, 3], "respuesta": "no"})
        result = api.cmd_vocal_batch_undo({"contentId": "BATCH1", "quadratures": [1, 2]})
        self.assertTrue(result["ok"])
        self.assertEqual(sorted(result["undone"]), [1, 2])
        doc = vq.load_answers("BATCH1", self.dir)
        self.assertEqual({a["quadrature"] for a in doc["answers"]}, {3})

    def test_batch_endpoints_reject_unregistered_track(self):
        for fn, payload in ((api.cmd_vocal_batch_answer, {"contentId": "GHOST", "quadratures": [1], "respuesta": "si"}),
                            (api.cmd_vocal_batch_undo, {"contentId": "GHOST", "quadratures": [1]})):
            with self.assertRaises(api.ApiError) as cm:
                fn(payload)
            self.assertEqual(cm.exception.code, "UNKNOWN_TRACK")

    def test_answers_and_labels_export_stay_in_the_temp_dir_never_the_real_data_folder(self):
        # Regression: the handlers re-export labels_export.csv after every answer; that export used to fall back to
        # the real data/vocal_answers/ (default bound at import time) and overwrite the user's CSV with this fake track.
        real_csv = ROOT / "data" / "vocal_answers" / "labels_export.csv"
        before = real_csv.read_bytes() if real_csv.is_file() else None
        api.cmd_vocal_batch_answer({"contentId": "BATCH1", "quadratures": [1, 3], "respuesta": "si"})
        api.cmd_vocal_batch_undo({"contentId": "BATCH1", "quadratures": [1]})
        exported = self.dir / "labels_export.csv"
        self.assertTrue(exported.is_file())
        self.assertIn("Batch Track", exported.read_text(encoding="utf-8"))
        self.assertEqual(before, real_csv.read_bytes() if real_csv.is_file() else None)

    def test_siblings_endpoint_never_writes_an_answer_itself(self):
        result = api.cmd_vocal_siblings({"contentId": "BATCH1", "quadrature": 1})
        self.assertTrue(result["ok"])
        self.assertEqual(vq.load_answers("BATCH1", self.dir)["answers"], [])  # reading candidates changes nothing


if __name__ == "__main__":
    unittest.main()
