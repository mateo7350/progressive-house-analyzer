"""The two candidate voice-conflict policies are PREPARED, NOT APPLIED (waiting on the listening test)."""
import re
import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import vocal_conflict_policy_v1 as vcp  # noqa: E402
import decision_visibility_v1 as dv  # noqa: E402


class ClassificationTests(unittest.TestCase):
    def test_roce_intermedio_sustancial_boundaries(self):
        W = (100.0, 116.0)  # 16 s = 32 pulses
        self.assertEqual(vcp.classify_overlap(*W, 84.0, 100.99), vcp.ROCE)           # 0.99 s
        self.assertEqual(vcp.classify_overlap(*W, 84.0, 101.0), vcp.INTERMEDIO)      # exactly 1 s counts
        self.assertEqual(vcp.classify_overlap(*W, 100.0, 111.9), vcp.INTERMEDIO)     # 11.9 s < 12 s (75%)
        self.assertEqual(vcp.classify_overlap(*W, 100.0, 112.0), vcp.SUSTANCIAL)     # 12 s = 24 of 32 pulses
        self.assertEqual(vcp.classify_overlap(*W, 90.0, 130.0), vcp.SUSTANCIAL)


class ConstantsAreInSyncTests(unittest.TestCase):
    def test_the_roce_threshold_equals_the_plan_builders(self):
        try:
            import build_harm_plan_v1 as bhp  # needs librosa: only the .venv has it
        except ImportError:
            self.skipTest("build_harm_plan_v1 not importable here (.venv, not .venv-rekordbox-audit)")
        self.assertEqual(vcp.MIN_CONFLICT_OVERLAP_SECONDS, bhp.MIN_CONFLICT_OVERLAP_SECONDS)


class PolicyATests(unittest.TestCase):
    W = (100.0, 116.0)

    def test_inherited_when_the_answers_cover_75_percent_with_one_verdict(self):
        self.assertEqual(vcp.policy_a_inherited_vocal(*self.W, [{"start": 104.0, "end": 130.0, "vocal": 1}]), 1)
        self.assertEqual(vcp.policy_a_inherited_vocal(*self.W, [{"start": 100.0, "end": 106.0, "vocal": 0}, {"start": 106.0, "end": 113.0, "vocal": 0}]), 0)

    def test_not_inherited_below_75_percent_or_with_mixed_verdicts_or_only_slivers(self):
        self.assertIsNone(vcp.policy_a_inherited_vocal(*self.W, [{"start": 108.0, "end": 130.0, "vocal": 1}]))   # 8 s
        self.assertIsNone(vcp.policy_a_inherited_vocal(*self.W, [{"start": 100.0, "end": 108.0, "vocal": 1}, {"start": 108.0, "end": 116.0, "vocal": 0}]))
        self.assertIsNone(vcp.policy_a_inherited_vocal(*self.W, [{"start": 84.0, "end": 100.5, "vocal": 1}]))

    def test_the_old_answer_is_shown_as_context_in_the_persons_own_terms(self):
        self.assertEqual(vcp.old_answer_context({"start": 130.0, "end": 146.0, "vocal": 1}, "2026-09-28T10:00:00"), "el 28/9 dijiste «hay voz» en 2:10–2:26")
        self.assertEqual(vcp.old_answer_context({"start": 130.0, "end": 146.0, "vocal": 0}, None), "dijiste «no hay voz» en 2:10–2:26")

    def test_only_an_intermediate_conflict_becomes_a_dudas_question(self):
        inter = {"quadrature": 5, "start_seconds": 100.0, "end_seconds": 116.0, "automatic_vocal": 0, "touching_answers": [{"start": 108.0, "end": 124.0, "vocal": 1}]}
        q = vcp.policy_a_question("1", inter, {(108.0, 124.0): {"answered_at": "2026-09-28T10:00:00"}})
        self.assertEqual((q["kind"], q["quadrature"], q["current_vocal"]), ("voz", 5, 0))
        self.assertIn("el 28/9 dijiste «hay voz» en 1:48–2:04", q["context"])
        sustained = {**inter, "touching_answers": [{"start": 100.0, "end": 116.0, "vocal": 1}]}
        self.assertIsNone(vcp.policy_a_question("1", sustained, {}))   # inherited, not asked


class PolicyBTests(unittest.TestCase):
    def test_a_replaced_answer_is_kept_visible_and_the_input_is_untouched(self):
        d = {"decision_id": "x", "kind": "voz", "closes": True, "consumed_status": "conflicto", "answer": "si"}
        r = vcp.policy_b_replacement(d, now=datetime(2026, 12, 7, 12, 0, 0))
        self.assertEqual(r["replaced_reason"], vcp.REPLACED_REASON)
        self.assertNotIn("replaced_reason", d)
        self.assertEqual(dv.destination_of(r, {"plan": {}}), dv.REPLACED)  # the invariant accepts it as a visible destination


class LegacyResolutionTests(unittest.TestCase):
    """The final policy table (2026-12-07), one cell per row."""

    def test_the_table(self):
        r = vcp.legacy_resolution
        self.assertEqual(r(0.05, 1, 0), vcp.REPLACE)
        self.assertEqual(r(0.2999, 1, 0), vcp.REPLACE)
        self.assertEqual(r(0.30, 1, 0), vcp.ASK)
        self.assertEqual(r(0.35, 1, 0), vcp.ASK)
        self.assertEqual(r(0.45, 0, 1), vcp.ASK)
        self.assertEqual(r(0.50, 0, 1), vcp.ASK)
        self.assertEqual(r(0.80, 0, 1), vcp.ASK)
        for agrees in ((0.05, 0, 0), (0.9, 1, 1), (0.35, 0, 0), (0.45, 1, 1)):
            self.assertIsNone(r(*agrees))
        self.assertIsNone(r(None, 1, 0))  # no coverage evidence: no policy

    def test_the_zone_is_the_doubt_zone_dudas_already_uses(self):
        import review_questions_v1 as rq
        self.assertAlmostEqual(vcp.DOUBT_LOW, 0.40 - rq.VOCAL_UNCERTAIN_MARGIN)
        self.assertAlmostEqual(vcp.DOUBT_HIGH, 0.40 + rq.VOCAL_UNCERTAIN_MARGIN)


class WiredWhereIntendedTests(unittest.TestCase):
    def test_only_the_intended_modules_import_the_policy(self):
        """Applied 2026-12-07 after the listening test: the plan builder (decides), the batch (marks the legacy answers and their
        consumption), Dudas (asks) and the listening-prep script. Nothing else gets a second copy of the thresholds."""
        allowed = {"vocal_conflict_policy_v1.py", "prepare_voz_listening_v1.py", "build_harm_plan_v1.py",
                   "harm_library_batch_v1.py", "review_questions_v1.py"}
        offenders = []
        for sub in ("scripts", "src"):
            for path in (ROOT / sub).rglob("*.py"):
                if path.name in allowed or ".venv" in path.parts:
                    continue
                if re.search(r"^\s*(import|from)\s+vocal_conflict_policy_v1\b", path.read_text(encoding="utf-8", errors="ignore"), re.M):
                    offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
