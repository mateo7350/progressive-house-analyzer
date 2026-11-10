"""review_questions_v1 (2026-11-10, Bloque C8): real candidates from bar_votes+Rekordbox (never just
bar_candidate_anchor alone), a real question only for a real BLOQUEADO track, and the one answer path
writes exclusively through human_decisions_v1. No real audio, no real DB - fakes + temp dirs only."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import review_questions_v1 as rq  # noqa: E402
import harm_plan_store_v1 as hps  # noqa: E402
import human_decisions_v1 as hd  # noqa: E402

FP = {"content_id": "1", "audio_sha256": "a", "grid_fingerprint": "g", "code_fingerprint": "c",
     "decisions_fingerprint": "d"}

CONFLICTO_INFO = {"origin": 2, "o_cur": 2, "bar_status": "conflicto", "message": "escuchá y confirmá",
                  "support": {"bar_candidate_rb": 2, "bar_candidate_anchor": None, "bar_votes": [2, 3]}}

INSUFICIENTE_INFO = {"origin": 10, "o_cur": 10, "bar_status": "insuficiente", "message": "escuchá y confirmá",
                     "support": {"bar_candidate_rb": 10, "bar_candidate_anchor": 11, "bar_votes": [11]}}


class CandidatesForBlockedTests(unittest.TestCase):
    def test_conflicto_never_collapses_to_bar_candidate_anchor_alone(self):
        # 2026-11-10 (Opus correction): bar_candidate_anchor is None here (anchors disagree with each
        # other) - candidates must still show BOTH real votes, never just one.
        cands = rq.candidates_for_blocked(CONFLICTO_INFO, "1", grid_cache_dir=Path("/does/not/exist"))
        residues = sorted(c["bar_residue"] for c in cands)
        self.assertEqual(residues, [2, 3])
        rb_flags = {c["bar_residue"]: c["is_rekordbox"] for c in cands}
        self.assertEqual(rb_flags, {2: True, 3: False})

    def test_label_says_where_each_candidate_comes_from(self):
        # 2026-11-10 (Opus): never a bare number - say WHO backs each candidate.
        cands = rq.candidates_for_blocked(CONFLICTO_INFO, "1", grid_cache_dir=Path("/does/not/exist"))
        by_residue = {c["bar_residue"]: c["label"] for c in cands}
        self.assertIn("Rekordbox", by_residue[2])
        self.assertIn("1 ancla", by_residue[2])
        self.assertIn("1 ancla", by_residue[3])
        self.assertNotIn("Rekordbox", by_residue[3])

    def test_label_includes_the_real_time_when_grid_is_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            grid_dir = Path(tmp)
            grid = [{"time_ms": i * 500, "beat_in_bar": i % 4 + 1} for i in range(40)]
            (grid_dir / "1.json").write_text(json.dumps({"grid": grid}), encoding="utf-8")
            cands = rq.candidates_for_blocked(CONFLICTO_INFO, "1", grid_cache_dir=grid_dir)
            for c in cands:
                self.assertIn("en ", c["label"])
                self.assertIn(c["mmss"], c["label"])

    def test_insuficiente_gives_rekordbox_vs_anchor(self):
        cands = rq.candidates_for_blocked(INSUFICIENTE_INFO, "1", grid_cache_dir=Path("/does/not/exist"))
        residues = sorted(c["bar_residue"] for c in cands)
        self.assertEqual(residues, [10, 11])
        anchor_flags = {c["bar_residue"]: c["is_anchor"] for c in cands}
        self.assertEqual(anchor_flags, {10: False, 11: True})

    def test_origin_beat_is_the_real_nearest_position_to_o_cur(self):
        cands = rq.candidates_for_blocked(CONFLICTO_INFO, "1", grid_cache_dir=Path("/does/not/exist"))
        by_residue = {c["bar_residue"]: c["origin_beat"] for c in cands}
        self.assertEqual(by_residue[2] % 4, 2)
        self.assertEqual(by_residue[3] % 4, 3)

    def test_seconds_present_when_grid_cache_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            grid_dir = Path(tmp)
            grid = [{"time_ms": i * 500, "beat_in_bar": i % 4 + 1} for i in range(40)]
            (grid_dir / "1.json").write_text(json.dumps({"grid": grid}), encoding="utf-8")
            cands = rq.candidates_for_blocked(CONFLICTO_INFO, "1", grid_cache_dir=grid_dir)
            self.assertTrue(all("seconds" in c for c in cands))


class OpenCompasQuestionsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name)

    def test_a_blocked_track_shows_up_with_real_candidates(self):
        hps.save_blocked("1", CONFLICTO_INFO, FP, self.store_dir)
        qs = rq.open_compas_questions(self.store_dir, grid_cache_dir=Path("/does/not/exist"))
        self.assertEqual(len(qs), 1)
        self.assertEqual(qs[0]["content_id"], "1")
        self.assertEqual(sorted(c["bar_residue"] for c in qs[0]["candidates"]), [2, 3])

    def test_fix_grid_option_is_always_present_and_comes_first_in_the_question(self):
        # 2026-11-10 (Opus): "corregí la grilla" is offered as the first option, with its own explanation.
        hps.save_blocked("1", CONFLICTO_INFO, FP, self.store_dir)
        qs = rq.open_compas_questions(self.store_dir, grid_cache_dir=Path("/does/not/exist"))
        q = qs[0]
        self.assertEqual(list(q.keys()).index("fix_grid_option") < list(q.keys()).index("candidates"), True)
        self.assertIn("Corregí la grilla", q["fix_grid_option"]["label"])
        self.assertIn("grilla", q["fix_grid_option"]["explanation"])
        self.assertTrue(len(q["fix_grid_option"]["explanation"]) > 50)

    def test_a_vigente_track_never_shows_up(self):
        hps.save_plan("1", {"blocked": False}, FP, self.store_dir)
        self.assertEqual(rq.open_compas_questions(self.store_dir), [])

    def test_a_fallo_track_never_shows_up(self):
        hps.save_failure("1", "algo roto", FP, self.store_dir)
        self.assertEqual(rq.open_compas_questions(self.store_dir), [])


class AnswerCompasQuestionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name) / "store"
        self.decisions_dir = Path(self._tmp.name) / "decisions"

    def test_answer_writes_exclusively_through_human_decisions_v1(self):
        hps.save_blocked("1", CONFLICTO_INFO, FP, self.store_dir)
        candidates = rq.candidates_for_blocked(CONFLICTO_INFO, "1", grid_cache_dir=Path("/does/not/exist"))
        entry = rq.answer_compas_question("1", 3, candidates, self.store_dir, self.decisions_dir)
        self.assertEqual(entry["kind"], "compas")
        self.assertEqual(entry["grid_beat_index"], next(c["origin_beat"] for c in candidates if c["bar_residue"] == 3))
        self.assertEqual(entry["answer"], "no")  # 3 is not Rekordbox's own vote (2)
        stored = hd.load("1", self.decisions_dir)
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["decision_id"], entry["decision_id"])

    def test_choosing_rekordboxs_own_candidate_answers_si(self):
        hps.save_blocked("1", CONFLICTO_INFO, FP, self.store_dir)
        candidates = rq.candidates_for_blocked(CONFLICTO_INFO, "1", grid_cache_dir=Path("/does/not/exist"))
        entry = rq.answer_compas_question("1", 2, candidates, self.store_dir, self.decisions_dir)
        self.assertEqual(entry["answer"], "si")

    def test_a_bar_residue_not_among_the_real_candidates_is_rejected(self):
        hps.save_blocked("1", CONFLICTO_INFO, FP, self.store_dir)
        candidates = rq.candidates_for_blocked(CONFLICTO_INFO, "1", grid_cache_dir=Path("/does/not/exist"))
        with self.assertRaises(ValueError):
            rq.answer_compas_question("1", 999, candidates, self.store_dir, self.decisions_dir)


class RecomputeOneTrackTests(unittest.TestCase):
    """2026-11-10 (Bloque C8, "corregí la grilla"): the venv-crossing subprocess bridge, tested against a
    FAKE python/script (no real audio, no real .venv) - only the plumbing (command built, args passed,
    exit code/stdout/stderr surfaced, timeout handled) is this function's own job."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.fake_script = Path(self._tmp.name) / "fake_batch.py"

    def test_a_clean_exit_reports_ok_with_stdout(self):
        self.fake_script.write_text(
            "import sys, json\nprint(json.dumps({'run_id': 'x', 'total': 1}))\nsys.exit(0)\n",
            encoding="utf-8")
        result = rq.recompute_one_track("1", python_exe=Path(sys.executable), script=self.fake_script)
        self.assertTrue(result["ok"])
        self.assertEqual(result["returncode"], 0)
        self.assertIn('"run_id"', result["stdout"])
        self.assertFalse(result["timed_out"])

    def test_a_nonzero_exit_reports_not_ok_without_raising(self):
        self.fake_script.write_text("import sys\nsys.exit(1)\n", encoding="utf-8")
        result = rq.recompute_one_track("1", python_exe=Path(sys.executable), script=self.fake_script)
        self.assertFalse(result["ok"])
        self.assertEqual(result["returncode"], 1)

    def test_content_id_and_optional_dirs_are_passed_as_real_arguments(self):
        self.fake_script.write_text(
            "import sys\nprint(' '.join(sys.argv[1:]))\nsys.exit(0)\n", encoding="utf-8")
        result = rq.recompute_one_track("127128717", python_exe=Path(sys.executable), script=self.fake_script,
                                        store_dir=Path("/tmp/store"), decisions_dir=Path("/tmp/dec"))
        self.assertIn("--content-id 127128717", result["stdout"])
        self.assertIn("--store-dir", result["stdout"])
        self.assertIn("--decisions-dir", result["stdout"])
        self.assertIn("--json", result["stdout"])

    def test_a_timeout_is_reported_never_raised(self):
        self.fake_script.write_text("import time\ntime.sleep(5)\n", encoding="utf-8")
        result = rq.recompute_one_track("1", python_exe=Path(sys.executable), script=self.fake_script,
                                        timeout=0.1)
        self.assertFalse(result["ok"])
        self.assertTrue(result["timed_out"])


if __name__ == "__main__":
    unittest.main()
