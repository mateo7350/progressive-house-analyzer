"""post_vocal_v2 (real-coverage Vocal rule), its switch, the analyzer wiring and the old-library dry-run helpers.

The frozen ``post_vocal`` is never imported or modified here. Real-data cases come from tests/golden_vocal_fp_v1.json
(native frame scores of real quadratures stored in the PHA library raw outputs; the model is never run).
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRODUCT = ROOT / "scripts" / "product"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(PRODUCT))

import post_vocal_v2 as v2  # noqa: E402
import vocal_rule_v2_dryrun_v1 as dry  # noqa: E402

GOLD = json.loads((ROOT / "tests" / "golden_vocal_fp_v1.json").read_text(encoding="utf-8"))["cases"]
TH = v2.THRESHOLD


def frames(scores, hop=0.05, start=0.0):
    return [{"time_start": round(start + i * hop, 4), "time_end": round(start + (i + 1) * hop, 4), "vocal_score": s} for i, s in enumerate(scores)]


class RealCoverageTests(unittest.TestCase):
    def test_threshold_is_the_frozen_one(self):
        self.assertEqual(v2.THRESHOLD, 0.5544489026069641)
        text = (PRODUCT / "build_v1_integrated_vm_poc.py").read_text(encoding="utf-8")
        self.assertIn("THRESHOLD=0.5544489026069641; GAP=2.0; MIN_DUR=1.0", text)  # frozen values untouched

    def test_coverage_is_the_fraction_of_time_over_the_threshold(self):
        f = frames([0.9] * 40 + [0.1] * 60)  # 100 frames = 5 s, first 2 s vocal
        self.assertAlmostEqual(v2.real_coverage(f, 0.0, 5.0), 0.4, places=6)
        self.assertAlmostEqual(v2.real_coverage(f, 0.0, 2.0), 1.0, places=6)
        self.assertAlmostEqual(v2.real_coverage(f, 2.0, 5.0), 0.0, places=6)
        self.assertAlmostEqual(v2.real_coverage(f, 1.0, 3.0), 0.5, places=6)

    def test_partial_frame_overlap_counts_proportionally(self):
        f = frames([0.9, 0.1])  # 0-0.05 vocal, 0.05-0.1 not
        self.assertAlmostEqual(v2.real_coverage(f, 0.025, 0.075), 0.5, places=6)

    def test_no_gap_fusion_isolated_peaks_do_not_add_up(self):
        # one 0.05 s peak every 1.95 s (once per bar): the frozen rule chains them into one long region; real coverage stays tiny
        scores = [0.05] * 400
        for k in range(0, 400, 39):
            scores[k] = 0.95
        cov = v2.real_coverage(frames(scores), 0.0, 20.0)
        self.assertLess(cov, 0.05)

    def test_empty_or_degenerate_inputs(self):
        self.assertEqual(v2.real_coverage([], 0, 10), 0.0)
        self.assertEqual(v2.real_coverage(frames([0.9] * 10), 5.0, 5.0), 0.0)
        self.assertEqual(v2.real_coverage(frames([0.9] * 10), 100.0, 110.0), 0.0)  # window outside the audio

    def test_score_exactly_on_the_threshold_counts(self):
        self.assertEqual(v2.real_coverage(frames([TH] * 20), 0.0, 1.0), 1.0)

    def test_bit_boundary_at_the_selected_coverage(self):
        q = [{"quadrature": 1, "start_seconds": 0.0, "end_seconds": 10.0}]
        at = frames([0.9] * 80 + [0.1] * 120)  # exactly 40 % of 10 s
        below = frames([0.9] * 79 + [0.1] * 121)
        self.assertEqual(v2.post_vocal_v2(at, q)[0], [1])
        self.assertEqual(v2.post_vocal_v2(below, q)[0], [0])
        bits, meta = v2.post_vocal_v2(at, q)
        self.assertEqual(meta[0]["quadrature"], 1)
        self.assertAlmostEqual(meta[0]["real_coverage"], 0.4, places=3)

    def test_one_bit_per_quadrature_in_order(self):
        f = frames([0.9] * 100 + [0.1] * 100 + [0.9] * 100)  # 15 s: vocal, silent, vocal
        q = [{"start_seconds": 0, "end_seconds": 5}, {"start_seconds": 5, "end_seconds": 10}, {"start_seconds": 10, "end_seconds": 15}]
        bits, meta = v2.post_vocal_v2(f, q)
        self.assertEqual(bits, [1, 0, 1])
        self.assertEqual([m["quadrature"] for m in meta], [1, 2, 3])


class RealQuadratureCaseTests(unittest.TestCase):
    def test_fixture_contains_the_reported_cases(self):
        kinds = [c["kind"] for c in GOLD]
        self.assertEqual(sum(k.startswith("false_positive_thoughts") for k in kinds), 1)
        self.assertEqual(sum(k.startswith("false_positive_hornbostel") for k in kinds), 7)
        self.assertGreaterEqual(sum(k.startswith("control_true_vocal") for k in kinds), 2)

    def test_every_real_case_matches_its_expected_bit(self):
        for c in GOLD:
            bits, meta = v2.post_vocal_v2(c["frames"], [{"quadrature": c["quadrature"], "start_seconds": c["start_seconds"], "end_seconds": c["end_seconds"]}])
            self.assertEqual(bits[0], c["expected_v2"], f"{c['track']} q{c['quadrature']} coverage {meta[0]['real_coverage']}")
            self.assertAlmostEqual(meta[0]["real_coverage"], c["real_coverage"], places=3)

    def test_thoughts_q18_and_the_seven_hornbostel_quadrants_become_v0(self):
        fps = [c for c in GOLD if c["kind"].startswith("false_positive")]
        self.assertEqual(len(fps), 8)
        for c in fps:
            self.assertEqual(c["old_v"], 1)  # the frozen rule had them at V=1
            q = {"start_seconds": c["start_seconds"], "end_seconds": c["end_seconds"]}
            self.assertEqual(v2.post_vocal_v2(c["frames"], [q])[0], [0], f"{c['track']} q{c['quadrature']}")
            self.assertLess(v2.real_coverage(c["frames"], c["start_seconds"], c["end_seconds"]), 0.10)

    def test_true_vocal_controls_stay_v1(self):
        controls = [c for c in GOLD if c["kind"].startswith("control")]
        self.assertTrue(controls)
        for c in controls:
            self.assertEqual(v2.post_vocal_v2(c["frames"], [{"start_seconds": c["start_seconds"], "end_seconds": c["end_seconds"]}])[0], [1])

    def test_recall_gain_case_documents_the_zero_to_one_direction(self):
        gains = [c for c in GOLD if c["kind"].startswith("recall_gain")]
        for c in gains:
            self.assertEqual((c["old_v"], c["expected_v2"]), (0, 1))


class SwitchAndWiringTests(unittest.TestCase):
    def test_switch_selects_the_rule_version(self):
        orig = v2.USE_VOCAL_RULE_V2
        self.addCleanup(lambda: setattr(v2, "USE_VOCAL_RULE_V2", orig))
        v2.USE_VOCAL_RULE_V2 = True
        self.assertEqual(v2.vocal_rule_version(), v2.VOCAL_RULE_VERSION)
        v2.USE_VOCAL_RULE_V2 = False
        self.assertEqual(v2.vocal_rule_version(), v2.LEGACY_VOCAL_RULE_VERSION)
        self.assertNotEqual(v2.VOCAL_RULE_VERSION, v2.LEGACY_VOCAL_RULE_VERSION)

    def test_new_rule_is_on_by_default(self):
        self.assertTrue(v2.USE_VOCAL_RULE_V2)

    def test_frozen_post_vocal_is_untouched_and_not_reimplemented_in_the_new_file(self):
        frozen = (PRODUCT / "build_v1_integrated_vm_poc.py").read_text(encoding="utf-8")
        self.assertIn("def post_vocal(native):", frozen)
        self.assertIn("if merged and a-merged[-1][1]<=GAP", frozen)
        new = (PRODUCT / "post_vocal_v2.py").read_text(encoding="utf-8")
        self.assertNotIn("def post_vocal(", new)
        self.assertNotIn("import build_v1_integrated_vm_poc", new)
        self.assertNotIn("import numpy", new)  # pure python, runs in any interpreter

    def test_new_library_analyzer_uses_the_new_rule_and_keeps_the_legacy_branch(self):
        src = (PRODUCT / "analyze_new_library_track_v1.py").read_text(encoding="utf-8")
        self.assertIn("from post_vocal_v2 import", src)
        self.assertIn("post_vocal_v2(native_payload[\"native\"], quadratures)", src)
        self.assertIn("if USE_VOCAL_RULE_V2:", src)
        self.assertIn("legacy frozen rule: any beat inside a fused region", src)  # switch off = old behaviour
        self.assertIn("cache.get(\"frozen_rules\", {}).get(\"vocal_rule\") == vocal_rule_version()", src)  # old timelines recomputed
        self.assertIn('"vocal_real_coverage": vocal_cov', src)
        self.assertIn("post_vocal(native)", src)  # frozen regions still produced as evidence

    def test_recorded_selection_matches_the_code_constant(self):
        p = ROOT / "output" / "vocal_rule_v2_protocol_v1_result.json"
        if not p.is_file():
            self.skipTest("protocol result not present")
        res = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(res["chosen"]["R1"], v2.MIN_REAL_COVERAGE)


class DryRunHelperTests(unittest.TestCase):
    def rows(self, states):
        return [{"quadrature": i + 1, "start_seconds": i * 15.0, "end_seconds": (i + 1) * 15.0, "state_bits": s, "harmonic": int(s[0]), "vocal": int(s[1]), "rhythm_loaded": int(s[2])}
                for i, s in enumerate(states)]

    def test_projection_uses_the_canonical_colors(self):
        # "cue del inicio" (2026-10-05): quadrature 1's own state now emits a cue too
        cues = dry.project(self.rows(["000", "101", "101", "110", "110"]))
        self.assertEqual([(c["quadrature"], c["state_bits"], c["color"]) for c in cues], [(1, "000", "GREEN"), (2, "101", "BLUE"), (4, "110", "PURPLE")])

    def test_removing_a_false_vocal_bit_changes_cues_and_is_counted(self):
        old = dry.project(self.rows(["100", "110", "110", "100"]))  # false V=1 in the middle: 2 vocal transitions
        new = dry.project(self.rows(["100", "100", "100", "100"]))
        self.assertEqual((len(old), len(new)), (3, 1))  # quadrature 1's own cue is in both; the two transitions differ
        d = dry.compare_cues(old, new)
        self.assertEqual((d["cues_removed"], d["cues_added"], d["cues_recolored"], d["cue_changes_total"]), (2, 0, 0, 2))

    def test_recolored_added_and_unchanged(self):
        old = dry.project(self.rows(["000", "100", "100", "101"]))
        new = dry.project(self.rows(["000", "110", "110", "101"]))  # same transition quadrature, different state -> recolored
        d = dry.compare_cues(old, new)
        self.assertEqual(d["cues_recolored"], 1)
        self.assertEqual(d["cues_unchanged"], 2)  # quadrature 1 (the first-section cue) AND quadrature 4
        self.assertEqual(d["cue_changes_total"], 1)


if __name__ == "__main__":
    unittest.main()
