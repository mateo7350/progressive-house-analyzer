"""F16 (2026-11-10): synthetic tracks (no real audio - grids/decisions built by hand) designed to hit hard
cases of the human-decision pipeline with a known-correct answer (an "oracle" user who knows the ground
truth because the track is synthetic) and cases designed to break it (an "adversarial" user: contradictory
answers, double-answered questions, overlapping conflicting voz windows). Covers two real gaps left by the
existing harm_library_batch_v1/unified_phase_v1 test suites:

1. human_voz_answers()/_mark_voz_consumption() had ZERO direct tests before this file (confirmed by a real
   search - everything else in this pipeline, compas/frase residues and reconcile_frase_with_bar, already
   had dedicated coverage in tests/test_harm_library_batch_v1.py).
2. Two adversarial inputs this file checks are already handled safely by EXISTING production code (not new
   fixes) - a double-answered question (_latest_closed() picks the most recent, deterministically) and
   contradictory overlapping voz answers (build_harm_plan_v1.human_vocal_for_window() only inherits when
   ALL touching answers agree) - these tests exist to guard that safe behavior going forward, not because
   a bug was found while writing them."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import harm_library_batch_v1 as hlb  # noqa: E402
    import human_decisions_v1 as hd  # noqa: E402
    import build_harm_plan_v1 as bhp  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv (not .venv-rekordbox-audit)")


GRID = [{"time_ms": i * 500, "beat_in_bar": i % 4 + 1} for i in range(400)]


def _plan(conflicts=()):
    """A minimal synthetic plan dict - just enough for _mark_voz_consumption()'s own read of
    plan["human_vocal_conflicts"]; everything else about a real plan is irrelevant to that function."""
    return {"human_vocal_conflicts": [{"start_seconds": a, "end_seconds": b} for a, b in conflicts]}


class OracleVozConsumptionTests(unittest.TestCase):
    """The oracle: windows and conflicts are built by hand, so the correct respetada/conflicto split is
    known in advance, independent of what the function under test actually does."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_two_non_overlapping_voz_answers_are_both_respetada_when_plan_has_no_conflicts(self):
        hd.record("1", "voz", grid_beat_index=0, seconds=10.0, plan_origin=0, question="hay voz?",
                 answer="si", end_seconds=15.0, directory=self.directory)
        hd.record("1", "voz", grid_beat_index=0, seconds=40.0, plan_origin=0, question="hay voz?",
                 answer="no", end_seconds=45.0, directory=self.directory)
        answers, closed = hlb.human_voz_answers("1", self.directory)
        self.assertEqual(len(answers), 2)
        self.assertEqual({a["vocal"] for a in answers}, {0, 1})
        report = hlb._mark_voz_consumption("1", closed, _plan(), self.directory)
        self.assertEqual(report, {"respetada": 2, "conflicto": 0})

    def test_voz_answer_overlapping_a_reported_conflict_is_marked_conflicto(self):
        entry = hd.record("1", "voz", grid_beat_index=0, seconds=10.0, plan_origin=0, question="hay voz?",
                          answer="si", end_seconds=15.0, directory=self.directory)
        _, closed = hlb.human_voz_answers("1", self.directory)
        report = hlb._mark_voz_consumption("1", closed, _plan(conflicts=[(12.0, 20.0)]), self.directory)
        self.assertEqual(report, {"respetada": 0, "conflicto": 1})
        stored = hd.load("1", self.directory)
        self.assertEqual(stored[0]["decision_id"], entry["decision_id"])
        self.assertEqual(stored[0]["consumed_status"], "conflicto")

    def test_voz_answer_not_overlapping_any_conflict_is_respetada_even_with_other_conflicts_present(self):
        hd.record("1", "voz", grid_beat_index=0, seconds=10.0, plan_origin=0, question="hay voz?",
                 answer="si", end_seconds=15.0, directory=self.directory)
        _, closed = hlb.human_voz_answers("1", self.directory)
        # a conflict far from the answered window must not contaminate an unrelated answer
        report = hlb._mark_voz_consumption("1", closed, _plan(conflicts=[(200.0, 210.0)]), self.directory)
        self.assertEqual(report, {"respetada": 1, "conflicto": 0})


class AdversarialDoubleAnsweredQuestionTests(unittest.TestCase):
    """The adversarial user answers the same compás question twice with contradictory residues - the
    system must pick exactly one (deterministically, the most recent) and never silently merge or crash."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_two_contradictory_compas_answers_the_latest_wins_deterministically(self):
        hd.record("1", "compas", grid_beat_index=10, seconds=5.0, plan_origin=10, question="q",
                 answer="si", directory=self.directory)
        second = hd.record("1", "compas", grid_beat_index=11, seconds=5.5, plan_origin=10, question="q",
                           answer="si", directory=self.directory)
        residues = hlb.human_residues("1", GRID, self.directory)
        self.assertEqual(residues["compas"]["residue"], 11)
        self.assertEqual(residues["compas"]["decision"]["decision_id"], second["decision_id"])

    def test_the_superseded_older_answer_stays_visibly_unconsumed_not_silently_dropped(self):
        first = hd.record("1", "compas", grid_beat_index=10, seconds=5.0, plan_origin=10, question="q",
                          answer="si", directory=self.directory)
        hd.record("1", "compas", grid_beat_index=11, seconds=5.5, plan_origin=10, question="q",
                 answer="si", directory=self.directory)
        residues = hlb.human_residues("1", GRID, self.directory)
        hlb._mark_bar_phrase_consumption("1", residues, self.directory)
        stored = {d["decision_id"]: d for d in hd.load("1", self.directory)}
        # only the one _latest_closed() actually picked gets marked - the older, contradicted answer is
        # left "unconsumed", which is exactly what should surface it to a human via unconsumed_decisions()
        self.assertEqual(stored[first["decision_id"]]["consumed_status"], "unconsumed")
        self.assertIn(first["decision_id"], [d["decision_id"] for d in hd.unconsumed_decisions("1", self.directory)])


class AdversarialContradictoryOverlappingVozTests(unittest.TestCase):
    """The adversarial user answers "hay voz" twice for the SAME, overlapping window with opposite
    verdicts. The real question: does anything downstream silently pick one side? It must not - a window
    only inherits a human verdict when every touching answer agrees."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_human_voz_answers_passes_both_contradictory_entries_through_unfiltered(self):
        hd.record("1", "voz", grid_beat_index=0, seconds=10.0, plan_origin=0, question="hay voz?",
                 answer="si", end_seconds=20.0, directory=self.directory)
        hd.record("1", "voz", grid_beat_index=0, seconds=10.0, plan_origin=0, question="hay voz?",
                 answer="no", end_seconds=20.0, directory=self.directory)
        answers, closed = hlb.human_voz_answers("1", self.directory)
        # this function itself does not dedupe or arbitrate - that is deliberately the next function's job
        self.assertEqual(len(answers), 2)
        self.assertEqual(len(closed), 2)

    def test_contradictory_overlapping_answers_are_never_inherited_by_a_window(self):
        hd.record("1", "voz", grid_beat_index=0, seconds=10.0, plan_origin=0, question="hay voz?",
                 answer="si", end_seconds=20.0, directory=self.directory)
        hd.record("1", "voz", grid_beat_index=0, seconds=10.0, plan_origin=0, question="hay voz?",
                 answer="no", end_seconds=20.0, directory=self.directory)
        answers, _ = hlb.human_voz_answers("1", self.directory)
        window = {"start_seconds": 10.0, "end_seconds": 20.0}
        inherited, touching = bhp.human_vocal_for_window(window, answers)
        self.assertIsNone(inherited)  # must fall through to automatic computation, never guess a side
        self.assertEqual(len(touching), 2)


class AdversarialOutOfRangeResidueTests(unittest.TestCase):
    """The adversarial user's answer points at a grid position beyond the track's own length (e.g. a
    decision recorded against a longer version of the grid, or simple corruption). human_residues() must
    still return a plain value for the resolver to reduce mod BAR/PHRASE - never crash on a value that
    looks "impossible" for this grid."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_grid_beat_index_far_beyond_grid_length_is_still_returned_not_rejected(self):
        short_grid = GRID[:50]
        hd.record("1", "compas", grid_beat_index=9999, seconds=5000.0, plan_origin=10, question="q",
                 answer="si", directory=self.directory)
        residues = hlb.human_residues("1", short_grid, self.directory)
        self.assertEqual(residues["compas"]["residue"], 9999)  # resolve()'s _nearest() reduces it mod BAR


if __name__ == "__main__":
    unittest.main()
