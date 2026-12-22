import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
import loop_playlists_v1 as lp  # noqa: E402


def color(n, arc):
    return {"quadrature": n, "start_seconds": n * 16.0, "kind": "color", "arc": arc, "reliable": True}


def green(n, cause, doubt=()):
    return {"quadrature": n, "start_seconds": n * 16.0, "kind": "green", "arc": None, "cause": cause,
            "doubt_arcs": list(doubt), "reliable": False}


def voice(n, under=None, doubt=()):
    q = {"quadrature": n, "start_seconds": n * 16.0, "kind": "voice", "arc": under, "under_arc": under,
         "reliable": under is not None}
    if under is None:
        q.update({"cause": "empate", "doubt_arcs": list(doubt)})
    return q


def track(quads, added="2026-01-01", sections=True):
    return {"quads": quads, "sections_complete": sections, "added": added}


class RuleCases(unittest.TestCase):
    def test_everything_of_the_loop_colour_enters(self):
        ev = lp.evaluate([color(1, 2), color(2, 2)], 2)
        self.assertEqual((ev["fits"], ev["own"]), (True, 2))

    def test_colour_plus_neighbours_enters_and_the_circle_wraps(self):
        ev = lp.evaluate([color(1, 0), color(2, 1), color(3, 5)], 0)  # 5 and 1 are both neighbours of 0
        self.assertEqual((ev["fits"], ev["neighbor"]), (True, 2))

    def test_one_far_stretch_rules_the_track_out_and_says_where(self):
        ev = lp.evaluate([color(1, 0), color(2, 0), color(3, 2)], 0)
        self.assertFalse(ev["fits"])
        self.assertEqual((ev["reason"], ev["out_at"]["arcs"], ev["out_at"]["quadrature"], ev["out_at"]["how"]), ("afuera", [2], 3, "color"))

    def test_green_without_harmony_is_compatible(self):
        self.assertTrue(lp.evaluate([color(1, 3), green(2, "sin_armonia")], 3)["fits"])

    def test_a_tie_whose_colours_are_all_inside_the_family_is_compatible(self):
        self.assertTrue(lp.evaluate([color(1, 0), green(2, "empate", [0, 1])], 0)["fits"])
        # loop 0: arcs 5 and 1 are its two neighbours; ring_dist(5, 1) = 2 but both are inside the family
        self.assertTrue(lp.evaluate([color(1, 0), green(2, "empate", [5, 1])], 0)["fits"])

    def test_a_tie_with_ANY_colour_outside_the_family_keeps_the_track_out(self):
        for tie in ([1, 3], [0, 3], [2, 4]):
            ev = lp.evaluate([color(1, 0), green(2, "empate", tie)], 0)
            self.assertFalse(ev["fits"], tie)
            self.assertEqual((ev["reason"], ev["out_at"]["how"], ev["out_at"]["arcs"]), ("afuera", "tie", tie))

    def test_the_same_tie_is_judged_per_loop(self):
        tie = [5, 1]
        self.assertTrue(lp.evaluate([color(1, 0), green(2, "empate", tie)], 0)["fits"])      # both inside the family of 0
        self.assertFalse(lp.evaluate([color(1, 5), green(2, "empate", tie)], 5)["fits"])     # 1 is far from 5

    def test_low_confidence_uses_the_most_probable_arc(self):
        ev = lp.evaluate([color(1, 0), green(2, "confianza_baja", [0])], 0)
        self.assertEqual((ev["fits"], ev["own"]), (True, 2))
        self.assertTrue(lp.evaluate([color(1, 0), green(2, "confianza_baja", [5])], 0)["fits"])
        out = lp.evaluate([color(1, 0), green(2, "confianza_baja", [3])], 0)
        self.assertEqual((out["fits"], out["out_at"]["how"]), (False, "low_confidence"))

    def test_voice_with_a_reliable_arc_is_judged_like_a_colour(self):
        self.assertTrue(lp.evaluate([color(1, 4), voice(2, under=5)], 4)["fits"])
        ev = lp.evaluate([color(1, 4), voice(2, under=1)], 4)
        self.assertEqual((ev["fits"], ev["out_at"]["how"]), (False, "voice_arc"))

    def test_voice_with_an_unreliable_arc_is_judged_by_its_possible_colours(self):
        self.assertTrue(lp.evaluate([color(1, 4), voice(2, doubt=[4, 5])], 4)["fits"])
        ev = lp.evaluate([color(1, 4), voice(2, doubt=[4, 1])], 4)
        self.assertEqual((ev["fits"], ev["out_at"]["how"]), (False, "voice_doubt"))

    def test_voice_with_no_possible_colour_cannot_be_judged_so_it_stays_out(self):
        ev = lp.evaluate([color(1, 4), voice(2, doubt=[])], 4)
        self.assertEqual((ev["fits"], ev["out_at"]["how"]), (False, "voice_no_arc"))

    def test_a_track_with_no_colour_stretch_is_not_in_colour_playlists(self):
        ev = lp.evaluate([green(1, "sin_armonia"), green(2, "empate", [0, 1])], 0)
        self.assertEqual((ev["fits"], ev["reason"]), (False, "sin_color"))

    def test_a_track_all_green_with_harmony_does_not_enter_any_playlist(self):
        t = {"a": track([green(1, "empate", [0, 1]), green(2, "confianza_baja", [2])])}
        out = lp.build_playlists(t)
        self.assertTrue(all(out[k] == [] for k in lp.LOOP_KEYS))

    def test_sin_armonia_playlist_is_only_for_all_green_without_harmony(self):
        t = {"a": track([green(1, "sin_armonia"), green(2, "sin_armonia")]),
             "b": track([green(1, "sin_armonia"), green(2, "empate", [0, 1])]),
             "c": track([green(1, "sin_armonia"), color(2, 0)])}
        out = lp.build_playlists(t)
        self.assertEqual([e["content_id"] for e in out[lp.SIN_ARMONIA_KEY]], ["a"])
        self.assertEqual([e["content_id"] for e in out[0]], ["c"])

    def test_the_sequence_is_counted_by_quadratures_not_by_runs(self):
        # one quadrature of the loop colour among many neighbours still enters; 1 far quadrature among 9 does not
        self.assertTrue(lp.evaluate([color(1, 0)] + [color(i, 1) for i in range(2, 11)], 0)["fits"])
        self.assertFalse(lp.evaluate([color(i, 0) for i in range(1, 10)] + [color(10, 3)], 0)["fits"])


class ExcludedList(unittest.TestCase):
    def test_each_playlist_lists_who_is_out_with_time_and_cause(self):
        t = {"in": track([color(1, 0)]), "far": track([color(1, 0), color(5, 3)]),
             "tie": track([color(1, 0), green(3, "empate", [0, 3])]), "pending": track([color(1, 0)], sections=False)}
        d = lp.build_playlists_detail(t)[0]
        self.assertEqual([e["content_id"] for e in d["entries"]], ["in"])
        ex = {e["content_id"]: e for e in d["excluded"]}
        self.assertEqual(sorted(ex), ["far", "tie"])
        self.assertEqual((ex["far"]["at"]["quadrature"], ex["far"]["at"]["how"], ex["far"]["at"]["start_seconds"]), (5, "color", 80.0))
        self.assertEqual((ex["tie"]["at"]["how"], ex["tie"]["at"]["arcs"]), ("tie", [0, 3]))
        self.assertEqual(d["pending_sections"], 1)

    def test_the_excluded_text_names_the_colour_and_the_time(self):
        text = lp.describe_exclusion("afuera", {"start_seconds": 270.0, "how": "color", "arcs": [2]})
        self.assertIn("Celeste", text)
        self.assertIn("4:30", text)
        tie = lp.describe_exclusion("afuera", {"start_seconds": 83.0, "how": "tie", "arcs": [0, 3]})
        self.assertIn("1:23", tie)
        self.assertIn("Azul", tie)

    def test_a_manual_exclusion_is_listed_as_manual(self):
        t = {"a": track([color(1, 0)])}
        d = lp.build_playlists_detail(t, {0: {"exclude": ["a"]}})[0]
        self.assertEqual(d["excluded"], [{"content_id": "a", "reason": "manual", "at": None}])
        self.assertEqual(d["entries"], [])


class SectionsRequirement(unittest.TestCase):
    def test_tracks_without_complete_sections_are_not_listed_but_the_preview_lists_them(self):
        t = {"a": track([color(1, 0)], sections=False), "b": track([color(1, 0)], sections=True)}
        self.assertEqual([e["content_id"] for e in lp.build_playlists(t)[0]], ["b"])
        self.assertEqual({e["content_id"] for e in lp.build_playlists(t, require_sections=False)[0]}, {"a", "b"})


class Ordering(unittest.TestCase):
    def test_by_share_of_the_loop_colour_then_newest_then_id(self):
        t = {"l1_few": track([color(1, 0), color(2, 0)]),
             "l1_many": track([color(1, 0), color(2, 0), color(3, 0)]),
             "l2": track([color(1, 0), color(2, 1), color(3, 1), color(4, 1)]),
             "t_new": track([color(1, 0), color(2, 0)], added="2026-06-01"),
             "t_none": track([color(1, 0), color(2, 0)], added=None)}
        got = [e["content_id"] for e in lp.build_playlists(t)[0]]
        # share 1 for the four all-loop-colour tracks: newest first, no date last, ties by id; then the 1/4 one
        self.assertEqual(got, ["t_new", "l1_few", "l1_many", "t_none", "l2"])

    def test_the_share_is_over_all_quadratures_not_a_count(self):
        t = {"short": track([color(1, 0), color(2, 0)]),                                     # 2/2
             "long": track([color(i, 0) for i in range(1, 9)] + [green(9, "sin_armonia")])}  # 8/9
        self.assertEqual([e["content_id"] for e in lp.build_playlists(t)[0]], ["short", "long"])

    def test_an_empty_sin_armonia_playlist_is_not_created(self):
        empty = lp.build_playlists({"a": track([color(1, 0)])})
        self.assertNotIn(lp.SIN_ARMONIA_KEY, lp.playlists_to_create(empty))
        self.assertEqual(lp.playlists_to_create(empty), [0, 1, 2, 3, 4, 5])
        full = lp.build_playlists({"a": track([green(1, "sin_armonia")])})
        self.assertIn(lp.SIN_ARMONIA_KEY, lp.playlists_to_create(full))

    def test_same_everything_is_broken_by_numeric_id(self):
        t = {i: track([color(1, 0)]) for i in ("100", "9", "30")}
        self.assertEqual([e["content_id"] for e in lp.build_playlists(t)[0]], ["9", "30", "100"])

    def test_composition_is_reported(self):
        t = {"a": track([color(1, 0), color(2, 1), voice(3, under=0), green(4, "sin_armonia"), green(5, "empate", [0, 1])])}
        c = lp.build_playlists(t)[0][0]["composition"]
        self.assertEqual((c["arcs"][0], c["arcs"][1], c["voice"], c["green_sin_armonia"], c["green_con_armonia"]), (1, 1, 1, 1, 1))


class ManualAdjustments(unittest.TestCase):
    def test_exclude_removes_and_pin_adds_at_the_end_with_the_reason(self):
        t = {"in": track([color(1, 0)]), "far": track([color(1, 0), color(2, 3)]), "gone": track([color(1, 0)])}
        out = lp.build_playlists(t, {0: {"pin": ["far"], "exclude": ["gone"]}})[0]
        self.assertEqual([e["content_id"] for e in out], ["in", "far"])
        self.assertEqual(out[1]["warning"]["reason"], "afuera")
        self.assertEqual(out[1]["warning"]["at"]["arcs"], [3])
        self.assertIn("Azul", lp.describe_exclusion(out[1]["warning"]["reason"], out[1]["warning"]["at"]))
        self.assertTrue(out[1]["pinned"])

    def test_a_pinned_track_that_fits_keeps_its_natural_place_without_warning(self):
        t = {"a": track([color(1, 0)]), "b": track([color(1, 0), color(2, 1)])}
        out = lp.build_playlists(t, {0: {"pin": ["b"]}})[0]
        self.assertEqual([e["content_id"] for e in out], ["a", "b"])
        self.assertIsNone(out[1]["warning"])

    def test_a_pinned_track_without_sections_is_listed_last_with_that_warning(self):
        t = {"a": track([color(1, 0)], sections=False), "b": track([color(1, 0)])}
        out = lp.build_playlists(t, {0: {"pin": ["a"]}})[0]
        self.assertEqual([(e["content_id"], (e["warning"] or {}).get("reason")) for e in out], [("b", None), ("a", "sin_secciones")])

    def test_exclude_wins_over_pin(self):
        t = {"a": track([color(1, 0)])}
        self.assertEqual(lp.build_playlists(t, {0: {"pin": ["a"], "exclude": ["a"]}})[0], [])


class Determinism(unittest.TestCase):
    SCRIPT = (
        "import json,sys;sys.path.insert(0,sys.argv[1]);import loop_playlists_v1 as lp;"
        "q=lambda n,a:{'quadrature':n,'start_seconds':n*16.0,'kind':'color','arc':a,'reliable':True};"
        "g=lambda n,d:{'quadrature':n,'start_seconds':n*16.0,'kind':'green','arc':None,'cause':'empate','doubt_arcs':d,'reliable':False};"
        "t={str(i):{'quads':[q(1,i%6),q(2,(i+1)%6),g(3,[(i+2)%6,i%6])],'sections_complete':True,'added':'2026-0%d-01'%(1+i%3)} for i in range(60)};"
        "m={0:{'pin':['5','7'],'exclude':['6']},'sin_armonia':{'pin':['1']}};"
        "print(json.dumps({str(k):v for k,v in lp.build_playlists(t,m).items()},sort_keys=True))"
    )

    def test_identical_playlists_in_five_processes_with_different_hash_seeds(self):
        outs = set()
        for seed in ("0", "1", "42", "777", "31337"):
            env = {**os.environ, "PYTHONHASHSEED": seed}
            r = subprocess.run([sys.executable, "-c", self.SCRIPT, str(ROOT / "scripts" / "product")], env=env,
                               capture_output=True, text=True, encoding="utf-8", check=True)
            outs.add(r.stdout)
        self.assertEqual(len(outs), 1)
        data = json.loads(outs.pop())
        self.assertGreater(len(data["0"]), 0)


if __name__ == "__main__":
    unittest.main()
