"""Permanent check for code nobody calls (vulture). A new finding fails: delete it, or list it here with its reason.
An entry that vulture no longer reports fails too, so the list cannot rot.
"""
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FROZEN_SRC = "src/ is frozen (CLAUDE.md)"
FINGERPRINT = "in the plans' code fingerprint: deleting it stales every stored plan, needs mate's OK"
KEPT = "kept on purpose (CLAUDE.md: built and tested, wired to nothing)"
EVIDENCE = "frozen evidence: record of how a past result was built"
TESTS_ONLY = "design/report helper only its tests call"
NOT_WIRED = "review rule that nothing in the app calls: wire it or delete it, mate's decision"
NOT_DEAD = "false positive: set on a library object, or part of the test double's interface"

# whole files or folders, by reason
BY_PATH = {
    "src/": FROZEN_SRC,
    "scripts/frozen_evidence/": EVIDENCE,
    "scripts/product/build_harm_plan_v1.py": FINGERPRINT,
    "scripts/product/cue_times_v1.py": FINGERPRINT,
    "scripts/product/harmonic_compat_color_v1.py": FINGERPRINT,
    "scripts/product/vocal_conflict_policy_v1.py": FINGERPRINT,
    "scripts/product/blind_test_v1.py": KEPT,
    "scripts/product/loop_repetition_grouping_v1.py": KEPT,
}
# one name in one file
BY_NAME = {
    ("scripts/product/kick_anchor_review_v1.py", "compute_kick_anchor_unconfirmed"): NOT_WIRED,
    ("scripts/product/grid_offset_review_v1.py", "review"): NOT_WIRED,
    ("scripts/product/rhythm_kick_floor.py", "kick_filter_windows"): NOT_WIRED,
    ("scripts/product/rhythm_kick_floor.py", "load_other_bands"): NOT_WIRED,
    ("scripts/product/rhythm_jump_rule.py", "rhythm_edges"): NOT_WIRED,
    ("scripts/product/cue_budget_v1.py", "cost"): TESTS_ONLY,
    ("scripts/product/pair_risk_v1.py", "describe"): TESTS_ONLY,
    ("scripts/dev/make_gate_sandbox_v1.py", "sandbox_env"): TESTS_ONLY,
    ("scripts/dev/backfill_memory_cue_ids_v1.py", "_adapter"): NOT_DEAD,
    ("scripts/product/export_beatgrid_from_rekordbox_pqtz_v1.py", "autoflush"): NOT_DEAD,
    ("scripts/rekordbox_readers/export_rekordbox_waveform_for_trainer_v1.py", "autoflush"): NOT_DEAD,
    ("scripts/rekordbox_writers/review_api.py", "autoflush"): NOT_DEAD,
    ("scripts/product/rekordbox_adapter_v1.py", "is_rekordbox_open"): NOT_DEAD,
    ("scripts/product/rekordbox_adapter_v1.py", "FakeRekordboxAdapter"): NOT_DEAD,
    ("scripts/product/rekordbox_adapter_v1.py", "seed_cues"): NOT_DEAD,
    ("scripts/product/rekordbox_adapter_v1.py", "seed_hot_cues"): NOT_DEAD,
    ("scripts/product/rekordbox_adapter_v1.py", "set_rekordbox_open"): NOT_DEAD,
    ("scripts/dev/loop_listening_v1.py", "do_POST"): NOT_DEAD,
    ("scripts/dev/loop_listening_v1.py", "log_message"): NOT_DEAD,
    ("scripts/dev/rules_graph_v1.py", "definitions"): TESTS_ONLY,
    ("scripts/dev/rules_graph_v1.py", "reachable_names"): TESTS_ONLY,
    ("scripts/dev/rules_graph_v1.py", "direct_callers"): TESTS_ONLY,
    ("scripts/product/loop_playlists_v1.py", "describe_warning"): TESTS_ONLY,
    ("scripts/product/loop_playlists_v1.py", "playlists_to_create"): TESTS_ONLY,
}
# asked to the interpreter that will run it: inside a suite, other tests add the other environment's paths to sys.path
HAS_VULTURE = subprocess.run([sys.executable, "-m", "vulture", "--version"], capture_output=True).returncode == 0
FINDING = re.compile(r"(.+?):\d+: unused (\w+) '(\w+)'")


def unreferenced_constant(name: str) -> bool:
    """vulture does not read the tests, and reports every dataclass field as a variable: a variable counts only if it is
    a CONSTANT whose name appears nowhere but where it is defined."""
    if not name.lstrip("_").isupper():
        return False
    word = re.compile(rf"\b{name}\b")
    return sum(len(word.findall(p.read_text(encoding="utf-8", errors="replace")))
               for base in ("scripts", "tests", "src") for p in (ROOT / base).rglob("*.py")) <= 1


@unittest.skipUnless(HAS_VULTURE, "vulture is not installed in this environment (requirements-dev.txt)")
class UnusedPythonTests(unittest.TestCase):
    def test_nothing_new_is_left_without_a_caller(self):
        out = subprocess.run([sys.executable, "-m", "vulture", "scripts", "src", "--exclude", "research_archive"],
                             cwd=ROOT, capture_output=True, text=True, encoding="utf-8").stdout
        found = {(m[1].replace("\\", "/"), m[3]) for m in map(FINDING.match, out.splitlines()) if m and (m[2] != "variable" or unreferenced_constant(m[3]))}
        self.assertTrue(found, "vulture reported nothing at all: the check is not running")
        new = sorted(f for f in found if f not in BY_NAME and not any(f[0].startswith(p) for p in BY_PATH))
        self.assertEqual(new, [], "code nobody calls")
        stale = sorted(k for k in BY_NAME if k not in found) + sorted(p for p in BY_PATH if not any(f.startswith(p) for f, _ in found))
        self.assertEqual(stale, [], "listed here but no longer reported")


if __name__ == "__main__":
    unittest.main()
