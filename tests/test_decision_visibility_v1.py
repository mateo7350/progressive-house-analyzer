"""The invariant "a human decision consumed as 'conflicto' always has a visible destination" - checked for EVERY decision kind."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import decision_visibility_v1 as dv  # noqa: E402
import human_decisions_v1 as hd  # noqa: E402
import harm_plan_store_v1 as hps  # noqa: E402


def decision(kind, answer="si", status="conflicto", **extra):
    return {"decision_id": f"d-{kind}", "kind": kind, "answer": answer, "closes": True, "consumed_status": status,
            "seconds": 10.0, "end_seconds": 26.0, "answered_at": "2026-09-28T10:00:00", **extra}


# per kind: a stored plan document in which the conflict IS surfaced, and one in which it is NOT
VISIBLE = {
    "cue": {"plan": {"human_cue_decision_conflicts": [{"kind": "delete_overridden", "human_time": 10.0}]}},
    "compas": {"plan": None, "blocked_info": {"bar_status": "conflicto"}},
    "frase": {"plan": {"unified_phase": {"phrase_status": "conflicto"}}},
    "seccion": {"plan": {"section_plan": {"order_conflict": True}}},
}
MUTE = {k: {"plan": {"unified_phase": {"phrase_status": "confirmado"}, "section_plan": {"order_conflict": False}}, "blocked_info": None}
        for k in ("cue", "compas", "frase", "seccion", "voz")}


class EveryKindIsCoveredTests(unittest.TestCase):
    def test_every_decision_kind_has_a_destination_rule(self):
        """A new kind in human_decisions_v1.KINDS fails here until it says where its conflicts become visible."""
        self.assertEqual(set(dv.DESTINATIONS), set(hd.KINDS))


class ConflictsHaveAVisibleDestinationTests(unittest.TestCase):
    def test_kinds_with_a_surface_never_leave_a_silent_conflict(self):
        for kind, doc in VISIBLE.items():
            with self.subTest(kind=kind):
                d = decision(kind)
                self.assertEqual(dv.destination_of(d, doc), dv.QUESTION)
                self.assertEqual(dv.silent_conflicts("1", doc, [d]), [])

    def test_the_check_really_finds_a_mute_conflict_for_every_kind(self):
        """If the surface is gone, the conflict is reported - the invariant can fail."""
        for kind, doc in MUTE.items():
            with self.subTest(kind=kind):
                d = decision(kind)
                self.assertEqual([x["decision_id"] for x in dv.silent_conflicts("1", doc, [d])], [d["decision_id"]])

    def test_only_conflicts_matter(self):
        for status in ("respetada", "unconsumed"):
            self.assertEqual(dv.silent_conflicts("1", MUTE["cue"], [decision("cue", status=status)]), [])
        self.assertEqual(dv.silent_conflicts("1", MUTE["cue"], [{**decision("cue"), "closes": False}]), [])

    def test_a_replaced_voice_answer_counts_as_visible(self):
        d = decision("voz", replaced_reason="reemplazada por la definición de HARM")
        self.assertEqual(dv.destination_of(d, MUTE["voz"]), dv.REPLACED)
        self.assertEqual(dv.silent_conflicts("1", MUTE["voz"], [d]), [])

    @unittest.expectedFailure
    def test_a_voice_conflict_has_a_visible_destination(self):
        """KNOWN GAP, on purpose: the policy for voice answers that disagree with the automatic voice waits on a listening test
        (Policy A: a Dudas question / Policy B: a "reemplazada" record). When one is applied this starts passing -> this
        'unexpected success' fails the run until the decorator is removed, so the gap cannot be forgotten."""
        d = decision("voz")
        self.assertEqual(dv.silent_conflicts("1", MUTE["voz"], [d]), [])


class SweepTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = Path(self._tmp.name) / "plans"
        self.dec = Path(self._tmp.name) / "decisions"

    def _conflict(self, cid, kind, answer="si"):
        d = hd.record(cid, kind, 0, 10.0, 0, "q", answer, end_seconds=26.0 if kind == "voz" else None, directory=self.dec)
        hd.mark_consumption(cid, d["decision_id"], "conflicto", self.dec)
        return d

    def test_counts_visible_and_silent_by_kind(self):
        fp = {"content_id": "x", "audio_sha256": "a", "grid_fingerprint": "g", "code_fingerprint": "c", "decisions_fingerprint": "d"}
        hps.save_plan("a", {"blocked": False, "human_cue_decision_conflicts": [{"kind": "delete_overridden"}]}, fp, self.store)
        hps.save_plan("b", {"blocked": False}, fp, self.store)
        self._conflict("a", "cue")
        self._conflict("b", "voz")
        self._conflict("b", "voz", "no")
        r = dv.sweep(self.store, self.dec)
        self.assertEqual(r["conflicts"], 3)
        self.assertEqual(r["visible"], {("cue", "question"): 1})
        self.assertEqual(r["silent_by_kind"], {"voz": 2})
        self.assertEqual({s["content_id"] for s in r["silent"]}, {"b"})


if __name__ == "__main__":
    unittest.main()
