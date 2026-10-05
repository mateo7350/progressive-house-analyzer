"""Melody V1 (2026-10-01): the frozen melody rule, the M/V/R colour table, Evidencia-breve protection in the Memory Cue
compression, and the fallback that keeps every track WITHOUT melody evidence exactly on H/V/R. Synthetic data only."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts" / "product", ROOT / "scripts" / "rekordbox_writers"):
    sys.path.insert(0, str(p))

import melody_rule_v1 as mr  # noqa: E402
from src.memory_cue_projection import project_state_runs  # noqa: E402
from src.rekordbox_memorycue_colors import (MELODY_STATE_COLOR_BY_BITS, MEMORY_CUE_COLOR_BY_LABEL,  # noqa: E402
                                            PRODUCT_STATE_COLOR_BY_BITS, state_color)

LABEL = {v: k for k, v in MEMORY_CUE_COLOR_BY_LABEL.items()}
ON, OFF = [0.5] * 8, [0.0] * 8


def evidence(bars, f0=300.0, one=0.3):
    return {"quadratures": [{"bars": b, "f0_median_hz": f0, "one_note_share": one} for b in bars]}


class MelodyRuleTests(unittest.TestCase):
    def test_bar_threshold_and_four_of_eight(self):
        three = [0.5, 0.5, 0.5, 0, 0, 0, 0, 0]
        four = [0.5, 0.5, 0.5, 0.5, 0, 0, 0, 0]
        st = mr.melody_state(evidence([three, four, [0.099] * 8]), [0] * 3, [1] * 3)
        self.assertEqual(st["m"], [0, 1, 0])
        self.assertEqual(st["own_bars"], [3, 4, 0])

    def test_one_and_two_bar_gaps_are_filled_three_are_not(self):
        two_gap = [0.5, 0.5, 0, 0, 0.5, 0, 0, 0]  # 2 own + 2 filled + 1 = 5 bars
        three_gap = [0.5, 0, 0, 0, 0.5, 0, 0, 0]
        st = mr.melody_state(evidence([two_gap, three_gap]), [0, 0], [1, 1])
        self.assertEqual(st["filled_bars"][0], 5)
        self.assertEqual(st["m"][0], 1)
        self.assertEqual(st["filled_bars"][1], 2)

    def test_hole_filled_only_when_rhythm_and_voice_hold(self):
        bars = [ON, OFF, ON]
        self.assertEqual(mr.melody_state(evidence(bars), [0, 0, 0], [1, 1, 1])["m"], [1, 1, 1])
        self.assertEqual(mr.melody_state(evidence(bars), [0, 0, 0], [1, 0, 1])["m"], [1, 0, 1])  # rhythm drop = real break
        self.assertEqual(mr.melody_state(evidence(bars), [0, 1, 1], [1, 1, 1])["m"], [1, 0, 1])  # voice change

    def test_filled_hole_is_not_debil_but_island_is_kept_and_brief(self):
        st = mr.melody_state(evidence([ON, OFF, ON]), [0] * 3, [1] * 3)
        self.assertEqual(st["holes_filled"], [1])
        self.assertNotIn(1, st["confusion"])
        weak = [0.5, 0.5, 0.5, 0, 0, 0, 0, 0]
        st = mr.melody_state(evidence([OFF, [0.5, 0, 0, 0, 0, 0, 0, 0], [0.5] * 4 + [0] * 4, weak, OFF]), [0] * 5, [1] * 5)
        self.assertEqual(st["m"], [0, 0, 1, 0, 0])
        self.assertEqual(st["islands"], [2])
        self.assertEqual(st["brief"], [1, 2, 3])  # neighbours with 1-3 own melodic bars widen the window

    def test_island_at_track_edge_is_not_an_island(self):
        st = mr.melody_state(evidence([ON, OFF, OFF]), [0] * 3, [1] * 3)
        self.assertEqual(st["islands"], [])

    def test_confusion_reasons(self):
        st = mr.melody_state(evidence([ON], f0=150.0, one=0.8), [0], [1])
        self.assertEqual(st["confusion"], {0: ["grave", "nota_fija"]})
        st = mr.melody_state(evidence([ON], f0=180.0, one=0.69), [0], [1])
        self.assertEqual(st["confusion"], {})

    def test_review_flags_windows(self):
        qs = [{"quadrature": i + 1, "start_seconds": 15.0 * i, "end_seconds": 15.0 * (i + 1)} for i in range(5)]
        st = mr.melody_state(evidence([OFF, [0.5, 0, 0, 0, 0, 0, 0, 0], ON, OFF, OFF]), [0] * 5, [1] * 5)
        f = mr.review_flags(st, qs)
        self.assertEqual(f["brief"], [{"start_seconds": 15.0, "end_seconds": 45.0, "quadratures": [2, 3]}])


class MelodyColourTableTests(unittest.TestCase):
    def test_melody_table_is_the_user_specification(self):
        spec = {"000": "GREEN", "001": "AQUAMARINE", "100": "YELLOW", "101": "BLUE",
                "010": "PINK", "011": "PURPLE", "110": "ORANGE", "111": "RED"}
        self.assertEqual({b: LABEL[v] for b, v in MELODY_STATE_COLOR_BY_BITS.items()}, spec)

    def test_hvr_table_is_unchanged(self):
        frozen = {"000": "GREEN", "001": "AQUAMARINE", "100": "YELLOW", "101": "BLUE",
                  "010": "PINK", "110": "PURPLE", "011": "ORANGE", "111": "RED"}
        self.assertEqual({b: LABEL[v] for b, v in PRODUCT_STATE_COLOR_BY_BITS.items()}, frozen)

    def test_state_color_defaults_to_hvr(self):
        for bits in PRODUCT_STATE_COLOR_BY_BITS:
            self.assertEqual(state_color(bits), PRODUCT_STATE_COLOR_BY_BITS[bits])
            self.assertEqual(state_color(bits, "HVR"), PRODUCT_STATE_COLOR_BY_BITS[bits])
            self.assertEqual(state_color(bits, "MVR"), MELODY_STATE_COLOR_BY_BITS[bits])
        self.assertIsNone(state_color("111", "XYZ"))


def runs(states, protected=()):
    out = []
    for i, s in enumerate(states):
        r = {"run": i + 1, "start_quadrature": i + 1, "end_quadrature": i + 1, "start_seconds": float(i), "end_seconds": float(i + 1),
             "state_bits": s, "color": None, "quadrature_count": 1}
        if i in protected:
            r["protected"] = True
        out.append(r)
    return out


class ProtectionTests(unittest.TestCase):
    STATES = ["100", "101", "100", "101", "100", "101", "100", "101", "100", "101", "100", "101", "100"]  # 13 runs

    def test_unprotected_excursions_are_compressed_to_ten(self):
        # the limit now counts every emitted cue, the first-section one included (2026-10-05): 13 runs need TWO
        # removals (not one) to reach <=10 total, since one of the 10 is now always "spent" on the first cue
        removed, cues = project_state_runs(runs(self.STATES))
        self.assertEqual(len(cues), 9)
        self.assertEqual([r["quadrature"] for r in removed], [2, 4])

    def test_protected_excursion_is_never_compressed(self):
        removed, cues = project_state_runs(runs(self.STATES, protected={1, 3, 5, 7, 9, 11}))
        self.assertTrue(all(r["quadrature"] % 2 == 1 for r in removed))  # only the unprotected "100" runs went
        self.assertNotIn(2, [r["quadrature"] for r in removed])
        self.assertEqual(len(cues), 9)

    def test_everything_protected_stays_over_the_limit(self):
        removed, cues = project_state_runs(runs(self.STATES, protected=set(range(13))))
        self.assertEqual(removed, [])
        self.assertEqual(len(cues), 13)


class FallbackTests(unittest.TestCase):
    def setUp(self):
        import vocal_questions as vq
        self.vq = vq
        self.qs = [{"quadrature": i + 1, "start_seconds": 15.0 * i, "end_seconds": 15.0 * (i + 1), "harmonic": h, "vocal": 0, "rhythm_loaded": r}
                   for i, (h, r) in enumerate([(1, 0), (1, 1), (1, 1), (0, 1)])]

    def test_track_without_melody_keeps_hvr_cues_and_shape(self):
        # "cue del inicio" (2026-10-05): quadrature 1's own state ("100") now emits a cue too, marked is_first_section
        cues = self.vq.cues_from_bits({"quadratures": self.qs}, [0, 0, 0, 0])
        self.assertEqual([c["state_bits"] for c in cues], ["100", "101", "001"])
        self.assertEqual([c.get("is_first_section") for c in cues], [True, None, None])
        self.assertTrue(all("state_scheme" not in c for c in cues))
        plan = [self.vq.plan_cue(c) for c in cues]
        self.assertEqual(sorted(plan[1]), ["color_label", "source_color_label", "start_seconds", "state_bits"])
        self.assertEqual(plan[1]["color_label"], "BLUE")
        self.assertEqual(sorted(plan[0]), ["color_label", "is_first_section", "source_color_label", "start_seconds", "state_bits"])
        self.assertTrue(plan[0]["is_first_section"])

    def test_track_with_melody_uses_mvr_and_melody_colours(self):
        ctx = {"quadratures": self.qs, "melody": evidence([OFF, OFF, OFF, OFF])}
        ctx["quadratures"] = [dict(q, vocal=v) for q, v in zip(self.qs, [1, 1, 0, 0])]
        cues = self.vq.cues_from_bits(ctx, [1, 1, 0, 0])
        self.assertEqual([(c["state_bits"], c["state_scheme"]) for c in cues], [("010", "MVR"), ("011", "MVR"), ("001", "MVR")])
        self.assertEqual(self.vq.plan_cue(cues[0])["is_first_section"], True)
        self.assertEqual(self.vq.plan_cue(cues[1])["color_label"], "PURPLE")  # 011 = Vocal+Rhythm under M/V/R

    def test_fingerprint_unchanged_for_hvr_and_scheme_aware_for_mvr(self):
        import review_decisions as rd
        hvr = {"cues": [{"start_seconds": 1.0, "state_bits": "011"}]}
        mvr = {"cues": [{"start_seconds": 1.0, "state_bits": "011", "state_scheme": "MVR"}]}
        self.assertNotEqual(rd.fingerprint(hvr, None), rd.fingerprint(mvr, None))
        import hashlib
        import json
        legacy = hashlib.sha256(json.dumps({"cues": [[1.0, "011"]], "grid": []}, separators=(",", ":")).encode()).hexdigest()
        self.assertEqual(rd.fingerprint(hvr, None), legacy)

    def test_sync_colour_follows_scheme(self):
        import rekordbox_sync as sync
        self.assertEqual(sync.canonical_label("110"), "PURPLE")
        self.assertEqual(sync.canonical_label("110", "MVR"), "ORANGE")
        self.assertEqual(sync.state_errors([{"state_bits": "110", "state_scheme": "MVR"}]), [])

    def test_review_flags_surface_melody_windows(self):
        import review_flags as rf
        plan = {"cues": [{"start_seconds": 1.0, "state_bits": "101", "state_scheme": "MVR"}],
                "melody_flags": {"confusion": [{"start_seconds": 63.0, "end_seconds": 78.0, "quadratures": [5], "reasons": ["grave"]}],
                                 "brief": [{"start_seconds": 32.0, "end_seconds": 64.0, "quadratures": [3, 4]}]}}
        flags = {f["code"]: f for f in rf.compute_flags(plan, None, in_rekordbox=True)}
        self.assertIn("1:03 (grave)", flags["MELODY_CONFUSION"]["reason_es"])
        self.assertIn("0:32–1:04", flags["MELODY_BRIEF"]["reason_es"])
        self.assertEqual(flags["MELODY_BRIEF"]["severity"], rf.REVIEW)


if __name__ == "__main__":
    unittest.main()
