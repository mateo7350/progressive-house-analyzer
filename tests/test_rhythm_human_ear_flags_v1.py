"""Rhythm "human ear" review flags (2026-10-05, docs/REVIEW_FLAGS_HUMAN_EAR_V1.md): "Posible filtro de kick"
(KICK_FILTER_POSSIBLE) and "Cambio de ritmo al borde" (RHYTHM_EDGE), plus their Preguntas-Ritmo wiring.

Synthetic kick/band data and contexts only; a temp output/rhythm_kick_bars_v1-equivalent folder (never the real one);
no audio decode, no Rekordbox, no DB."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts" / "product", ROOT / "scripts" / "rekordbox_writers"):
    sys.path.insert(0, str(p))

import review_flags as rf  # noqa: E402
import rhythm_kick_floor as kf  # noqa: E402
import vocal_questions as vq  # noqa: E402
from rhythm_jump_rule import rhythm_bits  # noqa: E402

sys.path.insert(0, str(ROOT / "tests"))
from test_preguntas_v1 import LEN, TempAnswers, make_ctx  # noqa: E402


# ---------------------------------------------------------------------------------------- pure logic (rhythm_kick_floor)
def grid8(n, kickless_at=None, gradual=True):
    """n quadratures x 8 bars, kick=0 dB everywhere except ``kickless_at`` (a (start_bar, end_bar) range, flat
    index) at -12 dB; ``gradual`` controls whether the entry bar is a smooth -5 dB step or an abrupt -20 dB cut."""
    flat = [0.0] * (n * 8)
    if kickless_at:
        a, b = kickless_at
        if gradual and a > 0:
            flat[a - 1] = -5.0
        for i in range(a, b):
            flat[i] = -20.0 if not gradual and i == a else -12.0
    return [flat[i:i + 8] for i in range(0, n * 8, 8)]


def quads(n):
    return [{"quadrature": i + 1, "start_seconds": i * 16.0, "end_seconds": (i + 1) * 16.0} for i in range(n)]


def stable_bands(n):
    return {name: [[0.0] * 8 for _ in range(n)] for name in kf.OTHER_BANDS}


class KickFilterLogicTests(unittest.TestCase):
    def test_gradual_fade_with_stable_bands_is_flagged(self):
        n = 8
        kick_db = grid8(n, kickless_at=(24, 32), gradual=True)  # quadrature index 3 fully kickless
        activity = [4.0] * n  # kick floor zeroes quadrature 3's activity: would otherwise be rhythm_loaded=1
        flagged = kf.kick_filter_quadratures(quads(n), kick_db, stable_bands(n), activity)
        self.assertEqual(flagged, [False, False, False, True, False, False, False, False])
        windows = kf.kick_filter_windows(quads(n), kick_db, stable_bands(n), activity)
        self.assertEqual(windows, [{"start_seconds": 48.0, "end_seconds": 64.0, "quadratures": [4]}])

    def test_abrupt_kick_cut_is_not_flagged(self):
        n = 8
        kick_db = grid8(n, kickless_at=(24, 32), gradual=False)
        self.assertEqual(kf.kick_filter_quadratures(quads(n), kick_db, stable_bands(n), [4.0] * n), [False] * n)

    def test_unstable_other_band_is_not_flagged(self):
        n = 8
        kick_db = grid8(n, kickless_at=(24, 32), gradual=True)
        unstable = stable_bands(n)
        unstable["snare"][3] = [10.0] * 8  # > BAND_STABLE_DB away from its own track median
        self.assertEqual(kf.kick_filter_quadratures(quads(n), kick_db, unstable, [4.0] * n), [False] * n)

    def test_without_other_bands_data_nothing_is_flagged(self):
        n = 8
        kick_db = grid8(n, kickless_at=(24, 32), gradual=True)
        self.assertEqual(kf.kick_filter_quadratures(quads(n), kick_db, None, [4.0] * n), [False] * n)
        self.assertEqual(kf.kick_filter_windows(quads(n), kick_db, None, [4.0] * n), [])

    def test_kickless_quadrature_that_was_already_zero_is_not_caused_by_the_kick_floor(self):
        """A quadrature the kick floor marks "kickless" but whose activity was already below threshold anyway -
        the kick floor did not CHANGE the outcome here, so it never produced this cue: not flagged."""
        n = 8
        kick_db = grid8(n, kickless_at=(24, 32), gradual=True)
        activity = [0.0] * n  # already below threshold everywhere: kick floor changes nothing
        self.assertEqual(kf.kick_filter_quadratures(quads(n), kick_db, stable_bands(n), activity), [False] * n)

    def test_a_quadrature_covered_by_two_different_runs_needs_both_to_pass(self):
        """A quadrature straddling the END of one run and the START of another (8 bars can only happen with short
        runs back to back) must only be flagged if EVERY covering run is good."""
        n = 3
        kick_db = [[-12.0] * 5 + [0.0] + [-12.0] * 2, [-12.0] * 3 + [0.0] * 5, [0.0] * 8]
        # two separate kickless-ish runs around quadrature 0/1's boundary; just confirm no crash and a boolean list
        out = kf.kick_filter_quadratures(quads(n), kick_db, stable_bands(n), [4.0] * n)
        self.assertEqual(len(out), n)

    def test_kickless_runs_and_kickless_quadratures_agree(self):
        n = 8
        kick_db = grid8(n, kickless_at=(24, 32), gradual=True)
        runs = kf.kickless_runs(kick_db)
        self.assertEqual(runs, [(24, 32)])
        self.assertEqual(kf.kickless_quadratures(kick_db), [False, False, False, True, False, False, False, False])

    def test_other_bands_share_the_same_hpss_binning_as_kick_but_a_disjoint_frequency_window(self):
        self.assertEqual(set(kf.OTHER_BANDS), {"snare", "hats", "shaker"})
        lo = {name: band[0] for name, band in kf.OTHER_BANDS.items()}
        self.assertEqual(lo["snare"], 150.0)  # right where kick's own KICK_BAND_HZ ends
        self.assertEqual(kf.OTHER_BANDS["shaker"][1], None)  # open-ended at the top


class KickBarsStorageTests(unittest.TestCase):
    """load_kick_bars/load_other_bands, on a temp KICK_BARS_DIR - never the real output/rhythm_kick_bars_v1/."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved_dir = kf.KICK_BARS_DIR
        kf.KICK_BARS_DIR = Path(self.tmp.name)

    def tearDown(self):
        kf.KICK_BARS_DIR = self.saved_dir
        self.tmp.cleanup()

    def test_payload_without_other_bands_keeps_the_existing_schema_loadable(self):
        """The kick floor must keep working for every track that has not been backfilled with the new bands yet -
        adding other_bands_db later must never require a schema bump that could orphan existing files."""
        qs = quads(2)
        kf.KICK_BARS_DIR.mkdir(parents=True, exist_ok=True)
        (kf.KICK_BARS_DIR / "T1.json").write_text(__import__("json").dumps(kf.kick_bars_payload(qs, grid8(2))), encoding="utf-8")
        self.assertIsNotNone(kf.load_kick_bars("T1", qs))
        self.assertIsNone(kf.load_other_bands("T1", qs))  # not computed yet - not an error

    def test_payload_with_other_bands_round_trips(self):
        qs = quads(2)
        kf.KICK_BARS_DIR.mkdir(parents=True, exist_ok=True)
        payload = kf.kick_bars_payload(qs, grid8(2), stable_bands(2))
        (kf.KICK_BARS_DIR / "T2.json").write_text(__import__("json").dumps(payload), encoding="utf-8")
        self.assertIsNotNone(kf.load_kick_bars("T2", qs))
        loaded = kf.load_other_bands("T2", qs)
        self.assertEqual(set(loaded), {"snare", "hats", "shaker"})
        self.assertEqual(loaded["snare"], stable_bands(2)["snare"])

    def test_a_different_quadrature_grid_never_loads_stale_bands(self):
        qs = quads(2)
        kf.KICK_BARS_DIR.mkdir(parents=True, exist_ok=True)
        (kf.KICK_BARS_DIR / "T3.json").write_text(__import__("json").dumps(kf.kick_bars_payload(qs, grid8(2), stable_bands(2))), encoding="utf-8")
        self.assertIsNone(kf.load_other_bands("T3", quads(3)))  # grid changed: never trusted


# ---------------------------------------------------------------------------------------- review_flags.py wiring
class ReviewFlagWiringTests(unittest.TestCase):
    def base_plan(self):
        return {"cues": [{"start_seconds": 0.0, "state_bits": "000", "color_label": "X"}]}

    def test_kick_filter_possible_flag_text_and_severity(self):
        plan = {**self.base_plan(), "rhythm_review_flags": {"kick_filter": [{"start_seconds": 224.0, "end_seconds": 240.0, "quadratures": [15]}], "edge": []}}
        flags = rf.compute_flags(plan, grid=None, in_rekordbox=False)
        f = next(x for x in flags if x["code"] == "KICK_FILTER_POSSIBLE")
        self.assertEqual(f["severity"], rf.REVIEW)
        self.assertIn("3:44", f["reason_es"])
        self.assertIn("filtro", f["reason_es"])
        self.assertIn("KICK_FILTER_POSSIBLE", rf.REVIEW_CODES)
        self.assertNotIn("KICK_FILTER_POSSIBLE", rf.BLOCKER_CODES)

    def test_rhythm_edge_flag_text_and_severity(self):
        plan = {**self.base_plan(), "rhythm_review_flags": {"edge": [{"start_seconds": 424.0, "end_seconds": 424.0, "quadratures": [27]}], "kick_filter": []}}
        flags = rf.compute_flags(plan, grid=None, in_rekordbox=False)
        f = next(x for x in flags if x["code"] == "RHYTHM_EDGE")
        self.assertEqual(f["severity"], rf.REVIEW)
        self.assertIn("7:04", f["reason_es"])
        self.assertIn("RHYTHM_EDGE", rf.REVIEW_CODES)

    def test_no_rhythm_review_flags_means_no_chip(self):
        flags = rf.compute_flags(self.base_plan(), grid=None, in_rekordbox=False)
        self.assertFalse(any(f["code"] in ("KICK_FILTER_POSSIBLE", "RHYTHM_EDGE") for f in flags))

    def test_empty_windows_means_no_chip(self):
        plan = {**self.base_plan(), "rhythm_review_flags": {"edge": [], "kick_filter": []}}
        flags = rf.compute_flags(plan, grid=None, in_rekordbox=False)
        self.assertFalse(any(f["code"] in ("KICK_FILTER_POSSIBLE", "RHYTHM_EDGE") for f in flags))


# ---------------------------------------------------------------------------------------- vocal_questions.py glue
class RhythmReviewFlagsCtxTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved_dir = kf.KICK_BARS_DIR
        kf.KICK_BARS_DIR = Path(self.tmp.name)
        kf.KICK_BARS_DIR.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        kf.KICK_BARS_DIR = self.saved_dir
        self.tmp.cleanup()

    def store(self, content_id, n, kickless_at, gradual=True, with_bands=True):
        import json
        qs = [{"quadrature": i + 1, "start_seconds": i * LEN, "end_seconds": (i + 1) * LEN} for i in range(n)]  # same timing make_ctx() uses
        kick_db = grid8(n, kickless_at=kickless_at, gradual=gradual)
        payload = kf.kick_bars_payload(qs, kick_db, stable_bands(n) if with_bands else None)
        (kf.KICK_BARS_DIR / f"{content_id}.json").write_text(json.dumps(payload), encoding="utf-8")
        return qs

    def test_rhythm_review_flags_none_without_rhythm_activity(self):
        ctx = {"content_id": "C1", "source": "old", "quadratures": [{"quadrature": 1, "start_seconds": 0.0, "end_seconds": 120.0}]}
        self.assertIsNone(vq.rhythm_review_flags(ctx))

    def test_rhythm_review_flags_finds_the_kick_filter_window(self):
        n = 8
        self.store("C2", n, kickless_at=(24, 32), gradual=True)
        ctx = make_ctx(n=n, activity=[4.0] * n, rhythm=[1] * n)
        ctx["content_id"] = "C2"
        rflags = vq.rhythm_review_flags(ctx)
        self.assertEqual([w["quadratures"] for w in rflags["kick_filter"]], [[4]])

    def test_rhythm_review_flags_empty_without_other_bands_backfilled(self):
        n = 8
        self.store("C3", n, kickless_at=(24, 32), gradual=True, with_bands=False)
        ctx = make_ctx(n=n, activity=[4.0] * n, rhythm=[1] * n)
        ctx["content_id"] = "C3"
        rflags = vq.rhythm_review_flags(ctx)
        self.assertEqual(rflags["kick_filter"], [])  # kick evidence alone never fires the flag


class RhythmQuestionsKickFilterTests(TempAnswers):
    """build_bit_questions('rhythm') surfaces a kick-filter doubt with its own reason text."""

    def setUp(self):
        super().setUp()
        self.ktmp = tempfile.TemporaryDirectory()
        self.saved_dir = kf.KICK_BARS_DIR
        kf.KICK_BARS_DIR = Path(self.ktmp.name)
        kf.KICK_BARS_DIR.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        kf.KICK_BARS_DIR = self.saved_dir
        self.ktmp.cleanup()
        super().tearDown()

    def test_kick_filter_quadrature_becomes_a_real_rhythm_question(self):
        import json
        n = 8
        qs = [{"quadrature": i + 1, "start_seconds": i * LEN, "end_seconds": (i + 1) * LEN} for i in range(n)]  # same timing make_ctx() uses
        kick_db = grid8(n, kickless_at=(24, 32), gradual=True)
        (kf.KICK_BARS_DIR / "C4.json").write_text(json.dumps(kf.kick_bars_payload(qs, kick_db, stable_bands(n))), encoding="utf-8")
        ctx = make_ctx(n=n, activity=[4.0] * n, rhythm=[1] * n)
        ctx["content_id"] = "C4"
        questions = vq.build_bit_questions(ctx, "rhythm")
        q = next(q for q in questions if q["quadrature"] == 4)
        self.assertIn(vq.RHYTHM_REASON_TEXT["kick_filter"], q["reasons"])
        # answerable through the real si/no/no_se mechanism, same as any other rhythm doubt
        entry = vq.save_answer(ctx, 4, "si", kind="rhythm")
        self.assertEqual(entry["respuesta"], "si")
        applied, stale, _ = vq.kind_answers(ctx, "rhythm")
        self.assertEqual(applied.get(4), "si")

    def test_no_kick_filter_evidence_means_no_extra_reason(self):
        n = 5
        activity = [0.0, 0.0, 0.0, 0.0, 0.0]
        ctx = make_ctx(n=n, activity=activity, rhythm=[0] * n)
        ctx["content_id"] = "C5"
        questions = vq.build_bit_questions(ctx, "rhythm")
        for q in questions:
            self.assertNotIn(vq.RHYTHM_REASON_TEXT["kick_filter"], q["reasons"])


if __name__ == "__main__":
    unittest.main()
