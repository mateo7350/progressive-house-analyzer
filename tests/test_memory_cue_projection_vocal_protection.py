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
        # quadrature 1 (the first section's own "000") now emits a cue too (user decision 2026-10-05)
        self.assert_cues([("000", 1), ("010", 2), ("000", 1)], [1, 2, 4])

    def test_one_quadrature_vocal_excursion_keeps_both_boundaries(self):
        self.assert_cues([("000", 1), ("010", 1), ("000", 1)], [1, 2, 3])

    def test_vocal_exit_and_reentry_are_preserved(self):
        self.assert_cues([("010", 2), ("000", 2), ("010", 1)], [1, 3, 5])

    def test_stable_none_has_no_extra_cues(self):
        # a track that never changes state still gets its one cue - the first (and only) section's own
        self.assert_cues([("000", 3)], [1])

    def test_a_later_000_still_behaves_like_before(self):
        self.assert_cues([("000", 2), ("100", 1)], [1, 3])

    def test_vocal_excursions_cannot_be_removed_under_cue_pressure(self):
        # 12 alternating runs: the first run's own cue + 11 transition cues.
        # Every candidate temporary excursion changes V on both sides and must remain.
        sequence = [("000" if index % 2 == 0 else "010", 1) for index in range(12)]
        removed, cues = project_state_runs(runs(sequence))
        self.assertEqual(removed, [])
        self.assertEqual(len(cues), 12)


class FirstSectionCueTest(unittest.TestCase):
    """"Cue del inicio" (2026-10-05): the first run's own cue - real colour/comment, never special-cased by state,
    never removable by compression, marked for callers that must exclude it from the decision fingerprint."""

    def test_the_first_cue_is_marked_is_first_section_and_only_it(self):
        _, cues = project_state_runs(runs([("000", 1), ("010", 1), ("100", 1)]))
        self.assertEqual([c.get("is_first_section") for c in cues], [True, None, None])

    def test_the_first_cue_keeps_its_own_colour_like_any_other_state(self):
        # no special "anchor" colour - whatever the first section's real state is
        _, cues = project_state_runs(runs([("101", 2), ("000", 1)]))
        self.assertEqual(cues[0]["state_bits"], "101")
        self.assertEqual(cues[0]["color"], "STATE")  # the test helper's stand-in for a real non-green colour

    def test_the_first_cue_is_never_the_excursion_removed_under_cue_pressure(self):
        # 13 runs (> 10): the one-quadrature-excursion search must never pick index 0 as the excursion, even when
        # it would otherwise match the A->B->A pattern against its own neighbours.
        sequence = [("000", 1), ("100", 1)] + [("000" if i % 2 else "100", 1) for i in range(11)]
        removed, cues = project_state_runs(runs(sequence), protect_vocal_transitions=False)
        self.assertNotIn(1, [r["quadrature"] for r in removed])  # quadrature 1 (the first run) never omitted
        self.assertTrue(cues[0]["is_first_section"])
        self.assertEqual(cues[0]["quadrature"], 1)
        self.assertLessEqual(len(cues), 10)

    def test_a_merge_into_the_first_run_keeps_its_own_start_and_state_only_the_end_extends(self):
        # run 2 ("100", 1 quadrature, V bit unchanged on both sides) is the only removable excursion: flanked by
        # "000" on both sides, everything else is 2 quadratures long (never eligible) - exactly one merge happens,
        # absorbing run 2 into run 1 ("before"). 11 runs (> 10) so compression actually triggers.
        states = [("000", 2), ("100", 1), ("000", 2)] + [(f"{i % 2}{1 - i % 2}0", 2) for i in range(8)]
        removed, cues = project_state_runs(runs(states))
        self.assertEqual([r["quadrature"] for r in removed], [3])  # the lone "100" excursion, not the first run
        self.assertTrue(cues[0]["is_first_section"])
        self.assertEqual(cues[0]["start_seconds"], 1.0)  # unchanged: run 1's own original start
        self.assertEqual(cues[0]["state_bits"], "000")  # unchanged: run 1's own original state
        self.assertEqual(len(cues), 9)  # 11 runs; one merge replaces 3 runs with 1 (net -2) = 9, below the ceiling

    def test_fewer_than_eleven_runs_never_compress_so_the_first_cue_is_exactly_the_first_run(self):
        for n in range(1, 11):
            sequence = [(f"{i % 2}{(i // 2) % 2}{i % 3 == 0:d}", 1) for i in range(n)]
            removed, cues = project_state_runs(runs(sequence))
            self.assertEqual(removed, [])
            self.assertEqual(len(cues), n)
            self.assertEqual(cues[0]["quadrature"], 1)
            self.assertTrue(cues[0]["is_first_section"])


if __name__ == "__main__":
    unittest.main()
