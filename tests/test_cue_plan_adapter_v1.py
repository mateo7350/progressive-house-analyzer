"""Tests for cue_plan_adapter_v1.py - the real wiring between HARM per-quadrature state and cue_plan_v1's
compression. Does not re-test cue_plan_v1's own DP/cost guarantees (covered by test_cue_plan_v1.py) - only the
adapter's own responsibilities: state_bits<->label translation, falling through to project_state_runs() when
already under cap, calling cue_plan_v1 only when over cap, and reshaping its sections back into real cue dicts."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from cue_plan_adapter_v1 import ARC_DIGIT_BY_INDEX, _label_of, _state_bits_of, compress_harm_quadratures  # noqa: E402
from cue_budget_v1 import NEUTRAL, VOICE  # noqa: E402
from src.memory_cue_projection import project_state_runs  # noqa: E402


def make_rows(labels, sec_per_q=16.0):
    """labels: list of cue_plan labels (int 0-5, NEUTRAL, or VOICE), one per quadrature."""
    rows = []
    for i, lab in enumerate(labels):
        rows.append({"quadrature": i + 1, "start_seconds": i * sec_per_q, "end_seconds": (i + 1) * sec_per_q,
                     "state_bits": _state_bits_of(lab)})
    return rows


class LabelRoundTripTests(unittest.TestCase):
    def test_every_real_arc_digit_round_trips(self):
        for digit in "123456":
            label = _label_of(f"{digit}00")
            self.assertIsInstance(label, int)
            self.assertEqual(_state_bits_of(label), f"{digit}00")

    def test_voice_bit_always_forces_010_regardless_of_arc_digit_underneath(self):
        for digit in "0123456":
            self.assertEqual(_label_of(f"{digit}10"), VOICE)
        self.assertEqual(_state_bits_of(VOICE), "010")

    def test_neutral_digit_is_neutral_label(self):
        self.assertEqual(_label_of("000"), NEUTRAL)
        self.assertEqual(_state_bits_of(NEUTRAL), "000")


class UnderCapTests(unittest.TestCase):
    def test_under_cap_returns_project_state_runs_unchanged(self):
        # 6 one-quadrature runs, well under the default cap of 10.
        labels = [0, 1, 2, 3, 4, 5]
        rows = make_rows(labels)
        result = compress_harm_quadratures(rows, cap=10)
        self.assertEqual(result["status"], "bajo_limite")
        self.assertIsNone(result["plan"])

        from cue_plan_adapter_v1 import _group_runs
        expected_removed, expected_cues = project_state_runs(_group_runs(rows), protect_vocal_transitions=True)
        self.assertEqual(result["cues"], expected_cues)
        self.assertEqual(result["removed"], expected_removed)


class OverCapResolvableTests(unittest.TestCase):
    def test_over_cap_compresses_to_at_most_cap_cues(self):
        # Same shape as test_cue_plan_v1's own "alternating_voice_resolved_by_short_bridges": 13 natural
        # sections (over the default cap of 10), resolvable via short voice bridges.
        labels = [0] + [VOICE, 0] * 6 + [VOICE] + [0]
        rows = make_rows(labels)
        result = compress_harm_quadratures(rows, cap=10)
        self.assertEqual(result["status"], "comprimido")
        self.assertLessEqual(len(result["cues"]), 10)
        self.assertIsNotNone(result["plan"])

    def test_compressed_cues_carry_real_quadrature_and_start_seconds(self):
        labels = [0] + [VOICE, 0] * 6 + [VOICE] + [0]
        rows = make_rows(labels)
        result = compress_harm_quadratures(rows, cap=10)
        by_quadrature = {r["quadrature"]: r for r in rows}
        for cue in result["cues"]:
            row = by_quadrature[cue["quadrature"]]
            self.assertEqual(cue["start_seconds"], row["start_seconds"])

    def test_first_cue_is_marked_is_first_section_and_only_it(self):
        labels = [0] + [VOICE, 0] * 6 + [VOICE] + [0]
        rows = make_rows(labels)
        result = compress_harm_quadratures(rows, cap=10)
        flagged = [c for c in result["cues"] if c.get("is_first_section")]
        self.assertEqual(len(flagged), 1)
        self.assertEqual(flagged[0]["quadrature"], result["cues"][0]["quadrature"])

    def test_compressed_cue_colors_match_the_canonical_harm_table(self):
        from src.rekordbox_memorycue_colors import HARMONIC_COMPAT_STATE_COLOR_BY_BITS, MEMORY_CUE_COLOR_BY_LABEL
        label_by_int = {v: k for k, v in MEMORY_CUE_COLOR_BY_LABEL.items()}
        labels = [0] + [VOICE, 0] * 6 + [VOICE] + [0]
        rows = make_rows(labels)
        result = compress_harm_quadratures(rows, cap=10)
        for cue in result["cues"]:
            expected = label_by_int[HARMONIC_COMPAT_STATE_COLOR_BY_BITS[cue["state_bits"]]]
            self.assertEqual(cue["color"], expected)


class OverCapIrresolvableTests(unittest.TestCase):
    def test_irresolvable_case_never_raises_and_keeps_old_cues_available_for_review(self):
        # Same shape as test_cue_plan_v1's "long_gaps_are_irresolvable": voices separated by gaps too long to
        # bridge - genuinely needs more than 10 cues.
        labels = [0]
        for _ in range(6):
            labels += [VOICE, VOICE] + [0] * 4
        rows = make_rows(labels)
        result = compress_harm_quadratures(rows, cap=10)
        self.assertEqual(result["status"], "irresoluble")
        self.assertIsNone(result["cues"])
        self.assertIsNotNone(result["plan"])
        self.assertGreater(result["plan"]["min_cues"], 10)
        self.assertTrue(result["plan"]["sugerencias"])


if __name__ == "__main__":
    unittest.main()
