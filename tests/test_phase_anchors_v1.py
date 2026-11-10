"""Verificaciones de phase_anchors.py (diseño de Opus, 2026-10-18, usado tal cual como especificación ejecutable).
Correr con: python3 -m pytest -q, o vía tests/test_phase_anchors_v1_discoverable.py para `python -m unittest
discover`. NO MODIFICAR estos cuerpos de test - solo el import cambia (scripts/product/phase_anchors_v1.py en vez
del phase_anchors.py original) para integrarlo al resto del código de producción."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from phase_anchors_v1 import (Anchor, find_kick_anchors, resolve_phase, cue_phase,  # noqa: E402
                              signed, BAR)

BPM = 124
SPB = 60 / BPM


def grid(n):
    return np.arange(n) * SPB


def kicks_except(n, holes, extra=()):
    """kicks en todos los beats menos en los intervalos `holes` [(a,b) excl]."""
    k = [i * SPB for i in range(n) if not any(a <= i < b for a, b in holes)]
    return np.sort(np.array(k + list(extra)))


# ---------- P1 ----------
def test_plus3_and_minus1_are_the_same_phase():
    a = [Anchor(1, "inicio"), Anchor(101, "kick")]          # fase 3 y fase 3
    segs = resolve_phase(a, 400)
    assert all(st != "indeterminado" for *_, st in segs)
    assert cue_phase(segs, 50) == (-1, "confirmado") and signed(3) == -1


# ---------- P2 ----------
def test_clean_kick_return_with_marker_is_anchor():
    n = 200
    k = kicks_except(n, [(64, 96)])                          # breakdown de 8 compases
    anchors = find_kick_anchors(grid(n), k, markers=[96 * SPB])
    assert [x.beat for x in anchors] == [96]


def test_kick_return_without_corroboration_is_not_anchor():
    n = 200
    k = kicks_except(n, [(64, 96)])
    assert find_kick_anchors(grid(n), k, markers=[]) == []


def test_pickup_kicks_on_3_and_4_are_rejected():
    # el compás 1 real es 96, pero los kicks vuelven en 94 (pickup en 3-4):
    # la racha arranca en 94 y el marcador (bajo/crash) está en 96 -> inválida
    n = 200
    k = kicks_except(n, [(64, 94)])
    assert find_kick_anchors(grid(n), k, markers=[96 * SPB]) == []


def test_offgrid_fill_inside_gap_is_rejected():
    n = 200
    fill = [95 * SPB + SPB / 4, 95 * SPB + 3 * SPB / 4]      # semicorcheas
    k = kicks_except(n, [(64, 96)], extra=fill)
    assert find_kick_anchors(grid(n), k, markers=[96 * SPB]) == []


def test_short_gap_is_not_anchor_by_default():
    n = 200
    k = kicks_except(n, [(95, 96)])                          # falta sólo un kick
    assert find_kick_anchors(grid(n), k, markers=[96 * SPB]) == []


# ---------- P3/P4 ----------
def test_disagreement_without_localized_break_is_indeterminate():
    a = [Anchor(0, "inicio"), Anchor(96, "kick")] + [Anchor(194, "kick")]
    segs = resolve_phase(a, 300)
    assert cue_phase(segs, 120) == (None, "indeterminado")
    assert cue_phase(segs, 50) == (0, "confirmado")          # no se toca lo que coincide


def test_no_majority_vote_across_segments():
    # 0, 0, 2: la mayoría NO corrige el tramo final; el tramo intermedio queda
    # indeterminado y el final usa su propia medición, marcada extrapolada
    a = [Anchor(0, "inicio"), Anchor(96, "kick"), Anchor(194, "kick")]
    segs = resolve_phase(a, 300)
    assert cue_phase(segs, 250) == (signed((-194) % BAR), "extrapolado")


def test_localized_break_explaining_the_jump_is_accepted():
    # compás de 2 tiempos insertado en el beat 150: la fase salta 2
    a = [Anchor(0, "inicio"), Anchor(96, "kick"), Anchor(194, "kick")]
    segs = resolve_phase(a, 300, breaks=[(150, 2)])
    assert cue_phase(segs, 120)[0] == 0
    assert cue_phase(segs, 160)[0] == signed(2)


def test_break_that_does_not_explain_jump_is_ignored():
    a = [Anchor(0, "inicio"), Anchor(194, "kick")]           # salto de 2
    segs = resolve_phase(a, 300, breaks=[(150, 1)])          # explica 1, no 2
    assert cue_phase(segs, 160) == (None, "indeterminado")


def test_tail_after_agreeing_anchors_needs_no_review():
    from phase_anchors_v1 import needs_review
    a = [Anchor(0, "inicio"), Anchor(96, "kick"), Anchor(224, "kick")]
    segs = resolve_phase(a, 400)
    assert cue_phase(segs, 300) == (0, "extrapolado")         # fase sin cambios
    assert not needs_review(a, segs, 300)                       # pero no se pide revisar


def test_lone_kick_anchor_still_needs_review():
    from phase_anchors_v1 import needs_review
    a = [Anchor(96, "kick")]                                    # sin inicio ni otra
    segs = resolve_phase(a, 400)
    assert needs_review(a, segs, 300) and needs_review(a, segs, 10)


def test_kick_after_disagreement_needs_review():
    from phase_anchors_v1 import needs_review
    a = [Anchor(0, "inicio"), Anchor(96, "kick"), Anchor(194, "kick")]  # 0, 0, 2
    segs = resolve_phase(a, 300)
    assert needs_review(a, segs, 250)                           # el 2 está solo
    assert not needs_review(a, segs, 50)


def test_review_flag_never_changes_phases():
    import random
    from phase_anchors_v1 import needs_review
    rng = random.Random(0)
    for _ in range(500):
        a = [Anchor(b, rng.choice(["inicio", "kick"]))
             for b in sorted(rng.sample(range(0, 400), rng.randint(1, 5)))]
        segs = resolve_phase(a, 400)
        before = [cue_phase(segs, c) for c in range(0, 400, 7)]
        for c in range(0, 400, 7):
            needs_review(a, segs, c)
        assert [cue_phase(segs, c) for c in range(0, 400, 7)] == before


def test_no_anchors_means_no_correction():
    assert cue_phase(resolve_phase([], 300), 10) == (None, "indeterminado")
