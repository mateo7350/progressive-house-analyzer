"""The active-rules registry is checked in both directions (see scripts/product/active_rules_v1.py)."""
import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "dev"))
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import active_rules_v1 as ar  # noqa: E402
import rules_claude_md_v1 as gen  # noqa: E402
import rules_graph_v1 as g  # noqa: E402

DEFS = g.definitions()


def entries() -> list[str]:
    found = [k for k in DEFS if k.startswith("review_api:cmd_")]
    return found + [e for e in ar.ENTRY_POINTS]


REACHABLE = g.reachable_names(entries(), DEFS)


def name(function: str) -> str:
    return function.split(":", 1)[1]


def ambiguous(function: str) -> bool:
    """The call graph matches by simple name: two functions called `resolve` cannot be told apart."""
    return sum(1 for k in DEFS if k.split(":", 1)[1] == name(function) and not DEFS[k]["dev"]) > 1


def imported_outside_dev(module: str) -> list[str]:
    found = []
    for p in g.source_files():
        if "scripts/dev" in p.as_posix() or p.stem == module:
            continue
        for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                ([node.module] + [a.name for a in node.names] if isinstance(node, ast.ImportFrom) and node.module else [])
            if module in names:
                found.append(p.stem)
    return found


class RegistryToCode(unittest.TestCase):
    def test_every_rule_function_exists_and_names_are_unique(self):
        self.assertEqual(len({r.function for r in ar.RULES}), len(ar.RULES))
        self.assertEqual(len({r.name for r in ar.RULES}), len(ar.RULES))
        for r in ar.RULES:
            self.assertIn(r.function, DEFS, r.function)

    def test_a_rule_has_its_test_and_the_test_names_the_function(self):
        for r in ar.RULES:
            if r.test is None:
                self.assertEqual(r.status, ar.NOT_WIRED, f"{r.name}: an applied rule needs a test")
                continue
            path = ROOT / r.test
            self.assertTrue(path.is_file(), f"{r.name}: {r.test} does not exist")
            self.assertIn(name(r.function), path.read_text(encoding="utf-8"), f"{r.name}: {r.test} never mentions {name(r.function)}")

    def test_the_caller_really_calls_the_function(self):
        for r in ar.RULES:
            if r.called_by is None:
                self.assertEqual(r.status, ar.NOT_WIRED, f"{r.name}: no caller but it is {r.status}")
                continue
            self.assertIn(r.called_by, DEFS, f"{r.name}: caller {r.called_by} not found")
            self.assertIn(name(r.function), DEFS[r.called_by]["calls"], f"{r.name}: {r.called_by} does not call {name(r.function)}")

    def test_an_applied_rule_is_reachable_from_a_real_entry_point(self):
        for r in ar.RULES:
            if r.status == ar.APPLIED:
                self.assertIn(name(r.function), REACHABLE, f"{r.name} is marked applied but no entry point reaches it")

    def test_a_rule_that_is_not_applied_is_not_reachable(self):
        """If someone wires one, this fails and says to change its status - the document cannot lag the code."""
        for r in ar.RULES:
            if r.status == ar.APPLIED:
                continue
            if ambiguous(r.function):  # same name as another function: fall back to "does anything import its module"
                self.assertEqual(imported_outside_dev(r.function.split(":")[0]), [], f"{r.name}: its module is imported by the app")
            else:
                self.assertNotIn(name(r.function), REACHABLE, f"{r.name} is now reached by the app: mark it {ar.APPLIED}")

    def test_the_old_not_wired_list_and_the_registry_agree(self):
        text = (ROOT / "tests" / "test_no_unused_python.py").read_text(encoding="utf-8")
        for r in ar.RULES:
            if r.status == ar.NOT_WIRED and r.called_by is None and r.function.split(":")[0] in (
                    "grid_offset_review_v1", "kick_anchor_review_v1", "rhythm_jump_rule"):
                self.assertIn(name(r.function), text, f"{r.function} is not wired but test_no_unused_python does not know it")


class CodeToRegistry(unittest.TestCase):
    KNOWN = {r.function for r in ar.RULES} | set(ar.HELPERS)

    def test_helpers_exist_and_are_not_also_rules(self):
        for h in ar.HELPERS:
            self.assertIn(h, DEFS, h)
            self.assertNotIn(h, {r.function for r in ar.RULES}, h)

    def test_every_public_function_of_a_rule_module_is_registered(self):
        for key in sorted(DEFS):
            mod, fn = key.split(":", 1)
            if mod in ar.RULE_MODULES and not fn.startswith("_") and fn != "<module>" and fn[0].islower():
                self.assertIn(key, self.KNOWN, f"{key} is a public function of a rule module: register it as a rule or a helper")

    def test_every_producer_of_flags_and_questions_is_registered(self):
        producers = []
        for p in g.source_files():
            if "scripts/dev" in p.as_posix():
                continue
            tree = ast.parse(p.read_text(encoding="utf-8"))
            for node in tree.body:
                if not isinstance(node, ast.FunctionDef):
                    continue
                calls_flag = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "_flag"
                                 for n in ast.walk(node))
                if node.name != "_flag" and (calls_flag or (node.name.startswith("open_") and node.name.endswith("_questions"))):
                    producers.append(f"{p.stem}:{node.name}")
        self.assertGreater(len(producers), 0)
        covered = self.KNOWN | {r.function for r in ar.RULES}
        # a producer is covered when it is registered, or lives in a registered rule's function (compute_flags)
        missing = [k for k in producers if k not in covered and k not in SUBSUMED_QUESTION_PRODUCERS]
        self.assertEqual(missing, [], "register these (rule or helper) or add them to SUBSUMED_QUESTION_PRODUCERS with the reason")


# The question lists the Review screen shows come from review_questions_v1; each one is a producer of QUESTIONS and
# is surfaced through review_api. They are the questions, not rules: registered here as accepted producers.
SUBSUMED_QUESTION_PRODUCERS = {
    "review_questions_v1:open_compas_questions": "question list: compás",
    "review_questions_v1:open_frase_questions": "question list: frase",
    "review_questions_v1:open_cue_conflict_questions": "question list: cue conflicts",
    "review_questions_v1:open_vocal_questions": "question list: voice",
    "review_questions_v1:open_listen_questions": "question list: listen cards",
    "review_questions_v1:open_dudas_questions": "question list: doubts",
}


class ClaudeMdIsGenerated(unittest.TestCase):
    def test_the_table_in_claude_md_is_the_generated_one(self):
        text = (ROOT / "CLAUDE.md").read_bytes().decode("utf-8").replace("\r\n", "\n")
        self.assertEqual(gen.current_block(text), gen.render(),
                         "CLAUDE.md is out of date: python scripts/dev/rules_claude_md_v1.py --apply")


if __name__ == "__main__":
    unittest.main()
