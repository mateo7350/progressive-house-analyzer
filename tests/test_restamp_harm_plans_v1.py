"""2026-12-07: the one-time migration that applies the (value-free) change of build_harm_plan_v1 - compressed cues now carry
state_scheme "HARM" - to stored plans and re-stamps their code fingerprint, instead of recomputing the whole library."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import harm_plan_store_v1 as hps  # noqa: E402
    import human_decisions_v1 as hd  # noqa: E402
    import restamp_harm_plans_v1 as rs  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv (not .venv-rekordbox-audit)")


OLD, NEW = "old-code-fp", "new-code-fp"


def fp(code):
    return {"content_id": "x", "audio_sha256": "a", "grid_fingerprint": "g", "code_fingerprint": code, "decisions_fingerprint": "d"}


def plan(tagged):
    cue = {"start_seconds": 1.0, "state_bits": "100", "color": "Rojo", "source_runs": [1]}
    if tagged:
        cue["state_scheme"] = "HARM"
    return {"blocked": False, "unified_phase": {}, "projected_cues": [cue], "cue_plan_status": None if tagged else "comprimido"}


class RestampTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        hps.save_plan("plain", plan(True), fp(OLD), self.dir)
        hps.save_plan("compressed", plan(False), fp(OLD), self.dir)
        hps.save_blocked("blocked", {"bar_status": "conflicto"}, fp(OLD), self.dir)
        hps.save_failure("failed", "boom", fp(OLD), self.dir)
        hps.save_plan("elsewhere", plan(True), fp("some-third-code"), self.dir)
        hps.save_plan("current", plan(True), fp(NEW), self.dir)

    def _fp(self, cid):
        return hps.load(cid, self.dir)["fingerprints"]["code_fingerprint"]

    def test_a_dry_run_changes_nothing(self):
        before = {c: json.dumps(hps.load(c, self.dir), sort_keys=True) for c in ("plain", "compressed", "blocked", "failed", "elsewhere", "current")}
        report = rs.restamp_store(OLD, NEW, self.dir, apply=False)
        self.assertEqual(report["restamped"], 3)  # it only COUNTS what it would do
        for c, b in before.items():
            self.assertEqual(json.dumps(hps.load(c, self.dir), sort_keys=True), b, c)

    def test_apply_tags_compressed_cues_and_restamps_only_plans_made_by_the_old_code(self):
        report = rs.restamp_store(OLD, NEW, self.dir, apply=True)
        self.assertEqual((report["restamped"], report["tagged_cues_in_plans"], report["already_current"],
                          report["left_alone_other_code"], report["left_alone_failed"]), (3, 1, 1, 1, 1))
        self.assertEqual([self._fp(c) for c in ("plain", "compressed", "blocked", "current")], [NEW] * 4)
        self.assertEqual(self._fp("elsewhere"), "some-third-code")  # stale for another reason: untouched
        self.assertEqual(self._fp("failed"), OLD)                   # a real failure is never "fixed" here
        self.assertTrue(all(c["state_scheme"] == "HARM" for c in hps.load("compressed", self.dir)["plan"]["projected_cues"]))

    def test_nothing_but_the_scheme_tag_and_the_code_fingerprint_changes(self):
        before = hps.load("compressed", self.dir)
        rs.restamp_store(OLD, NEW, self.dir, apply=True)
        after = hps.load("compressed", self.dir)
        for k in ("audio_sha256", "grid_fingerprint", "decisions_fingerprint", "content_id"):
            self.assertEqual(after["fingerprints"][k], before["fingerprints"][k])
        stripped = [{k: v for k, v in c.items() if k != "state_scheme"} for c in after["plan"]["projected_cues"]]
        self.assertEqual(stripped, before["plan"]["projected_cues"])
        self.assertEqual(after["plan"]["cue_plan_status"], before["plan"]["cue_plan_status"])

    def test_a_blocked_plan_keeps_its_question(self):
        before = hps.load("blocked", self.dir)["blocked_info"]
        rs.restamp_store(OLD, NEW, self.dir, apply=True)
        self.assertEqual(hps.load("blocked", self.dir)["blocked_info"], before)

    def test_running_it_twice_is_harmless(self):
        rs.restamp_store(OLD, NEW, self.dir, apply=True)
        second = rs.restamp_store(OLD, NEW, self.dir, apply=True)
        self.assertEqual(second["restamped"], 0)


class VoiceSliverConflictsMigrationTests(unittest.TestCase):
    """2026-12-07 (2): stored human_vocal_conflicts are re-derived without slivers, and the answers that were only in conflict
    because of a sliver go back to "respetada"."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = Path(self._tmp.name) / "store"
        self.decisions = Path(self._tmp.name) / "decisions"
        sliver_answer = {"start": 84.0, "end": 100.4, "vocal": 1}
        real_answer = {"start": 120.0, "end": 136.0, "vocal": 1}
        plan = {**plan_(True), "human_vocal_conflicts": [
            {"quadrature": 5, "start_seconds": 100.0, "end_seconds": 116.0, "automatic_vocal": 0, "touching_answers": [sliver_answer]},
            {"quadrature": 6, "start_seconds": 116.0, "end_seconds": 132.0, "automatic_vocal": 0, "touching_answers": [real_answer, sliver_answer]}]}
        hps.save_plan("t", plan, fp(OLD), self.store)
        self.d_sliver = hd.record("t", "voz", 0, 84.0, 0, "q", "si", end_seconds=100.4, directory=self.decisions)
        self.d_real = hd.record("t", "voz", 0, 120.0, 0, "q", "si", end_seconds=136.0, directory=self.decisions)
        for d in (self.d_sliver, self.d_real):
            hd.mark_consumption("t", d["decision_id"], "conflicto", self.decisions)

    def _status(self, d):
        return {x["decision_id"]: x["consumed_status"] for x in hd.load("t", self.decisions)}[d["decision_id"]]

    def test_dry_run_counts_but_changes_nothing(self):
        report = rs.restamp_store(OLD, NEW, self.store, apply=False, decisions_dir=self.decisions)
        self.assertEqual((report["vocal_conflicts_before"], report["vocal_conflicts_after"]), (2, 1))
        self.assertEqual(report["voice_answers_released_from_conflict"], 1)
        self.assertEqual(len(hps.load("t", self.store)["plan"]["human_vocal_conflicts"]), 2)
        self.assertEqual((self._status(self.d_sliver), self._status(self.d_real)), ("conflicto", "conflicto"))

    def test_apply_drops_the_sliver_conflict_keeps_the_real_one_and_releases_only_the_sliver_answer(self):
        rs.restamp_store(OLD, NEW, self.store, apply=True, decisions_dir=self.decisions)
        conflicts = hps.load("t", self.store)["plan"]["human_vocal_conflicts"]
        self.assertEqual([c["quadrature"] for c in conflicts], [6])
        self.assertEqual(conflicts[0]["touching_answers"], [{"start": 120.0, "end": 136.0, "vocal": 1}])  # the sliver left the item too
        self.assertEqual(self._status(self.d_sliver), "respetada")
        self.assertEqual(self._status(self.d_real), "conflicto")  # a real conflict keeps its state

    def test_running_it_again_changes_nothing(self):
        rs.restamp_store(OLD, NEW, self.store, apply=True, decisions_dir=self.decisions)
        again = rs.restamp_store(OLD, NEW, self.store, apply=True, decisions_dir=self.decisions)
        self.assertEqual((again["restamped"], again["already_current"], again["voice_answers_released_from_conflict"]), (0, 1, 0))


def plan_(tagged):
    return plan(tagged)


if __name__ == "__main__":
    unittest.main()


class StampOnlyTests(unittest.TestCase):
    """2026-12-10: a change that moves no computed value for most plans (the section-marks phrase vote) only needs the stored
    code fingerprint swapped - without re-running the older migrations (cue tagging, voice-sliver release)."""
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = Path(self._tmp.name) / "store"
        self.decisions = Path(self._tmp.name) / "decisions"
        hps.save_plan("plain", plan(True), fp(OLD), self.store)
        hps.save_plan("compressed", plan(False), fp(OLD), self.store)  # untagged cues: the OLD migration would tag them
        hps.save_plan("voted", plan(True), fp(OLD), self.store)
        hps.save_blocked("blocked", {"bar_status": "conflicto"}, fp(OLD), self.store)
        for tipo, sec in zip(("intro_buildup", "buildup_main", "main_builddown"), (10.0, 40.0, 70.0)):
            hd.record("voted", "seccion", grid_beat_index=0, seconds=sec, plan_origin=0, tipo=tipo, question="q", answer="marcado",
                      directory=self.decisions)

    def _fp(self, cid):
        return hps.load(cid, self.store)["fingerprints"]["code_fingerprint"]

    def test_a_dry_run_reports_and_writes_nothing(self):
        report = rs.restamp_store(OLD, NEW, self.store, apply=False, decisions_dir=self.decisions, stamp_only=True)
        self.assertEqual((report["restamped"], report["needs_recompute"]), (3, ["voted"]))
        self.assertEqual({self._fp(c) for c in ("plain", "compressed", "voted", "blocked")}, {OLD})

    def test_apply_swaps_only_the_fingerprint_and_leaves_tracks_with_section_votes_for_a_recompute(self):
        before = hps.load("compressed", self.store)["plan"]
        rs.restamp_store(OLD, NEW, self.store, apply=True, decisions_dir=self.decisions, stamp_only=True)
        self.assertEqual([self._fp(c) for c in ("plain", "compressed", "blocked")], [NEW] * 3)
        self.assertEqual(self._fp("voted"), OLD)  # stays "desactualizado": the batch recomputes it
        self.assertEqual(hps.load("compressed", self.store)["plan"], before)  # the older migration did NOT run (cues stay untagged)
        self.assertEqual(hps.load("blocked", self.store)["blocked_info"], {"bar_status": "conflicto"})

    def test_only_a_plan_with_a_vocal_quadrature_needs_the_voice_arc_recompute(self):
        self.assertTrue(rs.has_voice({"rows": [{"state_bits": "200"}, {"state_bits": "010"}]}))
        self.assertFalse(rs.has_voice({"rows": [{"state_bits": "200"}, {"state_bits": "000"}]}))
        self.assertFalse(rs.has_voice(None))

    def test_the_compas_change_leaves_only_tracks_with_a_compas_answer_for_a_recompute(self):
        hps.save_plan("answered", plan(True), fp(OLD), self.store)
        hd.record("answered", "compas", grid_beat_index=3, seconds=0.0, plan_origin=0, question="q", answer="si",
                  directory=self.decisions)
        report = rs.restamp_store(OLD, NEW, self.store, apply=True, decisions_dir=self.decisions, stamp_only=True, compas_only=True)
        self.assertEqual(report["needs_recompute"], ["answered"])  # section marks ("voted") do not matter for this change
        self.assertEqual((self._fp("answered"), self._fp("voted"), self._fp("plain")), (OLD, NEW, NEW))

    def test_it_never_touches_a_decision(self):
        path = next(self.decisions.glob("voted.json"))
        raw = path.read_bytes()
        rs.restamp_store(OLD, NEW, self.store, apply=True, decisions_dir=self.decisions, stamp_only=True)
        self.assertEqual(path.read_bytes(), raw)


class CuePlanOnlyTests(unittest.TestCase):
    """2026-12-21: cue_plan_v1 / cue_plan_adapter_v1 joined HARM_CODE_FILES. Only a compressed plan whose stored cues differ
    from what the current compression gives is left for a recompute; every other plan is just re-stamped."""
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = Path(self._tmp.name) / "store"
        stored = {"start_seconds": 309.67, "state_bits": "200"}
        compressed = {**plan(True), "cue_plan_status": "comprimido", "rows": [{"state_bits": "200"}], "projected_cues": [stored]}
        hps.save_plan("same", compressed, fp(OLD), self.store)
        hps.save_plan("moved", compressed, fp(OLD), self.store)
        hps.save_plan("plain", plan(True), fp(OLD), self.store)  # not compressed: the compression never ran for it
        self._real = rs.cpa.compress_harm_quadratures
        self.addCleanup(lambda: setattr(rs.cpa, "compress_harm_quadratures", self._real))

    def _now_gives(self, bits):
        rs.cpa.compress_harm_quadratures = lambda rows, cap: {"status": "comprimido", "cues": [{"start_seconds": 309.670001, "state_bits": bits}]}

    def test_a_compressed_plan_that_the_current_compression_does_not_move_is_only_restamped(self):
        self._now_gives("200")
        report = rs.restamp_store(OLD, NEW, self.store, apply=True, stamp_only=True, cue_plan_only=True)
        self.assertEqual((report["needs_recompute"], report["restamped"]), ([], 3))

    def test_a_compressed_plan_whose_colour_would_change_is_left_stale_for_a_recompute(self):
        self._now_gives("100")
        report = rs.restamp_store(OLD, NEW, self.store, apply=True, stamp_only=True, cue_plan_only=True)
        self.assertEqual(sorted(report["needs_recompute"]), ["moved", "same"])
        self.assertEqual(hps.load("same", self.store)["fingerprints"]["code_fingerprint"], OLD)
        self.assertEqual(hps.load("plain", self.store)["fingerprints"]["code_fingerprint"], NEW)

    def test_the_colour_code_files_are_part_of_the_plan_fingerprint(self):
        import track_fingerprint_v1 as tf
        self.assertIn("scripts/product/cue_plan_v1.py", tf.HARM_CODE_FILES)
        self.assertIn("scripts/product/cue_plan_adapter_v1.py", tf.HARM_CODE_FILES)
