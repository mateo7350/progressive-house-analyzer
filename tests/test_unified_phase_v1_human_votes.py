"""A3 (2026-11-02, plan block A): human_bar_residue/human_phrase_residue on unified_phase_v1.resolve() -
a closed human decision enters the resolver as a source, with priority by level, replacing
build_harm_plan_v1.human_origin_override (removed in A3 - see test_build_harm_plan_v1.py). Kept separate
from test_unified_phase_v1.py, whose own docstring says "NO MODIFICAR estos cuerpos de test" (it is Opus's
frozen spec, imported as-is) - this file only adds new cases, never edits that one."""
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from phase_anchors_v1 import Anchor, BAR  # noqa: E402
from unified_phase_v1 import resolve, PHRASE, BLOCK, INFO, NONE  # noqa: E402

sys.path.insert(0, str(ROOT / "tests"))
from test_unified_phase_v1 import _random_case, S, K  # noqa: E402


class HumanVoteTests(unittest.TestCase):
    def test_human_bar_residue_confirms_with_zero_anchors(self):
        d = resolve([], o_cur=10, human_bar_residue=2)
        self.assertEqual(d.bar_status, "confirmado")
        self.assertEqual(d.origin % BAR, 2)
        self.assertIn(d.severity, (INFO, NONE))

    def test_human_bar_residue_overrides_a_real_anchor_conflict(self):
        d = resolve([Anchor(0, S), Anchor(97, K), Anchor(193, K)], o_cur=0, human_bar_residue=1)
        self.assertEqual(d.bar_status, "confirmado")
        self.assertEqual(d.origin % BAR, 1)

    def test_human_phrase_residue_confirms_without_touching_bar_residue(self):
        d = resolve([Anchor(0, S)], o_cur=0, human_bar_residue=0, human_phrase_residue=8)
        self.assertEqual(d.phrase_status, "confirmado")
        self.assertEqual(d.origin % PHRASE, 8)
        self.assertEqual(d.origin % BAR, 0)  # U3: frase never moves bar residue

    def test_bar_insuficiente_still_blocks_unconditionally(self):
        # 2026-11-02 point 2 (user audit, after A4): "frase insuficiente no bloquea" must NEVER have
        # leaked into compás - a single anchor contradicting Rekordbox's own bar-1 vote (real case: Mago)
        # is 2 real, disagreeing sources - an actionable question, not nothing-to-ask. Verified unchanged
        # byte-for-byte across the A4 edit (diffed against the pre-A4 backup); this test locks it in
        # permanently so a future edit can't silently merge the two levels' blocking rules.
        d = resolve([Anchor(1, K)], o_cur=0, rb_bar_residue=0)  # 1 anchor (≡1), Rekordbox says ≡0: disagree
        self.assertEqual(d.bar_status, "insuficiente")
        self.assertEqual(d.severity, BLOCK)

    def test_bar_conflicto_still_blocks_unconditionally(self):
        d = resolve([Anchor(0, S), Anchor(97, K), Anchor(193, K)], o_cur=0)
        self.assertEqual(d.bar_status, "conflicto")
        self.assertEqual(d.severity, BLOCK)

    def test_kicks_on_another_downbeat_never_move_an_answered_compas(self):
        # 2026-12-14 real bug (found by the browser walk): two kicks agreeing on a frase moved the origin back to
        # their own downbeat, so all three answers gave the same plan and were marked "respetada"
        anchors = [Anchor(32, K), Anchor(64, K), Anchor(19, S)]
        for residue in range(BAR):
            d = resolve(anchors, o_cur=0, human_bar_residue=residue)
            self.assertEqual(d.origin % BAR, residue)
            self.assertEqual(d.bar_status, "confirmado")

    def test_kicks_on_the_answered_compas_still_vote_the_frase(self):
        d = resolve([Anchor(35, K), Anchor(67, K), Anchor(32, K)], o_cur=0, human_bar_residue=3)
        self.assertEqual(d.origin % PHRASE, 3)

    def test_an_answered_compas_holds_on_random_anchors(self):
        rng = random.Random(11)
        for _ in range(500):
            anchors, o_cur = _random_case(rng)
            residue = rng.randrange(BAR)
            self.assertEqual(resolve(anchors, o_cur, human_bar_residue=residue).origin % BAR, residue)

    def test_no_human_votes_behaves_exactly_as_before(self):
        rng = random.Random(3)
        for _ in range(500):
            an, o = _random_case(rng)
            d_explicit_none = resolve(an, o, human_bar_residue=None, human_phrase_residue=None)
            d_default = resolve(an, o)
            self.assertEqual(d_explicit_none, d_default)


if __name__ == "__main__":
    unittest.main()
