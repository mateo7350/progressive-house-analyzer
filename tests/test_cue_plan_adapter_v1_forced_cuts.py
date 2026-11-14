"""cue_plan_adapter_v1's own forced_cuts plumbing (2026-11-11, Secciones de energía Fase 1): real quadrature
NUMBERS (never a list index) threaded into _group_runs()'s "protected" marking and, on the compression
path, translated into cue_plan_v1's own 0-based row-index space. Kept separate from
test_cue_plan_adapter_v1.py (that file documents the pre-existing, unmodified behavior)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from cue_plan_adapter_v1 import _group_runs, _state_bits_of, compress_harm_quadratures  # noqa: E402
from cue_budget_v1 import VOICE  # noqa: E402


def make_rows(labels, sec_per_q=16.0):
    rows = []
    for i, lab in enumerate(labels):
        rows.append({"quadrature": i + 1, "start_seconds": i * sec_per_q, "end_seconds": (i + 1) * sec_per_q,
                     "state_bits": _state_bits_of(lab)})
    return rows


class GroupRunsForcedCutsTests(unittest.TestCase):
    def test_a_forced_cut_splits_a_run_of_identical_color(self):
        rows = make_rows([0, 0, 0, 0])
        runs = _group_runs(rows, forced_cuts={3})
        self.assertEqual([r["start_quadrature"] for r in runs], [1, 3])
        self.assertEqual([r["end_quadrature"] for r in runs], [2, 4])

    def test_the_run_starting_at_a_forced_cut_is_marked_protected(self):
        rows = make_rows([0, 0, 0, 0])
        runs = _group_runs(rows, forced_cuts={3})
        self.assertFalse(runs[0]["protected"])
        self.assertTrue(runs[1]["protected"])

    def test_no_forced_cuts_behaves_exactly_as_before(self):
        rows = make_rows([0, 0, 1, 1])
        runs = _group_runs(rows)
        self.assertEqual([r["start_quadrature"] for r in runs], [1, 3])


class CompressHarmQuadraturesForcedCutsTests(unittest.TestCase):
    def test_under_cap_plain_path_includes_the_forced_split(self):
        rows = make_rows([0] * 6)
        result = compress_harm_quadratures(rows, cap=10, forced_cuts=(3,))
        self.assertEqual(result["status"], "bajo_limite")
        self.assertEqual([c["quadrature"] for c in result["cues"]], [1, 3])

    def test_forced_cut_never_removed_by_excursion_compression(self):
        # 11 single-quadrature runs over the cap of 10 - project_state_runs() would normally be free to
        # delete a 1-quadrature A->B->A excursion; a forced-cut run must be immune to that.
        labels = [0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0]
        rows = make_rows(labels)
        result = compress_harm_quadratures(rows, cap=10, forced_cuts=(6,))
        kept_quadratures = {c["quadrature"] for c in result["cues"]}
        self.assertIn(6, kept_quadratures)

    def test_over_cap_dp_path_never_merges_across_a_forced_cut(self):
        rows = make_rows([0] * 20)
        result = compress_harm_quadratures(rows, cap=5, forced_cuts=(4, 8, 12, 16))
        self.assertIn(result["status"], ("bajo_limite", "comprimido"))
        self.assertEqual(sorted(c["quadrature"] for c in result["cues"]), [1, 4, 8, 12, 16])

    def test_too_many_forced_cuts_for_the_cap_is_irresoluble_never_raises(self):
        rows = make_rows([0] * 12)
        result = compress_harm_quadratures(rows, cap=3, forced_cuts=(2, 4, 6, 8, 10))
        self.assertEqual(result["status"], "irresoluble")
        self.assertIsNotNone(result["plan"])

    def test_forced_cuts_never_hide_a_voice_quadrature(self):                                       # C1
        labels = [0] + [VOICE, 0] * 6 + [VOICE] + [0]
        rows = make_rows(labels)
        result = compress_harm_quadratures(rows, cap=10, forced_cuts=(1,))
        self.assertEqual(result["status"], "comprimido")
        by_start = sorted(result["cues"], key=lambda c: c["quadrature"])
        last_q = rows[-1]["quadrature"]
        for i, c in enumerate(by_start):
            end_q = (by_start[i + 1]["quadrature"] - 1) if i + 1 < len(by_start) else last_q
            covered_voice = any(r["state_bits"] == "010" for r in rows
                                if c["quadrature"] <= r["quadrature"] <= end_q)
            if covered_voice:
                self.assertEqual(c["state_bits"], "010")


if __name__ == "__main__":
    unittest.main()
