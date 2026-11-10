"""Verificaciones de cue_times.py (diseño de Opus, 2026-10-21, usado tal cual como especificación ejecutable).
NO MODIFICAR estos cuerpos de test - solo el import cambia (scripts/product/cue_times_v1.py en vez del
cue_times.py original, y phase_anchors_v1 en vez de phase_anchors) para integrarlo al resto del código de
producción. Correr con: python3 -m pytest -q, o vía tests/test_cue_times_v1_discoverable.py."""
import random
import sys
from pathlib import Path

import numpy as np

try:
    import pytest
    _MISSING_DEP = None
except ImportError as e:
    # 2026-11-10 (E15): pytest isn't installed in .venv-rekordbox-audit. Nothing this module actually
    # tests needs pytest itself (cue_times_v1/phase_anchors_v1 have no rekordbox/librosa dependency) - only
    # @pytest.mark.parametrize below does, so a no-op stand-in keeps this file importable there; the
    # discoverable wrapper is what decides whether to skip (see test_cue_times_v1_discoverable.py).
    _MISSING_DEP = str(e)

    class _NoOpMark:
        @staticmethod
        def parametrize(*_args, **_kwargs):
            def _decorator(fn):
                return fn
            return _decorator

    class pytest:  # noqa: N801 - deliberate stand-in for the missing module
        mark = _NoOpMark()

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from cue_times_v1 import derive_cue_times, check_cues, CUADRATURA  # noqa: E402
from phase_anchors_v1 import BAR  # noqa: E402


def grid(first_ms, bpm, n=600):
    return first_ms / 1000 + np.arange(n) * 60 / bpm


# ---------- regresión: Groovejet ----------
def test_groovejet_pha000_lands_on_first_beat():
    g = grid(319.0, 129.53)
    (idx, t), = derive_cue_times(g, origin=0, section_starts=[0])
    assert idx == 0 and abs(t - 0.319) < 1e-9
    assert check_cues(g, 0, [t]) == []


def test_groovejet_buggy_cue_is_detected_not_passed():
    g = grid(319.0, 129.53)
    probs = check_cues(g, 0, [-0.1442])
    assert probs and probs[0]["problema"] == "negativo"
    assert abs(probs[0]["pulsos_desde_primer_beat"] + 1.0) < 0.01     # "uno de menos"


# ---------- T3 ----------
def test_origin_before_grid_start_never_gives_negative_time():
    g = grid(319.0, 124)
    for origin in (-1, -2, -3, -5):
        (idx, t), = derive_cue_times(g, origin, [0])
        assert t >= 0 and (idx - origin) % BAR == 0


# ---------- T1, T2 sobre casos aleatorios ----------
def test_derived_cues_always_pass_independent_check():
    rng = random.Random(0)
    for _ in range(2000):
        g = grid(rng.uniform(0, 900), rng.uniform(118, 132))
        origin = rng.randint(-3, 40)
        starts = [0] + sorted(rng.sample(range(1, 15), rng.randint(0, 9)))
        cues = derive_cue_times(g, origin, starts)
        times = [t for _, t in cues]
        assert all(t >= 0 for t in times)                              # T1
        assert check_cues(g, origin, times) == []                      # T1, T2


# ---------- T4: el verificador sí detecta errores (prueba de mutación) ----------
@pytest.mark.parametrize("shift_beats", [-1, 1, 2])
def test_checker_catches_phase_errors(shift_beats):
    g = grid(319.0, 124)
    cues = derive_cue_times(g, 0, [0, 1, 2, 3])
    bad = [float(g[i + shift_beats]) if i + shift_beats >= 0 else -0.1
           for i, _ in cues[1:]]
    assert all(check_cues(g, 0, [t]) for t in bad)


def test_checker_catches_off_grid_cue():
    g = grid(319.0, 124)
    assert check_cues(g, 0, [float(g[32]) + 0.030])[0]["problema"] == "fuera_de_grilla"
