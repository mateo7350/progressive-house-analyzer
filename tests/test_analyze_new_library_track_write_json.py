"""write_json's atomicity fix (2026-10-07, analysis queue hardening) - scripts/product/analyze_new_library_track_v1.py.

Imports the real module (same heavy deps librosa/pyloudnorm/scipy the production script itself needs) - run under
the main .venv:
    .venv/Scripts/python.exe -m unittest tests.test_analyze_new_library_track_write_json -v
Never touches data/ - every path here is inside a tempfile.TemporaryDirectory().
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "scripts" / "product"), str(Path(__file__).resolve().parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    import analyze_new_library_track_v1 as analyze  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv (not .venv-rekordbox-audit)")


class WriteJsonAtomicityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "stage.json"

    def test_a_normal_write_leaves_no_tmp_file_behind(self):
        analyze.write_json(self.path, {"stage": "beat_anchor", "beat_count": 834})
        self.assertTrue(self.path.is_file())
        self.assertFalse(self.path.with_suffix(".json.tmp").exists())
        self.assertEqual(analyze.read_json(self.path), {"stage": "beat_anchor", "beat_count": 834})

    def test_a_failure_between_tmp_write_and_replace_leaves_the_original_untouched(self):
        """Simulates the real crash window write_json is meant to close: the .tmp write finishes, but the
        rename never happens (process killed/power cut right there) - read_json must still see the OLD,
        complete file, never nothing and never a half-written one."""
        analyze.write_json(self.path, {"stage": "beat_anchor", "version": 1})
        with mock.patch.object(Path, "replace", side_effect=OSError("simulated crash before replace()")):
            with self.assertRaises(OSError):
                analyze.write_json(self.path, {"stage": "beat_anchor", "version": 2})
        # The old, complete version is exactly what a cache-check (`if cache and not force`) would still find.
        self.assertEqual(analyze.read_json(self.path), {"stage": "beat_anchor", "version": 1})
        # The .tmp file is the only thing left half-done - read_json never looks at it, so it can never be
        # mistaken for a finished stage.
        self.assertTrue(self.path.with_suffix(".json.tmp").exists())

    def test_a_truncated_tmp_file_never_overwrites_the_real_path_since_replace_never_ran(self):
        """What a genuine OS crash mid tmp.write_text() leaves: a corrupt/partial .tmp, `path` itself
        untouched - read_json on `path` is exactly as if write_json had never been called."""
        tmp_path = self.path.with_suffix(".json.tmp")
        tmp_path.write_text('{"stage": "harmonic", "incompl', encoding="utf-8")  # deliberately truncated
        self.assertFalse(self.path.exists())
        self.assertIsNone(analyze.read_json(self.path))  # a cache-check sees this as "not cached" - safe to redo


if __name__ == "__main__":
    unittest.main()
