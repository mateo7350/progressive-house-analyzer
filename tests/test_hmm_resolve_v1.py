"""Verificaciones de las garantías G1-G6 (diseño de Opus, 2026-10-17, usado tal cual como especificación
ejecutable). Correr con: python3 -m pytest -q, o vía tests/test_hmm_resolve_v1_discoverable.py para
`python -m unittest discover`. NO MODIFICAR estos cuerpos de test - solo el import cambia (scripts/product/
hmm_resolve_v1.py en vez del hmm_resolve.py original) para integrarlo al resto del código de producción."""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from hmm_resolve_v1 import resolve, apply, CONF, TYPE_A, TYPE_B, VOICE  # noqa: E402

A, B, C, V = TYPE_A, TYPE_B, CONF, VOICE


def track(spec):
    """spec: lista de 'A', 'V', int (confiable) o tuple (B con candidatos)."""
    types, cands, labels = [], [], []
    for x in spec:
        if x in (A, V):
            types.append(x); cands.append(set()); labels.append("N" if x == A else "V")
        elif isinstance(x, int):
            types.append(C); cands.append({x}); labels.append(x)
        else:
            types.append(B); cands.append(set(x)); labels.append("N")
    return types, cands, labels


def random_track(rng, n=40):
    spec = []
    for _ in range(n):
        r = rng.random()
        if r < 0.2: spec.append(A)
        elif r < 0.25: spec.append(V)
        elif r < 0.45: spec.append(tuple(rng.sample(range(6), rng.choice([2, 3]))))
        else: spec.append(rng.randrange(6))
    return spec


# ---------- G1 + G2: invariantes sobre 2000 tracks aleatorios ----------
def test_invariants_random():
    rng = random.Random(0)
    for _ in range(2000):
        types, cands, labels = track(random_track(rng))
        new, _ = apply(types, labels, cands, q=rng.uniform(0.02, 0.5))
        for t, ty in enumerate(types):
            if ty == B:
                assert new[t] == "N" or new[t] in cands[t]          # G1
            else:
                assert new[t] == labels[t]                           # G2


# ---------- G3/G4: ni el índice ni la dirección deciden ----------
def test_rotation_equivariance():
    rng = random.Random(1)
    for _ in range(500):
        spec = random_track(rng); k = rng.randrange(1, 6)
        rot = [x if x in (A, V) else ((x + k) % 6 if isinstance(x, int)
               else tuple((y + k) % 6 for y in x)) for x in spec]
        r1 = resolve(*track(spec)[:2], q=0.1); r2 = resolve(*track(rot)[:2], q=0.1)
        for t in r1:
            a1, a2 = r1[t][0], r2[t][0]
            assert (a1 is None and a2 is None) or (a2 == (a1 + k) % 6)


def test_time_reversal():
    rng = random.Random(2)
    for _ in range(500):
        spec = random_track(rng); n = len(spec)
        r1 = resolve(*track(spec)[:2], q=0.1)
        r2 = resolve(*track(spec[::-1])[:2], q=0.1)
        for t in r1:
            assert r1[t][0] == r2[n - 1 - t][0]


# ---------- G4: casos de comportamiento esperado ----------
def test_context_agrees_resolves():
    types, cands, _ = track([0, 0, (0, 3), 0, 0])
    assert resolve(types, cands, q=0.1)[2][0] == 0


def test_context_split_stays_unresolved():
    types, cands, _ = track([0, 0, (0, 3), 3, 3])
    assert resolve(types, cands, q=0.1)[2][0] is None


def test_no_context_stays_unresolved():
    types, cands, _ = track([A, A, (0, 3), A, A])
    assert resolve(types, cands, q=0.1)[2][0] is None


def test_chain_of_ties_stays_unresolved():
    # el caso "Back To The Roots" si las vecinas también empatan igual
    types, cands, _ = track([(1, 3), (1, 3), (1, 3), (1, 3)])
    assert all(v[0] is None for v in resolve(types, cands, q=0.1).values())


def test_context_from_irrelevant_arc_does_not_resolve():
    # vecinas confiables en arco 5, candidatos {0,3}: el contexto no favorece a ninguno
    types, cands, _ = track([5, 5, (0, 3), 5, 5])
    assert resolve(types, cands, q=0.1)[2][0] is None


# ---------- G6: el contexto no cruza un breakdown ----------
def test_breakdown_blocks_context():
    types, cands, _ = track([0, 0, 0, A, A, A, (0, 3), A, A, A])
    assert resolve(types, cands, q=0.03, max_gap=2)[6][0] is None


# ---------- G5: determinismo y sin cascada ----------
def test_deterministic():
    rng = random.Random(3)
    spec = random_track(rng, 80)
    types, cands, _ = track(spec)
    assert resolve(types, cands, q=0.1) == resolve(types, cands, q=0.1)


def test_no_cascade_from_resolved_B():
    # una B resuelta no debe volverse "confiable" para la siguiente:
    # una sola confiable lejana no alcanza para resolver una cadena larga de B
    types, cands, _ = track([0] + [(0, 3)] * 8)
    res = resolve(types, cands, q=0.1)
    assert res[1][0] == 0 and res[2][0] == 0          # soporte a 1-2 cuadraturas
    assert all(res[t][0] is None for t in range(3, 9))  # sin soporte cercano


def test_every_resolution_has_near_support():
    rng = random.Random(4)
    for _ in range(1000):
        types, cands, _ = track(random_track(rng))
        for t, (arc, _) in resolve(types, cands, q=0.1).items():
            if arc is not None:
                assert any(types[u] == C and arc in cands[u]
                           for u in range(max(0, t - 2), min(len(types), t + 3)))
