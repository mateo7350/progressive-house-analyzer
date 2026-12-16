"""Melody V1 (2026-10-01): the M/V/R colour table, Evidencia-breve protection in the Memory Cue
compression, and the fallback that keeps every track WITHOUT melody evidence exactly on H/V/R. Synthetic data only."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts" / "product", ROOT / "scripts" / "rekordbox_writers"):
    sys.path.insert(0, str(p))

from src.memory_cue_projection import project_state_runs  # noqa: E402
from src.rekordbox_memorycue_colors import (MELODY_STATE_COLOR_BY_BITS, MEMORY_CUE_COLOR_BY_LABEL,  # noqa: E402
                                            PRODUCT_STATE_COLOR_BY_BITS, state_color)

LABEL = {v: k for k, v in MEMORY_CUE_COLOR_BY_LABEL.items()}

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

    def test_fingerprint_unchanged_for_hvr_and_scheme_aware_for_mvr(self):
        import review_decisions as rd
        hvr = {"cues": [{"start_seconds": 1.0, "state_bits": "011"}]}
        mvr = {"cues": [{"start_seconds": 1.0, "state_bits": "011", "state_scheme": "MVR"}]}
        self.assertNotEqual(rd.fingerprint(hvr, None), rd.fingerprint(mvr, None))
        import hashlib
        import json
        legacy = hashlib.sha256(json.dumps({"cues": [[1.0, "011"]], "grid": []}, separators=(",", ":")).encode()).hexdigest()
        self.assertEqual(rd.fingerprint(hvr, None), legacy)


if __name__ == "__main__":
    unittest.main()
