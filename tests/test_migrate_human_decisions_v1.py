"""migrate_human_decisions_v1.migrate_review_decisions() (F16, 2026-11-10, real bug fix): a legacy
global_shift (bars/beats) used to be migrated by looking up the OLD cue 0's nearest downbeat and recording
THAT directly as a "compas" decision - the shift itself (bars*BAR + beats) was never added, silently
dropped. Confirmed real: 3 already-migrated decisions (Julian Millán, Behind The Wheel, Chris Cargo) had to
be hand-corrected afterward by a separate one-time script (fix_frase_migration_v1.py) because this function
got them wrong. This file tests the FUNCTION directly, modeled on those exact 3 real cases, so any future
run of this migration (e.g. against a future production library, if this legacy shape ever reappears)
computes the corrected value immediately - no separate manual-correction script needed afterward."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import migrate_human_decisions_v1 as mig  # noqa: E402
    import human_decisions_v1 as hd  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv (not .venv-rekordbox-audit)")


BAR = 4


def _grid(n=400, bpm=120.0, start_ms=0.0):
    interval = 60000.0 / bpm
    return [{"beat_index": i, "beat_in_bar": i % BAR + 1, "time_ms": start_ms + i * interval}
            for i in range(n)]


class MigrateGlobalShiftTests(unittest.TestCase):
    """Same structural pattern as the 3 real cases fix_frase_migration_v1.py had to hand-correct
    (107218331 Julian Millán bars=2, 108424102 Behind The Wheel bars=3, 250178521 Chris Cargo bars=1) -
    old_cue0_ms landing exactly on a downbeat here, unlike the real cases' own raw grid numbering, only to
    keep the expected index arithmetic simple; the bug and its fix are in the +bars*BAR+beats step, not in
    nearest_downbeat_index()'s own snapping (already covered elsewhere)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)
        self.grid = _grid()

    def _migrate(self, old_index: int, bars: int, beats: int = 0, content_id: str = "1"):
        assert old_index % BAR == 0, "old_index must itself be a downbeat for this test's arithmetic"
        old_ms = self.grid[old_index]["time_ms"]
        decision_doc = {"global_shift": {"bars": bars, "beats": beats}}
        n = mig.migrate_review_decisions(content_id, self.grid, decision_doc, [old_ms], self.directory)
        return n

    def test_julian_millan_case_bars_2_migrates_directly_to_the_corrected_frase_value(self):
        n = self._migrate(old_index=36, bars=2)
        self.assertEqual(n, 1)
        [entry] = hd.load("1", self.directory)
        self.assertEqual(entry["kind"], "frase")
        self.assertEqual(entry["grid_beat_index"], 36 + 2 * BAR)  # 44
        self.assertAlmostEqual(entry["seconds"], self.grid[44]["time_ms"] / 1000.0)

    def test_behind_the_wheel_case_bars_3_migrates_directly_to_the_corrected_frase_value(self):
        n = self._migrate(old_index=44, bars=3, content_id="2")
        self.assertEqual(n, 1)
        [entry] = hd.load("2", self.directory)
        self.assertEqual(entry["kind"], "frase")
        self.assertEqual(entry["grid_beat_index"], 44 + 3 * BAR)  # 56

    def test_chris_cargo_case_bars_1_migrates_directly_to_the_corrected_frase_value(self):
        n = self._migrate(old_index=100, bars=1, content_id="3")
        self.assertEqual(n, 1)
        [entry] = hd.load("3", self.directory)
        self.assertEqual(entry["kind"], "frase")
        self.assertEqual(entry["grid_beat_index"], 100 + 1 * BAR)  # 104

    def test_a_sub_bar_beats_component_is_also_added_not_just_whole_bars(self):
        n = self._migrate(old_index=8, bars=1, beats=2, content_id="4")
        self.assertEqual(n, 1)
        [entry] = hd.load("4", self.directory)
        self.assertEqual(entry["grid_beat_index"], 8 + 1 * BAR + 2)  # 14

    def test_fixing_the_function_now_never_touches_an_already_migrated_real_decision(self):
        """This function only ever acts on the decision_doc/live_cue_ms it is explicitly given - it never
        reads or re-derives anything from human_decisions_v1's own already-migrated store. Confirms the fix
        cannot re-migrate or duplicate the 3 real decisions fix_frase_migration_v1.py already corrected."""
        hd.record("107218331", "frase", grid_beat_index=47, seconds=22.881, plan_origin=39,
                 question="ya corregido antes", answer="si", directory=self.directory)
        before = hd.load("107218331", self.directory)
        # calling migrate_review_decisions again for a DIFFERENT track must never write into "107218331"
        self._migrate(old_index=36, bars=2, content_id="999")
        after = hd.load("107218331", self.directory)
        self.assertEqual(before, after)

    def test_shift_that_would_land_outside_the_grid_falls_back_to_the_unshifted_position_not_a_crash(self):
        n = self._migrate(old_index=396, bars=50)  # far beyond len(self.grid) == 400
        self.assertEqual(n, 1)
        [entry] = hd.load("1", self.directory)
        self.assertEqual(entry["grid_beat_index"], 396)  # base_idx, unshifted - never an IndexError

    def test_no_global_shift_at_all_migrates_nothing(self):
        n = mig.migrate_review_decisions("1", self.grid, {}, [0.0], self.directory)
        self.assertEqual(n, 0)
        self.assertEqual(hd.load("1", self.directory), [])


class MigratePhaseOffsetBeatsTests(unittest.TestCase):
    """Same bug pattern as MigrateGlobalShiftTests above, fixed the same way (2026-11-10): the legacy
    phase_offset_beats value was never added to the base downbeat lookup either. No real decision ever had
    a nonzero phase_offset_beats (confirmed against data/review_decisions/*.json), so this never produced a
    wrong migrated entry in practice - but the function itself had the same latent bug."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)
        self.grid = _grid()

    def _migrate(self, old_index: int, offset: int, content_id: str = "1"):
        assert old_index % BAR == 0, "old_index must itself be a downbeat for this test's arithmetic"
        old_ms = self.grid[old_index]["time_ms"]
        decision_doc = {"phase_offset_beats": offset}
        return mig.migrate_review_decisions(content_id, self.grid, decision_doc, [old_ms], self.directory)

    def test_offset_is_added_to_the_base_downbeat_not_dropped(self):
        n = self._migrate(old_index=20, offset=6)
        self.assertEqual(n, 1)
        [entry] = hd.load("1", self.directory)
        self.assertEqual(entry["kind"], "frase")
        self.assertEqual(entry["grid_beat_index"], 20 + 6)  # 26
        self.assertAlmostEqual(entry["seconds"], self.grid[26]["time_ms"] / 1000.0)

    def test_offset_that_would_land_outside_the_grid_falls_back_to_the_unshifted_position_not_a_crash(self):
        n = self._migrate(old_index=396, offset=500)
        self.assertEqual(n, 1)
        [entry] = hd.load("1", self.directory)
        self.assertEqual(entry["grid_beat_index"], 396)

    def test_zero_or_missing_phase_offset_beats_migrates_nothing(self):
        n = mig.migrate_review_decisions("1", self.grid, {"phase_offset_beats": 0}, [0.0], self.directory)
        self.assertEqual(n, 0)
        n = mig.migrate_review_decisions("1", self.grid, {}, [0.0], self.directory)
        self.assertEqual(n, 0)
        self.assertEqual(hd.load("1", self.directory), [])


if __name__ == "__main__":
    unittest.main()
