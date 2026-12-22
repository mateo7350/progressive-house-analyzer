"""review_questions_v1 (2026-11-10, Bloque C8): real candidates from bar_votes+Rekordbox (never just
bar_candidate_anchor alone), a real question only for a real BLOQUEADO track, and the one answer path
writes exclusively through human_decisions_v1. No real audio, no real DB - fakes + temp dirs only."""
import json
import sys
import tempfile
import unittest
from unittest import mock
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


PHRASE_CONFLICT_UNIFIED_PHASE = {"origin": 8, "o_cur": 8, "bar_status": "confirmado",
                                 "phrase_status": "conflicto", "message": "escuchá y confirmá la frase",
                                 "support": {"phrase_votes": [0, 8]}}


class CandidatesForPhraseConflictTests(unittest.TestCase):
    def test_every_distinct_vote_becomes_a_candidate(self):
        cands = rq.candidates_for_phrase_conflict(PHRASE_CONFLICT_UNIFIED_PHASE, "1",
                                                   grid_cache_dir=Path("/does/not/exist"))
        self.assertEqual(sorted(c["phrase_residue"] for c in cands), [0, 8])

    def test_origin_beat_is_nearest_to_the_already_confirmed_bar_origin(self):
        cands = rq.candidates_for_phrase_conflict(PHRASE_CONFLICT_UNIFIED_PHASE, "1",
                                                   grid_cache_dir=Path("/does/not/exist"))
        by_residue = {c["phrase_residue"]: c["origin_beat"] for c in cands}
        self.assertEqual(by_residue[8], 8)  # bar_origin itself already has residue 8 mod 16
        self.assertEqual(by_residue[0] % 16, 0)

    def test_no_rekordbox_concept_at_phrase_level_label_is_anchor_only(self):
        cands = rq.candidates_for_phrase_conflict(PHRASE_CONFLICT_UNIFIED_PHASE, "1",
                                                   grid_cache_dir=Path("/does/not/exist"))
        for c in cands:
            self.assertNotIn("Rekordbox", c["label"])
            self.assertIn("ancla", c["label"])


class OpenFraseQuestionsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name)

    def test_a_vigente_track_with_phrase_conflicto_shows_up(self):
        hps.save_plan("1", {"blocked": False, "unified_phase": PHRASE_CONFLICT_UNIFIED_PHASE}, FP, self.store_dir)
        qs = rq.open_frase_questions(self.store_dir, grid_cache_dir=Path("/does/not/exist"))
        self.assertEqual(len(qs), 1)
        self.assertEqual(qs[0]["content_id"], "1")
        self.assertEqual(qs[0]["kind"], "frase")
        self.assertEqual(sorted(c["phrase_residue"] for c in qs[0]["candidates"]), [0, 8])

    def test_a_vigente_track_with_phrase_confirmado_never_shows_up(self):
        confirmado = {**PHRASE_CONFLICT_UNIFIED_PHASE, "phrase_status": "confirmado"}
        hps.save_plan("1", {"blocked": False, "unified_phase": confirmado}, FP, self.store_dir)
        self.assertEqual(rq.open_frase_questions(self.store_dir), [])

    def test_a_blocked_compas_track_never_shows_up_as_a_frase_question(self):
        # a BLOQUEADO track has no plan["unified_phase"] at all (plan is None) - must never crash or
        # mistakenly surface here, frase questions only ever come from a real VIGENTE plan.
        hps.save_blocked("1", CONFLICTO_INFO, FP, self.store_dir)
        self.assertEqual(rq.open_frase_questions(self.store_dir), [])

    def test_a_fallo_track_never_shows_up(self):
        hps.save_failure("1", "algo roto", FP, self.store_dir)
        self.assertEqual(rq.open_frase_questions(self.store_dir), [])


class AnswerFraseQuestionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name) / "store"
        self.decisions_dir = Path(self._tmp.name) / "decisions"

    def test_answer_writes_exclusively_through_human_decisions_v1_as_kind_frase(self):
        hps.save_plan("1", {"blocked": False, "unified_phase": PHRASE_CONFLICT_UNIFIED_PHASE}, FP, self.store_dir)
        candidates = rq.candidates_for_phrase_conflict(PHRASE_CONFLICT_UNIFIED_PHASE, "1",
                                                        grid_cache_dir=Path("/does/not/exist"))
        entry = rq.answer_frase_question("1", 0, candidates, self.store_dir, self.decisions_dir)
        self.assertEqual(entry["kind"], "frase")
        self.assertEqual(entry["answer"], "no")  # no Rekordbox vote to ever agree with at phrase level
        stored = hd.load("1", self.decisions_dir)
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["decision_id"], entry["decision_id"])

    def test_a_phrase_residue_not_among_the_real_candidates_is_rejected(self):
        hps.save_plan("1", {"blocked": False, "unified_phase": PHRASE_CONFLICT_UNIFIED_PHASE}, FP, self.store_dir)
        candidates = rq.candidates_for_phrase_conflict(PHRASE_CONFLICT_UNIFIED_PHASE, "1",
                                                        grid_cache_dir=Path("/does/not/exist"))
        with self.assertRaises(ValueError):
            rq.answer_frase_question("1", 999, candidates, self.store_dir, self.decisions_dir)


SECTION_VOTE = {"status": "majority", "residue": 4, "marks": [
    {"tipo": "intro_buildup", "seconds": 24.0, "beat_index": 36}, {"tipo": "buildup_main", "seconds": 56.0, "beat_index": 68},
    {"tipo": "main_builddown", "seconds": 88.0, "beat_index": 100}, {"tipo": "builddown_outro", "seconds": 124.0, "beat_index": 120}],
    "dissenters": [{"index": 3, "tipo": "builddown_outro", "seconds": 124.0, "beat_index": 120, "bars_from_phrase_start": 2,
                    "question": "Esta marca está a 2 compases de un inicio de frase, ¿la frase arranca acá?"}]}
CONFIRMADO = {"origin": 8, "o_cur": 8, "bar_status": "confirmado", "phrase_status": "confirmado", "message": "", "support": {}}


class SectionMarksFraseQuestionTests(unittest.TestCase):
    """2026-12-10 (Secciones con hot cues, step 1): ONE section mark disagrees with the other marks about where the phrase starts ->
    a normal frase question ("¿la frase arranca acá?"): same decision kind, same consumer, same close/undo as any frase question."""
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name) / "store"
        self.decisions_dir = Path(self._tmp.name) / "decisions"
        self.nogrid = Path("/does/not/exist")

    def _save(self, vote=SECTION_VOTE, unified=CONFIRMADO):
        plan = {"blocked": False, "unified_phase": unified}
        if vote is not None:
            plan["section_phrase_vote"] = vote
        hps.save_plan("1", plan, FP, self.store_dir)

    def _qs(self):
        return rq.open_frase_questions(self.store_dir, self.nogrid, self.decisions_dir)

    def test_the_odd_mark_opens_a_frase_question_with_both_answers(self):
        self._save()
        qs = self._qs()
        self.assertEqual((len(qs), qs[0]["kind"], qs[0]["source"]), (1, "frase", "marcas"))
        self.assertIn("¿la frase arranca acá?", qs[0]["message"])
        self.assertEqual(sorted(c["phrase_residue"] for c in qs[0]["candidates"]), [4, 8])  # the others' residue / the odd mark's (120 % 16)
        self.assertEqual({c["origin_beat"] for c in qs[0]["candidates"]}, {36, 120})
        labels = " | ".join(c["label"] for c in qs[0]["candidates"])
        self.assertIn("las otras 3 marcas", labels)
        self.assertIn("Build Down", labels)

    def test_no_odd_mark_means_no_question(self):
        self._save({"status": "agree", "residue": 4, "dissenters": [], "marks": []})
        self.assertEqual(self._qs(), [])
        self._save(None)
        self.assertEqual(self._qs(), [])

    def test_a_real_phrase_conflict_wins_and_keeps_its_own_candidates(self):
        self._save(unified=PHRASE_CONFLICT_UNIFIED_PHASE)
        qs = self._qs()
        self.assertEqual((len(qs), qs[0]["source"]), (1, "conflicto"))
        self.assertEqual(sorted(c["phrase_residue"] for c in qs[0]["candidates"]), [0, 8])

    def test_answering_closes_it_through_the_ordinary_frase_decision_and_undo_reopens_it(self):
        self._save()
        cands = self._qs()[0]["candidates"]
        entry = rq.answer_frase_question("1", 8, cands, self.store_dir, self.decisions_dir)  # "yes, the phrase starts at the odd mark"
        stored = hd.load("1", self.decisions_dir)
        self.assertEqual((entry["kind"], stored[0]["kind"], stored[0]["grid_beat_index"] % 16), ("frase", "frase", 8))
        self.assertEqual(self._qs(), [])  # closed by the answer
        hd.revoke_last("1", self.decisions_dir)
        self.assertEqual(len(self._qs()), 1)  # Deshacer: the question comes back

    def test_no_se_puede_closes_it_without_moving_anything(self):
        self._save()
        entry = rq.answer_frase_unknown("1", self.store_dir, self.decisions_dir)
        self.assertEqual(entry["answer"], "no_se_puede")
        self.assertEqual(self._qs(), [])

    def test_a_track_with_neither_source_cannot_be_answered_as_unknown(self):
        self._save(None)
        with self.assertRaises(ValueError):
            rq.answer_frase_unknown("1", self.store_dir, self.decisions_dir)

    def test_the_dudas_envelope_carries_it_as_a_frase_question_with_the_message(self):
        self._save()
        qs = rq.open_dudas_questions(self.store_dir, self.decisions_dir, self.nogrid, kind="frase")
        self.assertEqual((len(qs), qs[0]["kind"]), (1, "frase"))
        self.assertIn("la frase arranca acá", qs[0]["detail"])
        self.assertEqual(qs[0]["message"], rq.QUESTION_PROMPT["frase"])  # the usual frase question...
        self.assertIn("Build Down", qs[0]["context"])  # ...explained by WHICH mark is the odd one
        self.assertIn("2 compases", qs[0]["context"])
        self.assertEqual(len(qs[0]["candidates"]), 2)


class RecomputeWaitsForTheBatchTests(unittest.TestCase):
    """2026-12-13: an answer given while the background planner holds the batch lock waits, never fails."""

    def test_a_busy_lock_is_waited_for(self):
        with tempfile.TemporaryDirectory() as d:
            script = Path(d) / "busy_twice.py"
            script.write_text("import sys\nfrom pathlib import Path\np = Path(__file__).with_name('n')\n"
                              "n = int(p.read_text()) if p.is_file() else 0\np.write_text(str(n + 1))\n"
                              "if n < 2:\n    sys.exit('harm_write_v1.AnotherRunInProgress: busy')\n", encoding="utf-8")
            with mock.patch.object(rq, "BATCH_BUSY_RETRY_SECONDS", 0):
                res = rq.recompute_one_track("1", python_exe=Path(sys.executable), script=script)
            self.assertTrue(res["ok"])
            self.assertEqual((Path(d) / "n").read_text(), "3")


class OpenCueConflictQuestionsTests(unittest.TestCase):
    """2026-11-11 (Opus checkpoint, point 2 - real gap found: Behind The Wheel/108424102 had 3 real
    cue-decision conflicts that only ever flipped a decision's consumed_status to "conflicto" - invisible
    bookkeeping, confirmed never surfaced anywhere in Review). harm_library_batch_v1.process_track() now
    persists the real conflicts list onto the plan itself - this is the Review-facing surface for it."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name)

    def test_a_track_with_real_conflicts_shows_up(self):
        conflict = [{"kind": "delete_overridden", "human_time": 100.0, "new_cue_time": 103.0, "deleted_on": "2026-12-12T10:00:00"}]
        hps.save_plan("1", {"blocked": False, "human_cue_decision_conflicts": conflict}, FP, self.store_dir)
        qs = rq.open_cue_conflict_questions(self.store_dir)
        self.assertEqual(len(qs), 1)
        self.assertEqual(qs[0]["content_id"], "1")
        self.assertEqual(qs[0]["kind"], "cue_conflict")
        self.assertIn("borrado", qs[0]["conflicts"][0]["label"])

    def test_a_track_with_no_conflicts_never_shows_up(self):
        hps.save_plan("1", {"blocked": False, "human_cue_decision_conflicts": []}, FP, self.store_dir)
        self.assertEqual(rq.open_cue_conflict_questions(self.store_dir), [])

    def test_an_older_plan_with_no_such_field_at_all_never_crashes(self):
        hps.save_plan("1", {"blocked": False}, FP, self.store_dir)
        self.assertEqual(rq.open_cue_conflict_questions(self.store_dir), [])

    def test_a_blocked_track_never_shows_up(self):
        hps.save_blocked("1", CONFLICTO_INFO, FP, self.store_dir)
        self.assertEqual(rq.open_cue_conflict_questions(self.store_dir), [])

    def test_a_conflict_from_the_old_reader_is_never_asked_nor_answered(self):
        conflict = [{"kind": "delete_overridden", "human_time": 100.0, "new_cue_time": 103.0}]
        hps.save_plan("1", {"blocked": False, "human_cue_decision_conflicts": conflict}, FP, self.store_dir)
        self.assertEqual(rq.open_cue_conflict_questions(self.store_dir), [])
        with tempfile.TemporaryDirectory() as d, self.assertRaises(ValueError):
            rq.answer_cue_conflict("1", 100.0, "mantener_borrado", self.store_dir, Path(d))

    def test_a_moved_cue_or_old_phase_shift_is_a_note_never_a_question(self):
        conflicts = [{"kind": "move_or_pin_not_reconciled", "human_time": 50.0, "override": {}},
                     {"kind": "legacy_phase_override_not_reconciled"}]
        hps.save_plan("1", {"blocked": False, "human_cue_decision_conflicts": conflicts}, FP, self.store_dir)
        self.assertEqual(rq.open_cue_conflict_questions(self.store_dir), [])

    def test_answering_records_one_closed_cue_decision_per_choice(self):
        conflict = [{"kind": "delete_overridden", "human_time": 100.0, "new_cue_time": 103.0, "deleted_on": "2026-12-12T10:00:00"}]
        hps.save_plan("1", {"blocked": False, "human_cue_decision_conflicts": conflict}, FP, self.store_dir)
        with tempfile.TemporaryDirectory() as d:
            entry = rq.answer_cue_conflict("1", 100.0, "mantener_borrado", self.store_dir, Path(d))
            self.assertTrue(entry["closes"])
            self.assertEqual(rq.hd.cue_conflict_resolutions("1", Path(d))[0]["answer"], "mantener_borrado")
            with self.assertRaises(ValueError):
                rq.answer_cue_conflict("1", 100.0, "no_se", self.store_dir, Path(d))
            with self.assertRaises(ValueError):
                rq.answer_cue_conflict("1", 777.0, "aceptar_nuevo", self.store_dir, Path(d))  # not an open conflict


VOCAL_PLAN = {"blocked": False,
             "windows": [{"quadrature": 1, "start_seconds": 0.0, "end_seconds": 16.0},
                        {"quadrature": 2, "start_seconds": 16.0, "end_seconds": 32.0},
                        {"quadrature": 3, "start_seconds": 32.0, "end_seconds": 48.0}],
             "vocal_meta": [{"quadrature": 1, "real_coverage": 0.0, "vocal": 0},   # obvious no-vocal
                           {"quadrature": 2, "real_coverage": 0.45, "vocal": 1},  # uncertain, near 0.40
                           {"quadrature": 3, "real_coverage": 0.95, "vocal": 1}]}  # obvious vocal


class OpenVocalQuestionsTests(unittest.TestCase):
    """2026-11-11 (Opus checkpoint, point 6 - mate's decision: sí). Only genuinely uncertain quadratures
    (real_coverage near post_vocal_v2's own 0.40 threshold) get asked - never an obvious case, never one
    already answered."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name) / "store"
        self.decisions_dir = Path(self._tmp.name) / "decisions"

    def test_only_the_uncertain_quadrature_is_asked(self):
        hps.save_plan("1", VOCAL_PLAN, FP, self.store_dir)
        qs = rq.open_vocal_questions(self.store_dir, self.decisions_dir)
        self.assertEqual(len(qs), 1)
        self.assertEqual(qs[0]["quadrature"], 2)
        self.assertEqual(qs[0]["start_seconds"], 16.0)
        self.assertEqual(qs[0]["end_seconds"], 32.0)

    def test_an_already_answered_window_is_never_asked_again(self):
        hps.save_plan("1", VOCAL_PLAN, FP, self.store_dir)
        hd.record("1", "voz", grid_beat_index=0, seconds=16.0, end_seconds=32.0, plan_origin=0, question="q",
                 answer="si", directory=self.decisions_dir)
        self.assertEqual(rq.open_vocal_questions(self.store_dir, self.decisions_dir), [])

    def test_a_blocked_track_never_shows_up(self):
        hps.save_blocked("1", CONFLICTO_INFO, FP, self.store_dir)
        self.assertEqual(rq.open_vocal_questions(self.store_dir, self.decisions_dir), [])


class OldAnswerVoiceQuestionsTests(unittest.TestCase):
    """2026-12-07 final voice policy: an OLD-era answer that contradicts the automatic voice in the doubt zone becomes a Dudas
    question (the plan lists it in human_vocal_questions) with the old answer as context; a newer answer closes it."""
    ENTRY = {"quadrature": 2, "start_seconds": 16.0, "end_seconds": 32.0, "automatic_vocal": 0, "real_coverage": 0.35,
             "answers": [{"start": 14.0, "end": 32.0, "vocal": 1}]}

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name) / "store"
        self.decisions_dir = Path(self._tmp.name) / "decisions"
        plan = {**VOCAL_PLAN, "human_vocal_questions": [self.ENTRY],
                "vocal_meta": [{"quadrature": 1, "real_coverage": 0.0, "vocal": 0}, {"quadrature": 2, "real_coverage": 0.35, "vocal": 0},
                               {"quadrature": 3, "real_coverage": 0.95, "vocal": 1}],
                "rows": [{"quadrature": q, "state_bits": b} for q, b in ((1, "000"), (2, "010"), (3, "010"))]}
        hps.save_plan("1", plan, FP, self.store_dir)
        hd.record("1", "voz", 0, 14.0, 0, "q", "si", end_seconds=32.0, directory=self.decisions_dir, source="vocal_answers_migration_v1")

    def test_the_old_answer_is_asked_again_with_the_old_answer_as_context(self):
        qs = rq.open_vocal_questions(self.store_dir, self.decisions_dir)
        self.assertEqual([q["quadrature"] for q in qs], [2])
        self.assertIn("dijiste «hay voz» en 0:14–0:32", qs[0]["context"])
        self.assertEqual(qs[0]["current_vocal"], 1)  # what the plan uses today (the old answer) until the person answers

    def test_a_newer_answer_closes_the_question(self):
        hd.record("1", "voz", 0, 16.0, 0, "q", "no", end_seconds=32.0, directory=self.decisions_dir)
        self.assertEqual(rq.open_vocal_questions(self.store_dir, self.decisions_dir), [])

    def test_the_question_text_is_the_official_definition(self):
        self.assertEqual(rq.vcp.VOICE_QUESTION_TEXT, "¿Hay algo cantado que chocaría con otra voz? (Los recortes cortos no cuentan.)")


class AnswerUnknownTests(unittest.TestCase):
    """2026-12-07: "No se puede saber" in the Dudas tab - the same closing answer the terminal command always had
    (human_decisions_v1.CLOSING_ANSWERS), with the conservative default each kind adopts."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name) / "store"
        self.decisions_dir = Path(self._tmp.name) / "decisions"

    def test_compas_closes_with_rekordboxs_own_origin_as_the_conservative_default(self):
        hps.save_blocked("1", CONFLICTO_INFO, FP, self.store_dir)
        rekordbox_origin = next(c["origin_beat"] for c in rq.candidates_for_blocked(CONFLICTO_INFO, "1", grid_cache_dir=Path("/does/not/exist")) if c["is_rekordbox"])
        entry = rq.answer_compas_unknown("1", self.store_dir, self.decisions_dir, grid_cache_dir=Path("/does/not/exist"))
        self.assertEqual((entry["kind"], entry["answer"], entry["closes"]), ("compas", "no_se_puede", True))
        self.assertEqual(entry["conservative_default"], "resolver_origin")
        self.assertEqual(entry["grid_beat_index"], rekordbox_origin)  # what the resolver reads as the human residue

    def test_frase_closes_keeping_the_plans_current_origin_never_residue_zero(self):
        hps.save_plan("1", {"blocked": False, "unified_phase": PHRASE_CONFLICT_UNIFIED_PHASE}, FP, self.store_dir)
        entry = rq.answer_frase_unknown("1", self.store_dir, self.decisions_dir)
        self.assertEqual((entry["kind"], entry["answer"], entry["closes"]), ("frase", "no_se_puede", True))
        self.assertEqual(entry["grid_beat_index"], PHRASE_CONFLICT_UNIFIED_PHASE["origin"])  # the old terminal "x" wrote 0

    def test_frase_without_an_open_question_is_refused(self):
        hps.save_plan("1", {"blocked": False, "unified_phase": {"origin": 8, "phrase_status": "confirmado"}}, FP, self.store_dir)
        with self.assertRaises(ValueError):
            rq.answer_frase_unknown("1", self.store_dir, self.decisions_dir)

    def test_voz_closes_the_question_and_keeps_the_automatic_detection(self):
        entry = rq.answer_vocal_question("1", 16.0, 32.0, "no_se_puede", self.decisions_dir)
        self.assertEqual((entry["answer"], entry["closes"], entry["conservative_default"]), ("no_se_puede", True, "deteccion_automatica"))
        # closed -> never asked again, and it is not a vocal verdict anyone consumes
        hps.save_plan("1", VOCAL_PLAN, FP, self.store_dir)
        self.assertEqual(rq.open_vocal_questions(self.store_dir, self.decisions_dir), [])

    def test_every_kind_declares_its_options_and_only_known_kinds(self):
        self.assertEqual(set(rq.QUESTION_OPTIONS), set(rq.QUESTION_KINDS))
        for kind in ("compas", "frase", "voz"):
            self.assertIn("no_se_puede", rq.QUESTION_OPTIONS[kind])
        self.assertNotIn("no_se_puede", rq.QUESTION_OPTIONS["cue_conflict"])  # display-only
        self.assertIn("fix_grid", rq.QUESTION_OPTIONS["compas"])


class AnswerVocalQuestionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.decisions_dir = Path(self._tmp.name)

    def test_answer_writes_exclusively_through_human_decisions_v1_as_kind_voz(self):
        entry = rq.answer_vocal_question("1", 16.0, 32.0, "si", self.decisions_dir)
        self.assertEqual(entry["kind"], "voz")
        self.assertEqual(entry["answer"], "si")
        self.assertTrue(entry["closes"])
        stored = hd.load("1", self.decisions_dir)
        self.assertEqual(len(stored), 1)

    def test_the_old_consumer_reads_this_new_answer_the_same_way_as_a_migrated_one(self):
        """The real point of point 6: reuse the EXISTING consumer, never a second one."""
        try:
            import harm_library_batch_v1 as hlb
        except ImportError:
            self.skipTest("harm_library_batch_v1 not importable here (.venv, not .venv-rekordbox-audit)")
        rq.answer_vocal_question("1", 16.0, 32.0, "no", self.decisions_dir)
        answers, closed = hlb.human_voz_answers("1", self.decisions_dir)
        self.assertEqual(answers, [{"start": 16.0, "end": 32.0, "vocal": 0, "legacy": False}])  # a new answer is never legacy
        self.assertEqual(len(closed), 1)

    def test_an_invalid_answer_is_rejected(self):
        with self.assertRaises(ValueError):
            rq.answer_vocal_question("1", 16.0, 32.0, "tal vez", self.decisions_dir)


SECTION_PLAN = {"blocked": False,
               "windows": [{"quadrature": 1, "start_seconds": 0.0, "end_seconds": 16.0},
                          {"quadrature": 2, "start_seconds": 16.0, "end_seconds": 32.0}],
               "section_plan": {"boundaries": [{"tipo": "intro_buildup", "seconds": 16.0, "bar_seconds": 16.0}],
                                "order_conflict": False}}


class AnswerSectionQuestionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.decisions_dir = Path(self._tmp.name)

    def test_marcado_writes_exclusively_through_human_decisions_v1_as_kind_seccion(self):
        entry = rq.answer_section_question("1", "buildup_main", "marcado", seconds=48.0,
                                           decisions_dir=self.decisions_dir)
        self.assertEqual(entry["kind"], "seccion")
        self.assertEqual(entry["tipo"], "buildup_main")
        self.assertEqual(entry["answer"], "marcado")
        self.assertEqual(entry["seconds"], 48.0)
        self.assertTrue(entry["closes"])

    def test_no_existe_does_not_require_seconds(self):
        entry = rq.answer_section_question("1", "buildup_main", "no_existe", decisions_dir=self.decisions_dir)
        self.assertEqual(entry["answer"], "no_existe")
        self.assertTrue(entry["closes"])

    def test_marcado_without_seconds_is_rejected(self):
        with self.assertRaises(ValueError):
            rq.answer_section_question("1", "buildup_main", "marcado", decisions_dir=self.decisions_dir)

    def test_an_unknown_tipo_is_rejected(self):
        with self.assertRaises(ValueError):
            rq.answer_section_question("1", "not_a_real_tipo", "marcado", seconds=1.0,
                                       decisions_dir=self.decisions_dir)

    def test_the_real_consumer_reads_this_answer_through_section_decisions(self):
        """The real point of this round: reuse human_decisions_v1.section_decisions(), never a second
        reader - same "no parallel logic" rule as every other kind's own round-trip test."""
        rq.answer_section_question("1", "intro_buildup", "marcado", seconds=16.0, decisions_dir=self.decisions_dir)
        out = hd.section_decisions("1", self.decisions_dir)
        self.assertEqual(out["intro_buildup"]["seconds"], 16.0)
        self.assertIsNone(out["buildup_main"])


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


# ---------------------------------------------------------------------------------------------------------
GRID_40 = {"grid": [{"time_ms": i * 500, "beat_in_bar": i % 4 + 1} for i in range(40)]}


class OpenDudasQuestionsContractTests(unittest.TestCase):
    """2026-11-13 (contrato único): the ONE schema every real "Dudas" response must match - built from
    REAL open_*_questions() output (never a hand-faked shape), validated with the exact same
    validate_dudas_question() cmd_question_list itself calls on every real response. If a field is
    renamed or dropped tomorrow, THIS breaks, never the screen silently going blank."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name) / "store"
        self.decisions_dir = Path(self._tmp.name) / "decisions"
        self.grid_dir = Path(self._tmp.name) / "grid"
        self.grid_dir.mkdir(parents=True)
        (self.grid_dir / "1.json").write_text(json.dumps(GRID_40), encoding="utf-8")
        (self.grid_dir / "2.json").write_text(json.dumps(GRID_40), encoding="utf-8")
        (self.grid_dir / "3.json").write_text(json.dumps(GRID_40), encoding="utf-8")
        (self.grid_dir / "4.json").write_text(json.dumps(GRID_40), encoding="utf-8")

    def test_every_real_kind_validates_against_the_one_schema(self):
        hps.save_blocked("1", CONFLICTO_INFO, FP, self.store_dir)  # compás
        hps.save_plan("2", {"blocked": False, "unified_phase": {"phrase_status": "conflicto", "origin": 8,
                      "message": "escuchá", "support": {"phrase_votes": [4]}}}, FP, self.store_dir)  # frase
        hps.save_plan("3", VOCAL_PLAN, FP, self.store_dir)  # voz
        conflict = [{"kind": "delete_overridden", "human_time": 10.0, "new_cue_time": 10.5, "deleted_on": "2026-12-12T10:00:00"}]
        hps.save_plan("4", {"blocked": False, "human_cue_decision_conflicts": conflict}, FP, self.store_dir)
        qs = rq.open_dudas_questions(self.store_dir, self.decisions_dir, self.grid_dir)
        self.assertEqual({q["kind"] for q in qs}, {"compas", "frase", "voz", "cue_conflict"})
        for q in qs:
            rq.validate_dudas_question(q)  # never raises for a real response

    def test_seconds_resolve_to_a_real_bar_and_pulse_not_a_cuadratura_index(self):
        hps.save_plan("3", VOCAL_PLAN, FP, self.store_dir)
        qs = rq.open_dudas_questions(self.store_dir, self.decisions_dir, self.grid_dir, kind="voz")
        self.assertEqual(len(qs), 1)
        q = qs[0]
        self.assertEqual(q["seconds"], 16.0)  # the uncertain quadrature's real start_seconds
        self.assertIsInstance(q["bar"], int)
        self.assertIsInstance(q["pulse"], int)
        self.assertIn("Compás", q["barLabel"])

    def test_each_kind_carries_its_own_official_question_and_closing_button(self):
        """Compás and frase are different questions; the voice text is the policy module's own; every closing button names its consequence."""
        hps.save_blocked("1", CONFLICTO_INFO, FP, self.store_dir)
        hps.save_plan("3", VOCAL_PLAN, FP, self.store_dir)
        by_kind = {q["kind"]: q for q in rq.open_dudas_questions(self.store_dir, self.decisions_dir, self.grid_dir)}
        self.assertEqual(by_kind["compas"]["message"], "¿En cuál de estos puntos cae el primer tiempo fuerte?")
        self.assertEqual(by_kind["compas"]["closeLabel"], "Usá la grilla de Rekordbox")
        self.assertEqual(by_kind["voz"]["message"], rq.vcp.VOICE_QUESTION_TEXT)
        self.assertEqual(by_kind["voz"]["closeLabel"], "Que decida PHA")
        self.assertEqual(rq.QUESTION_PROMPT["frase"], "¿Dónde arranca un bloque de 4 compases?")
        self.assertEqual(rq.QUESTION_CLOSE_LABEL["frase"], "Dejá las frases como están")
        self.assertNotEqual(rq.QUESTION_PROMPT["compas"], rq.QUESTION_PROMPT["frase"])

    def test_filtering_by_a_real_kind_only_returns_that_kind(self):
        hps.save_blocked("1", CONFLICTO_INFO, FP, self.store_dir)
        hps.save_plan("3", VOCAL_PLAN, FP, self.store_dir)
        qs = rq.open_dudas_questions(self.store_dir, self.decisions_dir, self.grid_dir, kind="compas")
        self.assertTrue(qs)
        self.assertTrue(all(q["kind"] == "compas" for q in qs))

    def test_an_old_retired_kind_is_rejected_not_silently_ignored(self):
        for retired in ("vocal", "melody", "rhythm"):
            with self.assertRaises(ValueError):
                rq.open_dudas_questions(self.store_dir, self.decisions_dir, self.grid_dir, kind=retired)

    def test_results_are_sorted_by_track_then_by_real_time(self):
        hps.save_blocked("1", CONFLICTO_INFO, FP, self.store_dir)
        hps.save_plan("3", VOCAL_PLAN, FP, self.store_dir)
        qs = rq.open_dudas_questions(self.store_dir, self.decisions_dir, self.grid_dir)
        keys = [(q["contentId"], q["seconds"] if q["seconds"] is not None else -1.0) for q in qs]
        self.assertEqual(keys, sorted(keys))


class ValidateDudasQuestionTests(unittest.TestCase):
    VALID = {"id": "voz:1:2", "kind": "voz", "contentId": "1", "seconds": 16.0, "bar": 3, "pulse": 1,
            "barLabel": "Compás 3 · pulso 1", "message": "¿Hay algo cantado que chocaría con otra voz? (Los recortes cortos no cuentan.)",
            "closeLabel": "Que decida PHA"}

    def test_a_real_shaped_question_passes(self):
        rq.validate_dudas_question(dict(self.VALID))  # never raises

    def test_a_missing_field_is_rejected_by_name(self):
        bad = dict(self.VALID)
        del bad["seconds"]
        with self.assertRaises(ValueError) as ctx:
            rq.validate_dudas_question(bad)
        self.assertIn("seconds", str(ctx.exception))

    def test_a_wrong_type_is_rejected(self):
        bad = dict(self.VALID, seconds="16.0")  # a string, not a real number
        with self.assertRaises(ValueError):
            rq.validate_dudas_question(bad)

    def test_an_unknown_kind_is_rejected(self):
        bad = dict(self.VALID, kind="melody")
        with self.assertRaises(ValueError):
            rq.validate_dudas_question(bad)

    def test_none_bar_pulse_is_valid_when_there_is_no_grid(self):
        ok = dict(self.VALID, bar=None, pulse=None, barLabel="—")
        rq.validate_dudas_question(ok)  # never raises - a track with no cached grid still validates


class OpenGridQuestionsTests(unittest.TestCase):
    """Kind "grilla" (2026-12-23): the real kicks do not fall on the Rekordbox grid. It is not a decision inside PHA: the
    only way out is to fix the grid in Rekordbox and come back."""

    FIXABLE = {"unmeasurable": False, "flagged": True, "kind": "corregible", "calibrated_ms": -114.9, "mad_ms": 2.7, "n": 116,
               "segments": [], "first_beat_ms": 115.0, "proposed_first_beat_ms": 0.1}

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name)

    def _save(self, review, cid="1"):
        hps.save_plan(cid, {"blocked": False, "grid_offset_review": review}, FP, self.store_dir)

    def test_a_shifted_grid_asks_to_fix_it_in_rekordbox_and_says_where_the_first_beat_goes(self):
        self._save(self.FIXABLE)
        qs = rq.open_dudas_questions(self.store_dir, kind="grilla")
        self.assertEqual(len(qs), 1)
        q = qs[0]
        self.assertEqual((q["id"], q["gridKind"], q["proposedLabel"]), ("grilla:1", "corregible", "0:00,000"))
        self.assertIn("0:00,000", q["message"])
        self.assertIn("115 ms", q["message"])
        self.assertEqual(q["fixGridOption"]["label"], "Corregí la grilla en Rekordbox")
        self.assertIsNone(q["closeLabel"])
        self.assertEqual(rq.QUESTION_OPTIONS["grilla"], ("fix_grid",))
        rq.validate_dudas_question(q)

    def test_another_problem_and_an_ambiguous_one_ask_too_but_propose_no_position(self):
        for kind in ("otro_problema", "ambiguo"):
            self._save({**self.FIXABLE, "kind": kind, "proposed_first_beat_ms": None})
            (q,) = rq.open_dudas_questions(self.store_dir, kind="grilla")
            self.assertIsNone(q["proposedLabel"])
            self.assertNotIn("0:00,000", q["message"])

    def test_a_grid_that_is_fine_or_not_measured_asks_nothing(self):
        for review in ({"unmeasurable": False, "flagged": False, "calibrated_ms": 3.0}, {"unmeasurable": True, "why": "x"}, None):
            self._save(review)
            self.assertEqual(rq.open_grid_questions(self.store_dir), [])

    def test_the_question_closes_by_itself_when_the_recomputed_plan_no_longer_shows_the_offset(self):
        self._save(self.FIXABLE)
        self.assertEqual(len(rq.open_grid_questions(self.store_dir)), 1)
        self._save({"unmeasurable": False, "flagged": False, "calibrated_ms": 0.4})
        self.assertEqual(rq.open_grid_questions(self.store_dir), [])


if __name__ == "__main__":
    unittest.main()
