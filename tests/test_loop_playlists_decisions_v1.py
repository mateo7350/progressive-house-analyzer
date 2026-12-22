"""Pins and exclusions of the loop playlists: append-only, latest wins, never the real store from a test."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
import loop_playlists_decisions_v1 as ld  # noqa: E402
import loop_playlists_v1 as lp  # noqa: E402


class Decisions(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.d = Path(self.t.name)

    def test_the_default_store_is_never_the_real_one_in_a_test_process(self):
        self.assertNotIn(str(ROOT / "data"), str(ld.store_dir()))

    def test_pin_exclude_clear_latest_wins_and_nothing_is_overwritten(self):
        ld.decide(0, "10", ld.PIN, self.d)
        ld.decide(0, "10", ld.EXCLUDE, self.d)           # changed their mind: the exclusion counts now
        ld.decide(3, "10", ld.PIN, self.d)               # another playlist is independent
        ld.decide(0, "11", ld.PIN, self.d)
        ld.decide(0, "11", ld.CLEAR, self.d)
        self.assertEqual(ld.manual_map(self.d), {0: {"pin": [], "exclude": ["10"]}, 3: {"pin": ["10"], "exclude": []}})
        self.assertEqual(len(ld.load(self.d)), 5)         # append-only: every line is still there
        self.assertTrue(list(self.d.glob("decisions.*.bak.json")))

    def test_the_sin_armonia_key_and_text_numbers_are_accepted(self):
        ld.decide("2", "a", ld.PIN, self.d)
        ld.decide(lp.SIN_ARMONIA_KEY, "b", ld.EXCLUDE, self.d)
        self.assertEqual(set(ld.manual_map(self.d)), {2, lp.SIN_ARMONIA_KEY})

    def test_refusals(self):
        for args, code in (((7, "a", ld.PIN), "BAD_LOOP"), (("x", "a", ld.PIN), "BAD_LOOP"), ((True, "a", ld.PIN), "BAD_LOOP"),
                           ((0, "a", "delete"), "BAD_ACTION"), ((0, "", ld.PIN), "BAD_TRACK"), ((0, 5, ld.PIN), "BAD_TRACK"),
                           ((0, "a", ld.CLEAR), "NOTHING_TO_CLEAR")):
            with self.assertRaises(ld.DecisionError, msg=code) as cm:
                ld.decide(*args, directory=self.d)
            self.assertEqual(cm.exception.code, code)
        ld.decide(0, "a", ld.PIN, self.d)
        with self.assertRaises(ld.DecisionError) as cm:
            ld.decide(0, "a", ld.PIN, self.d)
        self.assertEqual(cm.exception.code, "ALREADY_DECIDED")
        self.assertEqual(len(ld.load(self.d)), 1)          # the refused ones wrote nothing

    def test_the_fingerprint_moves_only_when_what_counts_moves(self):
        empty = ld.fingerprint(self.d)
        ld.decide(1, "a", ld.PIN, self.d)
        pinned = ld.fingerprint(self.d)
        self.assertNotEqual(empty, pinned)
        ld.decide(1, "a", ld.CLEAR, self.d)
        self.assertEqual(ld.fingerprint(self.d), empty)

    def test_what_the_rule_receives_is_what_build_playlists_expects(self):
        q = {"quadrature": 1, "start_seconds": 0.0, "end_seconds": 15.0, "kind": "color", "arc": 0}
        tracks = {"a": {"quads": [q], "sections_complete": True, "added": None},
                  "b": {"quads": [{**q, "arc": 3}], "sections_complete": True, "added": None}}
        ld.decide(0, "b", ld.PIN, self.d)
        ld.decide(0, "a", ld.EXCLUDE, self.d)
        out = lp.build_playlists(tracks, ld.manual_map(self.d))[0]
        self.assertEqual([(e["content_id"], e["pinned"]) for e in out], [("b", True)])


if __name__ == "__main__":
    unittest.main()
