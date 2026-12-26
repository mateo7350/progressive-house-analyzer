"""The real stages of calculating a track, as the app shows them: one line on stderr when each starts and ends (stdout
carries the answer). Read by the dev server (frontend/devserver/harmPlanPoller.ts). No dependencies: both venvs use it."""
from __future__ import annotations

import json
import sys
import time
from contextlib import contextmanager

PREFIX = "PHA_STAGE "  # the stages, in the order they run: leer, colores, grilla, cues


def _line(content_id: str, stage: str, state: str, seconds: float | None = None) -> None:
    doc = {"contentId": str(content_id), "stage": stage, "state": state}
    if seconds is not None:
        doc["seconds"] = round(seconds, 1)
    print(PREFIX + json.dumps(doc), file=sys.stderr, flush=True)


@contextmanager
def stage(content_id: str, name: str):
    """Says the stage started and, only if it ran to the end, how long it took."""
    _line(content_id, name, "start")
    started = time.perf_counter()
    yield
    _line(content_id, name, "done", time.perf_counter() - started)
