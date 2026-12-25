"""write_screen_v1: today / after / what changes of one track, out of the writer's own plan."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
import write_screen_v1 as wsv  # noqa: E402

NAMES = ("pink", "red", "orange", "yellow", "green", "aqua", "blue", "purple")


def name(color):
    return NAMES[color] if 0 <= color < len(NAMES) else None


def cue(ms, color=4, comment="", id=None):
    return {"in_ms": ms, "color": color, "comment": comment, **({"id": id} if id else {})}


def hot(kind, ms, index=1, id=None):
    return {"kind": kind, "in_ms": ms, "color_table_index": index, **({"id": id} if id else {})}


class MemoryCues(unittest.TestCase):
    def test_after_is_what_stays_plus_what_the_plan_inserts(self):
        today = [cue(0, id="a"), cue(5000, comment="mine", id="b"), cue(20000, id="c")]
        plan = {"delete": [today[0], today[2]], "insert": [cue(30000, 6), cue(0, 4)]}
        self.assertEqual([(c["in_ms"], c["comment"]) for c in wsv.after_memory(today, plan)], [(0, ""), (5000, "mine"), (30000, "")])

    def test_only_what_differs_is_told(self):
        today = [cue(0, 4), cue(141000, 6), cue(217000, 6, "Am"), cue(300000, 1)]
        after = [cue(0, 4), cue(155000, 6), cue(217000, 0, "C"), cue(400000, 2)]
        self.assertEqual(wsv.memory_changes(today, after, name), [
            {"kind": "moved", "ms": 141000, "toMs": 155000},
            {"kind": "colour", "ms": 217000, "from": "blue", "to": "pink"},
            {"kind": "comment", "ms": 217000, "from": "Am", "to": "C"},
            {"kind": "removed", "ms": 300000},
            {"kind": "added", "ms": 400000},
        ])
        self.assertEqual(wsv.memory_changes(today, list(today), name), [])

    def test_a_moved_cue_is_paired_with_the_one_of_its_colour_and_only_within_reach(self):
        self.assertEqual(wsv.memory_changes([cue(10000, 6)], [cue(9000, 1), cue(14000, 6)], name),
                         [{"kind": "added", "ms": 9000}, {"kind": "moved", "ms": 10000, "toMs": 14000}])
        self.assertEqual([c["kind"] for c in wsv.memory_changes([cue(0)], [cue(wsv.MOVED_WITHIN_MS + 1)], name)], ["removed", "added"])


class Sections(unittest.TestCase):
    def test_each_pad_is_compared_with_itself(self):
        today = [hot(1, 0), hot(3, 141000), hot(6, 300000), hot(8, 5)]
        after = [hot(1, 0, index=9), hot(2, 60000), hot(3, 155000), hot(8, 5)]
        self.assertEqual(wsv.section_changes(today, after), [
            {"kind": "colour", "section": "Intro", "ms": 0},
            {"kind": "added", "section": "Build Up", "ms": 60000},
            {"kind": "moved", "section": "Main", "ms": 141000, "toMs": 155000},
            {"kind": "removed", "section": "Outro", "ms": 300000},
        ])


class TrackView(unittest.TestCase):
    def test_a_new_track_and_a_changing_one(self):
        plan = {"delete": [], "insert": [cue(0, 4), cue(60000, 6)], "hot": {"delete": [], "insert": [hot(1, 0)]}}
        view = wsv.track_view([], [], plan, False, name)
        self.assertEqual((view["kind"], view["cueCount"], view["sectionCount"]), ("new", 2, 1))
        self.assertEqual(view["after"], {"strip": [{"ms": 0, "color": "green"}, {"ms": 60000, "color": "blue"}],
                                         "sections": [{"name": "Intro", "ms": 0}]})
        self.assertEqual(view["today"], {"strip": [], "sections": []})
        self.assertEqual(wsv.track_view([cue(0, id="a")], [], {"delete": [], "insert": []}, True, name)["kind"], "change")

    def test_a_hot_cue_of_the_persons_own_on_a_pad_is_not_a_section(self):
        today = [hot(1, 0, id="pha"), hot(3, 90000, id="theirs")]
        view = wsv.track_view([], today, {"delete": [], "insert": []}, True, name, owned_hot=[{"id": "pha"}])
        self.assertEqual(view["today"]["sections"], [{"name": "Intro", "ms": 0}])
        self.assertEqual(view["after"]["sections"], [{"name": "Intro", "ms": 0}])
        self.assertEqual(view["sectionChanges"], [])


if __name__ == "__main__":
    unittest.main()
