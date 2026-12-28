"""An answer that only confirms what the plan already applies is saved and nothing is calculated (mate, 2026-12-28): which answers
those are, that the stored plan stays as it was, and that «Deshacer» takes back exactly what the screen says. Temporary stores
only; the calculation itself is mocked."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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


# two stretches: the first with voice, the second without
PLAN = {"rows": [{"quadrature": 0, "start_seconds": 0.0, "end_seconds": 16.0, "state_bits": "010"},
                 {"quadrature": 1, "start_seconds": 16.0, "end_seconds": 32.0, "state_bits": "400"}],
        "unified_phase": {"origin": 32, "offset": 0}, "projected_cues": [{"start_seconds": 0.0, "state_bits": "010"}]}


class AnswersThatKeepThePlan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.calculated = []
        for p in (patch.object(api.rqv.hd, "DEFAULT_STORE_DIR", Path(tmp.name) / "decisions"),
                  patch.object(api.rqv.hps, "DEFAULT_STORE_DIR", Path(tmp.name) / "plans"),
                  patch.object(api, "_recompute_after_answer", self._calculate)):
            p.start()
            self.addCleanup(p.stop)
        api.hps.save_plan("1", PLAN, {"code_fingerprint": api.tf.code_fingerprint(),
                                      "decisions_fingerprint": api.tf.decisions_fingerprint("1")})

    def _calculate(self, content_id):
        self.calculated.append(content_id)
        return {"ok": True, "status": "vigente"}

    def _voz(self, start, answer):
        return api.cmd_decision({"kind": "voz", "contentId": "1", "startSeconds": start, "endSeconds": start + 16.0,
                                 "answer": answer, "recompute": True})

    def _current(self):
        return api.rqv.plan_is_current("1")

    def test_confirming_the_voice_that_is_there_calculates_nothing_and_leaves_the_plan_as_it_was(self):
        for start, answer in ((0.0, "si"), (16.0, "no"), (16.0, "no_se_puede")):
            result = self._voz(start, answer)
            self.assertTrue(result["kept"], (start, answer))
        self.assertEqual(self.calculated, [])
        self.assertTrue(self._current())
        self.assertEqual(api.hps.load("1")["plan"], PLAN)
        self.assertEqual({d["consumed_status"] for d in api.rqv.hd.load("1")}, {"respetada"})

    def test_an_answer_that_changes_a_block_is_calculated(self):
        for start, answer in ((0.0, "no"), (16.0, "si")):
            self.assertNotIn("kept", self._voz(start, answer))
        self.assertEqual(self.calculated, ["1", "1"])

    def test_a_group_is_kept_only_when_every_stretch_is(self):
        spans = [{"startSeconds": 0.0, "endSeconds": 16.0}, {"startSeconds": 16.0, "endSeconds": 32.0}]
        api.cmd_decision({"kind": "voz_grupo", "contentId": "1", "spans": spans, "answer": "si", "recompute": True})
        self.assertEqual(self.calculated, ["1"])

    def test_a_plan_that_was_already_behind_is_calculated(self):
        api.rqv.hd.record("1", "voz", grid_beat_index=0, seconds=99.0, end_seconds=115.0, plan_origin=0, question="?", answer="no")
        self.assertNotIn("kept", self._voz(0.0, "si"))
        self.assertEqual(self.calculated, ["1"])

    def test_the_phrase_start_the_plan_already_uses(self):
        plan = api.hps.load("1")["plan"]
        self.assertTrue(api.rqv.phrase_keeps(plan, 0))
        self.assertTrue(api.rqv.phrase_keeps(plan, None))  # «dejá las frases como están»
        self.assertFalse(api.rqv.phrase_keeps(plan, 40))

    def test_sections_saved_as_they_were_record_nothing(self):
        items = [{"tipo": t, "answer": "marcado", "seconds": 10.0 * (i + 1)} for i, t in enumerate(api.rqv.hd.SECCION_TIPOS)]
        save = {"kind": "secciones", "contentId": "1", "items": items, "recompute": True}
        with patch.object(api.rqv, "_load_grid", return_value=None):
            api.cmd_decision(save)
            recorded, calculated = len(api.rqv.hd.load("1")), len(self.calculated)
            self.assertTrue(api.cmd_decision(save)["kept"])
            self.assertEqual((len(api.rqv.hd.load("1")), len(self.calculated)), (recorded, calculated))
            items[1]["seconds"] += 8.0
            self.assertNotIn("kept", api.cmd_decision(save))

    def test_deshacer_takes_back_only_the_answer_the_screen_names_and_calculates_nothing(self):
        first = self._voz(0.0, "si")["decisionIds"]
        second = self._voz(16.0, "no")["decisionIds"]  # a moment later: one gesture to the old two-second rule
        undo = {"kind": "deshacer", "contentId": "1", "decisionIds": second, "recompute": True}
        self.assertTrue(api.cmd_decision(undo)["kept"])
        self.assertEqual([d["decision_id"] for d in api.rqv.hd.load("1")], first)
        self.assertTrue(self._current())
        self.assertEqual(self.calculated, [])
        with self.assertRaises(api.ApiError):
            api.cmd_decision(undo)

    def test_deshacer_of_an_answer_that_changed_something_is_calculated(self):
        ids = self._voz(0.0, "no")["decisionIds"]
        api.cmd_decision({"kind": "deshacer", "contentId": "1", "decisionIds": ids, "recompute": True})
        self.assertEqual(self.calculated, ["1", "1"])
        self.assertEqual(api.rqv.hd.load("1"), [])


if __name__ == "__main__":
    unittest.main()
