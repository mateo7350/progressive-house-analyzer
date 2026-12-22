"""The review API side of the loop playlists: the state it shows, the decisions it stores and the write command's guards."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
import loop_playlists_api_v1 as lpa  # noqa: E402
import loop_playlists_decisions_v1 as ld  # noqa: E402
import loop_playlists_v1 as lp  # noqa: E402
import loop_playlists_write_v1 as lw  # noqa: E402


def quad(arc, n=1):
    return {"quadrature": n, "start_seconds": 15.0 * (n - 1), "end_seconds": 15.0 * n, "kind": "color", "arc": arc}


class State(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.d = Path(self.t.name)
        self.inputs = self.d / "inputs.json"
        self.inputs.write_text(json.dumps([
            {"content_id": "1", "plan_computed_at": "T1", "quadratures": [quad(0)]},
            {"content_id": "2", "plan_computed_at": "T2", "quadratures": [quad(3)]},
            {"content_id": "3", "plan_computed_at": "OLD", "quadratures": [quad(0)]},
            {"content_id": "4", "skipped": "sin plan"}]), encoding="utf-8")
        self.stamps = {"1": "T1", "2": "T2", "3": "T3"}
        self.complete = {"1": True, "2": True, "3": True}
        for name, fn in (("_plan_stamp", self.stamps.get), ("sections_complete", lambda c: self.complete[c])):
            original = getattr(lpa, name)
            setattr(lpa, name, fn)
            self.addCleanup(setattr, lpa, name, original)

    def test_a_track_whose_plan_is_newer_than_its_inputs_is_stale_and_left_out(self):
        tracks, stale = lpa.load_tracks({"1": "2026-01-02"}, self.inputs)
        self.assertEqual((sorted(tracks), stale), (["1", "2"], ["3"]))
        self.assertEqual(tracks["1"]["added"], "2026-01-02")

    def test_sections_are_read_live_not_from_the_inputs(self):
        self.complete["2"] = False
        tracks, _ = lpa.load_tracks({}, self.inputs)
        self.assertFalse(tracks["2"]["sections_complete"])

    def test_state_lists_entries_excluded_with_a_reason_and_pending_sections(self):
        self.complete["2"] = False
        tracks, stale = lpa.load_tracks({}, self.inputs)
        s = lpa.state(tracks, stale, self.d / "dec", self.d / "st")
        naranja = s["playlists"][0]
        self.assertEqual([e["contentId"] for e in naranja["entries"]], ["1"])
        self.assertEqual(naranja["pendingSections"], 1)
        azul = s["playlists"][3]
        self.assertEqual(azul["entries"], [])                  # track 2 is Azul but its sections are not complete
        self.assertEqual([x["contentId"] for x in azul["excluded"]], ["1"])
        self.assertIn("Naranja", azul["excluded"][0]["text"])  # the reason names the colour that rules it out
        self.assertEqual(s["staleInputs"], ["3"])

    def test_a_pin_shows_the_warning_and_marks_the_playlist_outdated_against_what_was_written(self):
        tracks, stale = lpa.load_tracks({}, self.inputs)
        before = lpa.state(tracks, stale, self.d / "dec", self.d / "st")
        self.assertTrue(before["outdated"])                    # never written, and it has tracks
        everything = {str(k): [e["content_id"] for e in v["entries"]] for k, v in lp.build_playlists_detail(tracks).items()}
        lw.save_state({"folder_id": "F", "playlists": {k: "P" + k for k in everything if k != "sin_armonia"},
                       "written": {k: v for k, v in everything.items() if k != "sin_armonia"}, "written_at": "now",
                       "names": {str(k): lp.loop_label(k) for k in range(6)}}, self.d / "st")
        current = lpa.state(tracks, stale, self.d / "dec", self.d / "st")
        self.assertFalse(current["outdated"])
        ld.decide(0, "2", ld.PIN, self.d / "dec")
        pinned = lpa.state(tracks, stale, self.d / "dec", self.d / "st")
        entry = pinned["playlists"][0]["entries"][-1]
        self.assertEqual((entry["contentId"], entry["pinned"], entry["warning"]["reason"]), ("2", True, "afuera"))
        self.assertTrue(pinned["outdated"])
        self.assertEqual(pinned["playlists"][0]["outdated"], {"added": 1, "removed": 0})


class Commands(unittest.TestCase):
    def setUp(self):
        try:
            import review_api as api
        except ImportError as exc:                       # .venv has no pyrekordbox: these run in .venv-rekordbox-audit
            raise unittest.SkipTest(f"review_api needs .venv-rekordbox-audit ({exc})")
        self.api = api

    def test_decide_stores_in_the_process_store_and_refuses_what_is_invalid(self):
        out = self.api.cmd_loop_playlists_decide({"loop": 2, "contentId": "zz-test", "action": "pin"})
        self.assertEqual(out["decision"]["action"], "pin")
        self.addCleanup(lambda: ld.decide(2, "zz-test", ld.CLEAR))
        self.assertNotIn(str(ROOT / "data"), str(ld.store_dir()))
        for req, code in (({"loop": 2, "contentId": "zz-test", "action": "pin"}, "ALREADY_DECIDED"),
                          ({"loop": 9, "contentId": "x", "action": "pin"}, "BAD_LOOP"),
                          ({"loop": 1, "contentId": "x", "action": "nope"}, "BAD_ACTION")):
            with self.assertRaises(self.api.ApiError) as cm:
                self.api.cmd_loop_playlists_decide(req)
            self.assertEqual(cm.exception.code, code)

    def test_write_refuses_a_bad_request_a_missing_confirmation_and_lists_that_changed(self):
        api = self.api
        original = api._loop_playlists_now
        api._loop_playlists_now = lambda: ({"1": {"quads": [quad(0)], "sections_complete": True, "added": None}}, [])
        self.addCleanup(setattr, api, "_loop_playlists_now", original)
        for req, code in (({}, "BAD_REQUEST"), ({"expected": {"0": [1]}}, "BAD_REQUEST"),
                          ({"expected": {"0": ["1"]}}, "CONFIRM_REQUIRED"),
                          ({"expected": {"0": ["other"]}, "confirm": True}, "PLAYLISTS_CHANGED")):
            with self.assertRaises(api.ApiError, msg=code) as cm:
                api.cmd_loop_playlists_write(req)
            self.assertEqual(cm.exception.code, code)

    def test_a_dry_run_needs_no_confirmation_and_reports_without_writing(self):
        api = self.api
        original, writer = api._loop_playlists_now, api.lpw.write
        api._loop_playlists_now = lambda: ({"1": {"quads": [quad(0)], "sections_complete": True, "added": None}}, [])
        seen = {}

        def fake(db, desired, apply=False, **kw):
            seen["apply"], seen["desired"] = apply, desired
            return {"plan": {"folder": {"action": "create"}, "items": [{"loop": 0, "name": "Naranja", "status": "create",
                    "added": ["1"], "removed": [], "removed_titles": []}]}}
        api.lpw.write = fake
        self.addCleanup(setattr, api, "_loop_playlists_now", original)
        self.addCleanup(setattr, api.lpw, "write", writer)
        expected = {str(k): v for k, v in lw.desired_lists(
            {k: v for k, v in lp.build_playlists({"1": {"quads": [quad(0)], "sections_complete": True, "added": None}}).items()},
            {"playlists": {}}).items()}
        out = api.cmd_loop_playlists_write({"expected": expected, "dryRun": True})
        self.assertEqual((seen["apply"], out["dryRun"], out["folder"], out["playlists"][0]["added"]), (False, True, "create", 1))


if __name__ == "__main__":
    unittest.main()
