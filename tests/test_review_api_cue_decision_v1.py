"""review_api.cmd_decision's "cue"/"cue_restore" kinds (2026-11-13, contrato único point 4): "Borrar un
cue" keeps its real, already-tested consumer (review_decisions.py's cue_overrides, read by
build_harm_plan_v1.load_human_cue_decision()/human_cue_decision_conflicts()) - this only confirms the
kind-gated entry point wires into it correctly, with a clear error for a track with no vigente plan or not
in Rekordbox. DB access is mocked throughout - no real master.db, no real audio."""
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
            patch.object(api.rd, "decisions_dir", return_value=self.decisions_dir),
            patch.object(api.rd, "DECISIONS_DIR", self.decisions_dir),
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
                api.cmd_decision({"kind": "cue", "key": "k", "decision": {"cue_overrides": {}}})
        self.assertEqual(ctx.exception.code, "NOT_IN_REKORDBOX")

    def test_no_vigente_plan_is_a_clear_error(self):
        with self._resolve_as("1"), patch.object(api.hps, "load", return_value=None):
            with self.assertRaises(api.ApiError) as ctx:
                api.cmd_decision({"kind": "cue", "key": "1", "decision": {"cue_overrides": {}}})
        self.assertEqual(ctx.exception.code, "NOT_VIGENTE")

    def test_deleting_a_cue_saves_through_review_decisions_for_real(self):
        plan = {"projected_cues": [{"start_seconds": 0.0, "state_bits": "100"}]}
        with self._resolve_as("1"), patch.object(api.hps, "load", return_value={"plan": plan}):
            result = api.cmd_decision({"kind": "cue", "key": "1",
                                       "decision": {"status": "corrected", "cue_overrides": {"0": {"action": "delete"}}}})
        self.assertTrue(result["ok"])
        self.assertEqual(result["decision"]["cue_overrides"], {"0": {"action": "delete"}})
        # the real consumer reads this straight back from disk, never from a second store
        import review_decisions as rd
        reloaded = rd.load_decision("1", self.decisions_dir)
        self.assertEqual(reloaded["cue_overrides"], {"0": {"action": "delete"}})

    def test_restoring_clears_the_overrides(self):
        plan = {"projected_cues": [{"start_seconds": 0.0, "state_bits": "100"}]}
        with self._resolve_as("1"), patch.object(api.hps, "load", return_value={"plan": plan}):
            api.cmd_decision({"kind": "cue", "key": "1",
                             "decision": {"status": "corrected", "cue_overrides": {"0": {"action": "delete"}}}})
            result = api.cmd_decision({"kind": "cue_restore", "key": "1"})
        self.assertTrue(result["ok"])
        self.assertEqual(result["decision"]["cue_overrides"], {})
        self.assertEqual(result["decision"]["status"], "pending")

    def test_an_invalid_cue_index_is_a_clear_bad_request_not_a_crash(self):
        plan = {"projected_cues": [{"start_seconds": 0.0, "state_bits": "100"}]}
        with self._resolve_as("1"), patch.object(api.hps, "load", return_value={"plan": plan}):
            with self.assertRaises(api.ApiError) as ctx:
                api.cmd_decision({"kind": "cue", "key": "1",
                                  "decision": {"cue_overrides": {"99": {"action": "delete"}}}})
        self.assertEqual(ctx.exception.code, "BAD_REQUEST")

    def test_an_old_action_based_request_with_no_kind_is_still_rejected_clearly(self):
        # 2026-11-13: confirms the real, pre-existing gap stays a LOUD error, never silently accepted -
        # the frontend no longer sends bare {action:'save'} requests after this round's own fix, but a
        # stale cached bundle or a future caller must still get a clear rejection, not a crash.
        with self.assertRaises(api.ApiError) as ctx:
            api.cmd_decision({"action": "save", "key": "1", "decision": {}})
        self.assertEqual(ctx.exception.code, "PASA_A_BLOQUE_C")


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
