"""Verificaciones de local_marker.py (diseño de Opus, 2026-10-18, usado tal cual como especificación ejecutable).
Correr con: python3 -m pytest -q, o vía tests/test_local_marker_v1_discoverable.py para `python -m unittest
discover`. NO MODIFICAR estos cuerpos de test - solo el import cambia (scripts/product/local_marker_v1.py y
scripts/product/phase_anchors_v1.py en vez de los originales) para integrarlo al resto del código de producción."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from local_marker_v1 import make_corroborator  # noqa: E402
from phase_anchors_v1 import find_kick_anchors  # noqa: E402

SR, BPM, N = 22050, 124, 64
SPB = 60 / BPM
BEATS = np.arange(N) * SPB


def synth(kick_from, bass_from, gap=(16, None), crash_at=None, bass_always=False):
    y = np.zeros(int((N + 1) * SPB * SR))
    t_k = np.arange(int(0.18 * SR)) / SR
    kick = np.sin(2 * np.pi * (45 + 60 * np.exp(-t_k * 30)) * t_k) * np.exp(-t_k * 18)
    gap_end = kick_from
    for j in range(N):
        if gap[0] <= j < gap_end:
            continue                                  # breakdown sin kick
        s = int(BEATS[j] * SR); y[s:s + len(kick)] += kick
    t = np.arange(len(y)) / SR
    bass = 0.3 * np.sin(2 * np.pi * 82.4 * t)
    if not bass_always:
        bass[: int(BEATS[bass_from] * SR)] *= 0.0
        bass[int(BEATS[16] * SR): int(BEATS[bass_from] * SR)] = 0.0
    y += bass
    rng = np.random.default_rng(0)
    y += 0.002 * rng.normal(size=len(y))
    if crash_at is not None:
        s = int(BEATS[crash_at] * SR); n = int(1.5 * SR)
        y[s:s + n] += 0.2 * rng.normal(size=n) * np.exp(-np.arange(n) / SR * 2)
    return y


def kicks_of(kick_from, gap_start=16):
    return np.array([BEATS[j] for j in range(N) if not (gap_start <= j < kick_from)])


def test_bass_and_kick_return_together_is_anchor():
    y = synth(kick_from=32, bass_from=32)
    a = find_kick_anchors(BEATS, kicks_of(32), corroborate=make_corroborator(y, SR, BEATS))
    assert [x.beat for x in a] == [32]


def test_pickup_kicks_two_beats_early_is_rejected():
    y = synth(kick_from=30, bass_from=32)          # kicks en 3-4, bajo en el 1
    a = find_kick_anchors(BEATS, kicks_of(30), corroborate=make_corroborator(y, SR, BEATS))
    assert a == []


def test_no_other_layer_change_is_rejected():
    y = synth(kick_from=32, bass_from=0, bass_always=True)
    a = find_kick_anchors(BEATS, kicks_of(32), corroborate=make_corroborator(y, SR, BEATS))
    assert a == []


def test_crash_alone_corroborates():
    y = synth(kick_from=32, bass_from=0, bass_always=True, crash_at=32)
    a = find_kick_anchors(BEATS, kicks_of(32), corroborate=make_corroborator(y, SR, BEATS))
    assert [x.beat for x in a] == [32]
