"""2026-12-12: "Quitar" a cue. The delete is a decision about a POSITION (human_decisions_v1, tipo "borrado"), applied by
the one batch path to whatever plan is rebuilt - never a number in a list. Pure: no audio, no Rekordbox, temp stores."""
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
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

import decision_visibility_v1 as dvz  # noqa: E402
import human_decisions_v1 as hd  # noqa: E402
import review_questions_v1 as rqv  # noqa: E402
import track_fingerprint_v1 as tf  # noqa: E402
from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv (needs librosa)")


def plan(*cues):
    """(seconds, state_bits) pairs; the first one is the track's first cue."""
    return {"projected_cues": [{"start_seconds": s, "state_bits": b, **({"is_first_section": True} if i == 0 else {})}
                               for i, (s, b) in enumerate(cues)]}


class CueDeleteTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def quit_cue(self, seconds=100.0, bits="100"):
        return hd.record_cue_delete("1", seconds, 200, bits, "fp", directory=self.dir)

    def apply(self, p):
        result = hlb._cue_consumption("1", p, hd_directory=self.dir)
        return [c["start_seconds"] for c in p["projected_cues"]], result

    def test_delete_then_recalculate_has_no_cue_and_stays_that_way(self):
        self.quit_cue()
        for _ in range(3):
            times, result = self.apply(plan((0.0, "000"), (100.0, "100"), (200.0, "200")))
            self.assertEqual(times, [0.0, 200.0])
            self.assertEqual(result["conflicts"], [])
        self.assertEqual(hd.unconsumed_decisions("1", self.dir), [])

    def test_a_changed_grid_finds_the_cue_by_its_seconds(self):
        self.quit_cue(100.0)
        times, _ = self.apply(plan((0.0, "000"), (101.9, "100"), (132.0, "200")))  # everything moved a bar
        self.assertEqual(times, [0.0, 132.0])

    def test_no_cue_there_any_more_means_the_delete_is_already_done(self):
        self.quit_cue(100.0)
        times, result = self.apply(plan((0.0, "000"), (130.0, "100")))
        self.assertEqual(times, [0.0, 130.0])
        self.assertEqual(result["conflicts"], [])
        self.assertIsNone(result["kept"][0]["removed_cue_time"])

    def test_another_colour_there_is_still_removed_and_asked(self):
        self.quit_cue(100.0, "100")
        times, result = self.apply(plan((0.0, "000"), (100.0, "300")))
        self.assertEqual(times, [0.0])
        [c] = result["conflicts"]
        self.assertEqual((c["kind"], c["today_state_bits"], c["old_system"]), ("delete_overridden", "300", False))
        self.assertIn("El plan de hoy pone ahí un cue amarillo", rqv.cue_conflict_text(c))

    def test_a_delete_still_to_be_confirmed_is_asked_with_its_date_and_honoured_meanwhile(self):
        hd.record("1", "cue", grid_beat_index=200, seconds=100.0, plan_origin=0, question="q", answer="si",
                  tipo=hd.CUE_DELETE_TIPO, directory=self.dir,
                  extra={"state_bits": None, "needs_confirmation": True, "deleted_on": "2026-09-29T21:00:00"})
        times, result = self.apply(plan((0.0, "000"), (100.0, "100")))
        self.assertEqual(times, [0.0])
        text = rqv.cue_conflict_text(result["conflicts"][0])
        self.assertIn("el 29/9 (sobre el sistema de colores anterior)", text)
        self.assertIn("se respeta tu borrado", text)

    def test_mantener_stops_asking_and_aceptar_brings_the_cue_back(self):
        for answer, expected in (("mantener_borrado", [0.0]), ("aceptar_nuevo", [0.0, 100.0])):
            with self.subTest(answer):
                for f in self.dir.glob("*.json"):
                    f.unlink()
                self.quit_cue(100.0, "100")
                hd.record("1", "cue", grid_beat_index=0, seconds=100.0, plan_origin=0, question="q", answer=answer,
                          tipo=hd.CUE_CONFLICT_TIPO, directory=self.dir)
                times, result = self.apply(plan((0.0, "000"), (100.0, "300")))
                self.assertEqual((times, result["conflicts"]), (expected, []))
                self.assertEqual(hd.unconsumed_decisions("1", self.dir), [])

    def test_deleting_again_after_accepting_the_new_cue_applies_again(self):
        hd.record("1", "cue", grid_beat_index=0, seconds=100.0, plan_origin=0, question="q", answer="aceptar_nuevo",
                  tipo=hd.CUE_CONFLICT_TIPO, directory=self.dir)
        self.quit_cue(100.0)
        self.assertEqual(self.apply(plan((0.0, "000"), (100.0, "100")))[0], [0.0])

    def test_the_first_cue_is_never_removed_and_that_is_said(self):
        self.quit_cue(0.0, "000")
        times, result = self.apply(plan((0.0, "000"), (100.0, "100")))
        self.assertEqual(times, [0.0, 100.0])
        self.assertEqual([r["kind"] for r in result["replaced"]], ["delete_first_cue"])

    def test_giving_it_back_restores_the_cue_and_marks_the_plan_stale(self):
        before = tf.decisions_fingerprint("1", self.dir)
        entry = self.quit_cue()
        deleted = tf.decisions_fingerprint("1", self.dir)
        self.assertNotEqual(deleted, before)
        hd.revoke("1", entry["decision_id"], "Devolviste el cue en Review", directory=self.dir)
        self.assertEqual(tf.decisions_fingerprint("1", self.dir), before)
        self.assertEqual(self.apply(plan((0.0, "000"), (100.0, "100")))[0], [0.0, 100.0])
        self.assertEqual(hd.load("1", self.dir, include_revoked=True)[0]["revoked_reason"], "Devolviste el cue en Review")

    def test_positions_from_the_2_11_migration_are_never_applied_and_are_not_mute(self):
        old = hd.record("1", "cue", grid_beat_index=200, seconds=100.0, plan_origin=0, question="q", answer="si",
                        tipo="eliminado_legacy_unverified", source="review_decisions_migration_v1", directory=self.dir)
        times, result = self.apply(plan((0.0, "000"), (100.0, "100")))
        self.assertEqual((times, result["kept"], result["conflicts"]), ([0.0, 100.0], [], []))
        self.assertIsNotNone(dvz.destination_of(old, {"plan": {}}))


if __name__ == "__main__":
    unittest.main()
