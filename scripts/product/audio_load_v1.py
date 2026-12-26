"""The decoded audio of the track being calculated, read once: the kick search, the harmony analysis and the anchors of
one run all take it from here."""
from __future__ import annotations

import os
from functools import lru_cache

import librosa


@lru_cache(maxsize=1)  # one track: a run over the whole library never holds more than the one it is on
def _decoded(path: str, size: int, mtime_ns: int):
    y, sr = librosa.load(path, sr=None, mono=True)
    y.setflags(write=False)  # shared by several readers: none may change it
    return y, sr


def load(path) -> tuple:
    """librosa.load(path, sr=None, mono=True), remembered while the file keeps its size and date."""
    try:
        st = os.stat(path)
    except OSError:  # not a plain file: librosa says what is wrong with it, nothing is remembered
        return librosa.load(path, sr=None, mono=True)
    return _decoded(str(path), st.st_size, st.st_mtime_ns)
