"""How much work one command did, so speed can be checked by counting instead of by the clock: audio files read whole,
times the Rekordbox base was opened, tracks recalculated, list rows built and lists built.

Off unless PHA_COUNTERS names a file: then each command appends one JSON line to it.
"""
from __future__ import annotations

import collections
import contextlib
import json
import os
import time

ENV = "PHA_COUNTERS"
NAMES = ("audio_read", "rekordbox_open", "row_built", "row_reused", "list_built", "track_recalculated")
COUNTS: collections.Counter = collections.Counter()


def count(name: str, n: int = 1) -> None:
    COUNTS[name] += n


@contextlib.contextmanager
def command(name: str):
    """Counts of one command, whether it runs in its own process or in the long-lived one."""
    before = collections.Counter(COUNTS)
    start = time.perf_counter()
    try:
        yield
    finally:
        target = os.environ.get(ENV)
        if target:
            line = {"command": name, "seconds": round(time.perf_counter() - start, 2),
                    **{k: COUNTS[k] - before[k] for k in NAMES}}
            try:
                with open(target, "a", encoding="utf-8") as f:
                    f.write(json.dumps(line) + "\n")
            except OSError:
                pass  # counting must never break a command
