"""2026-11-02 (plan A4, cierre): build_harm_plan_v1.py, unified_phase_v1.py and the single-gate flag
emission in review_flags.compute_flags() must never import or call evaluate_phrase_rule() (the old,
separate time/snap-based phrase mechanism) or any of the other now-superseded paths
(snap_cues_to_downbeat/_canonical_shift/track_plan_v1._fallback). PHRASE_UNCERTAIN/PHRASE_NO_ANCHOR must
come directly from unified_phase_v1's own phrase_status, with no external gate - this is a static,
permanent guard against that old path quietly creeping back in."""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OLD_NAMES = ("evaluate_phrase_rule", "snap_cues_to_downbeat", "_canonical_shift")

# 2026-11-02 (Paso b): the whole old write path review_api.py was wired to before B7 - deleted in one piece
# (rekordbox_sync.decide_track/inspect_track/run_write/run_dry_run/eligibility/state_errors/
# source_color_mismatch/onset_adjusted_plan, review_flags.evaluate_phrase_rule, track_plan_v1's whole module
# incl. resolve_cue_positions/advance_past_intro_noise, vq.apply_to_plan, review_api's own all_plans/
# _phase_table). review_api.py now routes exclusively through harm_review_v1/harm_plan_store_v1 - this must
# never quietly creep back in either.
REVIEW_API_OLD_NAMES = (
    "decide_track", "inspect_track", "evaluate_phrase_rule", "snap_cues_to_downbeat", "_canonical_shift",
    "apply_to_plan", "run_write", "run_dry_run", "all_plans", "_phase_table", "resolve_cue_positions",
    "advance_past_intro_noise", "eligibility", "state_errors", "source_color_mismatch", "onset_adjusted_plan",
)


def _source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class NoOldPhrasePathsTests(unittest.TestCase):
    def test_build_harm_plan_v1_never_mentions_the_old_names(self):
        src = _source(ROOT / "scripts" / "product" / "build_harm_plan_v1.py")
        for name in OLD_NAMES:
            # allow it inside a string/comment that is explicitly explaining why NOT to use it (contains
            # "never"/"nunca" nearby) - but never as an actual identifier use (import, call).
            tree = ast.parse(src)
            calls_or_imports = [n for n in ast.walk(tree)
                                if (isinstance(n, ast.Name) and n.id == name)
                                or (isinstance(n, ast.Attribute) and n.attr == name)
                                or (isinstance(n, (ast.Import, ast.ImportFrom))
                                    and any(getattr(a, "name", "") == name for a in n.names))]
            self.assertEqual(calls_or_imports, [], f"{name} must not be imported or called from build_harm_plan_v1.py")

    def test_unified_phase_v1_never_mentions_the_old_names_as_code(self):
        src = _source(ROOT / "scripts" / "product" / "unified_phase_v1.py")
        tree = ast.parse(src)
        for name in OLD_NAMES:
            calls_or_imports = [n for n in ast.walk(tree)
                                if (isinstance(n, ast.Name) and n.id == name)
                                or (isinstance(n, ast.Attribute) and n.attr == name)
                                or (isinstance(n, (ast.Import, ast.ImportFrom))
                                    and any(getattr(a, "name", "") == name for a in n.names))]
            self.assertEqual(calls_or_imports, [], f"{name} must not be imported or called from unified_phase_v1.py")

    def test_resolve_has_no_phrase_rule_ok_parameter(self):
        src = _source(ROOT / "scripts" / "product" / "unified_phase_v1.py")
        tree = ast.parse(src)
        resolve_fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "resolve")
        arg_names = [a.arg for a in resolve_fn.args.args + resolve_fn.args.kwonlyargs]
        self.assertNotIn("phrase_rule_ok", arg_names)

    def test_build_harm_plan_has_no_phrase_rule_ok_parameter(self):
        src = _source(ROOT / "scripts" / "product" / "build_harm_plan_v1.py")
        tree = ast.parse(src)
        fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "build_harm_plan")
        arg_names = [a.arg for a in fn.args.args + fn.args.kwonlyargs]
        self.assertNotIn("phrase_rule_ok", arg_names)

    def test_compute_flags_function_body_never_calls_evaluate_phrase_rule(self):
        """compute_flags() (the real single-gate flag emission today - review_flags.py) must derive
        PHRASE_* severity from plan["unified_phase"]'s own phrase_status/severity, never by calling
        evaluate_phrase_rule() itself - that function may still exist in the module for the OLD, separate
        write-path fallback (rekordbox_sync.py), but compute_flags()'s own body must not call it."""
        src = _source(ROOT / "scripts" / "rekordbox_writers" / "review_flags.py")
        tree = ast.parse(src)
        fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "compute_flags")
        calls = [n.func.id for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
        self.assertNotIn("evaluate_phrase_rule", calls)

    def test_review_api_never_mentions_any_old_write_path_name(self):
        """review_api.py (the screen's own API) must route exclusively through harm_review_v1/
        harm_plan_store_v1 - none of the old write path's names (deleted whole in Paso b, 2026-11-02) may
        reappear as a real identifier use (import, call, attribute access). Comments mentioning them by name
        to explain the history are fine; only live code is checked, via the AST."""
        src = _source(ROOT / "scripts" / "rekordbox_writers" / "review_api.py")
        tree = ast.parse(src)
        for name in REVIEW_API_OLD_NAMES:
            calls_or_imports = [n for n in ast.walk(tree)
                                if (isinstance(n, ast.Name) and n.id == name)
                                or (isinstance(n, ast.Attribute) and n.attr == name)
                                or (isinstance(n, (ast.Import, ast.ImportFrom))
                                    and any(getattr(a, "name", "") == name for a in n.names))]
            self.assertEqual(calls_or_imports, [], f"{name} must not be imported or called from review_api.py")


if __name__ == "__main__":
    unittest.main()
