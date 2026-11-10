"""Thin unittest wrapper around test_harmonic_compat_color_v1.py's plain test_* functions, so `python -m unittest
discover -s tests` picks them up too (pytest-style functions otherwise invisible to unittest discovery)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_harmonic_compat_color_v1 as spec  # noqa: E402
from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(spec._MISSING_DEP, ".venv (not .venv-rekordbox-audit)")


class HarmonicCompatColorUnificationTests(unittest.TestCase):
    pass


def _make(name, fn):
    def _run(self):
        fn()
    _run.__name__ = name
    return _run


for _name in dir(spec):
    if _name.startswith("test_"):
        setattr(HarmonicCompatColorUnificationTests, _name, _make(_name, getattr(spec, _name)))


if __name__ == "__main__":
    unittest.main()
