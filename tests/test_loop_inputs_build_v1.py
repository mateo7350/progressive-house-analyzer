"""The loop data the app makes for itself: what is missing or old gets made, what is current is left alone."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
import loop_inputs_build_v1 as lib  # noqa: E402
import loop_playlists_api_v1 as lpa  # noqa: E402


class Build(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.plans = Path(self.t.name) / "plans"
        self.plans.mkdir()
        self.out = Path(self.t.name) / "out" / "inputs.json"

    def plan(self, content_id, computed_at, blocked=False):
        rows = [{"quadrature": 1, "start_seconds": 0.0, "end_seconds": 15.0, "state_bits": "000"}]
        (self.plans / f"{content_id}.json").write_text(json.dumps(
            {"content_id": content_id, "computed_at": computed_at, "fingerprints": {"audio_sha256": "x" * 64},
             "plan": {"blocked": blocked, "rows": [] if blocked else rows}}), encoding="utf-8")

    def refresh(self):
        return lib.refresh(self.out, self.plans)

    def test_a_new_or_recalculated_track_is_pending_until_made_and_a_current_one_is_kept(self):
        self.plan("1", "T1", blocked=True)
        self.assertEqual(lib.pending(self.out, self.plans), ["1"])            # no file yet: a new track
        self.assertEqual(self.refresh(), {"computed": 1, "kept": 0})
        self.assertEqual(lib.pending(self.out, self.plans), [])
        self.assertEqual(self.refresh(), {"computed": 0, "kept": 1})
        self.plan("1", "T2", blocked=True)                                    # recalculated
        self.assertEqual(lib.pending(self.out, self.plans), ["1"])
        self.plan("2", "T1", blocked=True)
        self.assertEqual(lib.pending(self.out, self.plans), ["1", "2"])

    def test_a_change_in_the_judging_code_makes_everything_again(self):
        self.plan("1", "T1", blocked=True)
        self.refresh()
        with patch.object(lib, "code_stamp", return_value="other"):
            self.assertEqual(lib.pending(self.out, self.plans), ["1"])

    def test_missing_harmony_or_a_broken_track_is_tried_again_and_never_stops_the_others(self):
        self.plan("1", "T1")
        self.plan("2", "T1", blocked=True)
        with patch.object(lib, "load_cached_track", return_value=None):
            self.refresh()
            self.assertEqual(lib.load_entries(self.out)["1"]["skipped"], lib.NO_CACHE)
            self.assertEqual(lib.pending(self.out, self.plans), ["1"])
        with patch.object(lib, "load_cached_track", side_effect=OSError("boom")):
            self.refresh()
        entries = lib.load_entries(self.out)
        self.assertEqual((entries["1"]["skipped"], entries["2"]["skipped"]), (lib.UNREADABLE, lib.BLOCKED))

    def test_a_record_waiting_for_an_answer_is_blocked_and_a_failed_one_has_no_plan(self):
        for cid, extra in (("1", {"blocked_info": {"origin": 2}}), ("2", {"failed_reason": "boom"})):
            (self.plans / f"{cid}.json").write_text(json.dumps({"content_id": cid, "computed_at": "T1", "plan": None, **extra}), encoding="utf-8")
        self.refresh()
        entries = lib.load_entries(self.out)
        self.assertEqual((entries["1"]["skipped"], entries["2"]["skipped"]), (lib.BLOCKED, lib.NO_PLAN))

    def test_the_app_only_runs_the_build_when_something_is_pending(self):
        ran = []
        self.assertIsNone(lpa.ensure_inputs(self.out, self.plans, run=ran.append))
        self.plan("1", "T1", blocked=True)
        lpa.ensure_inputs(self.out, self.plans, run=ran.append)
        self.assertEqual(ran, [self.out])
        self.assertEqual(lpa.ensure_inputs(self.out, self.plans, run=lambda p: "no python"), "no python")


if __name__ == "__main__":
    unittest.main()
