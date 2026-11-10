"""Shared helper (E15, 2026-11-10): this repo splits dependencies across two venvs - .venv has
librosa/soundfile/pytest but not pyrekordbox/sqlalchemy, .venv-rekordbox-audit is the inverse. A test
module that needs a package only one venv has must skip cleanly when collected under the other, not fail
collection with 17+ bogus "errors" every run.

Deliberately NOT done by raising SkipTest directly at module-import time (e.g. before the risky import):
that only skips cleanly when run via ``unittest discover`` - plain ``python -m unittest tests.test_x``
(the form CLAUDE.md's own targeted-test command uses) routes through TestLoader.loadTestsFromName, which
catches bare ImportError but NOT SkipTest, so it would crash instead of skip (verified empirically before
choosing this design). setUpModule() raising SkipTest is a core unittest fixture, honored identically by
both invocation styles - so the pattern here is: wrap the risky import in try/except, keep the module
importable either way, and let setUpModule() decide whether to skip. The real test bodies referencing the
unavailable names are safe either way, since function bodies aren't executed until a test actually runs,
and setUpModule() raises before that.

Usage, once per guarded test file:

    try:
        from src.audio_loader import load_audio
        _MISSING_DEP = None
    except ImportError as e:
        _MISSING_DEP = str(e)

    from venv_guard import skip_module_if_missing

    def setUpModule():
        skip_module_if_missing(_MISSING_DEP, ".venv (not .venv-rekordbox-audit)")
"""
import unittest


def skip_module_if_missing(missing_dep_error: str | None, venv_hint: str) -> None:
    if missing_dep_error:
        raise unittest.SkipTest(f"{missing_dep_error} - run under {venv_hint}")
