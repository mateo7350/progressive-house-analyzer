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


if __name__ == "__main__":
    unittest.main()
