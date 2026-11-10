"""Verificaciones de cue_plan.py (diseño de Opus, 2026-10-21, usado tal cual como especificación ejecutable).
NO MODIFICAR estos cuerpos de test - solo el import cambia (scripts/product/cue_plan_v1.py en vez del
cue_plan.py original, y cue_budget_v1.py en vez de cue_budget.py) para integrarlo al resto del código de
producción."""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from cue_budget_v1 import VOICE as V, NEUTRAL as N, ring_dist  # noqa: E402
from cue_plan_v1 import plan_cues, message, MAX_BRIDGE  # noqa: E402


def check_invariants(seq, plan):
    for i, j, lab in plan["sections"]:
        for t in range(i, j):
            if seq[t] == V:
                assert lab == V                                         # C1
            if isinstance(lab, int) and isinstance(seq[t], int):
                assert ring_dist(lab, seq[t]) <= 1                       # C3
        if lab == V:
            assert seq[i] == V and seq[j - 1] == V                      # C2
            run = 0
            for t in range(i, j):
                run = run + 1 if seq[t] != V else 0
                assert run <= MAX_BRIDGE
    covered = [t for i, j, _ in plan["sections"] for t in range(i, j)]
    assert covered == list(range(len(seq)))


def test_natural_fit_is_exact():                                       # C5
    seq = [0, 0, V, V, 1, 1]
    p = plan_cues(seq)
    assert p["status"] == "exacto" and p["hidden"] == []


def test_alternating_voice_resolved_by_short_bridges():
    # 7 voces separadas por huecos de 1 cuadratura: 13 secciones naturales
    seq = [0] + [V, 0] * 6 + [V] + [0]
    p = plan_cues(seq)
    assert p["status"] == "comprimido" and len(p["sections"]) <= 10
    check_invariants(seq, p)
    assert p["voz_extendida"]                                           # C6: reportado


def test_bridge_never_extends_to_track_edges():                        # C2
    seq = [3, 3, V, 0, V, 0, V, 0, V, 0, V, 0, V, 2, 2]
    p = plan_cues(seq, K=6)
    if p["status"] != "irresoluble":
        check_invariants(seq, p)
        assert p["sections"][0][2] == 3 and p["sections"][-1][2] == 2


def test_long_gaps_are_irresolvable_without_crashing():                # C4
    # 6 voces separadas por huecos instrumentales de 4 cuadraturas: no se puentean
    seq = [0]
    for _ in range(6):
        seq += [V, V] + [0] * 4
    p = plan_cues(seq)
    assert p["status"] == "irresoluble"
    assert p["min_cues"] > 10 and p["faltan"] == p["min_cues"] - 10
    assert all(s["accion"] == "unir_voz" for s in p["sugerencias"])
    assert sum(s["ahorra_cues"] for s in p["sugerencias"]) >= p["faltan"]   # alcanza
    txt = message(p)
    assert "necesita al menos" in txt and f"al menos {p['minimo_a_unir']}" in txt


def test_applying_dj_choice_resolves_and_keeps_invariants():
    seq = [0]
    for _ in range(6):
        seq += [V, V] + [0] * 4
    p = plan_cues(seq)
    chosen = [s["gap"] for s in p["sugerencias"][: p["minimo_a_unir"]]]
    p2 = plan_cues(seq, approved_gaps=chosen)
    assert p2["status"] == "comprimido" and len(p2["sections"]) <= 10
    # las voces siguen todas visibles; sólo los huecos aprobados se pintan de voz
    for i, j, lab in p2["sections"]:
        for t in range(i, j):
            assert seq[t] != V or lab == V
            if lab == V and seq[t] != V:
                assert any(a <= t < b for a, b in chosen)


def test_savings_count_inner_sections():
    seq = [V] + [0, 0, 1, 1, 0, 0] + [V] + [3] * 5 + [V] + [2] * 4 + [V, 4, V, 5, V, 0, V, 1, V]
    p = plan_cues(seq, K=5)
    if p["status"] == "irresoluble":
        big = next(s for s in p["sugerencias"] if s["desde"] == 1)
        assert big["ahorra_cues"] == 4                                    # 3 secciones internas + 1


def test_suggestions_prefer_shortest_gaps():
    seq = [V, V] + [0] * 6 + [V, V] + [0] * 3 + [V, V] + [0] * 5
    seq = seq * 3 + [V]
    p = plan_cues(seq, K=6)
    if p["status"] == "irresoluble" and len(p["sugerencias"]) > 1:
        lens = [s["cuadraturas"] for s in p["sugerencias"]]
        assert lens == sorted(lens)


def test_cap_makes_opposite_island_irresolvable_rather_than_hidden():  # C3
    seq = []
    for _ in range(6):
        seq += [0, 0, 3]                                                # islas opuestas
    p = plan_cues(seq, K=4)
    assert p["status"] == "irresoluble" or all(
        ring_dist(l, seq[t]) <= 1 for i, j, l in p["sections"] for t in range(i, j)
        if isinstance(l, int) and isinstance(seq[t], int))


def test_random_never_raises_and_respects_invariants():
    rng = random.Random(0)
    labels = [0, 1, 2, 3, 4, 5, N, V]
    for _ in range(300):
        n = rng.randint(5, 28)
        seq, cur = [], rng.choice(labels)
        for _ in range(n):
            if rng.random() < 0.35:
                cur = rng.choice(labels)
            seq.append(cur)
        p = plan_cues(seq, K=rng.randint(3, 10))                      # C4: nunca lanza
        if p["status"] in ("exacto", "comprimido"):
            check_invariants(seq, p)
            assert len(p["sections"]) <= 10
        else:
            assert p["faltan"] is None or p["faltan"] > 0
