"""review_api.cmd_decision's "cue_delete" / "cue_undelete" kinds ("Quitar" / "Devolver"): the delete is stored as a position in
human_decisions_v1. DB access is mocked throughout - no real master.db, no real audio."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import review_api as api  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv-rekordbox-audit (not .venv)")


class CueDecisionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.decisions_dir = Path(self._tmp.name)
        self._patches = [
            patch.object(api, "_open_db", return_value=(MagicMock(), object(), lambda: False)),
            patch.object(api, "_close", return_value=None),
            patch.object(api.sync, "_find_track", return_value=(object(), None)),
            patch.object(api.sync, "load_grid", return_value=([{"time_ms": 0, "beat_in_bar": 1}], None)),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

    def _resolve_as(self, content_id):
        return patch.object(api, "_resolve", return_value={"content_id": content_id, "track": "T", "path": "/t.wav"})

    def test_not_in_rekordbox_is_a_clear_error(self):
        with self._resolve_as(None):
            with self.assertRaises(api.ApiError) as ctx:
                api.cmd_decision({"kind": "cue_delete", "key": "k", "seconds": 1})
        self.assertEqual(ctx.exception.code, "NOT_IN_REKORDBOX")

    def test_no_vigente_plan_is_a_clear_error(self):
        with self._resolve_as("1"), patch.object(api.hps, "load", return_value=None):
            with self.assertRaises(api.ApiError) as ctx:
                api.cmd_decision({"kind": "cue_delete", "key": "1", "seconds": 1})
        self.assertEqual(ctx.exception.code, "NOT_VIGENTE")

    def _delete(self, seconds, plan=None):
        plan = plan or {"projected_cues": [{"start_seconds": 0.0, "state_bits": "000", "is_first_section": True},
                                           {"start_seconds": 62.0, "state_bits": "100"}]}
        with self._resolve_as("1"), patch.object(api.hps, "load", return_value={"plan": plan}), \
             patch.object(api.rqv.hd, "DEFAULT_STORE_DIR", self.decisions_dir):
            return api.cmd_decision({"kind": "cue_delete", "key": "1", "seconds": seconds})

    def test_deleting_a_cue_stores_its_position_and_colour_never_its_number(self):
        result = self._delete(62.0)
        [d] = api.rqv.hd.load("1", self.decisions_dir)
        self.assertEqual((d["decision_id"], d["tipo"], d["seconds"], d["state_bits"]), (result["decisionId"], "borrado", 62.0, "100"))
        self.assertTrue(d["grid_fingerprint"])

    def test_a_cue_that_is_no_longer_in_the_plan_and_the_first_cue_are_refused(self):
        for seconds, code in ((200.0, "BAD_REQUEST"), (0.0, "FIRST_CUE")):
            with self.assertRaises(api.ApiError) as ctx:
                self._delete(seconds)
            self.assertEqual(ctx.exception.code, code)
        self.assertEqual(api.rqv.hd.load("1", self.decisions_dir), [])

    def test_giving_a_cue_back_revokes_that_delete_and_only_once(self):
        decision_id = self._delete(62.0)["decisionId"]
        with patch.object(api.rqv.hd, "DEFAULT_STORE_DIR", self.decisions_dir):
            req = {"kind": "cue_undelete", "contentId": "1", "decisionId": decision_id}
            self.assertTrue(api.cmd_decision(req)["ok"])
            self.assertEqual(api.rqv.hd.load("1", self.decisions_dir), [])
            with self.assertRaises(api.ApiError):
                api.cmd_decision(req)

    def test_an_old_action_based_request_with_no_kind_is_still_rejected_clearly(self):
        # 2026-11-13: confirms the real, pre-existing gap stays a LOUD error, never silently accepted -
        # the frontend no longer sends bare {action:'save'} requests after this round's own fix, but a
        # stale cached bundle or a future caller must still get a clear rejection, not a crash.
        with self.assertRaises(api.ApiError) as ctx:
            api.cmd_decision({"action": "save", "key": "1", "decision": {}})
        self.assertEqual(ctx.exception.code, "PASA_A_BLOQUE_C")


class AnswerRecalculatesAtOnceTests(unittest.TestCase):
    """2026-12-07: answering a question used to wait for "la próxima corrida del Bloque D". With `recompute` (added by
    the Node guard, never by the client) the same track is recalculated in the same call and its new status reported."""

    def _decide(self, req, recompute_result=None):
        recompute = {"attempted": True, "ok": True, "seconds": 0.8, "status": "vigente", "proposedCues": 10, "error": None}
        with patch.object(api.hps, "load", return_value={"blocked_info": {"x": 1}, "plan": {"unified_phase": {"phrase_status": "conflicto"}}}), \
             patch.object(api.rqv, "candidates_for_blocked", return_value=[]), \
             patch.object(api.rqv, "frase_question_state", return_value={"candidates": []}), \
             patch.object(api.rqv, "answer_compas_unknown", return_value={"decision_id": "d1", "answer": "no_se_puede"}), \
             patch.object(api.rqv, "answer_frase_unknown", return_value={"decision_id": "d2", "answer": "no_se_puede"}), \
             patch.object(api.rqv, "answer_vocal_question", return_value={"decision_id": "d3", "answer": "no_se_puede"}), \
             patch.object(api, "_recompute_after_answer", return_value=recompute_result or recompute) as rc:
            return api.cmd_decision(req), rc

    def test_without_the_flag_nothing_is_recalculated(self):
        out, rc = self._decide({"kind": "compas", "contentId": "1", "answer": "no_se_puede"})
        rc.assert_not_called()
        self.assertNotIn("recompute", out)

    def test_every_question_kind_recalculates_and_reports_the_new_status(self):
        for req in ({"kind": "compas", "contentId": "1", "answer": "no_se_puede", "recompute": True},
                    {"kind": "frase", "contentId": "1", "answer": "no_se_puede", "recompute": True},
                    {"kind": "voz", "contentId": "1", "startSeconds": 1, "endSeconds": 2, "answer": "no_se_puede", "recompute": True}):
            out, rc = self._decide(req)
            rc.assert_called_once_with("1")
            self.assertEqual(out["recompute"]["status"], "vigente")
            self.assertIn("el track está al día", out["message"])

    def test_a_frase_answer_for_the_odd_section_mark_goes_through_the_ordinary_frase_decision(self):
        cands = [{"phrase_residue": 4, "origin_beat": 36}, {"phrase_residue": 8, "origin_beat": 120}]
        state = {"source": "marcas", "message": "m", "candidates": cands, "origin": 8}
        with patch.object(api.rqv, "frase_question_state", return_value=state),              patch.object(api.rqv, "answer_frase_question", return_value={"decision_id": "d9", "answer": "no"}) as ans,              patch.object(api, "_recompute_after_answer", return_value={"attempted": True, "ok": True, "seconds": 0.5, "status": "vigente", "proposedCues": 8, "error": None}) as rc:
            out = api.cmd_decision({"kind": "frase", "contentId": "1", "phraseResidue": 8, "recompute": True})
        ans.assert_called_once_with("1", 8, cands)  # the candidates offered by THAT question, not the kick-conflict ones
        rc.assert_called_once_with("1")
        self.assertEqual(out["decisionId"], "d9")

    def test_a_frase_answer_with_no_open_frase_question_is_refused(self):
        with patch.object(api.rqv, "frase_question_state", return_value=None):
            with self.assertRaises(api.ApiError) as cm:
                api.cmd_decision({"kind": "frase", "contentId": "1", "phraseResidue": 8})
        self.assertEqual(cm.exception.code, "NOT_BLOCKED")

    def test_a_group_of_voice_stretches_is_recorded_one_by_one_and_recalculated_once(self):
        with patch.object(api.rqv, "answer_vocal_question", side_effect=[{"decision_id": "a", "answer": "si"}, {"decision_id": "b", "answer": "si"}]) as ans,              patch.object(api, "_recompute_after_answer", return_value={"attempted": True, "ok": True, "seconds": 0.5, "status": "vigente", "proposedCues": 9, "error": None}) as rc:
            out = api.cmd_decision({"kind": "voz_grupo", "contentId": "1", "answer": "si", "recompute": True,
                                    "spans": [{"startSeconds": 10, "endSeconds": 26}, {"startSeconds": 26, "endSeconds": 42}]})
        self.assertEqual(out["decisionIds"], ["a", "b"])
        self.assertEqual(ans.call_count, 2)
        rc.assert_called_once_with("1")                                           # ONE recalculation for the whole group
        self.assertIn("el track está al día", out["message"])

    def test_undo_revokes_the_last_answer_recalculates_once_and_says_what_it_was(self):
        revoked = [{"kind": "voz", "tipo": "respuesta", "answer": "si", "seconds": 10.0, "end_seconds": 26.0}]
        with patch.object(api.rqv.hd, "revoke_last", return_value=revoked) as rv,              patch.object(api, "_recompute_after_answer", return_value={"attempted": True, "ok": True, "seconds": 0.5, "status": "vigente", "proposedCues": 9, "error": None}) as rc:
            out = api.cmd_decision({"kind": "deshacer", "contentId": "1", "recompute": True})
        rv.assert_called_once_with("1")
        rc.assert_called_once_with("1")
        self.assertEqual(out["undone"][0]["kind"], "voz")
        self.assertIn("Deshecho", out["message"])

    def test_undo_with_nothing_to_undo_is_a_clear_error(self):
        with patch.object(api.rqv.hd, "revoke_last", return_value=[]):
            with self.assertRaises(api.ApiError) as cm:
                api.cmd_decision({"kind": "deshacer", "contentId": "1"})
        self.assertEqual(cm.exception.code, "NOTHING_TO_UNDO")

    def test_a_voice_group_without_stretches_is_refused(self):
        with self.assertRaises(api.ApiError):
            api.cmd_decision({"kind": "voz_grupo", "contentId": "1", "answer": "si", "spans": []})

    def test_a_failed_recalculation_never_loses_the_answer_and_says_so(self):
        out, _ = self._decide({"kind": "compas", "contentId": "1", "answer": "no_se_puede", "recompute": True},
                              {"attempted": True, "ok": False, "seconds": 1.0, "status": None, "proposedCues": None, "error": "boom"})
        self.assertTrue(out["ok"])  # the decision itself is already recorded
        self.assertEqual(out["decisionId"], "d1")
        self.assertIn("no se pudo recalcular", out["message"])

    def test_question_list_declares_the_options_of_every_kind(self):
        with patch.object(api.rqv, "open_dudas_questions", return_value=[]), patch.object(api.ft, "forgotten_keys", return_value=set()):
            out = api.cmd_question_list({})
        self.assertEqual(set(out["optionsByKind"]), set(api.rqv.QUESTION_KINDS))
        self.assertIn("no_se_puede", out["optionsByKind"]["voz"])


class ForgottenTrackQuestionsAreNotPendingTests(unittest.TestCase):
    """2026-11-14: open questions of a track the user "olvidó" are orphans (no screen can reach them) and must not be
    listed as pending - found with the 2 compás questions of 'Deepmind' / 'Sparkling (Dub Mix)'."""

    def _q(self, cid):
        return {"id": f"compas:{cid}", "kind": "compas", "contentId": cid}

    def test_forgotten_tracks_questions_are_dropped_and_the_rest_kept(self):
        with patch.object(api.rqv, "open_dudas_questions", return_value=[self._q("1"), self._q("2")]),              patch.object(api.ft, "forgotten_keys", return_value={"2"}),              patch.object(api.rqv, "validate_dudas_question"):
            out = api.cmd_question_list({})
        self.assertEqual([q["contentId"] for q in out["questions"]], ["1"])

    def test_nothing_forgotten_changes_nothing(self):
        with patch.object(api.rqv, "open_dudas_questions", return_value=[self._q("1")]),              patch.object(api.ft, "forgotten_keys", return_value=set()),              patch.object(api.rqv, "validate_dudas_question"):
            self.assertEqual(len(api.cmd_question_list({})["questions"]), 1)


if __name__ == "__main__":
    unittest.main()
