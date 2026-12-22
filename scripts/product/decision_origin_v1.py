"""Where a saved decision came from (2026-12-11): "pantalla" (a person on the app), "test" or "script" (anything else, e.g. a
one-time migration). A "test" decision is REFUSED by the real store: fake answers have reached mate's data more than once.

A decision is "test" when a test runner is running (or started this process), when this is a sandbox, or when the screen
request came from an automated browser. A sandbox copy of the project (PHA_SANDBOX_DIR = its own root) keeps accepting them:
its data/ is not the real one."""
from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from pathlib import Path
from plan_texts_v1 import PTXT  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PANTALLA, TEST, SCRIPT = "pantalla", "test", "script"
SCREEN_ENV = "PHA_DECISION_ORIGIN"      # set by the app's own entry point (review_api)
CHILD_OF_TEST_ENV = "PHA_DECISION_TEST"  # inherited by processes a test starts
_automated = False


class TestDecisionInRealStore(RuntimeError):
    pass


def _under_test_runner() -> bool:
    main = sys.modules.get("__main__")
    name = getattr(getattr(main, "__spec__", None), "name", "") or ""
    script = Path(sys.argv[0]).name if sys.argv and sys.argv[0] else ""
    return name.split(".")[0] in ("unittest", "pytest") or script.startswith("test_") or "pytest" in sys.modules


if _under_test_runner():
    os.environ[CHILD_OF_TEST_ENV] = "1"


def opt_in_real_data() -> None:
    """The app's entry points call this to use the real data/ folder. Not inside a test: a test that merely imports one
    of them must not point the rest of its process at mate's data (it did: write locks and intent logs landed there)."""
    if os.environ.get(CHILD_OF_TEST_ENV) != "1" and not _under_test_runner():
        os.environ["PHA_REAL_DATA_ACCESS"] = "1"


def current() -> str:
    if (_automated or os.environ.get(CHILD_OF_TEST_ENV) == "1" or os.environ.get("PHA_TEST_RUN") == "1"
            or os.environ.get("PHA_SANDBOX_DIR") or _under_test_runner()):
        return TEST
    return os.environ.get(SCREEN_ENV) or SCRIPT


@contextmanager
def screen_request(automated: bool):
    """Wraps one request of the app: ``automated`` = the browser said it is driven by a program (navigator.webdriver)."""
    global _automated
    before, _automated = _automated, bool(automated)
    try:
        yield
    finally:
        _automated = before


def is_real_store(directory: Path) -> bool:
    sandbox = os.environ.get("PHA_SANDBOX_DIR")
    if sandbox and Path(sandbox).resolve() == ROOT:
        return False
    return Path(directory).resolve().is_relative_to(ROOT / "data")


def check(directory: Path, origin: str | None = None) -> str:
    """The origin to store with a write to ``directory``; raises when a test would reach the real store."""
    origin = origin or current()
    if origin == TEST and is_real_store(directory):
        raise TestDecisionInRealStore(PTXT.decision_origin_v1.esta_respuesta_viene_de_una)
    return origin
