import unittest

from src.memory_cue_projection import project_state_runs


def runs(states):
    values = []
    quadrature = 1
    for state, count in states:
        values.append({
            "run": len(values) + 1, "start_quadrature": quadrature,
            "end_quadrature": quadrature + count - 1, "start_seconds": float(quadrature),
            "end_seconds": float(quadrature + count), "state_bits": state,
            "color": "GREEN" if state == "000" else "STATE", "quadrature_count": count,
        })
        quadrature += count
    return values


class VocalTransitionProjectionTest(unittest.TestCase):
    def assert_cues(self, states, expected_quadratures):
        removed, cues = project_state_runs(runs(states))
        self.assertEqual(removed, [])
        self.assertEqual([cue["quadrature"] for cue in cues], expected_quadratures)

    def test_vocal_entry_then_exit_to_green(self):
        self.assert_cues([("000", 1), ("010", 2), ("000", 1)], [2, 4])

    def test_one_quadrature_vocal_excursion_keeps_both_boundaries(self):
        self.assert_cues([("000", 1), ("010", 1), ("000", 1)], [2, 3])

    def test_vocal_exit_and_reentry_are_preserved(self):
        self.assert_cues([("010", 2), ("000", 2), ("010", 1)], [3, 5])

    def test_stable_none_has_no_extra_cues(self):
        self.assert_cues([("000", 3)], [])

    def test_initial_green_is_implicit_but_later_exit_from_green_is_marked(self):
        self.assert_cues([("000", 2), ("100", 1)], [3])

    def test_vocal_excursions_cannot_be_removed_under_cue_pressure(self):
        # 12 alternating runs create 11 transition cues. Every candidate
        # temporary excursion changes V on both sides and must remain.
        sequence = [("000" if index % 2 == 0 else "010", 1) for index in range(12)]
        removed, cues = project_state_runs(runs(sequence))
        self.assertEqual(removed, [])
        self.assertEqual(len(cues), 11)


if __name__ == "__main__":
    unittest.main()
