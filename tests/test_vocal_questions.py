"""Vocal doubt questions: doubt band, answers (si/no/no_se), cue recomputation, and the Thoughts/Hornbostel cases.

Synthetic contexts + the stored raw fixture (tests/golden_vocal_fp_v1.json); no model run, no Rekordbox, no DB.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITERS = ROOT / "scripts" / "rekordbox_writers"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WRITERS))
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import post_vocal_v2 as v2  # noqa: E402
import review_decisions as rd  # noqa: E402
import vocal_questions as vq  # noqa: E402
from rhythm_jump_rule import rhythm_threshold  # noqa: E402

GOLDEN = json.loads((ROOT / "tests" / "golden_vocal_fp_v1.json").read_text(encoding="utf-8"))
CASES = {(c["content_id"], c["quadrature"]): c for c in GOLDEN["cases"]}


def synthetic_native(score_pattern):
    """[{time_start,time_end,vocal_score}] at 0.05 s hop; score_pattern: list of (duration_s, score)."""
    out, t = [], 0.0
    for dur, score in score_pattern:
        n = round(dur / 0.05)
        for _ in range(n):
            out.append({"time_start": round(t, 3), "time_end": round(t + 0.05, 3), "vocal_score": score})
            t += 0.05
    return out


def make_ctx(quadratures, native, *, content_id="1", track_id=None, source="old", track="T", path="x.wav", audio_sha256="sha"):
    return {"content_id": content_id, "track_id": track_id, "track": track, "path": path, "source": source,
            "audio_sha256": audio_sha256, "quadratures": quadratures, "native": native}


def three_quadratures(length=15.7):
    return [{"quadrature": i + 1, "start_seconds": i * length, "end_seconds": (i + 1) * length, "harmonic": 1, "rhythm_loaded": 1, "vocal": 0} for i in range(3)]


class DoubtBandTests(unittest.TestCase):
    def test_band_matches_documented_bounds(self):
        self.assertEqual(vq.DOUBT_BAND, (0.12, 0.36))

    def test_below_and_above_band_are_not_doubtful_by_coverage(self):
        native = synthetic_native([(15.7, 0.0)])  # 0% coverage, v1=0 -> not doubtful
        ctx = make_ctx(three_quadratures(), native)
        facts = vq.quadrature_facts(ctx)
        self.assertFalse(facts[0]["in_band"])
        self.assertFalse(facts[0]["doubtful"])

    def test_inside_band_is_doubtful_even_when_v1_v2_agree(self):
        # ~20% coverage: v1 (stored) = 0, v2 = 0 (below 0.40) -> rules agree, but coverage is inside the doubt band
        native = synthetic_native([(3.14, 1.0), (12.56, 0.0)])
        ctx = make_ctx(three_quadratures(), native)
        f = vq.quadrature_facts(ctx)[0]
        self.assertAlmostEqual(f["coverage"], 0.2, places=2)
        self.assertEqual((f["v1"], f["v2"]), (0, 0))
        self.assertTrue(f["in_band"])
        self.assertTrue(f["doubtful"])

    def test_v1_v2_disagreement_is_doubtful_even_outside_the_band(self):
        qs = three_quadratures()
        qs[0]["vocal"] = 1  # stored v1 says vocal...
        native = synthetic_native([(15.7, 0.0)])  # ...but real coverage is 0% (v2 = 0): far outside the band
        ctx = make_ctx(qs, native)
        f = vq.quadrature_facts(ctx)[0]
        self.assertFalse(f["in_band"])
        self.assertEqual((f["v1"], f["v2"]), (1, 0))
        self.assertTrue(f["doubtful"])
        self.assertIn("no coinciden", f["reasons"][0])


class SaveLoadUndoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.ctx = make_ctx(three_quadratures(), synthetic_native([(47.1, 0.0)]), content_id="42")

    def test_unsafe_key_rejected(self):
        with self.assertRaises(ValueError):
            vq.load_answers("../evil", self.dir)

class RhythmJumpRuleTests(unittest.TestCase):
    """R bit: per-track threshold (0.85 x p90, inside the range that keeps the 8 human labels right) + jump rule."""

    def test_app_and_new_library_analyzer_share_one_implementation(self):
        import rhythm_jump_rule
        self.assertIs(vq.rhythm_bits, rhythm_jump_rule.rhythm_bits)
        src = (ROOT / "scripts" / "product" / "analyze_new_library_track_v1.py").read_text(encoding="utf-8")
        self.assertIn("from rhythm_jump_rule import", src)
        self.assertIn("r = r_bits[q_index]", src)  # the stored R bit comes from the jump rule, not the fixed threshold
        self.assertIn("r_bits = rhythm_bits_with_kick(activity, kick_db)", src)  # ...with the same kick floor as the app
        import rhythm_kick_floor
        self.assertIs(vq.rhythm_bits_with_kick, rhythm_kick_floor.rhythm_bits_with_kick)

    def test_dense_track_keeps_the_frozen_threshold(self):
        self.assertEqual(rhythm_threshold([4.0] * 20 + [2.0] * 5), 3.3125)

    def test_sparse_track_gets_its_own_lower_threshold_but_never_below_the_labels(self):
        self.assertAlmostEqual(rhythm_threshold([3.2] * 20), 0.85 * 3.2)
        self.assertGreater(rhythm_threshold([0.5] * 20), 2.65625)  # the highest human-labelled SIMPLE sample stays 0

    def test_small_crossings_near_the_threshold_are_ignored(self):
        self.assertEqual(vq.rhythm_bits([4.0, 4.0, 3.5, 3.2, 3.4, 3.1, 3.45, 4.0]), [1] * 8)

    def test_big_jump_flips_on_that_quadrature(self):
        self.assertEqual(vq.rhythm_bits([4.0, 4.0, 4.0, 2.6, 2.7, 3.53, 4.0, 4.0]), [1, 1, 1, 0, 0, 1, 1, 1])

    def test_value_far_from_threshold_flips_even_after_a_slow_drift(self):
        self.assertEqual(vq.rhythm_bits([4.0, 4.0, 4.0, 3.6, 3.2, 2.9, 2.6, 4.0]), [1, 1, 1, 1, 1, 0, 0, 1])

class RhythmKickFloorTests(unittest.TestCase):
    """Kick floor ("e"): >= 5 consecutive bars at <= -6 dB under the track's median kick -> those quadratures have no
    rhythm; shorter gaps are ignored; without per-bar kick values the plain jump rule applies."""

    @staticmethod
    def kick(rows):  # rows of 8 bar values relative to 0 dB (the median bar)
        return [[float(v) for v in r] for r in rows]

    def test_a_long_kickless_stretch_zeroes_rhythm_there(self):
        import rhythm_kick_floor as kf
        k = self.kick([[0] * 8, [0] * 8, [-12] * 8, [0] * 8, [0] * 8])
        self.assertEqual(kf.kickless_quadratures(k), [False, False, True, False, False])
        self.assertEqual(vq.rhythm_bits_with_kick([4.0, 3.9, 3.4, 4.0, 3.9], k), [1, 1, 0, 1, 1])  # a dense break without kick

    def test_gaps_shorter_than_five_bars_are_ignored(self):
        import rhythm_kick_floor as kf
        k = self.kick([[0] * 8, [0, 0, 0, 0, -20, -20, -20, -20], [0] * 8])  # 4 bars: a production detail
        self.assertEqual(kf.kickless_quadratures(k), [False, False, False])
        k2 = self.kick([[0] * 8, [0, 0, 0, -20, -20, -20, -20, -20], [0] * 8])  # 5 bars, 5 of them in quadrature 2
        self.assertEqual(kf.kickless_quadratures(k2), [False, True, False])

    def test_a_run_split_across_quadratures_needs_half_of_the_bars(self):
        import rhythm_kick_floor as kf
        k = self.kick([[0] * 8, [0, 0, 0, 0, 0, -9, -9, -9], [-9, -9, -9, 0, 0, 0, 0, 0], [0] * 8])  # 6 bars: 3 + 3
        self.assertEqual(kf.kickless_quadratures(k), [False, False, False, False])

    def test_without_kick_values_the_jump_rule_is_unchanged(self):
        a = [4.0, 4.0, 4.0, 2.6, 2.7, 3.53, 4.0, 4.0]
        self.assertEqual(vq.rhythm_bits_with_kick(a, None), vq.rhythm_bits(a))

    def test_stored_values_only_apply_to_the_same_quadrature_grid(self):
        import rhythm_kick_floor as kf
        qs = three_quadratures()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "kick_bars.json").write_text(json.dumps(kf.kick_bars_payload(qs, [[1.0] * 8] * 3)), encoding="utf-8")
            self.assertEqual(kf.load_kick_bars("pha_x", qs, folder), [[1.0] * 8] * 3)
            moved = [{**q, "start_seconds": q["start_seconds"] + 0.5} for q in qs]
            self.assertIsNone(kf.load_kick_bars("pha_x", moved, folder))  # another grid: never misapplied


def plan_cue(c):
    out = {"start_seconds": c["start_seconds"], "state_bits": c["state_bits"], "color_label": vq.dry.label(c["state_bits"]), "source_color_label": None}
    if c.get("is_first_section"):
        out["is_first_section"] = True
    return out


class ThoughtsAndHornbostelTests(unittest.TestCase):
    """The exact stored raw scores of the two tracks from the diagnostic: real quadratures, not synthetic ones."""

    def ctx_for(self, content_id, quadrature):
        c = CASES[(content_id, quadrature)]
        q = {"quadrature": c["quadrature"], "start_seconds": c["start_seconds"], "end_seconds": c["end_seconds"], "harmonic": 1, "rhythm_loaded": 1, "vocal": c["old_v"]}
        return make_ctx([q], c["frames"], content_id=content_id, track=c["kind"])

    def test_thoughts_quadrature_18_is_doubtful_v1_v2_disagree(self):
        ctx = self.ctx_for("113804395", 18)
        f = vq.quadrature_facts(ctx)[0]
        self.assertEqual((f["v1"], f["v2"]), (1, 0))
        self.assertTrue(f["doubtful"])
        self.assertAlmostEqual(f["coverage"], 0.0378, places=3)

    def test_hornbostel_quadratures_are_all_doubtful_v1_v2_disagree(self):
        for qn in (8, 10, 11, 13, 14, 19, 20):
            ctx = self.ctx_for("164847509", qn)
            f = vq.quadrature_facts(ctx)[0]
            self.assertEqual((f["v1"], f["v2"]), (1, 0), qn)
            self.assertTrue(f["doubtful"], qn)

    def test_true_vocal_control_is_not_doubtful_rules_agree_and_outside_band(self):
        ctx = self.ctx_for("64427427", 8)
        f = vq.quadrature_facts(ctx)[0]
        self.assertEqual((f["v1"], f["v2"]), (1, 1))
        self.assertFalse(f["in_band"])
        self.assertFalse(f["doubtful"])

if __name__ == "__main__":
    unittest.main()
