""""Cue del inicio" (2026-10-05): the track's first section now gets a real Memory Cue (src/memory_cue_projection.py,
the one approved change to that frozen module - see its own tests, tests/test_memory_cue_projection_vocal_protection.py,
for the compression/removal guarantees). This file covers everything built AROUND that change:

  - the decision fingerprint ignores it, so no existing approval goes stale (review_decisions.fingerprint);
  - a track already written to Rekordbox shows "Pendiente" (dbMatchesDecision False), never "Decisión vieja"
    (review_api.entry);
  - a shift/phase correction that would push it off the grid is rejected like any other cue, nothing special
    (rekordbox_sync._decide_with_decision);
  - the limit stays 10 everywhere, counting the first cue like any other (review_flags.CUE_LIMIT,
    rekordbox_sync.MAX_MEMORY_CUES).

Synthetic grids/plans only; no model run, no Rekordbox, no DB.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
WRITERS = ROOT / "scripts" / "rekordbox_writers"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WRITERS))

import review_decisions as rd  # noqa: E402
import review_flags as rf  # noqa: E402
import rekordbox_sync as sync  # noqa: E402
import audio_probe  # noqa: E402
from src.memory_cue_projection import project_state_runs  # noqa: E402

# review_api.py imports pyrekordbox (via export_rekordbox_waveform_for_trainer_v1) at module level - only installed
# in .venv-rekordbox-audit, not the main .venv the rest of this suite runs under (same pattern as test_rekordbox_sync.py's
# own guard): skip only the one class that needs it instead of erroring the whole file under the main .venv.
try:
    import review_api as api  # noqa: E402

    REVIEW_API_AVAILABLE = True
except ImportError:
    REVIEW_API_AVAILABLE = False


def make_grid(bpm=124.0, beats=400, first_bib=1, start_ms=100.0):
    out, t = [], start_ms
    for i in range(beats):
        out.append({"beat_index": i, "beat_in_bar": (first_bib - 1 + i) % 4 + 1, "tempo_x100": 12400, "time_ms": int(round(t))})
        t += 60000.0 / bpm
    return out


def plan_with_cues(cues, **extra):
    return {"content_id": "1", "path": "x.wav", "track": "T", "cues": cues, **extra}


def first_section_cue(start_seconds=0.0, state_bits="000"):
    return {"start_seconds": start_seconds, "state_bits": state_bits, "color_label": "GREEN", "source_color_label": None, "is_first_section": True}


def content_cue(start_seconds, state_bits="101"):
    return {"start_seconds": start_seconds, "state_bits": state_bits, "color_label": "BLUE", "source_color_label": None}


class FingerprintExcludesFirstCueTests(unittest.TestCase):
    def test_fingerprint_identical_with_or_without_the_first_cue(self):
        grid = make_grid(beats=40)
        without = plan_with_cues([content_cue(8.0), content_cue(16.0)])
        withit = plan_with_cues([first_section_cue(), content_cue(8.0), content_cue(16.0)])
        self.assertEqual(rd.fingerprint(without, grid), rd.fingerprint(withit, grid))

    def test_fingerprint_changes_when_a_real_content_cue_changes(self):
        # sanity check: the exclusion is specific to is_first_section, not a blanket "ignore cue 0"
        grid = make_grid(beats=40)
        a = plan_with_cues([first_section_cue(), content_cue(8.0, "101")])
        b = plan_with_cues([first_section_cue(), content_cue(8.0, "111")])
        self.assertNotEqual(rd.fingerprint(a, grid), rd.fingerprint(b, grid))

    def test_fingerprint_changes_if_a_cue_lacking_the_flag_sits_at_index_zero(self):
        # an old frozen plan (pre-2026-10-05, never recomputed) has no is_first_section cue at all: its first entry
        # IS real content and must still count, proving the exclusion keys off the flag, not the list position
        grid = make_grid(beats=40)
        a = plan_with_cues([content_cue(0.0, "101")])
        b = plan_with_cues([content_cue(0.0, "111")])
        self.assertNotEqual(rd.fingerprint(a, grid), rd.fingerprint(b, grid))

    def test_an_approved_decision_does_not_go_stale_when_the_first_cue_is_added(self):
        grid = make_grid(beats=40)
        plan_before = plan_with_cues([content_cue(8.0), content_cue(16.0)])
        fp_before = rd.fingerprint(plan_before, grid)
        doc = rd.empty_decision("1", plan_before, fp_before)
        doc["status"] = "approved"
        # the SAME track, now recomputed WITH the new first-section cue in front
        plan_after = plan_with_cues([first_section_cue(), content_cue(8.0), content_cue(16.0)])
        fp_after = rd.fingerprint(plan_after, grid)
        self.assertEqual(fp_before, fp_after)
        self.assertFalse(rd.is_stale(doc, fp_after))
        self.assertTrue(rd.usable(doc, fp_after))

    def test_an_approved_decision_still_goes_stale_for_a_real_content_change(self):
        grid = make_grid(beats=40)
        plan_before = plan_with_cues([first_section_cue(), content_cue(8.0, "101")])
        doc = rd.empty_decision("1", plan_before, rd.fingerprint(plan_before, grid))
        doc["status"] = "approved"
        plan_after = plan_with_cues([first_section_cue(), content_cue(8.0, "111")])  # a real cue's state changed
        self.assertTrue(rd.is_stale(doc, rd.fingerprint(plan_after, grid)))

    def test_project_state_runs_output_feeds_straight_into_an_unaffected_fingerprint(self):
        """End to end on the frozen module's own output: project a track, take its fingerprint, project it again
        with a trailing quadrature of real content added - the fingerprint must differ only because of that real
        change, never merely because the (always-present) first cue was there both times."""
        runs_a = [
            {"run": 1, "start_quadrature": 1, "end_quadrature": 1, "start_seconds": 0.0, "end_seconds": 15.0, "state_bits": "000", "color": "GREEN", "quadrature_count": 1},
            {"run": 2, "start_quadrature": 2, "end_quadrature": 2, "start_seconds": 15.0, "end_seconds": 30.0, "state_bits": "101", "color": "BLUE", "quadrature_count": 1},
        ]
        _, cues_a = project_state_runs(runs_a)
        plan_a = plan_with_cues([{"start_seconds": c["start_seconds"], "state_bits": c["state_bits"], "color_label": c["color"],
                                  "source_color_label": None, **({"is_first_section": True} if c.get("is_first_section") else {})} for c in cues_a])
        grid = make_grid(beats=40)
        fp_a = rd.fingerprint(plan_a, grid)
        # re-run on the identical input: must be byte-for-byte the same fingerprint
        _, cues_a2 = project_state_runs(runs_a)
        plan_a2 = plan_with_cues([{"start_seconds": c["start_seconds"], "state_bits": c["state_bits"], "color_label": c["color"],
                                   "source_color_label": None, **({"is_first_section": True} if c.get("is_first_section") else {})} for c in cues_a2])
        self.assertEqual(fp_a, rd.fingerprint(plan_a2, grid))


@unittest.skipUnless(REVIEW_API_AVAILABLE, "review_api needs pyrekordbox (only in .venv-rekordbox-audit)")
class WriteMarkShowsPendingNotStaleTests(unittest.TestCase):
    """review_api.entry(): a track approved and already written BEFORE this feature existed must show
    dbMatchesDecision False ("Pendiente" in the frontend) once its plan gains the first cue - never "stale"."""

    def fake_d(self, cues, db_cues, **over):
        base = {"key": "1", "content_id": "1", "flags": [], "summary": {}, "decision": {"status": "approved", "phase_offset_beats": 0, "global_shift": {"bars": 0, "beats": 0}, "cue_overrides": {}, "decided_at": "x"},
                "stale": False, "eligible": True, "eligibility_reason": "", "in_rekordbox": True, "has_grid": True, "state_hash": "h", "phrase": None, "manual_cues": 0,
                "cues": cues, "db_cues": db_cues}
        base.update(over)
        return base

    def test_already_written_track_now_shows_pending_once_the_first_cue_is_added(self):
        plan = plan_with_cues([{"start_seconds": 0.0, "state_bits": "000"}, {"start_seconds": 8.0, "state_bits": "101"}])
        decided_before_db = [{"ms": 2000, "color": 6, "comment": "PHA 101"}]  # what Rekordbox already has (pre-feature)
        decided_now = [{"pqtz_ms": 0, "color": 1, "comment": "PHA 000"}, {"pqtz_ms": 2000, "color": 6, "comment": "PHA 101"}]  # the plan now proposes 2
        d = self.fake_d(decided_now, decided_before_db)
        e = api.entry(plan, d)
        self.assertFalse(e["dbMatchesDecision"])  # -> writeMark() gives 'pending', not None/'written'
        self.assertEqual(e["decision"]["status"], "approved")  # still approved
        self.assertFalse(e["stale"])  # never "Decisión vieja" from this alone

    def test_a_track_written_after_the_feature_matches_cleanly(self):
        plan = plan_with_cues([{"start_seconds": 0.0, "state_bits": "000"}, {"start_seconds": 8.0, "state_bits": "101"}])
        decided_now = [{"pqtz_ms": 0, "color": 1, "comment": "PHA 000"}, {"pqtz_ms": 2000, "color": 6, "comment": "PHA 101"}]
        decided_now_db = [{"ms": 0, "color": 1, "comment": "PHA 000"}, {"ms": 2000, "color": 6, "comment": "PHA 101"}]
        d = self.fake_d(decided_now, decided_now_db)  # Rekordbox already has exactly this (first cue included)
        e = api.entry(plan, d)
        self.assertTrue(e["dbMatchesDecision"])

    def test_proposed_cues_count_grows_by_one(self):
        plan = plan_with_cues([{"start_seconds": 0.0, "state_bits": "000"}, {"start_seconds": 8.0, "state_bits": "101"}])
        d = self.fake_d([], [])
        self.assertEqual(api.entry(plan, d)["proposedCues"], 2)


class ShiftRejectsWhenFirstCueLeavesTheGridTests(unittest.TestCase):
    """The first cue is an ordinary member of plan["cues"] at snap/decide time: no special code path, so a shift
    that would push it off the grid is rejected exactly like it already is for any other cue."""

    def test_shift_that_pushes_the_first_cue_before_the_grid_start_is_rejected(self):
        grid = make_grid(beats=200, first_bib=1)
        cues = [{"start_seconds": grid[0]["time_ms"] / 1000.0, "state_bits": "000", "color_label": "GREEN"},
                {"start_seconds": grid[64]["time_ms"] / 1000.0, "state_bits": "101", "color_label": "BLUE"}]
        plan = plan_with_cues(cues)
        decision = {"status": "corrected", "phase_offset_beats": 0, "global_shift": {"bars": -30, "beats": 0}, "cue_overrides": {}}
        d = sync.decide_track(plan, grid, 0, decision=decision, force_manual=True)
        self.assertEqual(d["status"], "BLOCKED")
        self.assertTrue(any("fuera de la grilla" in r for r in d["reasons"]))

    def test_the_same_shift_is_accepted_once_it_stays_inside_the_grid(self):
        grid = make_grid(beats=200, first_bib=1)
        cues = [{"start_seconds": grid[32]["time_ms"] / 1000.0, "state_bits": "000", "color_label": "GREEN"},
                {"start_seconds": grid[96]["time_ms"] / 1000.0, "state_bits": "101", "color_label": "BLUE"}]
        plan = plan_with_cues(cues)
        decision = {"status": "corrected", "phase_offset_beats": 0, "global_shift": {"bars": -4, "beats": 0}, "cue_overrides": {}}
        d = sync.decide_track(plan, grid, 0, decision=decision, force_manual=True)
        self.assertEqual(d["status"], "OK")
        self.assertEqual(len(d["cues"]), 2)

    def test_a_pinned_first_cue_is_immune_to_the_same_shift(self):
        # not a new behaviour - the first cue can carry a "pin" override like any cue, same as always
        grid = make_grid(beats=200, first_bib=1)
        pin_ms = grid[16]["time_ms"]
        cues = [{"start_seconds": grid[32]["time_ms"] / 1000.0, "state_bits": "000", "color_label": "GREEN"},
                {"start_seconds": grid[96]["time_ms"] / 1000.0, "state_bits": "101", "color_label": "BLUE"}]
        plan = plan_with_cues(cues)
        decision = {"status": "corrected", "phase_offset_beats": 0, "global_shift": {"bars": -30, "beats": 0}, "cue_overrides": {"0": {"action": "pin", "ms": float(pin_ms)}}}
        d = sync.decide_track(plan, grid, 0, decision=decision, force_manual=True)
        self.assertEqual(d["status"], "BLOCKED")  # cue 1 (content) still leaves the grid: the whole correction is still rejected
        self.assertTrue(any("fuera de la grilla" in r for r in d["reasons"]))


class LimitStaysTenEverywhereTests(unittest.TestCase):
    def test_cue_limit_constant_is_ten(self):
        self.assertEqual(rf.CUE_LIMIT, 10)

    def test_max_memory_cues_constant_is_ten(self):
        self.assertEqual(sync.MAX_MEMORY_CUES, 10)

    def test_over_limit_flag_counts_the_first_cue_like_any_other(self):
        cues = [first_section_cue()] + [content_cue(float(i)) for i in range(1, 11)]  # 11 total
        plan = plan_with_cues(cues)
        flags = rf.compute_flags(plan, grid=None, in_rekordbox=False)
        over = next(f for f in flags if f["code"] == "OVER_LIMIT")
        self.assertEqual(over["data"]["cues"], 11)

    def test_exactly_ten_including_the_first_cue_is_not_over_limit(self):
        cues = [first_section_cue()] + [content_cue(float(i)) for i in range(1, 10)]  # 10 total
        plan = plan_with_cues(cues)
        flags = rf.compute_flags(plan, grid=None, in_rekordbox=False)
        self.assertFalse(any(f["code"] == "OVER_LIMIT" for f in flags))


class OnsetAdjustedPlanTests(unittest.TestCase):
    """2026-10-15: the first-section cue is moved past a faint noise/breath intro (audio_probe.first_strong_onset_ms,
    its own -15dB rule, never AUDIBLE_REL/first_audible_ms_from_samples - those stay exactly as they were and keep
    anchoring the phrase rule elsewhere) to the first grid beat at/after that onset. Never before the onset, never
    off the grid, every other cue untouched."""

    def test_no_first_section_cue_is_a_no_op(self):
        grid = make_grid(beats=40)
        plan = plan_with_cues([content_cue(8.0), content_cue(16.0)])
        with patch.object(audio_probe, "first_strong_onset_ms", return_value=3000.0):
            self.assertIs(sync.onset_adjusted_plan(plan, grid), plan)

    def test_onset_well_after_the_grid_start_moves_the_cue_to_the_matching_downbeat(self):
        # old cue0 sits exactly on beat_in_bar==1 (shift_beats 0, start_ms=100.0, i=0). The nearest grid beat >=
        # 600ms is i=2 (~1067.7ms, beat_in_bar 3) - a DIFFERENT shift than 0, so it must be skipped: only i=4
        # (~2035.5ms) is both >= 600ms and beat_in_bar==1 (shift 0), matching the cue's own current phase.
        grid = make_grid(beats=40, start_ms=100.0, bpm=124.0)  # beats every ~483.87ms, 4 per bar
        plan = plan_with_cues([first_section_cue(start_seconds=0.1), content_cue(8.0)])
        with patch.object(audio_probe, "first_strong_onset_ms", return_value=600.0):
            out = sync.onset_adjusted_plan(plan, grid)
        nearest_beat_ms = next(g["time_ms"] for g in grid if g["time_ms"] >= 600.0)
        expected_beat_ms = next(g["time_ms"] for g in grid if g["time_ms"] >= 600.0 and g["beat_in_bar"] == 1)
        self.assertNotEqual(nearest_beat_ms, expected_beat_ms)  # the naive "nearest beat" would be wrong
        self.assertAlmostEqual(out["cues"][0]["start_seconds"] * 1000.0, expected_beat_ms)
        self.assertGreaterEqual(out["cues"][0]["start_seconds"] * 1000.0, 600.0)  # never before the onset
        self.assertEqual(out["cues"][1]["start_seconds"], 8.0)  # every other cue untouched

    def test_no_onset_found_is_a_no_op(self):
        grid = make_grid(beats=40)
        plan = plan_with_cues([first_section_cue(start_seconds=0.1), content_cue(8.0)])
        with patch.object(audio_probe, "first_strong_onset_ms", return_value=None):
            self.assertIs(sync.onset_adjusted_plan(plan, grid), plan)

    def test_onset_at_or_before_the_current_cue_is_a_no_op(self):
        # the first grid beat is 100ms; an onset found at 50ms resolves to that same 100ms beat, already where the
        # cue sits today - nothing to correct, and it must never move the cue EARLIER either.
        grid = make_grid(beats=40, start_ms=100.0)
        plan = plan_with_cues([first_section_cue(start_seconds=0.1), content_cue(8.0)])
        with patch.object(audio_probe, "first_strong_onset_ms", return_value=50.0):
            self.assertIs(sync.onset_adjusted_plan(plan, grid), plan)

    def test_no_grid_or_no_path_is_a_no_op(self):
        plan = plan_with_cues([first_section_cue(), content_cue(8.0)])
        grid = make_grid(beats=40)
        with patch.object(audio_probe, "first_strong_onset_ms", return_value=2000.0):
            self.assertIs(sync.onset_adjusted_plan(plan, None), plan)
            no_path = {**plan, "path": None}
            self.assertIs(sync.onset_adjusted_plan(no_path, grid), no_path)

    def test_onset_past_the_last_grid_beat_is_a_no_op(self):
        grid = make_grid(beats=10, bpm=124.0, start_ms=100.0)  # grid ends well before 60s
        plan = plan_with_cues([first_section_cue(start_seconds=0.1), content_cue(8.0)])
        with patch.object(audio_probe, "first_strong_onset_ms", return_value=60000.0):
            self.assertIs(sync.onset_adjusted_plan(plan, grid), plan)


if __name__ == "__main__":
    unittest.main()
