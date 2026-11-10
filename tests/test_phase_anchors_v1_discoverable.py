"""Thin unittest wrapper around test_phase_anchors_v1.py's plain test_* functions, so `python -m unittest
discover -s tests` picks them up too (that file is run as given, pytest-style, body untouched - this wrapper
only calls into it, it never re-implements or edits a single assertion)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_phase_anchors_v1 as spec  # noqa: E402


class PhaseAnchorsSpecTests(unittest.TestCase):
    pass


def _make(name, fn):
    def _run(self):
        fn()
    _run.__name__ = name
    return _run


for _name in dir(spec):
    if _name.startswith("test_"):
        setattr(PhaseAnchorsSpecTests, _name, _make(_name, getattr(spec, _name)))


if __name__ == "__main__":
    unittest.main()
