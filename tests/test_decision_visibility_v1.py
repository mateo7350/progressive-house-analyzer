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
    "frase": {"plan": {"human_phase_replaced": [{"kind": "frase", "reason": "x"}]}},
    "seccion": {"plan": {"section_plan": {"order_conflict": True}}},
}
HOW = {"cue": dv.RETAINED, "compas": dv.QUESTION, "frase": dv.REPLACED, "seccion": dv.QUESTION}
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
                self.assertEqual(dv.destination_of(d, doc), HOW[kind])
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
        """2026-12-07 final voice policy: the plan keeps the replaced old answer (with its reason) in human_vocal_replaced."""
        d = decision("voz")
        doc = {"plan": {"human_vocal_replaced": [{"answers": [{"start": 10.0, "end": 26.0, "vocal": 1}], "reason": "x"}]}}
        self.assertEqual(dv.destination_of(d, doc), dv.REPLACED)
        self.assertEqual(dv.silent_conflicts("1", doc, [d]), [])

    def test_a_voice_answer_turned_into_a_dudas_question_counts_as_visible(self):
        d = decision("voz")
        doc = {"plan": {"human_vocal_questions": [{"answers": [{"start": 10.0, "end": 26.0, "vocal": 1}]}]}}
        self.assertEqual(dv.destination_of(d, doc), dv.QUESTION)
        self.assertEqual(dv.silent_conflicts("1", doc, [d]), [])

    def test_a_compas_or_frase_answer_the_new_plan_could_not_follow_is_visible_as_replaced(self):
        """2026-12-09 (found by the browser walk): answering a compás question made an OLDER frase answer conflict with no
        destination -> a mute conflict -> the recalculation was reported as failed. The plan now keeps it with its reason."""
        for kind in ("compas", "frase"):
            d = decision(kind)
            doc = {"plan": {"human_phase_replaced": [{"kind": kind, "reason": "x"}]}}
            self.assertEqual(dv.destination_of(d, doc), dv.REPLACED)
            self.assertEqual(dv.silent_conflicts("1", doc, [d]), [])
        # a note about the OTHER kind does not cover this one
        self.assertIsNone(dv.destination_of(decision("frase"), {"plan": {"human_phase_replaced": [{"kind": "compas", "reason": "x"}]}}))

    def test_a_voice_conflict_the_plan_does_not_mention_is_still_mute(self):
        other = {"plan": {"human_vocal_replaced": [{"answers": [{"start": 99.0, "end": 115.0, "vocal": 1}]}]}}
        self.assertEqual(len(dv.silent_conflicts("1", other, [decision("voz")])), 1)

    def test_a_voice_answer_the_moved_blocks_could_not_take_is_retained_and_named(self):
        """2026-12-10: the compás/grid moved the blocks, the answer only covers part of one and the detector disagrees."""
        plan = {"human_vocal_conflicts": [
            {"start_seconds": s, "end_seconds": s + 16.0, "automatic_vocal": 0,
             "touching_answers": [{"start": 10.0, "end": 26.0, "vocal": 1}]} for s in (9.0, 25.0)]}
        d = decision("voz")
        self.assertEqual(dv.destination_of(d, {"plan": plan}), dv.RETAINED)
        self.assertEqual(dv.silent_conflicts("1", {"plan": plan}, [d]), [])
        self.assertEqual(dv.unapplied_voice_notes(plan), [
            "Tu respuesta «hay voz» (0:10–0:26) no se aplicó en 0:09–0:25, 0:25–0:41: ahí quedó «sin voz», según el "
            "detector. Tu respuesta sigue guardada."])

    def test_an_answer_that_agrees_with_the_block_is_not_listed_as_unapplied(self):
        plan = {"human_vocal_conflicts": [{"start_seconds": 0.0, "end_seconds": 16.0, "automatic_vocal": 0, "touching_answers": [
            {"start": 0.0, "end": 8.0, "vocal": 0}, {"start": 8.0, "end": 24.0, "vocal": 1}]}]}
        self.assertEqual([a["start"] for a in dv.unapplied_voice_answers(plan)], [8.0])
        self.assertEqual(dv.unapplied_voice_notes({}), [])

    def test_no_kind_is_a_known_gap_any_more(self):
        """The voice policy is applied: every kind with a mute conflict is a real error (the batch alarm fails the run)."""
        self.assertEqual(dv.KNOWN_UNRESOLVED_KINDS, frozenset())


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
        self.assertEqual(r["visible"], {("cue", "retained"): 1})
        self.assertEqual(r["silent_by_kind"], {"voz": 2})
        self.assertEqual({s["content_id"] for s in r["silent"]}, {"b"})

    def test_a_moved_cue_replaced_by_the_plan_is_visible_as_replaced(self):
        fp = {"content_id": "x", "audio_sha256": "a", "grid_fingerprint": "g", "code_fingerprint": "c", "decisions_fingerprint": "d"}
        plan = {"blocked": False, "human_cue_decision_conflicts": [],
                "human_cue_replaced": [{"kind": "move_or_pin_not_reconciled", "reason": "no se usa"}]}
        hps.save_plan("a", plan, fp, self.store)
        self._conflict("a", "cue")
        self.assertEqual(dv.sweep(self.store, self.dec)["visible"], {("cue", "replaced"): 1})


if __name__ == "__main__":
    unittest.main()
