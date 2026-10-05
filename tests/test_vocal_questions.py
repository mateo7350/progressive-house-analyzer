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


class AnswerApplicationTests(unittest.TestCase):
    def setUp(self):
        self.qs = three_quadratures()
        self.qs[1]["vocal"] = 1
        self.native = synthetic_native([(47.1, 0.0)])
        self.ctx = make_ctx(self.qs, self.native)
        self.facts = vq.quadrature_facts(self.ctx)
        self.auto = vq.auto_bits(self.ctx, self.facts)

    def test_si_forces_one_no_forces_zero(self):
        bits = vq.apply_answers(self.auto, self.facts, {1: "si"})
        self.assertEqual(bits[0], 1)
        bits2 = vq.apply_answers(self.auto, self.facts, {2: "no"})
        self.assertEqual(bits2[1], 0)  # v1 said 1, "no" overrides it

    def test_no_se_and_missing_answer_keep_the_automatic_bit(self):
        auto = list(self.auto)
        for resp in ({1: "no_se"}, {}):
            self.assertEqual(vq.apply_answers(self.auto, self.facts, resp), auto)

    def test_answer_wins_over_every_automatic_rule(self):
        # old library default policy is v1; a manual "no" still wins even though v1 (stored) says 1
        bits = vq.apply_answers(self.auto, self.facts, {2: "no"})
        self.assertEqual(self.auto[1], 1)  # v1 (policy default) would have kept it at 1
        self.assertEqual(bits[1], 0)  # the answer overrides it

    def test_invalid_response_rejected(self):
        # Explicit temp folder: stays isolated even if validation ever moves after the write.
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                vq.save_answer(self.ctx, 1, "tal_vez", Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])  # rejected before anything was written


class SaveLoadUndoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.ctx = make_ctx(three_quadratures(), synthetic_native([(47.1, 0.0)]), content_id="42")

    def test_save_then_load_roundtrip(self):
        vq.save_answer(self.ctx, 2, "si", self.dir)
        doc = vq.load_answers("42", self.dir)
        self.assertEqual(len(doc["answers"]), 1)
        self.assertEqual(doc["answers"][0]["respuesta"], "si")
        self.assertIn("cuadrante", doc["answers"][0])

    def test_replacing_an_answer_keeps_history(self):
        vq.save_answer(self.ctx, 2, "si", self.dir)
        vq.save_answer(self.ctx, 2, "no", self.dir)
        doc = vq.load_answers("42", self.dir)
        self.assertEqual(len(doc["answers"]), 1)
        self.assertEqual(doc["answers"][0]["respuesta"], "no")
        self.assertEqual(len(doc["history"]), 1)
        self.assertEqual(doc["history"][0]["respuesta"], "si")

    def test_undo_removes_the_answer_but_keeps_history(self):
        vq.save_answer(self.ctx, 2, "si", self.dir)
        self.assertTrue(vq.undo_answer(self.ctx, 2, self.dir))
        doc = vq.load_answers("42", self.dir)
        self.assertEqual(doc["answers"], [])
        self.assertEqual(len(doc["history"]), 1)
        self.assertFalse(vq.undo_answer(self.ctx, 2, self.dir))  # nothing left to undo

    def test_stale_answer_when_fingerprint_changes_but_is_not_discarded(self):
        vq.save_answer(self.ctx, 2, "si", self.dir)
        changed = make_ctx(three_quadratures(), synthetic_native([(20.0, 1.0), (27.1, 0.0)]), content_id="42")
        applied, stale = vq.valid_answers(vq.load_answers("42", self.dir), vq.fingerprint(changed))
        self.assertEqual(applied, {})
        self.assertEqual(stale, [2])
        # the original context's fingerprint is still valid
        applied2, stale2 = vq.valid_answers(vq.load_answers("42", self.dir), vq.fingerprint(self.ctx))
        self.assertEqual(applied2, {2: "si"})

    def test_unsafe_key_rejected(self):
        with self.assertRaises(ValueError):
            vq.load_answers("../evil", self.dir)

    def test_labels_export_csv(self):
        vq.save_answer(self.ctx, 1, "no", self.dir)
        vq.save_answer(self.ctx, 3, "si", self.dir)
        out = vq.export_labels([self.ctx], self.dir)
        rows = out.read_text(encoding="utf-8").splitlines()
        self.assertEqual(rows[0], "track,cuadrante,respuesta,cobertura,score,content_id,answered_at")
        self.assertEqual(len(rows), 3)  # header + 2 answers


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
        self.assertEqual(vq.rhythm_threshold([4.0] * 20 + [2.0] * 5), 3.3125)

    def test_sparse_track_gets_its_own_lower_threshold_but_never_below_the_labels(self):
        self.assertAlmostEqual(vq.rhythm_threshold([3.2] * 20), 0.85 * 3.2)
        self.assertGreater(vq.rhythm_threshold([0.5] * 20), 2.65625)  # the highest human-labelled SIMPLE sample stays 0

    def test_small_crossings_near_the_threshold_are_ignored(self):
        self.assertEqual(vq.rhythm_bits([4.0, 4.0, 3.5, 3.2, 3.4, 3.1, 3.45, 4.0]), [1] * 8)

    def test_big_jump_flips_on_that_quadrature(self):
        self.assertEqual(vq.rhythm_bits([4.0, 4.0, 4.0, 2.6, 2.7, 3.53, 4.0, 4.0]), [1, 1, 1, 0, 0, 1, 1, 1])

    def test_value_far_from_threshold_flips_even_after_a_slow_drift(self):
        self.assertEqual(vq.rhythm_bits([4.0, 4.0, 4.0, 3.6, 3.2, 2.9, 2.6, 4.0]), [1, 1, 1, 1, 1, 0, 0, 1])

    def test_contexts_keep_the_frozen_bit_and_synthetic_rows_are_untouched(self):
        qs = [{"quadrature": i + 1, "rhythm_activity": a, "rhythm_loaded": int(a >= 3.3125), "vocal": 0, "harmonic": 1} for i, a in enumerate([4.0, 3.6, 3.2, 3.6])]
        out = vq.with_rhythm_rule(qs)
        self.assertEqual([q["rhythm_loaded_frozen"] for q in out], [1, 1, 0, 1])
        self.assertEqual([q["rhythm_loaded"] for q in out], [1, 1, 1, 1])
        self.assertTrue(vq.rhythm_rule_changed({"quadratures": out}))
        synthetic = three_quadratures()
        self.assertIs(vq.with_rhythm_rule(synthetic), synthetic)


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


class IncrementalLabelsExportTests(unittest.TestCase):
    """export_labels_for(ctx) must leave labels_export.csv byte-identical to a full export_labels() regeneration."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        native = synthetic_native([(3.14, 1.0), (12.56, 0.0), (15.7, 0.3), (15.7, 1.0)])
        self.ctxs = [make_ctx(three_quadratures(), native, content_id=str(k), track=f"Track, \"{k}\"") for k in (10, 20, 30)]
        self.ctxs.append(make_ctx(three_quadratures(), native, content_id=None, track_id="n1", source="new", track="Nuevo"))

    def full_bytes(self):
        other = self.dir / "full"
        other.mkdir(exist_ok=True)
        for p in self.dir.glob("*.json"):
            (other / p.name).write_bytes(p.read_bytes())
        return vq.export_labels(self.ctxs, other).read_bytes()

    def check(self, ctx):
        got = vq.export_labels_for(ctx, self.ctxs, self.dir).read_bytes()
        self.assertEqual(got, self.full_bytes())
        return got

    def test_identical_to_full_regeneration_step_by_step(self):
        a, b, c, n = self.ctxs
        vq.save_answer(a, 1, "si", self.dir); self.check(a)  # no file yet -> full
        vq.save_answer(c, 2, "no", self.dir); self.check(c)  # appended at the end
        vq.save_answer(b, 3, "no_se", self.dir); self.check(b)  # inserted in the middle
        vq.save_answer(n, 1, "si", self.dir); self.check(n)
        vq.save_answer(b, 1, "no", self.dir); self.check(b)  # a second answer of one track
        vq.save_answer(b, 3, "si", self.dir); self.check(b)  # replaced answer
        vq.undo_answer(b, 3, self.dir); self.check(b)
        vq.undo_answer(b, 1, self.dir); self.check(b)  # the track leaves the CSV
        self.assertEqual(len(self.check(a).decode().splitlines()), 4)

    def test_untrusted_current_file_falls_back_to_the_full_export(self):
        a, b, c, n = self.ctxs
        for ctx in (a, b, c):
            vq.save_answer(ctx, 1, "si", self.dir)
        vq.export_labels(self.ctxs, self.dir)
        out = self.dir / "labels_export.csv"
        # another track's answer changed without re-export: its stale row must not survive
        vq.save_answer(c, 1, "no", self.dir)
        vq.save_answer(a, 2, "no", self.dir); self.check(a)
        # hand-edited / broken file, and a file whose rows are out of order
        out.write_text("garbage\n", encoding="utf-8"); self.check(b)
        lines = out.read_text(encoding="utf-8").splitlines(keepends=True)
        out.write_text(lines[0] + "".join(reversed(lines[1:])), encoding="utf-8"); self.check(b)
        out.unlink(); self.check(c)


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_default_policy_is_v1(self):
        self.assertEqual(vq.load_policy(self.dir)["old_library_auto_rule"], "v1")

    def test_saved_policy_persists(self):
        vq.save_policy("v2", self.dir)
        self.assertEqual(vq.load_policy(self.dir)["old_library_auto_rule"], "v2")

    def test_invalid_policy_rejected(self):
        with self.assertRaises(ValueError):
            vq.save_policy("v3", self.dir)


def plan_cue(c):
    out = {"start_seconds": c["start_seconds"], "state_bits": c["state_bits"], "color_label": vq.dry.label(c["state_bits"]), "source_color_label": None}
    if c.get("is_first_section"):
        out["is_first_section"] = True
    return out


class CueRecomputationAndReviewReturnTests(unittest.TestCase):
    """A 'si'/'no' answer must recompute the timeline -> project_state_runs -> canonical colours, and a written
    track whose cues change from it must fall back into review (its saved decision's fingerprint goes stale)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.answers_dir = Path(self.tmp.name) / "answers"
        self.decisions_dir = Path(self.tmp.name) / "decisions"
        # 4 quadratures, harmonic/rhythm fixed: q1,q2 vocal=0 (run1 - its own "cue del inicio", 2026-10-05); q3
        # vocal=1 (run2, a cue); q4 vocal=0, same bits as run1 but a separate run since run2 interrupts (a cue too) -
        # so the baseline has 3 real cues and the toggled quadrature (q2/q3) is never the first one.
        self.qs = [{"quadrature": i + 1, "start_seconds": i * 15.7, "end_seconds": (i + 1) * 15.7, "harmonic": 1, "rhythm_loaded": 0, "vocal": (1 if i == 2 else 0)} for i in range(4)]
        self.native = synthetic_native([(62.8, 0.0)])
        self.ctx = make_ctx(self.qs, self.native, content_id="99")
        self.baseline_cues = vq.cues_from_bits(self.ctx, [q["vocal"] for q in self.qs])
        self.assertEqual(len(self.baseline_cues), 3)  # sanity: the fixture really has 3 projected cues
        self.plan = {"content_id": "99", "path": "x.wav", "track": "T", "source": "old", "cues": [plan_cue(c) for c in self.baseline_cues]}

    def test_no_answers_leaves_the_plan_identical(self):
        out = vq.apply_to_plan(self.plan, self.ctx, self.answers_dir)
        self.assertIs(out, self.plan)

    def test_a_yes_answer_on_an_earlier_quadrature_moves_the_cue_and_marks_vocal_changed(self):
        vq.save_answer(self.ctx, 2, "si", self.answers_dir)  # q2 joins the vocal run -> the cue starts one quadrature earlier
        out = vq.apply_to_plan(self.plan, self.ctx, self.answers_dir)
        self.assertTrue(out["vocal_changed"])
        self.assertEqual([round(c["start_seconds"], 1) for c in out["cues"]],
                         [round(self.qs[0]["start_seconds"], 1), round(self.qs[1]["start_seconds"], 1), round(self.qs[3]["start_seconds"], 1)])
        self.assertTrue(out["cues"][0]["is_first_section"])
        self.assertEqual(out["cues"][0]["state_bits"], "100")  # quadrature 1's own state, unaffected by this answer
        self.assertEqual(out["cues"][1]["state_bits"], "110")  # harmonic=1, vocal=1, rhythm=0 - the vocal run itself
        self.assertEqual(out["vocal_base_cues"], self.plan["cues"])

    def test_written_tracks_saved_decision_goes_stale_after_the_answer_changes_cues(self):
        grid = [{"beat_index": i, "beat_in_bar": i % 4 + 1, "tempo_x100": 12000, "time_ms": 1000 + 500 * i} for i in range(400)]
        fp_before = rd.fingerprint(self.plan, grid)
        rd.save_decision("99", self.plan, fp_before, {"status": "approved"}, self.decisions_dir)
        vq.save_answer(self.ctx, 3, "no", self.answers_dir)  # forces the only vocal quadrature back to 0 -> no more content cues
        new_plan = vq.apply_to_plan(self.plan, self.ctx, self.answers_dir)
        # the whole track is now one run ("100" throughout): only its own "cue del inicio" is left, and even that
        # one is excluded from the fingerprint - yet the fingerprint still changes, because the two CONTENT cues
        # (q3 "110", q4 "100") that fed it before are simply gone now.
        self.assertEqual([c["state_bits"] for c in new_plan["cues"]], ["100"])
        self.assertTrue(new_plan["cues"][0]["is_first_section"])
        fp_after = rd.fingerprint(new_plan, grid)
        self.assertNotEqual(fp_before, fp_after)
        saved = rd.load_decision("99", self.decisions_dir)
        self.assertTrue(rd.is_stale(saved, fp_after))  # -> back to "Para revisar", never auto-written

    def test_answering_then_undoing_restores_the_original_cues(self):
        vq.save_answer(self.ctx, 3, "no", self.answers_dir)
        after_answer = vq.apply_to_plan(self.plan, self.ctx, self.answers_dir)["cues"]
        self.assertEqual([c["state_bits"] for c in after_answer], ["100"])
        vq.undo_answer(self.ctx, 3, self.answers_dir)
        out = vq.apply_to_plan(self.plan, self.ctx, self.answers_dir)
        self.assertIs(out, self.plan)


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

    def test_answering_no_on_thoughts_sets_v_to_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = self.ctx_for("113804395", 18)
            facts = vq.quadrature_facts(ctx)
            auto = vq.auto_bits(ctx, facts)  # old-library default policy v1 -> auto bit is 1 (the false positive)
            self.assertEqual(auto[0], 1)
            vq.save_answer(ctx, 18, "no", tmp)
            st = vq.effective_state(ctx, Path(tmp))
            self.assertEqual(st["bits"][0], 0)

    def test_hornbostels_real_periodic_blips_correlate_with_each_other(self):
        # real stored raw scores, not synthetic: Hornbostel's 7 false positives are periodic beat-locked blips
        # (per the diagnostic), so at least one pair should measure as "similar" with the real similarity function
        qns = (8, 10, 11, 13, 14, 19, 20)
        cases = [CASES[("164847509", qn)] for qn in qns]
        facts = [{"quadrature": c["quadrature"], "start_seconds": c["start_seconds"], "end_seconds": c["end_seconds"]} for c in cases]
        native = [f for c in cases for f in c["frames"]]
        corrs = [vq.similarity(native, facts[i], facts[j]) for i in range(len(facts)) for j in range(i + 1, len(facts))]
        self.assertTrue(any(r >= vq.SIMILARITY_THRESHOLD for r in corrs), corrs)


class SimilarityAndSiblingTests(unittest.TestCase):
    """Similarity = Pearson correlation of each quadrature's own score curve, resampled to SIMILARITY_BINS bins of
    its own span (vocal_questions.score_profile_bins / pearson); SIMILARITY_THRESHOLD = 0.75 (see the module
    docstring for the measurement over the real library that picked it)."""

    def wave(self, period_s, phase_s, dur_s, hop=0.05):
        import math
        n = int(dur_s / hop)
        return [{"time_start": round(i * hop, 3), "time_end": round((i + 1) * hop, 3),
                 "vocal_score": 0.5 + 0.5 * math.sin(2 * math.pi * (i * hop + phase_s) / period_s)} for i in range(n)]

    def test_pearson_of_identical_and_inverted_vectors(self):
        a = [1.0, 2.0, 3.0, 4.0]
        self.assertAlmostEqual(vq.pearson(a, a), 1.0, places=6)
        self.assertAlmostEqual(vq.pearson(a, [4.0, 3.0, 2.0, 1.0]), -1.0, places=6)
        self.assertEqual(vq.pearson([1.0, 1.0, 1.0], [1.0, 2.0, 3.0]), 0.0)  # constant vector -> degenerate, not an error
        self.assertEqual(vq.pearson([], []), 0.0)
        self.assertEqual(vq.pearson([1.0], [1.0, 2.0]), 0.0)  # mismatched length

    def test_score_profile_bins_shape(self):
        native = [{"time_start": t / 10, "time_end": t / 10 + 0.1, "vocal_score": 1.0 if t < 5 else 0.0} for t in range(10)]
        bins = vq.score_profile_bins(native, 0.0, 1.0, bins=2)
        self.assertEqual(len(bins), 2)
        self.assertAlmostEqual(bins[0], 1.0)
        self.assertAlmostEqual(bins[1], 0.0)
        self.assertEqual(vq.score_profile_bins([], 0.0, 1.0), [0.0] * vq.SIMILARITY_BINS)
        self.assertEqual(vq.score_profile_bins([{"time_start": 0, "time_end": 1, "vocal_score": 1}], 1.0, 0.0), [0.0] * vq.SIMILARITY_BINS)

    def test_same_shaped_quadratures_are_similar_different_ones_are_not(self):
        # two quadratures with the SAME repeating pattern (a periodic score, like Hornbostel's beat-locked blips)
        native = self.wave(period_s=2.0, phase_s=0.0, dur_s=200.0)
        same_a = {"quadrature": 1, "start_seconds": 0.0, "end_seconds": 40.0}
        same_b = {"quadrature": 2, "start_seconds": 40.0, "end_seconds": 80.0}  # same phase/period, later in the track
        r_same = vq.similarity(native, same_a, same_b)
        self.assertGreaterEqual(r_same, vq.SIMILARITY_THRESHOLD, r_same)
        # a quadrature that is flat (no vocal at all) looks nothing like the periodic one
        flat_native = [{"time_start": f["time_start"], "time_end": f["time_end"], "vocal_score": 0.0} for f in native]
        flat_c = {"quadrature": 3, "start_seconds": 80.0, "end_seconds": 120.0}
        mixed = native[: int(80 / 0.05)] + flat_native[int(80 / 0.05):]
        r_diff = vq.similarity(mixed, same_a, flat_c)
        self.assertLess(r_diff, vq.SIMILARITY_THRESHOLD, r_diff)

    def test_sibling_candidates_excludes_self_non_doubtful_and_current_answers_sorts_similar_first(self):
        native = self.wave(period_s=2.0, phase_s=0.0, dur_s=200.0)
        # q1,q2: same periodic pattern (similar); q3: different phase (less similar, still may be doubtful);
        # q4: constant mid-level score -> real coverage lands OUTSIDE the doubt band -> not doubtful, never a sibling
        qs = [
            {"quadrature": 1, "start_seconds": 0.0, "end_seconds": 15.7, "harmonic": 1, "rhythm_loaded": 1, "vocal": 0},
            {"quadrature": 2, "start_seconds": 40.0, "end_seconds": 55.7, "harmonic": 1, "rhythm_loaded": 1, "vocal": 0},
            {"quadrature": 3, "start_seconds": 81.0, "end_seconds": 96.7, "harmonic": 1, "rhythm_loaded": 1, "vocal": 0},
            {"quadrature": 4, "start_seconds": 120.0, "end_seconds": 135.7, "harmonic": 1, "rhythm_loaded": 1, "vocal": 1},
        ]
        native[int(120 / 0.05):int(135.7 / 0.05)] = [{"time_start": f["time_start"], "time_end": f["time_end"], "vocal_score": 0.99} for f in native[int(120 / 0.05):int(135.7 / 0.05)]]
        ctx = make_ctx(qs, native, content_id="55")
        facts = vq.quadrature_facts(ctx)
        self.assertFalse(facts[3]["doubtful"], "a confidently-vocal quadrature (q4) must not be a batch candidate")
        with tempfile.TemporaryDirectory() as tmp:
            siblings = vq.sibling_candidates(ctx, facts, 1, directory=Path(tmp))
            self.assertEqual({s["quadrature"] for s in siblings}, {2, 3})  # q1 excluded (self), q4 excluded (not doubtful)
            self.assertEqual(siblings[0]["quadrature"], 2)  # the same-shaped one is listed first
            self.assertTrue(siblings[0]["similar"])
            # once q2 has a CURRENT answer, it's no longer a pending doubt and drops out of the sibling list
            vq.save_answer(ctx, 2, "si", Path(tmp))
            siblings2 = vq.sibling_candidates(ctx, facts, 1, directory=Path(tmp))
            self.assertEqual({s["quadrature"] for s in siblings2}, {3})

    def test_stale_answer_makes_a_quadrature_a_sibling_again(self):
        native = self.wave(period_s=2.0, phase_s=0.0, dur_s=100.0)
        qs = [{"quadrature": i + 1, "start_seconds": i * 15.7, "end_seconds": (i + 1) * 15.7, "harmonic": 1, "rhythm_loaded": 1, "vocal": 0} for i in range(4)]
        ctx = make_ctx(qs, native, content_id="56")
        with tempfile.TemporaryDirectory() as tmp:
            fp = vq.fingerprint(ctx)
            vq.save_answer(ctx, 2, "si", Path(tmp))
            changed_ctx = make_ctx(qs, self.wave(period_s=2.0, phase_s=0.3, dur_s=100.0), content_id="56")  # native scores changed -> stale
            facts = vq.quadrature_facts(changed_ctx)
            siblings = vq.sibling_candidates(changed_ctx, facts, 1, directory=Path(tmp))
            self.assertIn(2, {s["quadrature"] for s in siblings if changed_ctx})
            self.assertNotEqual(fp, vq.fingerprint(changed_ctx))

    def test_batch_answer_and_batch_undo_apply_only_the_given_quadratures(self):
        native = self.wave(period_s=2.0, phase_s=0.0, dur_s=200.0)
        qs = [
            {"quadrature": 1, "start_seconds": 0.0, "end_seconds": 15.7, "harmonic": 1, "rhythm_loaded": 0, "vocal": 0},
            {"quadrature": 2, "start_seconds": 40.0, "end_seconds": 55.7, "harmonic": 1, "rhythm_loaded": 0, "vocal": 0},
            {"quadrature": 3, "start_seconds": 81.0, "end_seconds": 96.7, "harmonic": 1, "rhythm_loaded": 0, "vocal": 0},
        ]
        ctx = make_ctx(qs, native, content_id="57")
        with tempfile.TemporaryDirectory() as tmp:
            # apply "si" to quadratures 1 and 2 only - exactly the explicit list, nothing auto-discovered
            for qn in (1, 2):
                vq.save_answer(ctx, qn, "si", Path(tmp))
            doc = vq.load_answers("57", Path(tmp))
            self.assertEqual({a["quadrature"] for a in doc["answers"]}, {1, 2})
            self.assertEqual({a["respuesta"] for a in doc["answers"]}, {"si"})
            st = vq.effective_state(ctx, Path(tmp))
            self.assertEqual(st["bits"], [1, 1, 0])  # q3 untouched
            # undo only quadrature 1 (an individual undo out of what would have been a batch)
            vq.undo_answer(ctx, 1, Path(tmp))
            doc2 = vq.load_answers("57", Path(tmp))
            self.assertEqual({a["quadrature"] for a in doc2["answers"]}, {2})
            self.assertEqual(len(doc2["history"]), 1)


if __name__ == "__main__":
    unittest.main()
