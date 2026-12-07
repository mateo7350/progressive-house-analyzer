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


if __name__ == "__main__":
    unittest.main()
