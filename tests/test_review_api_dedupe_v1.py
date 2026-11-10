"""Tests for review_api._dedupe_by_path()'s real tie-break rule (2026-10-24 fix): a current HARM analysis
always wins over any other scheme for the same path; among equal-standing candidates the more recent one wins;
every real multi-candidate path is logged, never silently resolved. Does not touch Rekordbox or real data -
synthetic plan dicts only."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import review_api as api  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv-rekordbox-audit (not .venv)")


def harm_cue(state_bits="200"):
    return {"state_bits": state_bits, "state_scheme": "HARM", "color": "ORANGE"}


def hvr_cue(state_bits="001"):
    return {"state_bits": state_bits, "color": "AQUAMARINE"}


def make_plan(source, path, cues, **extra):
    return {"source": source, "path": path, "track": f"{source}-{path}", "cues": cues, **extra}


class BetterCandidateTests(unittest.TestCase):
    def test_current_harm_beats_new_scheme_regardless_of_source_priority(self):
        old_harm = make_plan("old", "a.wav", [harm_cue()], phrase_kick_support="blocking", unified_phase={"severity": "ninguna"})
        new_plain = make_plan("new", "a.wav", [hvr_cue()])
        self.assertIs(api._better_candidate(old_harm, new_plain), old_harm)
        self.assertIs(api._better_candidate(new_plain, old_harm), old_harm)

    def test_harm_missing_phrase_kick_support_or_unified_phase_is_not_current_and_loses(self):
        stale_harm = make_plan("old", "a.wav", [harm_cue()])  # no phrase_kick_support/unified_phase at all
        new_plain = make_plan("new", "a.wav", [hvr_cue()])
        with patch.object(api, "_analysis_mtime", return_value=0.0):
            self.assertIs(api._better_candidate(stale_harm, new_plain), new_plain)
            self.assertIs(api._better_candidate(new_plain, stale_harm), new_plain)

    def test_two_non_harm_plans_always_use_source_priority_never_mtime(self):
        # _analysis_mtime()'s "old" reading is the shared summary.json's mtime, bumped by any unrelated edit to
        # any of the 249 rows - never a real per-track recency signal, so it must be ignored entirely here, no
        # matter what it says. new beats old unconditionally for two non-HARM plans, exactly as before this fix.
        old_p = make_plan("old", "a.wav", [hvr_cue()])
        new_p = make_plan("new", "a.wav", [hvr_cue()])
        with patch.object(api, "_analysis_mtime", side_effect=lambda p: {"old": 999.0, "new": 1.0}[p["source"]]):
            self.assertIs(api._better_candidate(old_p, new_p), new_p)
        with patch.object(api, "_analysis_mtime", return_value=0.0):
            self.assertIs(api._better_candidate(old_p, new_p), new_p)

    def test_stale_harm_against_non_harm_also_ignores_mtime_and_uses_source_priority(self):
        stale_harm_old = make_plan("old", "a.wav", [harm_cue()])  # no phrase_kick_support/unified_phase
        new_p = make_plan("new", "a.wav", [hvr_cue()])
        with patch.object(api, "_analysis_mtime", side_effect=lambda p: {"old": 999.0, "new": 1.0}[p["source"]]):
            self.assertIs(api._better_candidate(stale_harm_old, new_p), new_p)

    def test_two_current_harm_plans_pick_the_more_recent_one(self):
        harm_a = make_plan("old", "a.wav", [harm_cue()], phrase_kick_support="blocking", unified_phase={"severity": "ninguna"})
        harm_b = make_plan("old", "a.wav", [harm_cue()], phrase_kick_support="informative", unified_phase={"severity": "ninguna"})
        with patch.object(api, "_analysis_mtime", side_effect=lambda p: 5.0 if p is harm_a else 50.0):
            self.assertIs(api._better_candidate(harm_a, harm_b), harm_b)

    def test_analysis_mtime_prefers_the_real_generated_at_field_over_file_mtime(self):
        # 2026-10-26: generated_at lives inside unified_phase (code_provenance_v1.stamp()) - a real per-track
        # timestamp, not a file's mtime (which copy/sync/restore can bump without the analysis changing).
        plan_with_stamp = make_plan("old", "a.wav", [harm_cue()], unified_phase={"severity": "ninguna", "generated_at": "2026-01-01T00:00:00+00:00"})
        with patch.object(api.sync, "OLD_LIBRARY") as mock_lib:
            mock_lib.stat.return_value.st_mtime = 99999999999.0  # would win if mtime were used instead
            t = api._analysis_mtime(plan_with_stamp)
        from datetime import datetime
        self.assertEqual(t, datetime.fromisoformat("2026-01-01T00:00:00+00:00").timestamp())

    def test_analysis_mtime_falls_back_to_file_mtime_when_no_generated_at_exists(self):
        # every real analysis today - this mechanism is new, nothing has been stamped yet.
        plan_without_stamp = make_plan("old", "a.wav", [harm_cue()], unified_phase={"severity": "ninguna"})
        with patch.object(api.sync, "OLD_LIBRARY") as mock_lib:
            mock_lib.stat.return_value.st_mtime = 123.0
            t = api._analysis_mtime(plan_without_stamp)
        self.assertEqual(t, 123.0)


class DedupeByPathIntegrationTests(unittest.TestCase):
    def test_no_collision_means_no_log_entries(self):
        plans = [make_plan("old", "a.wav", [hvr_cue()]), make_plan("new", "b.wav", [hvr_cue()])]
        out = api._dedupe_by_path(plans)
        self.assertEqual(len(out), 2)
        self.assertEqual(api.DEDUPE_LOG, [])

    def test_collision_is_logged_with_chosen_and_discarded(self):
        old_harm = make_plan("old", "a.wav", [harm_cue()], phrase_kick_support="blocking", unified_phase={"severity": "ninguna"})
        new_plain = make_plan("new", "a.wav", [hvr_cue()])
        out = api._dedupe_by_path([new_plain, old_harm])
        self.assertEqual(len(out), 1)
        self.assertIs(out[0], old_harm)
        self.assertEqual(len(api.DEDUPE_LOG), 1)
        entry = api.DEDUPE_LOG[0]
        self.assertEqual(entry["path"], "a.wav")
        self.assertTrue(entry["chosen"]["is_harm"])
        self.assertEqual(len(entry["discarded"]), 1)
        self.assertFalse(entry["discarded"][0]["is_harm"])

    def test_paths_with_no_path_are_never_collapsed_together(self):
        plans = [make_plan("old", None, [hvr_cue()]), make_plan("new", None, [hvr_cue()])]
        out = api._dedupe_by_path(plans)
        self.assertEqual(len(out), 2)
        self.assertEqual(api.DEDUPE_LOG, [])

    def test_log_is_cleared_on_every_call_not_accumulated_across_calls(self):
        old_harm = make_plan("old", "a.wav", [harm_cue()], phrase_kick_support="blocking", unified_phase={"severity": "ninguna"})
        new_plain = make_plan("new", "a.wav", [hvr_cue()])
        api._dedupe_by_path([new_plain, old_harm])
        self.assertEqual(len(api.DEDUPE_LOG), 1)
        api._dedupe_by_path([make_plan("old", "b.wav", [hvr_cue()])])
        self.assertEqual(api.DEDUPE_LOG, [])


if __name__ == "__main__":
    unittest.main()
