"""harm_library_batch_v1 (2026-11-10): human_residues()/_mark_bar_phrase_consumption() must treat "frase"
exactly like "compas" - same latest-closed lookup, same staleness check, same consumption marking - this
is the real consumer the 3 corrected frase decisions (fix_frase_migration_v1) now need, verified here with
a fake modeled on them rather than against the live store while the real batch run is in progress."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from unittest.mock import patch

try:
    import harm_library_batch_v1 as hlb  # noqa: E402
    import human_decisions_v1 as hd  # noqa: E402
    import harm_plan_store_v1 as hps  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv (not .venv-rekordbox-audit)")

GRID = [{"time_ms": i * 500, "beat_in_bar": i % 4 + 1} for i in range(200)]


class HumanResiduesFraseTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_a_closed_frase_decision_is_picked_up_as_phrase_residue(self):
        # modeled on the real corrected case: Julian Millán, grid_beat_index=47 after the fix
        entry = hd.record("1", "frase", grid_beat_index=47, seconds=22.881, plan_origin=39,
                          question="global_shift legado corregido a frase", answer="si",
                          tipo="confirmacion_legacy_unverified", directory=self.directory)
        residues = hlb.human_residues("1", GRID, self.directory)
        self.assertEqual(residues["frase"]["residue"], 47)
        self.assertEqual(residues["frase"]["decision"]["decision_id"], entry["decision_id"])
        self.assertFalse(residues["frase"]["stale"])
        self.assertIsNone(residues["compas"]["decision"])  # the old compas entry no longer exists - fixed in place

    def test_frase_and_compas_are_independent_and_both_can_be_present(self):
        hd.record("1", "compas", grid_beat_index=10, seconds=5.0, plan_origin=10, question="q", answer="si",
                 directory=self.directory)
        hd.record("1", "frase", grid_beat_index=47, seconds=22.881, plan_origin=39, question="q", answer="si",
                 directory=self.directory)
        residues = hlb.human_residues("1", GRID, self.directory)
        self.assertEqual(residues["compas"]["residue"], 10)
        self.assertEqual(residues["frase"]["residue"], 47)

    def test_a_frase_decision_asked_against_a_different_grid_is_stale_not_blindly_trusted(self):
        fp = hd.grid_fingerprint(GRID)
        hd.record("1", "frase", grid_beat_index=47, seconds=22.881, plan_origin=39, question="q", answer="si",
                 grid_fingerprint_value=fp, directory=self.directory)
        different_grid = [{"time_ms": i * 501, "beat_in_bar": i % 4 + 1} for i in range(200)]
        residues = hlb.human_residues("1", different_grid, self.directory)
        self.assertTrue(residues["frase"]["stale"])
        self.assertIsNone(residues["frase"]["residue"])

    def test_mark_bar_phrase_consumption_marks_frase_respetada_when_not_stale(self):
        hd.record("1", "frase", grid_beat_index=47, seconds=22.881, plan_origin=39, question="q", answer="si",
                 directory=self.directory)
        residues = hlb.human_residues("1", GRID, self.directory)
        report = hlb._mark_bar_phrase_consumption("1", residues, self.directory)
        self.assertEqual(report["frase"], "respetada")
        stored = hd.load("1", self.directory)
        self.assertEqual(stored[0]["consumed_status"], "respetada")

    def test_mark_bar_phrase_consumption_marks_frase_conflicto_when_stale(self):
        fp = hd.grid_fingerprint(GRID)
        hd.record("1", "frase", grid_beat_index=47, seconds=22.881, plan_origin=39, question="q", answer="si",
                 grid_fingerprint_value=fp, directory=self.directory)
        different_grid = [{"time_ms": i * 501, "beat_in_bar": i % 4 + 1} for i in range(200)]
        residues = hlb.human_residues("1", different_grid, self.directory)
        report = hlb._mark_bar_phrase_consumption("1", residues, self.directory)
        self.assertEqual(report["frase"], "conflicto")
        stored = hd.load("1", self.directory)
        self.assertEqual(stored[0]["consumed_status"], "conflicto")

    def test_no_decisions_at_all_leaves_both_residues_none_and_marks_nothing(self):
        residues = hlb.human_residues("1", GRID, self.directory)
        self.assertIsNone(residues["compas"]["residue"])
        self.assertIsNone(residues["frase"]["residue"])
        report = hlb._mark_bar_phrase_consumption("1", residues, self.directory)
        self.assertEqual(report, {})


class ProcessTrackRespectsDecisionsDirTests(unittest.TestCase):
    """2026-11-10, real bug found and fixed via the round-trip validation on a store copy (Four Candles):
    process_track() used to hardcode every human_decisions_v1 call to the real default store, with no way
    to point it at a sandbox - a test against a copy silently read/wrote the REAL store instead. Verified
    here with mocks (never real audio) that the decisions_dir parameter actually reaches every call site."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store_dir = Path(self._tmp.name) / "store"
        self.decisions_dir = Path(self._tmp.name) / "decisions"
        self.grid_dir = Path(self._tmp.name) / "grid_cache"
        self.grid_dir.mkdir(parents=True)
        self.old_rows = {}
        import json
        (self.grid_dir / "1.json").write_text(json.dumps({"grid": GRID, "first_pha_cue_ms": None}),
                                              encoding="utf-8")

    def test_human_bar_residue_is_read_from_the_given_decisions_dir_not_the_default(self):
        hd.record("1", "compas", grid_beat_index=10, seconds=5.0, plan_origin=10, question="q", answer="si",
                 directory=self.decisions_dir)
        captured = {}

        def fake_build_harm_plan(*args, **kwargs):
            captured["human_bar_residue"] = kwargs.get("human_bar_residue")
            return {"blocked": False, "unified_phase": {"bar_status": "confirmado", "origin": 10,
                    "production_delta": 0}, "projected_cues": [], "harm_review_flags": {},
                    "harm_compressed": False, "vocal_meta": [], "human_vocal_conflicts": []}

        entry = {"content_id": "1", "track": "T", "path": __file__, "source": "old"}
        with patch.object(hlb, "GRID_CACHE_DIR", self.grid_dir), \
             patch.object(hlb, "_native_vocal", return_value=[{"time_start": 0, "time_end": 1, "vocal_score": 0.0}]), \
             patch.object(hlb.ap, "first_audible_ms", return_value=None), \
             patch.object(hlb.bhp, "build_harm_plan", side_effect=fake_build_harm_plan), \
             patch.object(hlb.hfc, "get_or_compute", return_value=(object(), True)):
            hlb.process_track(entry, self.old_rows, self.store_dir, self.decisions_dir)
        self.assertEqual(captured["human_bar_residue"], 10)

    def test_consumption_marks_land_in_the_given_decisions_dir_not_the_default(self):
        hd.record("1", "compas", grid_beat_index=10, seconds=5.0, plan_origin=10, question="q", answer="si",
                 directory=self.decisions_dir)

        def fake_build_harm_plan(*args, **kwargs):
            return {"blocked": False, "unified_phase": {"bar_status": "confirmado", "origin": 10,
                    "production_delta": 0}, "projected_cues": [], "harm_review_flags": {},
                    "harm_compressed": False, "vocal_meta": [], "human_vocal_conflicts": []}

        entry = {"content_id": "1", "track": "T", "path": __file__, "source": "old"}
        with patch.object(hlb, "GRID_CACHE_DIR", self.grid_dir), \
             patch.object(hlb, "_native_vocal", return_value=[{"time_start": 0, "time_end": 1, "vocal_score": 0.0}]), \
             patch.object(hlb.ap, "first_audible_ms", return_value=None), \
             patch.object(hlb.bhp, "build_harm_plan", side_effect=fake_build_harm_plan), \
             patch.object(hlb.hfc, "get_or_compute", return_value=(object(), True)):
            result = hlb.process_track(entry, self.old_rows, self.store_dir, self.decisions_dir)
        self.assertEqual(result["result"], "calculado")
        stored_in_sandbox = hd.load("1", self.decisions_dir)
        self.assertEqual(stored_in_sandbox[0]["consumed_status"], "respetada")
        stored_in_default = hd.load("1")  # the real default store must be untouched
        self.assertEqual(stored_in_default, [])

    def test_a_real_cue_conflict_is_persisted_onto_the_saved_plan(self):
        """2026-11-11 (Opus checkpoint point 2): confirmed end to end against real data (Behind The
        Wheel/108424102) - this is the isolated, no-real-audio equivalent."""
        hd.record("1", "cue", grid_beat_index=10, seconds=5.0, plan_origin=10, question="q", answer="si",
                 directory=self.decisions_dir)
        self.old_rows["1"] = {"projected_cues": []}

        def fake_build_harm_plan(*args, **kwargs):
            return {"blocked": False, "unified_phase": {"bar_status": "confirmado", "origin": 10,
                    "production_delta": 0}, "projected_cues": [{"start_seconds": 100.0, "state_bits": "100", "state_scheme": "HARM"}], "harm_review_flags": {},
                    "harm_compressed": False, "vocal_meta": [], "human_vocal_conflicts": []}

        entry = {"content_id": "1", "track": "T", "path": __file__, "source": "old"}
        conflict = [{"kind": "delete_overridden", "human_time": 100.0, "new_cue_time": 100.0}]
        with patch.object(hlb, "GRID_CACHE_DIR", self.grid_dir), \
             patch.object(hlb, "_native_vocal", return_value=[{"time_start": 0, "time_end": 1, "vocal_score": 0.0}]), \
             patch.object(hlb.ap, "first_audible_ms", return_value=None), \
             patch.object(hlb.bhp, "build_harm_plan", side_effect=fake_build_harm_plan), \
             patch.object(hlb.hfc, "get_or_compute", return_value=(object(), True)), \
             patch.object(hlb.bhp, "load_human_cue_decision", return_value={"deleted_times": [100.0]}), \
             patch.object(hlb.bhp, "human_cue_decision_conflicts", return_value=conflict):
            hlb.process_track(entry, self.old_rows, self.store_dir, self.decisions_dir)
        saved = hps.load("1", self.store_dir)
        self.assertEqual(saved["plan"]["human_cue_decision_conflicts"], conflict)

    def _process_with_delete_conflict(self, answer=None, human_cue_decision=None):
        hd.record("1", "cue", grid_beat_index=10, seconds=5.0, plan_origin=10, question="q", answer="si",
                 directory=self.decisions_dir)
        if answer:
            hd.record("1", "cue", grid_beat_index=0, seconds=100.0, plan_origin=10, question="q", answer=answer,
                     tipo=hd.CUE_CONFLICT_TIPO, directory=self.decisions_dir)
        self.old_rows["1"] = {"projected_cues": []}

        def fake_build_harm_plan(*args, **kwargs):
            return {"blocked": False, "unified_phase": {"bar_status": "confirmado", "origin": 10, "production_delta": 0},
                    "projected_cues": [{"start_seconds": 4.0, "state_bits": "100", "state_scheme": "HARM", "is_first_section": True},
                                       {"start_seconds": 103.0, "state_bits": "100", "state_scheme": "HARM"}],
                    "harm_review_flags": {}, "harm_compressed": False, "vocal_meta": [], "human_vocal_conflicts": []}

        decision = human_cue_decision or {"deleted_times": [100.0], "moved": [], "has_legacy_phase_override": False}
        entry = {"content_id": "1", "track": "T", "path": __file__, "source": "old"}
        with patch.object(hlb, "GRID_CACHE_DIR", self.grid_dir), \
             patch.object(hlb, "_native_vocal", return_value=[{"time_start": 0, "time_end": 1, "vocal_score": 0.0}]), \
             patch.object(hlb.ap, "first_audible_ms", return_value=None), \
             patch.object(hlb.bhp, "build_harm_plan", side_effect=fake_build_harm_plan), \
             patch.object(hlb.hfc, "get_or_compute", return_value=(object(), True)), \
             patch.object(hlb.bhp, "load_human_cue_decision", return_value=decision):
            hlb.process_track(entry, self.old_rows, self.store_dir, self.decisions_dir)
        return hps.load("1", self.store_dir)["plan"]

    def test_an_unanswered_delete_conflict_stays_a_question(self):
        plan = self._process_with_delete_conflict()
        self.assertEqual([c["kind"] for c in plan["human_cue_decision_conflicts"]], ["delete_overridden"])
        self.assertEqual(len(plan["projected_cues"]), 2)

    def test_mantener_borrado_drops_the_cue_and_closes_the_conflict(self):
        plan = self._process_with_delete_conflict("mantener_borrado")
        self.assertEqual(plan["human_cue_decision_conflicts"], [])
        self.assertEqual([c["start_seconds"] for c in plan["projected_cues"]], [4.0])
        self.assertEqual(plan["human_cue_deletes_kept"], [{"human_time": 100.0, "removed_cue_time": 103.0}])
        # the answer itself is consumed: the A2 alarm (batch exit code 1) must stay silent for it
        self.assertEqual(hd.unconsumed_decisions("1", self.decisions_dir), [])

    def test_aceptar_nuevo_revokes_the_old_delete_and_keeps_the_cue(self):
        plan = self._process_with_delete_conflict("aceptar_nuevo")
        self.assertEqual(plan["human_cue_decision_conflicts"], [])
        self.assertEqual(len(plan["projected_cues"]), 2)
        self.assertEqual(plan["human_cue_deletes_kept"], [])
        self.assertEqual(hd.unconsumed_decisions("1", self.decisions_dir), [])

    def test_a_moved_cue_is_replaced_with_a_reason_never_asked(self):
        plan = self._process_with_delete_conflict(human_cue_decision={
            "deleted_times": [], "moved": [{"time": 50.0, "override": {"action": "move"}}], "has_legacy_phase_override": False})
        self.assertEqual(plan["human_cue_decision_conflicts"], [])
        self.assertEqual([r["kind"] for r in plan["human_cue_replaced"]], ["move_or_pin_not_reconciled"])
        self.assertTrue(plan["human_cue_replaced"][0]["reason"])


    def test_an_invalid_plan_is_a_system_error_never_published_as_a_plan(self):
        """2026-12-07: the only plan validator is HARM's. A plan that fails it is recorded as a real error (D12: plan status
        FALLO + error_real with its traceback) - Review never shows it as a doubt."""
        def fake_build_harm_plan(*args, **kwargs):
            return {"blocked": False, "unified_phase": {"bar_status": "confirmado", "origin": 10, "production_delta": 0},
                    "projected_cues": [{"start_seconds": 100.0, "state_bits": "100"}],  # no state_scheme: not a valid HARM plan
                    "harm_review_flags": {}, "harm_compressed": False, "vocal_meta": [], "human_vocal_conflicts": []}

        entry = {"content_id": "1", "track": "T", "path": __file__, "source": "old"}
        with patch.object(hlb, "GRID_CACHE_DIR", self.grid_dir),              patch.object(hlb, "_native_vocal", return_value=[{"time_start": 0, "time_end": 1, "vocal_score": 0.0}]),              patch.object(hlb.ap, "first_audible_ms", return_value=None),              patch.object(hlb.bhp, "build_harm_plan", side_effect=fake_build_harm_plan),              patch.object(hlb.hfc, "get_or_compute", return_value=(object(), True)):
            result = hlb.process_track(entry, self.old_rows, self.store_dir, self.decisions_dir)
        self.assertEqual(result["result"], "error_real")
        self.assertIn("plan HARM inválido", result["detail"])
        self.assertTrue(hps.load("1", self.store_dir)["failed_reason"].startswith("ValueError: plan HARM inv"))


class CueConsumptionConflictsAreReturnedTests(unittest.TestCase):
    """2026-11-11 (Opus checkpoint, point 2 - real gap found: a real conflict used to only ever flip a
    decision's consumed_status to "conflicto", invisible bookkeeping nobody read - Behind The Wheel/
    108424102 had 3 such conflicts, confirmed never surfaced anywhere). _cue_consumption() must return the
    real conflicts list, never just the count, so process_track() can persist it onto the plan."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.hd_dir = Path(self._tmp.name)
        hd.record("1", "cue", grid_beat_index=10, seconds=5.0, plan_origin=10, question="q", answer="si",
                 directory=self.hd_dir)

    def test_a_real_conflict_is_returned_not_just_counted(self):
        plan = {"projected_cues": [{"start_seconds": 100.0}]}
        with patch.object(hlb.bhp, "load_human_cue_decision", return_value={"deleted_times": [100.0]}), \
             patch.object(hlb.bhp, "human_cue_decision_conflicts",
                          return_value=[{"kind": "delete_overridden", "human_time": 100.0, "new_cue_time": 100.0}]):
            result = hlb._cue_consumption("1", {"projected_cues": []}, plan, set(), hd_directory=self.hd_dir)
        self.assertEqual(result["conflicts"],
                         [{"kind": "delete_overridden", "human_time": 100.0, "new_cue_time": 100.0}])
        self.assertEqual(hd.load("1", self.hd_dir)[0]["consumed_status"], "conflicto")

    def test_no_conflict_returns_an_empty_list_not_none(self):
        plan = {"projected_cues": []}
        with patch.object(hlb.bhp, "load_human_cue_decision", return_value={"deleted_times": []}), \
             patch.object(hlb.bhp, "human_cue_decision_conflicts", return_value=[]):
            result = hlb._cue_consumption("1", {"projected_cues": []}, plan, set(), hd_directory=self.hd_dir)
        self.assertEqual(result["conflicts"], [])
        self.assertEqual(hd.load("1", self.hd_dir)[0]["consumed_status"], "respetada")


class MarkSectionConsumptionTests(unittest.TestCase):
    """2026-11-11 (Secciones de energía, Fase 1): each closed 'seccion' decision - "marcado" or "no_existe"
    alike - is "respetada" unless the plan's own section_plan.order_conflict says none of this track's
    marks were trusted this run."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.hd_dir = Path(self._tmp.name)

    def test_marcado_and_no_existe_decisions_are_both_marked_respetada(self):
        hd.record("1", "seccion", 0, 48.0, 0, "q", "marcado", tipo="buildup_main", directory=self.hd_dir)
        hd.record("1", "seccion", 0, 0.0, 0, "q", "no_existe", tipo="main_builddown", directory=self.hd_dir)
        decisions = hd.section_decisions("1", self.hd_dir)
        plan = {"section_plan": {"order_conflict": False}}
        report = hlb._mark_section_consumption("1", decisions, plan, self.hd_dir)
        self.assertEqual(report, {"respetada": 2, "conflicto": 0})
        statuses = {d["tipo"]: d["consumed_status"] for d in hd.load("1", self.hd_dir)}
        self.assertEqual(statuses["buildup_main"], "respetada")
        self.assertEqual(statuses["main_builddown"], "respetada")

    def test_order_conflict_marks_every_closed_decision_as_conflicto(self):
        hd.record("1", "seccion", 0, 80.0, 0, "q", "marcado", tipo="intro_buildup", directory=self.hd_dir)
        hd.record("1", "seccion", 0, 16.0, 0, "q", "marcado", tipo="buildup_main", directory=self.hd_dir)
        decisions = hd.section_decisions("1", self.hd_dir)
        plan = {"section_plan": {"order_conflict": True}}
        report = hlb._mark_section_consumption("1", decisions, plan, self.hd_dir)
        self.assertEqual(report, {"respetada": 0, "conflicto": 2})

    def test_an_unanswered_tipo_is_never_marked(self):
        hd.record("1", "seccion", 0, 48.0, 0, "q", "marcado", tipo="buildup_main", directory=self.hd_dir)
        decisions = hd.section_decisions("1", self.hd_dir)  # the other 3 tipos are None
        plan = {"section_plan": {"order_conflict": False}}
        report = hlb._mark_section_consumption("1", decisions, plan, self.hd_dir)
        self.assertEqual(report, {"respetada": 1, "conflicto": 0})


class VozConsumptionIsPerAnswerTests(unittest.TestCase):
    """2026-12-07: an answer is "in conflict" only if it is one of the SUBSTANTIVE answers a conflict is about - touching a
    conflict window by a sliver is not enough."""

    def test_only_the_answers_a_conflict_is_about_are_marked_conflicto(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            real = hd.record("1", "voz", 0, 120.0, 0, "q", "si", end_seconds=136.0, directory=d)
            sliver_owner = hd.record("1", "voz", 0, 84.0, 0, "q", "si", end_seconds=100.4, directory=d)
            plan = {"human_vocal_conflicts": [{"quadrature": 6, "start_seconds": 116.0, "end_seconds": 132.0, "automatic_vocal": 0,
                                               "touching_answers": [{"start": 120.0, "end": 136.0, "vocal": 1}]}]}
            report = hlb._mark_voz_consumption("1", [real, sliver_owner], plan, d)
            agreeing = {**plan["human_vocal_conflicts"][0], "automatic_vocal": 1}
            self.assertEqual(hlb._mark_voz_consumption("1", [real], {"human_vocal_conflicts": [agreeing]}, d),
                             {"respetada": 1, "conflicto": 0})  # it says what the block got: followed
            hlb._mark_voz_consumption("1", [real, sliver_owner], plan, d)
            self.assertEqual(report, {"respetada": 1, "conflicto": 1})
            status = {x["decision_id"]: x["consumed_status"] for x in hd.load("1", d)}
            self.assertEqual((status[real["decision_id"]], status[sliver_owner["decision_id"]]), ("conflicto", "respetada"))


class ConservativeVozAnswerIsConsumedTests(unittest.TestCase):
    """2026-12-07: "no se puede saber" on a voz question keeps the automatic detection; nobody reads it as a verdict, so
    it used to stay unconsumed forever and the A2 alarm called it a real system error on every run."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.hd_dir = Path(self._tmp.name)

    def test_no_se_puede_voz_is_marked_respetada_and_the_alarm_stays_quiet(self):
        hd.record("1", "voz", 0, 16.0, 0, "q", "no_se_puede", end_seconds=32.0, directory=self.hd_dir)
        self.assertEqual(len(hd.unconsumed_decisions("1", self.hd_dir)), 1)
        self.assertEqual(hlb._mark_conservative_voz_consumption("1", self.hd_dir), 1)
        self.assertEqual(hd.unconsumed_decisions("1", self.hd_dir), [])
        self.assertEqual(hd.load("1", self.hd_dir)[0]["consumed_status"], "respetada")

    def test_real_voice_verdicts_and_other_kinds_are_left_for_their_own_consumers(self):
        hd.record("1", "voz", 0, 16.0, 0, "q", "si", end_seconds=32.0, directory=self.hd_dir)
        hd.record("1", "compas", 4, 2.0, 0, "q", "no_se_puede", directory=self.hd_dir)
        self.assertEqual(hlb._mark_conservative_voz_consumption("1", self.hd_dir), 0)
        self.assertEqual({d["consumed_status"] for d in hd.load("1", self.hd_dir)}, {"unconsumed"})


class SectionPhraseBonusFeedsFraseResiduesTests(unittest.TestCase):
    """2026-11-11 (Secciones de energía, point 4 - "resolver frase gratis"): the bonus is only ever a
    FALLBACK into the exact same residues["frase"] slot a real "frase" decision would occupy - never a
    second, parallel path that bypasses reconcile_frase_with_bar()'s own bar-vs-frase guard (2026-11-10)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.hd_dir = Path(self._tmp.name)

    def test_bonus_residue_is_computed_from_four_agreeing_marks(self):
        for i, tipo in enumerate(hd.SECCION_TIPOS):
            hd.record("1", "seccion", grid_beat_index=100 + i * 32, seconds=50.0 + i, plan_origin=0,
                     question="q", answer="marcado", tipo=tipo, directory=self.hd_dir)
        decisions = hd.section_decisions("1", self.hd_dir)
        self.assertEqual(hlb.bhp.section_phrase_bonus_residue(decisions), 100 % hlb.bhp.PHRASE)

    def test_a_real_frase_decision_is_never_overridden_by_the_bonus(self):
        # Mirrors process_track()'s own guard: residues["frase"]["decision"] is not None here, so the
        # bonus must never even be consulted - this is a property of process_track()'s own merge logic
        # (the `if residues["frase"]["residue"] is None and residues["frase"]["decision"] is None` guard),
        # proven here by checking that guard's two conditions directly rather than mocking the whole
        # pipeline (process_track() is exercised end to end elsewhere in this file).
        for tipo in hd.SECCION_TIPOS:
            hd.record("1", "seccion", 0, 50.0, 0, "q", "marcado", tipo=tipo, directory=self.hd_dir)
        frase_decision = hd.record("1", "frase", grid_beat_index=4, seconds=2.0, plan_origin=0,
                                   question="q", answer="no", directory=self.hd_dir)
        residues = hlb.human_residues("1", GRID, self.hd_dir)
        self.assertIsNotNone(residues["frase"]["decision"])
        self.assertEqual(residues["frase"]["decision"]["decision_id"], frase_decision["decision_id"])


class SectionMarksThatDoNotSettleThePhraseLeaveItOpenTests(unittest.TestCase):
    """The same steps process_track() takes: marks vote -> compás check -> the real resolver. Two kicks disagree about
    the phrase here, so the question stays open unless the marks give a usable answer."""

    def phrase_status(self, beat_indexes):
        from phase_anchors_v1 import Anchor
        anchors = [Anchor(0, "inicio"), Anchor(96, "kick"), Anchor(104, "kick")]
        marks = {tipo: {"answer": "marcado", "grid_beat_index": i} for tipo, i in zip(hd.SECCION_TIPOS, beat_indexes)}
        residues = {"compas": {"decision": None, "residue": None, "stale": False},
                    "frase": {"decision": None, "residue": hlb.bhp.section_phrase_bonus_residue(marks), "stale": False}}
        residues = hlb.reconcile_frase_with_bar(residues, (anchors, 0, 0, []))
        return hlb.up.resolve(anchors, 0, rb_bar_residue=0, human_phrase_residue=residues["frase"]["residue"]).phrase_status

    def test_marks_with_no_majority_leave_it_open(self):
        self.assertEqual(self.phrase_status([96, 100, 104, 108]), "conflicto")

    def test_marks_that_agree_against_the_compas_leave_it_open(self):
        self.assertEqual(self.phrase_status([97, 129, 161, 193]), "conflicto")

    def test_marks_that_agree_with_the_compas_settle_it(self):
        self.assertNotEqual(self.phrase_status([104, 136, 168, 200]), "conflicto")


class ReconcileFraseWithBarTests(unittest.TestCase):
    """2026-11-10 (Bloque C8 point 3): a frase residue must never be trusted if its own mod-BAR component
    disagrees with what the real resolver computes for compás TODAY - confirmed by this round's own test
    against unified_phase_v1.resolve() directly (tests/test_unified_phase_v1.py) that resolve()'s own
    _nearest(bar_origin, residue, PHRASE) does NOT by itself guarantee this; this is the caller-side guard."""

    def _residues(self, compas_residue=None, frase_residue=None, frase_decision_id="d1"):
        return {"compas": {"decision": None, "residue": compas_residue, "stale": False},
               "frase": {"decision": {"decision_id": frase_decision_id}, "residue": frase_residue, "stale": False}}

    def test_consistent_frase_residue_is_kept(self):
        from phase_anchors_v1 import Anchor
        anchors_result = ([Anchor(7, "inicio"), Anchor(7, "kick")], 7, 0, [])
        residues = self._residues(frase_residue=47)  # 47 % 4 == 3, matches anchor residue 7 % 4 == 3
        out = hlb.reconcile_frase_with_bar(residues, anchors_result)
        self.assertEqual(out["frase"]["residue"], 47)
        self.assertNotIn("bar_conflict", out["frase"])

    def test_inconsistent_frase_residue_is_dropped_and_flagged_not_silently_trusted(self):
        from phase_anchors_v1 import Anchor
        anchors_result = ([Anchor(8, "inicio"), Anchor(8, "kick")], 8, 0, [])  # bar residue 0
        residues = self._residues(frase_residue=47)  # 47 % 4 == 3 - disagrees with the real resolver's 0
        out = hlb.reconcile_frase_with_bar(residues, anchors_result)
        self.assertIsNone(out["frase"]["residue"])
        self.assertTrue(out["frase"]["bar_conflict"])

    def test_no_frase_residue_at_all_is_left_untouched(self):
        from phase_anchors_v1 import Anchor
        anchors_result = ([Anchor(8, "inicio"), Anchor(8, "kick")], 8, 0, [])
        residues = self._residues(frase_residue=None)
        out = hlb.reconcile_frase_with_bar(residues, anchors_result)
        self.assertEqual(out, residues)

    def test_unresolved_compas_skips_the_check_rather_than_guessing(self):
        from phase_anchors_v1 import Anchor
        anchors_result = ([Anchor(1, "inicio")], 1, 0, [])  # a single anchor - insuficiente
        residues = self._residues(frase_residue=47)
        out = hlb.reconcile_frase_with_bar(residues, anchors_result)
        self.assertEqual(out["frase"]["residue"], 47)  # untouched - nothing to reconcile against yet

    def test_a_frase_decision_never_changes_the_compas_residue_itself(self):
        """2026-11-11 (Opus checkpoint, point 1): reconcile_frase_with_bar() may null out or flag the
        FRASE residue, but must never touch residues["compas"] either way - the compás side is the thing
        frase gets checked AGAINST, never a value it can feed back into."""
        from phase_anchors_v1 import Anchor
        residues = self._residues(compas_residue=3, frase_residue=47)  # consistent case
        consistent = ([Anchor(7, "inicio"), Anchor(7, "kick")], 7, 0, [])
        out = hlb.reconcile_frase_with_bar(residues, consistent)
        self.assertEqual(out["compas"], residues["compas"])
        inconsistent = ([Anchor(8, "inicio"), Anchor(8, "kick")], 8, 0, [])
        out2 = hlb.reconcile_frase_with_bar(residues, inconsistent)
        self.assertEqual(out2["compas"], residues["compas"])

    def test_julian_millans_real_beat_47_reduces_to_the_same_compas_as_the_real_anchors(self):
        """2026-11-11 (Opus checkpoint, point 1): Julian Millan - Cutting Grapes (content_id 107218331),
        the real, migration-corrected frase decision (grid_beat_index=47, see fix_frase_migration_v1.py)
        against this track's real recomputed anchors (origin=15, confirmed in data/harm_plans/
        107218331.json after today's recompute). 47 and 15 are not the same beat, but both reduce to
        residue 3 mod BAR (47 % 4 == 15 % 4 == 3) - the comparison that matters is mod BAR ("al compás"),
        never the raw beat index, which is exactly what let this real decision stay CONSISTENT (kept, no
        bar_conflict) rather than being wrongly dropped for comparing unreduced numbers."""
        from phase_anchors_v1 import Anchor
        self.assertEqual(47 % hlb.up.BAR, 15 % hlb.up.BAR)  # both reduce to compás residue 3
        anchors_result = ([Anchor(15, "inicio"), Anchor(15, "kick")], 15, 0, [])
        residues = self._residues(frase_residue=47)
        out = hlb.reconcile_frase_with_bar(residues, anchors_result)
        self.assertEqual(out["frase"]["residue"], 47)
        self.assertNotIn("bar_conflict", out["frase"])

    def test_inconsistent_frase_decision_is_marked_conflicto_never_unconsumed(self):
        dir_ = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, dir_, ignore_errors=True)
        entry = hd.record("1", "frase", grid_beat_index=47, seconds=10.0, plan_origin=7, question="q",
                          answer="si", directory=dir_)
        from phase_anchors_v1 import Anchor
        anchors_result = ([Anchor(8, "inicio"), Anchor(8, "kick")], 8, 0, [])
        residues = {"compas": {"decision": None, "residue": None, "stale": False},
                   "frase": {"decision": entry, "residue": 47, "stale": False}}
        reconciled = hlb.reconcile_frase_with_bar(residues, anchors_result)
        report = hlb._mark_bar_phrase_consumption("1", reconciled, dir_)
        self.assertEqual(report["frase"], "conflicto")
        self.assertEqual(hd.load("1", dir_)[0]["consumed_status"], "conflicto")


class CanonicalIndexDedupesByAudioIdentityTests(unittest.TestCase):
    """2026-11-11 (Opus checkpoint 2, point 2): the batch's own universe used to be every entry in
    index.json verbatim - no dedupe at all, the real gap this round found (203 vs Review's 202)."""

    def test_the_same_audio_at_two_paths_collapses_to_the_lowest_content_id(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path_a = Path(tmp.name) / "a.wav"
        path_b = Path(tmp.name) / "copy_of_a.wav"
        path_a.write_bytes(b"identical audio bytes")
        path_b.write_bytes(b"identical audio bytes")
        fake_index = [{"content_id": "2", "track": "Dup (copy)", "path": str(path_b), "source": "old"},
                     {"content_id": "1", "track": "Dup (original)", "path": str(path_a), "source": "old"}]
        with patch.object(hlb, "_load_grid_index", return_value=fake_index):
            result = hlb._canonical_index()
        self.assertEqual([r["content_id"] for r in result], ["1"])

    def test_entries_with_no_cached_fingerprint_and_a_real_but_distinct_file_are_kept_both(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path_a = Path(tmp.name) / "a.wav"
        path_b = Path(tmp.name) / "b.wav"
        path_a.write_bytes(b"audio one")
        path_b.write_bytes(b"audio two - genuinely different")
        fake_index = [{"content_id": "1", "track": "A", "path": str(path_a), "source": "old"},
                     {"content_id": "2", "track": "B", "path": str(path_b), "source": "old"}]
        with patch.object(hlb, "_load_grid_index", return_value=fake_index):
            result = hlb._canonical_index()
        self.assertEqual(sorted(r["content_id"] for r in result), ["1", "2"])


class RunBatchLockTests(unittest.TestCase):
    """2026-11-11 (Opus checkpoint, point 7f - real gap found: this round's own concurrent-recompute
    incident had no lock protecting it at all). run_batch() must refuse to start while another run holds
    the same lock, and must always release it, even when nothing in the index needs processing."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.lock_path = Path(self._tmp.name) / "lock.json"
        self.store_dir = Path(self._tmp.name) / "store"
        self.decisions_dir = Path(self._tmp.name) / "decisions"
        self.log_dir = Path(self._tmp.name) / "logs"

    def test_a_second_run_is_refused_while_the_lock_is_held(self):
        import harm_write_v1 as hw
        hw.acquire_lock(self.lock_path)
        self.addCleanup(hw.release_lock, self.lock_path)
        with patch.object(hlb, "_load_grid_index", return_value=[]):
            with self.assertRaises(hw.AnotherRunInProgress):
                hlb.run_batch(store_dir=self.store_dir, log_dir=self.log_dir,
                             decisions_dir=self.decisions_dir, lock_path=self.lock_path)

    def test_the_lock_is_released_even_with_an_empty_index(self):
        import harm_write_v1 as hw
        with patch.object(hlb, "_load_grid_index", return_value=[]):
            hlb.run_batch(store_dir=self.store_dir, log_dir=self.log_dir,
                         decisions_dir=self.decisions_dir, lock_path=self.lock_path)
        self.assertFalse(self.lock_path.is_file())

    def test_uses_its_own_lock_path_never_the_write_lock(self):
        import harm_write_v1 as hw
        fake_write_lock = Path(self._tmp.name) / "write_lock.json"
        with patch.object(hw, "LOCK_PATH", fake_write_lock):
            hw.acquire_lock()  # the write lock (patched to a sandbox path here), held throughout
            with patch.object(hlb, "_load_grid_index", return_value=[]):
                hlb.run_batch(store_dir=self.store_dir, log_dir=self.log_dir,  # must NOT raise
                             decisions_dir=self.decisions_dir, lock_path=self.lock_path)


class RunBatchAggregationAndUnconsumedAlarmTests(unittest.TestCase):
    """F16 (2026-11-10): two real bugs this run_batch() section already fixed had no direct test before
    this - (1) decision_totals used to create a spurious, always-empty top-level "bar_phrase" bucket
    instead of folding its nested compas/frase outcomes into the real compas/frase buckets; (2)
    hd.unconsumed_decisions() (A2's own alarm) existed since plan A1/A2 but nothing in run_batch() ever
    called it - confirmed dormant until this round wired it in. process_track() itself is mocked (same
    pattern as ProcessTrackRespectsDecisionsDirTests) - only run_batch()'s own aggregation/wiring is
    under test here."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.log_dir = Path(self._tmp.name) / "logs"

    def test_bar_phrase_outcomes_fold_into_compas_and_frase_never_their_own_bucket(self):
        results = {
            "a": {"content_id": "a", "track": "A", "result": "calculado", "detail": None,
                 "consumption": {"bar_phrase": {"compas": "respetada", "frase": "conflicto"}}},
            "b": {"content_id": "b", "track": "B", "result": "calculado", "detail": None,
                 "consumption": {"bar_phrase": {"compas": "conflicto"},
                                 "voz": {"respetada": 3, "conflicto": 1}}},
        }

        def fake_process_track(entry, old_rows, store_dir, decisions_dir):
            return results[entry["content_id"]]

        index = [{"content_id": "a", "track": "A", "path": "a.mp3", "source": "old"},
                 {"content_id": "b", "track": "B", "path": "b.mp3", "source": "old"}]
        with patch.object(hlb, "_load_grid_index", return_value=index), \
             patch.object(hlb, "_old_library_rows", return_value={}), \
             patch.object(hlb, "process_track", side_effect=fake_process_track), \
             patch.object(hd, "unconsumed_decisions", return_value=[]):
            out = hlb.run_batch(log_dir=self.log_dir)
        self.assertNotIn("bar_phrase", out["decision_totals"])
        self.assertEqual(out["decision_totals"]["compas"], {"respetada": 1, "conflicto": 1})
        self.assertEqual(out["decision_totals"]["frase"], {"respetada": 0, "conflicto": 1})
        self.assertEqual(out["decision_totals"]["voz"], {"respetada": 3, "conflicto": 1})

    def test_unconsumed_decisions_are_scanned_per_track_and_written_to_their_own_log(self):
        index = [{"content_id": "a", "track": "A", "path": "a.mp3", "source": "old"}]
        fake_decision = {"decision_id": "d1", "kind": "compas", "tipo": "respuesta",
                         "answered_at": "2026-11-10T00:00:00"}

        def fake_unconsumed(content_id, directory=None, min_age_seconds=0.0):
            return [fake_decision] if content_id == "a" else []

        with patch.object(hlb, "_load_grid_index", return_value=index), \
             patch.object(hlb, "_old_library_rows", return_value={}), \
             patch.object(hlb, "process_track", return_value={"content_id": "a", "track": "A",
                          "result": "vigente_sin_cambios", "detail": None}), \
             patch.object(hd, "unconsumed_decisions", side_effect=fake_unconsumed):
            out = hlb.run_batch(log_dir=self.log_dir)
        self.assertEqual(out["n_unconsumed"], 1)
        self.assertIsNotNone(out["unconsumed_path"])
        log_text = Path(out["unconsumed_path"]).read_text(encoding="utf-8")
        self.assertIn("d1", log_text)
        self.assertIn("content_id=a", log_text)

    def test_no_unconsumed_decisions_writes_no_log_file_at_all(self):
        index = [{"content_id": "a", "track": "A", "path": "a.mp3", "source": "old"}]
        with patch.object(hlb, "_load_grid_index", return_value=index), \
             patch.object(hlb, "_old_library_rows", return_value={}), \
             patch.object(hlb, "process_track", return_value={"content_id": "a", "track": "A",
                          "result": "vigente_sin_cambios", "detail": None}), \
             patch.object(hd, "unconsumed_decisions", return_value=[]):
            out = hlb.run_batch(log_dir=self.log_dir)
        self.assertEqual(out["n_unconsumed"], 0)
        self.assertIsNone(out["unconsumed_path"])
        self.assertEqual(list(self.log_dir.glob("*_unconsumed_decisions.log")), [])


class PhaseReplacedNotesTests(unittest.TestCase):
    def test_a_stale_or_conflicting_bar_phrase_answer_becomes_a_note_with_its_reason(self):
        residues = {"compas": {"decision": None, "stale": False},
                    "frase": {"decision": {"answered_at": "2026-11-02T09:55:03"}, "stale": False, "bar_conflict": True}}
        notes = hlb.phase_replaced_notes(residues)
        self.assertEqual([n["kind"] for n in notes], ["frase"])
        self.assertIn("compás que quedó resuelto", notes[0]["reason"])
        residues["frase"]["bar_conflict"] = False
        residues["frase"]["stale"] = True
        self.assertIn("antes de que cambiara", hlb.phase_replaced_notes(residues)[0]["reason"])
        residues["frase"]["stale"] = False
        self.assertEqual(hlb.phase_replaced_notes(residues), [])           # a respected answer is not a note


if __name__ == "__main__":
    unittest.main()
