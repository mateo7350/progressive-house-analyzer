"""human_decisions_v1 (2026-10-30): one store, absolute positions, atomic writes with backup, and the
round-trip test the user explicitly asked for - this would have caught the 101-deleted-vocal_answers
problem immediately, since it directly proves a saved answer changes what build_harm_plan() computes."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import human_decisions_v1 as hd  # noqa: E402
    import build_harm_plan_v1 as bhp  # noqa: E402
    import unified_phase_v1 as up  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv (not .venv-rekordbox-audit)")


class RecordAndLoadTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_record_stores_absolute_grid_index_and_seconds_never_a_relative_offset(self):
        entry = hd.record("999", "voz", grid_beat_index=320, seconds=160.0, plan_origin=8,
                          question="¿hay voz en 2:40-2:56?", answer="si", end_seconds=176.0,
                          directory=self.directory)
        self.assertEqual(entry["grid_beat_index"], 320)
        self.assertEqual(entry["seconds"], 160.0)
        self.assertEqual(entry["asked_against_origin"], 8)
        self.assertTrue(entry["closes"])
        loaded = hd.load("999", self.directory)
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0]["answer"], "si")

    def test_no_se_puede_closes_the_question(self):
        entry = hd.record("999", "compas", 0, 0.0, 0, "¿cuál es el compás 1?", "no_se_puede",
                          conservative_default="autocorregido", directory=self.directory)
        self.assertTrue(entry["closes"])
        self.assertEqual(hd.pending("999", self.directory), [])

    def test_no_se_por_ahora_stays_pending(self):
        hd.record("999", "frase", 0, 0.0, 0, "¿la frase arranca aquí?", "no_se_por_ahora",
                  directory=self.directory)
        pending = hd.pending("999", self.directory)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["answer"], "no_se_por_ahora")

    def test_second_write_backs_up_the_previous_file_before_replacing_it(self):
        hd.record("999", "voz", 0, 0.0, 0, "q1", "si", end_seconds=16.0, directory=self.directory)
        hd.record("999", "voz", 32, 16.0, 0, "q2", "no", end_seconds=32.0, directory=self.directory)
        backups = list(self.directory.glob("999.*.bak.json"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(len(hd.load("999", self.directory)), 2)

    def test_write_is_atomic_no_tmp_file_left_behind(self):
        hd.record("999", "voz", 0, 0.0, 0, "q1", "si", end_seconds=16.0, directory=self.directory)
        self.assertEqual(list(self.directory.glob("*.tmp")), [])

    def test_unknown_kind_is_rejected(self):
        with self.assertRaises(ValueError):
            hd.record("999", "not_a_real_kind", 0, 0.0, 0, "q", "si", directory=self.directory)

    def test_unknown_answer_is_rejected(self):
        with self.assertRaises(ValueError):
            hd.record("999", "voz", 0, 0.0, 0, "q", "tal_vez", directory=self.directory)


class SectionDecisionTests(unittest.TestCase):
    """2026-11-11 (Secciones de energía, Fase 1): the 4 SECCION_TIPOS transitions - "marcado"/"no_existe"
    both close the question, section_decisions() returns the latest closed one per tipo."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_marcado_closes_and_stores_the_real_position(self):
        entry = hd.record("1", "seccion", grid_beat_index=320, seconds=160.0, plan_origin=0,
                          tipo="buildup_main", question="q", answer="marcado", directory=self.directory)
        self.assertTrue(entry["closes"])
        self.assertEqual(entry["seconds"], 160.0)

    def test_no_existe_closes_too(self):
        entry = hd.record("1", "seccion", grid_beat_index=0, seconds=0.0, plan_origin=0,
                          tipo="buildup_main", question="q", answer="no_existe", directory=self.directory)
        self.assertTrue(entry["closes"])

    def test_unknown_seccion_answer_rejected(self):
        with self.assertRaises(ValueError):
            hd.record("1", "seccion", 0, 0.0, 0, "q", "tal_vez", tipo="buildup_main", directory=self.directory)

    def test_section_decisions_returns_latest_per_tipo_and_none_for_unanswered(self):
        hd.record("1", "seccion", 0, 10.0, 0, "q", "marcado", tipo="intro_buildup", directory=self.directory)
        hd.record("1", "seccion", 0, 11.0, 0, "q", "marcado", tipo="intro_buildup", directory=self.directory)
        out = hd.section_decisions("1", self.directory)
        self.assertEqual(set(out.keys()), set(hd.SECCION_TIPOS))
        self.assertEqual(out["intro_buildup"]["seconds"], 11.0)  # the LATEST of the two
        self.assertIsNone(out["buildup_main"])

    def test_no_se_por_ahora_stays_pending_for_a_section_tipo(self):
        hd.record("1", "seccion", 0, 0.0, 0, "q", "no_se_por_ahora", tipo="main_builddown", directory=self.directory)
        self.assertIsNone(hd.section_decisions("1", self.directory)["main_builddown"])
        self.assertEqual(len(hd.pending("1", self.directory)), 1)


class GridFingerprintTests(unittest.TestCase):
    def test_same_grid_gives_the_same_fingerprint_regardless_of_order(self):
        grid = [{"time_ms": i * 500, "beat_in_bar": i % 4 + 1} for i in range(20)]
        shuffled = list(reversed(grid))
        self.assertEqual(hd.grid_fingerprint(grid), hd.grid_fingerprint(shuffled))

    def test_a_different_grid_gives_a_different_fingerprint(self):
        grid_a = [{"time_ms": i * 500, "beat_in_bar": i % 4 + 1} for i in range(20)]
        grid_b = [{"time_ms": i * 480, "beat_in_bar": i % 4 + 1} for i in range(20)]
        self.assertNotEqual(hd.grid_fingerprint(grid_a), hd.grid_fingerprint(grid_b))


class ConsumptionTrackingTests(unittest.TestCase):
    """A2 (2026-11-02): a decision nobody marks as used is a SYSTEM ERROR, never a review flag - this is
    the automated alarm for exactly the failure mode that let the 101 vocal_answers files go unused for
    rounds without anyone noticing."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_new_decision_starts_unconsumed(self):
        entry = hd.record("1", "voz", 0, 0.0, 0, "q", "si", end_seconds=16.0, directory=self.directory)
        self.assertEqual(entry["consumed_status"], "unconsumed")

    def test_mark_consumption_respetada(self):
        entry = hd.record("1", "compas", 0, 0.0, 0, "q", "si", directory=self.directory)
        updated = hd.mark_consumption("1", entry["decision_id"], "respetada", directory=self.directory)
        self.assertEqual(updated["consumed_status"], "respetada")
        self.assertEqual(hd.load("1", self.directory)[0]["consumed_status"], "respetada")

    def test_mark_consumption_conflicto(self):
        entry = hd.record("1", "compas", 0, 0.0, 0, "q", "si", directory=self.directory)
        hd.mark_consumption("1", entry["decision_id"], "conflicto", directory=self.directory)
        self.assertEqual(hd.load("1", self.directory)[0]["consumed_status"], "conflicto")

    def test_unknown_consumption_status_rejected(self):
        entry = hd.record("1", "compas", 0, 0.0, 0, "q", "si", directory=self.directory)
        with self.assertRaises(ValueError):
            hd.mark_consumption("1", entry["decision_id"], "tal_vez", directory=self.directory)

    def test_unknown_decision_id_rejected(self):
        hd.record("1", "compas", 0, 0.0, 0, "q", "si", directory=self.directory)
        with self.assertRaises(KeyError):
            hd.mark_consumption("1", "not-a-real-id", "respetada", directory=self.directory)

    def test_closed_unconsumed_decision_is_flagged_as_a_system_error(self):
        hd.record("1", "compas", 0, 0.0, 0, "q", "si", directory=self.directory)
        flagged = hd.unconsumed_decisions("1", directory=self.directory, min_age_seconds=0.0)
        self.assertEqual(len(flagged), 1)

    def test_pending_no_se_por_ahora_is_never_flagged_as_unconsumed(self):
        hd.record("1", "compas", 0, 0.0, 0, "q", "no_se_por_ahora", directory=self.directory)
        self.assertEqual(hd.unconsumed_decisions("1", directory=self.directory), [])

    def test_once_consumed_it_no_longer_shows_up_as_unconsumed(self):
        entry = hd.record("1", "compas", 0, 0.0, 0, "q", "si", directory=self.directory)
        hd.mark_consumption("1", entry["decision_id"], "respetada", directory=self.directory)
        self.assertEqual(hd.unconsumed_decisions("1", directory=self.directory), [])


class VoiceUnionInheritanceTests(unittest.TestCase):
    """Mirrors build_harm_plan_v1's own union-of-consecutive-answers rule (point 2, this round) over the
    new store's format - a window inherits only when the FULL span is covered by consistent decisions."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_union_of_two_consecutive_si_decisions_inherits(self):
        hd.record("999", "voz", 0, 90.0, 0, "q1", "si", end_seconds=108.0, directory=self.directory)
        hd.record("999", "voz", 0, 108.0, 0, "q2", "si", end_seconds=124.0, directory=self.directory)
        window = {"start_seconds": 100.0, "end_seconds": 116.0}
        self.assertEqual(hd.resolved_voice_for_window("999", window, self.directory), 1)

    def test_partial_coverage_does_not_inherit(self):
        hd.record("999", "voz", 0, 95.0, 0, "q1", "si", end_seconds=108.0, directory=self.directory)
        window = {"start_seconds": 100.0, "end_seconds": 116.0}
        self.assertIsNone(hd.resolved_voice_for_window("999", window, self.directory))


class RoundTripChangesBuildHarmPlanOutputTests(unittest.TestCase):
    """THE test the user explicitly asked for (point 5): a decision recorded through this module's own
    writer must actually change what build_harm_plan()/color_and_vocal() computes - not just be stored and
    forgotten, which is exactly how the 101 deleted vocal_answers files went unnoticed."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_recorded_si_overrides_an_automatic_not_vocal_result(self):
        content_id = "999"
        windows = [{"quadrature": 1, "start_seconds": 0.0, "end_seconds": 16.0}]
        hd.record(content_id, "voz", grid_beat_index=0, seconds=0.0, plan_origin=0,
                  question="¿hay voz 0:00-0:16?", answer="si", end_seconds=16.0, directory=self.directory)

        human_answers = []
        inherited = hd.resolved_voice_for_window(content_id, windows[0], self.directory)
        if inherited is not None:
            human_answers = [{"start": windows[0]["start_seconds"], "end": windows[0]["end_seconds"],
                              "vocal": inherited}]

        with patch.object(bhp.hc, "analyze_track", return_value=object()), \
             patch.object(bhp.hc, "weighted_chroma_vector", return_value=(None, 0.0)), \
             patch.object(bhp.hc, "_band_fit") as mock_fit, \
             patch.object(bhp.hc, "decide_color", return_value=("3", "x", "midhigh_confident")), \
             patch.object(bhp, "post_vocal_v2", return_value=([0], [{}])):
            mock_fit.return_value = type("F", (), {"near_ties": 0, "best_score": 1.0, "arc_scores": [0] * 6})()
            cv = bhp.color_and_vocal("x.wav", windows, native_vocal=[], human_vocal_answers=human_answers)

        self.assertEqual(cv["rows"][0]["state_bits"][1], "1",
                          "the recorded 'si' decision must flip the automatic 'not vocal' result to vocal")

    def test_recorded_compas_decision_changes_build_harm_plans_origin_and_windows(self):
        # 2026-11-02 (plan A3): the same trap the 101 deleted vocal_answers files fell into - a decision
        # recorded through human_decisions_v1 must actually be CONSUMED by build_harm_plan(), not just
        # stored and forgotten. "compas" answers feed human_bar_residue (unified_phase_v1.resolve() itself,
        # 2026-11-02 - real cases: Julian Millan, Behind The Wheel). Only the audio-heavy primitives are
        # mocked (no real kick detection needed to prove the plumbing) - resolve_phase() and
        # unified_phase_v1.resolve() run for REAL, so this proves the human vote reaches the actual
        # resolver, not just a mocked Decision.
        content_id = "999"
        grid = [{"beat_index": i, "beat_in_bar": i % 4 + 1, "tempo_x100": 12000, "time_ms": 500.0 + i * 500.0}
                for i in range(400)]
        entry = hd.record(content_id, "compas", grid_beat_index=2, seconds=1.5, plan_origin=0,
                          question="¿cuál es el compás 1 real?", answer="si", directory=self.directory)
        self.assertTrue(entry["closes"])
        human_bar_residue = entry["grid_beat_index"] % 4

        with patch.object(bhp, "_kick_onsets", return_value=[]), \
             patch.object(bhp.librosa, "get_samplerate", return_value=44100), \
             patch.object(bhp.librosa, "load", return_value=([0.0], 44100)), \
             patch.object(bhp.lm, "make_corroborator", return_value=lambda b: False), \
             patch.object(bhp, "inicio_anchor", return_value=None), \
             patch.object(bhp, "color_and_vocal", return_value={"rows": [], "vocal_meta": [], "nonadjacent_tie": [], "low_band_fallback": [], "human_vocal_conflicts": []}):
            plan_without = bhp.build_harm_plan("x.wav", grid, 500.0, 2, [])
            plan_with = bhp.build_harm_plan("x.wav", grid, 500.0, 2, [], human_bar_residue=human_bar_residue)

        self.assertFalse(plan_with["blocked"])
        self.assertEqual(plan_with["unified_phase"]["bar_status"], "confirmado")
        self.assertEqual(plan_with["unified_phase"]["origin"] % 4, human_bar_residue)
        self.assertEqual(plan_with["unified_phase"]["origin_source"], "human_confirmed")
        self.assertNotEqual(plan_without["unified_phase"]["origin"], plan_with["unified_phase"]["origin"],
                            "the recorded compas decision must actually change the resolved origin")
        self.assertNotEqual(plan_without["windows"], plan_with["windows"],
                            "the recorded compas decision must actually change the computed windows")


class UndoLastAnswerTests(unittest.TestCase):
    """2026-12-09 «Deshacer»: the person's last answer is revoked (history kept), invisible to every consumer of hd.load()."""

    def _record(self, d, kind="voz", seconds=10.0, answer="si", source=None):
        return hd.record("1", kind, 0, seconds, 0, "q", answer, directory=d, end_seconds=seconds + 16 if kind == "voz" else None, source=source)

    def test_undo_revokes_the_last_answer_and_load_stops_seeing_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            self._record(d, seconds=10.0)
            self._record(d, seconds=40.0, answer="no")
            # make the first answer clearly older than the undo window
            docs = hd._load_raw("1", d)
            docs[0]["answered_at"] = "2026-12-09T10:00:00"
            hd._write("1", docs, d)
            revoked = hd.revoke_last("1", d)
            self.assertEqual([r["seconds"] for r in revoked], [40.0])
            self.assertEqual([x["seconds"] for x in hd.load("1", d)], [10.0])
            self.assertEqual(len(hd.load("1", d, include_revoked=True)), 2)   # history is never erased
            self.assertEqual(len(hd.revoke_last("1", d)), 1)                   # undoing again takes the one before
            self.assertEqual(hd.revoke_last("1", d), [])                       # nothing left

    def test_one_gesture_with_several_decisions_is_undone_together(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for s in (10.0, 26.0, 42.0):
                self._record(d, seconds=s)
            self.assertEqual(len(hd.revoke_last("1", d)), 3)

    def test_migrated_and_seccion_decisions_are_never_undone(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            self._record(d, source="vocal_answers_migration_v1")
            hd.record("1", "seccion", 0, 5.0, 0, "q", "marcado", directory=d)
            self.assertEqual(hd.revoke_last("1", d), [])
            self.assertEqual(len(hd.load("1", d)), 2)

    def test_an_undone_answer_is_not_an_unconsumed_alarm(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            self._record(d)
            hd.revoke_last("1", d)
            self.assertEqual(hd.unconsumed_decisions("1", d, min_age_seconds=0), [])


if __name__ == "__main__":
    unittest.main()
