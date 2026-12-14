"""The "listen to this track" card: open until the person says they did, undoable, and never lost by "Deshacer"."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import harm_plan_store_v1 as hps  # noqa: E402
import review_questions_v1 as rq  # noqa: E402

FP = {"content_id": "1", "audio_sha256": "a", "grid_fingerprint": "g", "code_fingerprint": "c", "decisions_fingerprint": "d"}


class ListenCardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.plans, self.decisions, self.grids = (Path(tmp.name) / n for n in ("plans", "decisions", "grids"))
        hps.save_plan("1", {"blocked": False}, FP, self.plans)
        rq.hd.record("1", "cue", grid_beat_index=0, seconds=0.0, plan_origin=0, tipo=rq.hd.CUE_LISTEN_TIPO, question="q",
                     answer="no_se_por_ahora", directory=self.decisions, source="cue_repair_v1", extra={"n_deletes": 6})

    def _asked(self):
        return rq.open_dudas_questions(self.plans, self.decisions, self.grids, kind="revisar")

    def test_asked_until_answered_and_undo_reopens_it(self):
        (q,) = self._asked()
        rq.validate_dudas_question(q)
        self.assertIn("6 cues", q["message"])
        rq.answer_listen("1", self.plans, self.decisions)
        self.assertEqual(self._asked(), [])
        with self.assertRaises(ValueError):
            rq.answer_listen("1", self.plans, self.decisions)
        self.assertEqual([d["tipo"] for d in rq.hd.revoke_last("1", self.decisions)], [rq.hd.CUE_LISTENED_TIPO])
        self.assertEqual(len(self._asked()), 1)
        self.assertEqual(rq.hd.revoke_last("1", self.decisions), [])  # the repair's own marker is not an answer to undo


if __name__ == "__main__":
    unittest.main()
