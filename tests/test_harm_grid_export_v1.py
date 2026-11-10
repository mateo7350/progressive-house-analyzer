"""F16 (2026-11-10): regression test for the circular import between review_api.py and
harm_grid_export_v1.py. review_api.py needs harm_grid_export_v1 (for cmd_fix_grid's "corregí la grilla"
path); harm_grid_export_v1.py's own export_all() needs review_api/forgotten_tracks (to reuse
known_tracks()/dedupe rather than re-deriving them). The fix was moving those two imports from
harm_grid_export_v1's module level into the lazy body of export_all() itself - this must stay true, in
either import order, under a REAL interpreter (sys.modules caching inside one already-running test
process could hide a regression if either module happened to be imported earlier by another test file in
the same run)."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import pyrekordbox  # noqa: F401
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv-rekordbox-audit (not .venv)")


def _run(code: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", "-c", code], cwd=str(ROOT),
                          capture_output=True, text=True, timeout=30)


class CircularImportRegressionTests(unittest.TestCase):
    def test_review_api_first_then_harm_grid_export_v1(self):
        code = ("import sys; sys.path.insert(0, 'scripts/rekordbox_writers'); "
               "sys.path.insert(0, 'scripts/product'); "
               "import review_api; import harm_grid_export_v1")
        result = _run(code)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_harm_grid_export_v1_first_then_review_api(self):
        code = ("import sys; sys.path.insert(0, 'scripts/rekordbox_writers'); "
               "sys.path.insert(0, 'scripts/product'); "
               "import harm_grid_export_v1; import review_api")
        result = _run(code)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_harm_grid_export_v1_alone_does_not_eagerly_import_review_api_or_forgotten_tracks(self):
        # static guard: export_one()/export_single() (the single-track path review_api.py calls) must stay
        # importable without pulling review_api/forgotten_tracks at module level - that dependency belongs
        # ONLY inside export_all()'s own body.
        source = (ROOT / "scripts" / "product" / "harm_grid_export_v1.py").read_text(encoding="utf-8")
        import ast
        tree = ast.parse(source)
        module_level_names = set()
        for node in tree.body:  # top-level statements only, not inside any function
            if isinstance(node, ast.Import):
                module_level_names.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                module_level_names.add(node.module)
        self.assertNotIn("review_api", module_level_names)
        self.assertNotIn("forgotten_tracks", module_level_names)


if __name__ == "__main__":
    unittest.main()
