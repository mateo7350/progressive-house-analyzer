"""build_harm_plan_v1 (2026-10-30): ONE pipeline for HARM migration and recompute - no real audio needed for
these tests (quadrature_windows is pure grid arithmetic; the blocked-precondition gate is tested by mocking
resolve_phase, never by faking a real Decision)."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import build_harm_plan_v1 as bhp  # noqa: E402
    import unified_phase_v1 as up  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv (not .venv-rekordbox-audit)")


def _grid(n=400, bpm=120.0, start_ms=500.0):
    interval = 60000.0 / bpm
    return [{"beat_index": i, "beat_in_bar": i % 4 + 1, "tempo_x100": int(bpm * 100), "time_ms": start_ms + i * interval}
            for i in range(n)]


class QuadratureWindowsTests(unittest.TestCase):
    """Test 2 (ventanas exactas) + test 4 (alineación por construcción)."""

    def test_window_starts_are_exactly_grid_origin_plus_32k(self):
        grid = _grid()
        origin = 10
        windows = bhp.quadrature_windows(grid, origin, 5)
        grid_seconds = [r["time_ms"] / 1000.0 for r in grid]
        for k, w in enumerate(windows):
            self.assertAlmostEqual(w["start_seconds"], grid_seconds[origin + k * 32], places=9)

    def test_consecutive_windows_share_their_boundary_exactly(self):
        grid = _grid()
        windows = bhp.quadrature_windows(grid, 10, 5)
        for a, b in zip(windows, windows[1:]):
            self.assertEqual(a["end_seconds"], b["start_seconds"])

    def test_last_window_end_is_capped_at_the_grid_not_raw_arithmetic(self):
        # every quadrature's own START stays in range (0, 32, 64 < 70), only the LAST one's natural end
        # (64+32=96) runs past the grid - exactly the normal "grid only spans the analyzed audio" case.
        grid = _grid(n=70)
        windows = bhp.quadrature_windows(grid, 0, 3)
        self.assertEqual(windows[-1]["end_seconds"], grid[-1]["time_ms"] / 1000.0)

    def test_q0_uses_t3_first_bar_when_origin_is_negative(self):
        # origin negative: quadrature 0 must start at the FIRST real grid point that exists, via
        # derive_cue_times()'s own T3 handling - never a negative/raw-arithmetic time.
        grid = _grid()
        windows = bhp.quadrature_windows(grid, -5, 3)
        self.assertGreaterEqual(windows[0]["start_seconds"], 0.0)

    def test_requesting_more_than_fits_is_capped_never_raises(self):
        # 2026-11-04 (Bloque D, point 1c): a caller's own quadrature count (e.g. the OLD H/V/R scheme's -
        # never a promise about how many windows fit from HARM's resolved origin) can be a generous upper
        # bound; this must cap to what is real and return that many, never raise for "too many requested".
        grid = _grid(n=70)  # 70 beats from origin 10: starts 10 and 42 are valid (74 is not) -> 2, not the 5 asked
        windows = bhp.quadrature_windows(grid, 10, 5)
        self.assertEqual(len(windows), 2)
        self.assertEqual(bhp.max_quadratures_fitting(len(grid), 10), 2)

    def test_max_quadratures_fitting_matches_what_derive_cue_times_itself_accepts(self):
        grid = _grid()  # see _grid()'s own n default - large enough for several quadratures from origin 10
        n = bhp.max_quadratures_fitting(len(grid), 10)
        bhp.quadrature_windows(grid, 10, n)  # must not raise
        with self.assertRaises(IndexError):
            from cue_times_v1 import derive_cue_times
            grid_seconds = [r["time_ms"] / 1000.0 for r in grid]
            derive_cue_times(grid_seconds, 10, list(range(n + 1)))  # one more must be genuinely out of range


class BlockedPreconditionTests(unittest.TestCase):
    """Test 6 (condición previa): a phase-blocked track never gets a candidate plan."""

    def test_bloqueante_decision_returns_blocked_with_no_plan(self):
        blocked_decision = up.Decision(origin=0, delta=0, bar_status="insuficiente", phrase_status="no_evaluada",
                                       severity=up.BLOCK, message="x", support={})
        with patch.object(bhp, "resolve_phase", return_value=(blocked_decision, [], 0, 0, _grid())):
            plan = bhp.build_harm_plan("x.wav", _grid(), 500.0, 10, [])
        self.assertTrue(plan["blocked"])
        self.assertIsNone(plan["projected_cues"])
        self.assertIsNone(plan["windows"])

    def test_non_bloqueante_decision_proceeds_to_build_a_plan(self):
        ok_decision = up.Decision(origin=10, delta=0, bar_status="confirmado", phrase_status="insuficiente",
                                  severity=up.NONE, message="", support={})
        with patch.object(bhp, "resolve_phase", return_value=(ok_decision, [], 10, 0, _grid())):
            with patch.object(bhp, "color_and_vocal", return_value={"rows": [], "vocal_meta": [], "nonadjacent_tie": [], "low_band_fallback": [], "human_vocal_conflicts": []}):
                plan = bhp.build_harm_plan("x.wav", _grid(), 500.0, 0, [])
        self.assertFalse(plan["blocked"])
        self.assertIsNotNone(plan["windows"])


class PrecomputedFeatureCacheTests(unittest.TestCase):
    """2026-11-04 (Bloque D point 1d): resolve_phase()/color_and_vocal()/build_harm_plan() must accept a
    caller's own cached result for the two expensive, purely audio-dependent steps and skip recomputing
    them - this module still never writes to disk itself (caching is the caller's job), but it must not
    insist on redoing real audio work when the caller already has the answer."""

    def test_resolve_phase_skips_compute_anchors_when_given_precomputed_anchors(self):
        grid = _grid()
        anchors, o_cur, residue, grid_sorted = [], 10, 0, sorted(grid, key=lambda r: r["time_ms"])
        with patch.object(bhp, "compute_anchors", side_effect=AssertionError("must not be called")):
            decision, got_anchors, got_o_cur, got_residue, got_grid = bhp.resolve_phase(
                "x.wav", grid, 500.0, None, precomputed_anchors=(anchors, o_cur, residue, grid_sorted))
        self.assertEqual((got_anchors, got_o_cur, got_residue), (anchors, o_cur, residue))

    def test_resolve_phase_without_precomputed_anchors_calls_compute_anchors(self):
        grid = _grid()
        with patch.object(bhp, "compute_anchors", return_value=([], 10, 0, grid)) as mocked:
            bhp.resolve_phase("x.wav", grid, 500.0, None)
        mocked.assert_called_once()

    def test_color_and_vocal_skips_analyze_track_when_given_precomputed_track(self):
        sentinel_track = object()
        with patch.object(bhp.hc, "analyze_track", side_effect=AssertionError("must not be called")), \
             patch.object(bhp, "post_vocal_v2", return_value=([], [])):
            result = bhp.color_and_vocal("x.wav", [], [], precomputed_track=sentinel_track)
        self.assertEqual(result["rows"], [])

    def test_build_harm_plan_passes_both_precomputed_pieces_through(self):
        grid = _grid()
        ok_decision = up.Decision(origin=10, delta=0, bar_status="confirmado", phrase_status="insuficiente",
                                  severity=up.NONE, message="", support={})
        anchors_tuple = ([], 10, 0, sorted(grid, key=lambda r: r["time_ms"]))
        sentinel_track = object()
        with patch.object(bhp, "compute_anchors", side_effect=AssertionError("must not be called")), \
             patch.object(bhp.up, "resolve", return_value=ok_decision), \
             patch.object(bhp.hc, "analyze_track", side_effect=AssertionError("must not be called")), \
             patch.object(bhp, "post_vocal_v2", return_value=([], [])):
            plan = bhp.build_harm_plan("x.wav", grid, 500.0, 0, [], precomputed_anchors=anchors_tuple,
                                       precomputed_track=sentinel_track)
        self.assertFalse(plan["blocked"])


class HumanBarPhraseResidueTests(unittest.TestCase):
    """2026-11-02 (plan A3): human_origin_override (2026-10-31) is REMOVED - a closed 'compas'/'frase'
    human_decisions_v1 decision now enters unified_phase_v1.resolve() itself as a source (see
    tests/test_unified_phase_v1_human_votes.py for the resolver-level behavior), never a bypass at this
    layer. build_harm_plan() only forwards human_bar_residue/human_phrase_residue through to resolve_phase()
    - these tests check that plumbing, not the resolver's own decision logic."""

    def test_params_are_forwarded_to_resolve_phase(self):
        ok_decision = up.Decision(origin=16, delta=16, bar_status="confirmado", phrase_status="insuficiente",
                                  severity=up.NONE, message="", support={})
        with patch.object(bhp, "resolve_phase", return_value=(ok_decision, [], 0, 0, _grid())) as mock_rp:
            with patch.object(bhp, "color_and_vocal", return_value={"rows": [], "vocal_meta": [], "nonadjacent_tie": [], "low_band_fallback": [], "human_vocal_conflicts": []}):
                bhp.build_harm_plan("x.wav", _grid(), 500.0, 0, [], human_bar_residue=1, human_phrase_residue=9)
        _, kwargs = mock_rp.call_args
        self.assertEqual(kwargs["human_bar_residue"], 1)
        self.assertEqual(kwargs["human_phrase_residue"], 9)

    def test_resolve_phase_confirming_via_human_vote_unblocks_the_plan(self):
        # resolve_phase() (real one) would return bar_status="confirmado" when human_bar_residue is given,
        # even for a case that would otherwise be "insuficiente" - build_harm_plan() must not block then.
        confirmed_via_human = up.Decision(origin=16, delta=16, bar_status="confirmado",
                                          phrase_status="no_evaluada", severity=up.NONE, message="", support={})
        with patch.object(bhp, "resolve_phase", return_value=(confirmed_via_human, [], 0, 0, _grid())):
            with patch.object(bhp, "color_and_vocal", return_value={"rows": [], "vocal_meta": [], "nonadjacent_tie": [], "low_band_fallback": [], "human_vocal_conflicts": []}):
                plan = bhp.build_harm_plan("x.wav", _grid(), 500.0, 0, [], human_bar_residue=0)
        self.assertFalse(plan["blocked"])
        self.assertEqual(plan["unified_phase"]["origin"], 16)
        self.assertEqual(plan["unified_phase"]["origin_source"], "human_confirmed")

    def test_no_human_vote_keeps_resolver_origin_and_source(self):
        ok_decision = up.Decision(origin=10, delta=0, bar_status="confirmado", phrase_status="insuficiente",
                                  severity=up.NONE, message="", support={})
        with patch.object(bhp, "resolve_phase", return_value=(ok_decision, [], 10, 0, _grid())):
            with patch.object(bhp, "color_and_vocal", return_value={"rows": [], "vocal_meta": [], "nonadjacent_tie": [], "low_band_fallback": [], "human_vocal_conflicts": []}):
                plan = bhp.build_harm_plan("x.wav", _grid(), 500.0, 0, [])
        self.assertEqual(plan["unified_phase"]["origin"], 10)
        self.assertEqual(plan["unified_phase"]["origin_source"], "resolver")


class SameInputsSamePlanTests(unittest.TestCase):
    """Test 1 (un solo camino) + test 5 (idempotencia): migration and recompute are the same call with the
    same inputs - calling build_harm_plan twice with identical inputs must give an identical plan."""

    def test_calling_twice_with_identical_inputs_gives_an_identical_plan(self):
        ok_decision = up.Decision(origin=10, delta=0, bar_status="confirmado", phrase_status="insuficiente",
                                  severity=up.NONE, message="", support={})
        grid = _grid()
        with patch.object(bhp, "resolve_phase", return_value=(ok_decision, [], 10, 0, grid)):
            with patch.object(bhp, "color_and_vocal", return_value={"rows": [{"quadrature": 1, "start_seconds": 0.0,
                              "end_seconds": 1.0, "state_bits": "000"}], "vocal_meta": [], "nonadjacent_tie": [], "low_band_fallback": [], "human_vocal_conflicts": []}):
                plan1 = bhp.build_harm_plan("x.wav", grid, 500.0, 1, [])
                plan2 = bhp.build_harm_plan("x.wav", grid, 500.0, 1, [])
        self.assertEqual(plan1, plan2)


class NoWriteTests(unittest.TestCase):
    """Test 7 (sin escritura): build_harm_plan never touches a file - it is pure computation over its
    arguments, returning a plan dict for the CALLER to save. load_human_vocal_answers() is the one function
    in this module that reads a file (data/vocal_answers/, same pattern native_vocal already uses - loaded
    externally and passed in) - it is never called automatically from build_harm_plan() itself, and reading
    is not writing."""

    def test_module_has_no_file_write_calls(self):
        import inspect
        src = inspect.getsource(bhp)
        self.assertNotIn(".write_text(", src)
        self.assertNotIn("json.dump(", src)


class HumanVocalAnswerTests(unittest.TestCase):
    """2026-10-30 real bug: build_harm_plan() silently overrode real human si/no vocal answers (post_vocal_v2
    alone, no awareness of data/vocal_answers/). Human answers are located by TIME (their own stored
    cuadrante.start/end), never by quadrature number - a new window with shifted boundaries is not the same
    stretch of audio as the old quadrature with the same number."""

    def test_window_fully_covered_by_one_consistent_answer_inherits_it_over_the_automatic_bit(self):
        window = {"quadrature": 5, "start_seconds": 100.0, "end_seconds": 116.0}
        answers = [{"start": 95.0, "end": 120.0, "vocal": 1}]
        inherited, touching = bhp.human_vocal_for_window(window, answers)
        self.assertEqual(inherited, 1)
        self.assertEqual(len(touching), 1)

    def test_window_only_partially_covered_does_not_inherit(self):
        window = {"quadrature": 5, "start_seconds": 100.0, "end_seconds": 116.0}
        answers = [{"start": 95.0, "end": 108.0, "vocal": 1}]  # covers only half the window
        inherited, touching = bhp.human_vocal_for_window(window, answers)
        self.assertIsNone(inherited)
        self.assertEqual(len(touching), 1)  # still "touching" - for contradiction detection

    def test_window_covered_by_the_union_of_two_consecutive_same_verdict_answers_inherits(self):
        # 2026-10-30: the window must NOT need a single old answer to cover it end to end - two
        # consecutive "si" answers (the normal case: old quadratures are numbered consecutively) that
        # TOGETHER span the new window's full time range must inherit too (real cases found when
        # recounting herencia for Behind The Wheel and Laroz & Yuvee).
        window = {"quadrature": 5, "start_seconds": 100.0, "end_seconds": 116.0}
        answers = [{"start": 90.0, "end": 108.0, "vocal": 1}, {"start": 108.0, "end": 124.0, "vocal": 1}]
        inherited, touching = bhp.human_vocal_for_window(window, answers)
        self.assertEqual(inherited, 1)
        self.assertEqual(len(touching), 2)

    def test_window_straddling_two_different_answers_does_not_inherit(self):
        window = {"quadrature": 5, "start_seconds": 100.0, "end_seconds": 116.0}
        answers = [{"start": 90.0, "end": 108.0, "vocal": 1}, {"start": 108.0, "end": 130.0, "vocal": 0}]
        inherited, touching = bhp.human_vocal_for_window(window, answers)
        self.assertIsNone(inherited)
        self.assertEqual(len(touching), 2)

    def test_no_touching_answer_means_no_inheritance_and_nothing_to_contradict(self):
        window = {"quadrature": 5, "start_seconds": 100.0, "end_seconds": 116.0}
        inherited, touching = bhp.human_vocal_for_window(window, [])
        self.assertIsNone(inherited)
        self.assertEqual(touching, [])

    def test_automatic_result_never_silently_overrides_a_fully_covering_human_answer(self):
        # The core guarantee: even if post_vocal_v2 says "not vocal" (0), a window fully covered by a real
        # "sí" answer must come out vocal=1 in the final per-quadrature row.
        windows = [{"quadrature": 1, "start_seconds": 0.0, "end_seconds": 16.0}]
        native = []  # irrelevant - post_vocal_v2 would say 0 (no coverage) for empty native data
        human_answers = [{"start": 0.0, "end": 16.0, "vocal": 1}]
        with patch.object(bhp.hc, "analyze_track", return_value=object()), \
             patch.object(bhp.hc, "weighted_chroma_vector", return_value=(None, 0.0)), \
             patch.object(bhp.hc, "_band_fit") as mock_fit, \
             patch.object(bhp.hc, "decide_color", return_value=("3", "x", "midhigh_confident")):
            mock_fit.return_value = type("F", (), {"near_ties": 0, "best_score": 1.0, "arc_scores": [0]*6})()
            cv = bhp.color_and_vocal("x.wav", windows, native, human_answers)
        self.assertEqual(cv["rows"][0]["state_bits"][1], "1")  # vocal bit is 1, not 0
        self.assertEqual(cv["human_vocal_conflicts"], [])

    def test_automatic_contradiction_on_partial_touch_is_flagged_not_resolved_silently(self):
        windows = [{"quadrature": 1, "start_seconds": 0.0, "end_seconds": 16.0}]
        native = []
        # only half the window answered "sí" -> no inheritance, automatic stands, but it's recorded as a conflict
        human_answers = [{"start": 0.0, "end": 8.0, "vocal": 1}]
        with patch.object(bhp.hc, "analyze_track", return_value=object()), \
             patch.object(bhp.hc, "weighted_chroma_vector", return_value=(None, 0.0)), \
             patch.object(bhp.hc, "_band_fit") as mock_fit, \
             patch.object(bhp.hc, "decide_color", return_value=("3", "x", "midhigh_confident")), \
             patch.object(bhp, "post_vocal_v2", return_value=([0], [{}])):
            mock_fit.return_value = type("F", (), {"near_ties": 0, "best_score": 1.0, "arc_scores": [0]*6})()
            cv = bhp.color_and_vocal("x.wav", windows, native, human_answers)
        self.assertEqual(len(cv["human_vocal_conflicts"]), 1)
        self.assertEqual(cv["human_vocal_conflicts"][0]["automatic_vocal"], 0)


class ReviewDecisionsProtectionTests(unittest.TestCase):
    """2026-10-30: data/review_decisions/*.json (cue_overrides, global_shift, phase_offset_beats) is a SECOND
    real format of human decisions, separate from vocal_answers - one test per decision type, per the user's
    explicit ask."""

    def test_deleted_cue_is_located_by_the_old_plans_own_real_time_not_by_index(self):
        old_cues = [{"start_seconds": 10.0}, {"start_seconds": 50.0}, {"start_seconds": 90.0}]
        decision = {"status": "corrected", "cue_overrides": {"1": {"action": "delete"}},
                    "phase_offset_beats": 0, "global_shift": {"bars": 0, "beats": 0}}
        with patch("review_decisions.load_decision", return_value=decision), \
             patch("review_decisions.has_edits", return_value=True):
            result = bhp.load_human_cue_decision("x", old_cues)
        self.assertEqual(result["deleted_times"], [50.0])  # old_cues[1]'s real time, never the raw index "1"

    def test_automatic_plan_placing_a_cue_where_a_human_deleted_one_is_a_conflict(self):
        human = {"deleted_times": [50.0], "moved": [], "has_legacy_phase_override": False}
        new_cues = [{"start_seconds": 10.0}, {"start_seconds": 51.0}]  # within tol of the deleted time
        conflicts = bhp.human_cue_decision_conflicts(new_cues, human)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["kind"], "delete_overridden")

    def test_automatic_plan_respecting_a_deletion_has_no_conflict(self):
        human = {"deleted_times": [50.0], "moved": [], "has_legacy_phase_override": False}
        new_cues = [{"start_seconds": 10.0}, {"start_seconds": 90.0}]  # nothing near 50.0
        self.assertEqual(bhp.human_cue_decision_conflicts(new_cues, human), [])

    def test_a_moved_or_pinned_cue_is_always_reported_never_silently_reconciled(self):
        human = {"deleted_times": [], "moved": [{"time": 30.0, "override": {"action": "pin", "ms": 31000.0}}],
                 "has_legacy_phase_override": False}
        conflicts = bhp.human_cue_decision_conflicts([], human)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["kind"], "move_or_pin_not_reconciled")

    def test_a_legacy_global_shift_is_always_reported_never_silently_reconciled(self):
        human = {"deleted_times": [], "moved": [], "has_legacy_phase_override": True}
        conflicts = bhp.human_cue_decision_conflicts([], human)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["kind"], "legacy_phase_override_not_reconciled")

    def test_no_decision_at_all_is_not_a_conflict(self):
        human = {"deleted_times": [], "moved": [], "has_legacy_phase_override": False}
        self.assertEqual(bhp.human_cue_decision_conflicts([{"start_seconds": 10.0}], human), [])


class GlobalShiftTranslationTests(unittest.TestCase):
    """2026-10-30 fix: beat_humano = grid_index(old cue0 time) + shift_bars*BAR + shift_beats, compared
    against the resolved origin at FRASE granularity (mod 16 = 4 compases) and cuadratura granularity
    (mod 32 = 8 compases) - never mod BAR, which made any whole-compas shift_bars cancel out trivially
    (shift_bars*BAR % BAR is always 0, independent of shift_bars) and is exactly the bug Opus found in the
    previous round's translation."""

    def test_exact_whole_compas_shift_agrees_at_both_frase_and_cuadratura(self):
        # idx=0, shift_bars=4 (16 beats) -> beat_humano=16; origin=16 -> diff=0, multiple of both 16 and 32.
        grid = _grid()
        old_cue0_ms = grid[0]["time_ms"]
        result = bhp.reconcile_global_shift(old_cue0_ms, grid, shift_bars=4, shift_beats=0, resolved_origin=16)
        self.assertTrue(result["agrees"])
        self.assertTrue(result["agrees_cuadratura"])
        self.assertIsNone(result["message"])

    def test_shift_lands_on_frase_boundary_but_not_full_cuadratura(self):
        # idx=0, shift_bars=4 (16 beats) -> beat_humano=16; origin=0 -> diff=16: multiple of 16, not of 32.
        grid = _grid()
        old_cue0_ms = grid[0]["time_ms"]
        result = bhp.reconcile_global_shift(old_cue0_ms, grid, shift_bars=4, shift_beats=0, resolved_origin=0)
        self.assertTrue(result["agrees"])
        self.assertFalse(result["agrees_cuadratura"])
        self.assertIsNone(result["message"])

    def test_global_shift_real_conflict_when_not_a_multiple_of_the_frase_unit(self):
        # idx=0, shift_bars=2 (8 beats) -> beat_humano=8; origin=0 -> diff=8, not a multiple of 16.
        grid = _grid()
        old_cue0_ms = grid[0]["time_ms"]
        result = bhp.reconcile_global_shift(old_cue0_ms, grid, shift_bars=2, shift_beats=0, resolved_origin=0)
        self.assertFalse(result["agrees"])
        self.assertIn("Conflicto real", result["message"])

    def test_old_cue_off_bar_is_snapped_to_the_nearest_downbeat_before_adding_the_shift(self):
        # real case: Julian Millan - a 1-pulse disagreement cannot come from a whole-compas global_shift
        # (always a multiple of 4 pulses) - it means the OLD cue was already sitting off the nearest real
        # bar-1 pulse before the human's correction was applied on top of that pre-existing offset.
        # Here the old cue sits at grid index 1 (beat_in_bar=2, one pulse off bar-1 index 0) - snapping to
        # the nearest downbeat (index 0) before adding shift_bars*BAR must give the SAME beat_humano as if
        # the old cue had sat exactly on index 0, not index-1-plus-shift.
        grid = _grid()
        old_cue0_ms_off_bar = grid[1]["time_ms"]  # 1 pulse off the nearest downbeat (index 0)
        result = bhp.reconcile_global_shift(old_cue0_ms_off_bar, grid, shift_bars=4, shift_beats=0,
                                            resolved_origin=16)
        self.assertEqual(result["beat_humano"], 16)  # 0 (snapped) + 4*4, not 1 + 4*4 = 17
        self.assertTrue(result["agrees"])

    def test_no_shift_at_all_trivially_agrees_with_an_origin_at_the_same_index(self):
        grid = _grid()
        old_cue0_ms = grid[0]["time_ms"]
        result = bhp.reconcile_global_shift(old_cue0_ms, grid, shift_bars=0, shift_beats=0, resolved_origin=0)
        self.assertTrue(result["agrees"])
        self.assertTrue(result["agrees_cuadratura"])


class StrictPositionVerificationTests(unittest.TestCase):
    """2026-10-30 (real bug: Laroz & Yuvee) - "every cue on beat_in_bar==1" is not enough: a double-corrected
    +8+8=+16 phrase shift still lands on a real downbeat. The real check is index == origin + 32*k exactly."""

    def test_exact_match_has_no_problems(self):
        grid = _grid()
        grid_seconds = [r["time_ms"] / 1000.0 for r in grid]
        origin = 10
        section_starts = [0, 1, 2]
        written = [grid_seconds[origin + q * 32] * 1000.0 for q in section_starts]
        problems = bhp.verify_cues_match_planned_indices(written, grid, origin, section_starts)
        self.assertEqual(problems, [])

    def test_double_correction_still_on_a_downbeat_is_caught(self):
        # +8+8=+16 pulses off from the real plan - still a multiple of BAR (4), so still beat_in_bar==1,
        # but NOT the planned index - must be caught.
        grid = _grid()
        grid_seconds = [r["time_ms"] / 1000.0 for r in grid]
        origin = 8
        section_starts = [0]
        double_corrected_ms = grid_seconds[origin + 16] * 1000.0  # origin+delta+delta instead of origin
        problems = bhp.verify_cues_match_planned_indices([double_corrected_ms], grid, origin, section_starts)
        self.assertEqual(len(problems), 1)
        self.assertIn("does not match", problems[0]["problem"])


if __name__ == "__main__":
    unittest.main()
