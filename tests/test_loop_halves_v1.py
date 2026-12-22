"""The halves rule (prepared, NOT applied): whole quadrature and each half judged against a loop's family with the
system's own tie fraction (0.95) and confidence threshold (0.10); no thresholds of its own."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
import loop_halves_v1 as lh  # noqa: E402
import loop_playlists_v1 as lp  # noqa: E402

TIE, CONF = 0.95, 0.10


def sc(**by_arc):
    s = [0.0] * 6
    for k, v in by_arc.items():
        s[int(k[1:])] = v
    return s


def classify(whole, h1, h2, loop=0):
    return lh.classify(whole, [h1, h2], loop, TIE, CONF)


class ClassifyTests(unittest.TestCase):
    def test_family_is_the_arc_and_its_two_neighbours_around_the_circle(self):
        self.assertEqual(lh.family(0), [0, 1, 5])
        self.assertEqual(lh.family(3), [2, 3, 4])

    def test_compatible_when_whole_and_both_halves_fit_the_family(self):
        whole = sc(a0=0.5, a3=0.5)  # tie between the loop's arc and a far one
        self.assertEqual(classify(whole, sc(a0=0.5, a3=0.4), sc(a0=0.6), 0)["verdict"], lh.COMPATIBLE)

    def test_a_half_that_goes_clearly_outside_makes_it_a_real_mix_so_duda(self):
        c = classify(sc(a0=0.5, a3=0.5), sc(a0=0.6), sc(a3=0.6, a0=0.2), 0)
        self.assertEqual((c["verdict"], c["why"], c["halves_fit"]), (lh.DUDA, "mitad", [True, False]))

    def test_poor_with_everything_is_duda(self):
        c = classify(sc(a0=0.08, a3=0.08), sc(a0=0.08), sc(a0=0.08), 0)
        self.assertEqual((c["verdict"], c["why"]), (lh.DUDA, "pobre"))

    def test_clearly_better_outside_is_incompatible(self):
        c = classify(sc(a0=0.2, a3=0.6), sc(a3=0.6), sc(a3=0.6), 0)
        self.assertEqual(c["verdict"], lh.INCOMPATIBLE)

    def test_the_tolerance_is_the_systems_tie_fraction(self):
        edge = lh.classify(sc(a0=0.95, a3=1.0), [sc(a0=0.95, a3=1.0)] * 2, 0, TIE, CONF)
        self.assertEqual(edge["verdict"], lh.COMPATIBLE)           # exactly at the tolerance = tied
        under = lh.classify(sc(a0=0.94, a3=1.0), [sc(a0=0.94, a3=1.0)] * 2, 0, TIE, CONF)
        self.assertEqual(under["verdict"], lh.INCOMPATIBLE)

    def test_a_neighbour_in_the_family_counts_and_a_exact_tie_picks_the_lowest_arc(self):
        self.assertEqual(lh.family_best(sc(a1=0.5, a5=0.5), 0), (1, 0.5))


def stretch(scores, halves, doubt, loop_thresholds=True):
    q = {"quadrature": 2, "start_seconds": 16.0, "kind": "green", "arc": None, "cause": "empate", "doubt_arcs": doubt,
         "reliable": False, "arc_scores": scores, "half_scores": halves, "half_start_seconds": 24.0,
         "thresholds": {"tie_fraction": TIE, "confidence": CONF}}
    return q


def colour(n, arc):
    return {"quadrature": n, "start_seconds": n * 16.0, "kind": "color", "arc": arc, "reliable": True}


class PlaylistsWithTheHalvesRule(unittest.TestCase):
    def test_both_rules_stay_calculable_and_can_disagree(self):
        # tie between loop arc 0 and a far arc 3; second half goes to 3
        q = stretch(sc(a0=0.5, a3=0.5), [sc(a0=0.6), sc(a3=0.6, a0=0.2)], [0, 3])
        t = {"a": {"quads": [colour(1, 0), q], "sections_complete": True, "added": None}}
        familia = lp.build_playlists(t, rule=lp.RULE_FAMILIA)[0][0]["group"]
        mitades = lp.build_playlists(t, rule=lp.RULE_MITADES)[0][0]["group"]
        self.assertEqual((familia, mitades), (lp.CON_DUDA, lp.CON_DUDA))
        ok = stretch(sc(a0=0.5, a3=0.5), [sc(a0=0.6, a3=0.5), sc(a0=0.5, a3=0.5)], [0, 3])
        t2 = {"a": {"quads": [colour(1, 0), ok], "sections_complete": True, "added": None}}
        self.assertEqual(lp.build_playlists(t2, rule=lp.RULE_FAMILIA)[0][0]["group"], lp.CON_DUDA)
        self.assertEqual(lp.build_playlists(t2, rule=lp.RULE_MITADES)[0][0]["group"], lp.SEGURO)

    def test_incompatible_stretch_rules_the_track_out_only_under_the_halves_rule(self):
        out = stretch(sc(a0=0.2, a3=0.6), [sc(a3=0.6)] * 2, [0, 3])
        t = {"a": {"quads": [colour(1, 0), out], "sections_complete": True, "added": None}}
        self.assertEqual(len(lp.build_playlists(t, rule=lp.RULE_MITADES)[0]), 0)
        self.assertEqual(len(lp.build_playlists(t, rule=lp.RULE_FAMILIA)[0]), 1)

    def test_the_default_rule_is_still_the_family_one(self):
        t = {"a": {"quads": [colour(1, 0)], "sections_complete": True, "added": None}}
        self.assertEqual(lp.build_playlists(t), lp.build_playlists(t, rule=lp.RULE_FAMILIA))


if __name__ == "__main__":
    unittest.main()
