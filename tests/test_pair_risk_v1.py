"""Verificaciones de pair_risk.py (diseño de Opus, 2026-10-22, usado tal cual como especificación ejecutable).
NO MODIFICAR estos cuerpos de test - solo el import cambia (scripts/product/pair_risk_v1.py en vez del
pair_risk.py original) para integrarlo al resto del código de producción. Correr con: python3 -m pytest -q,
o vía tests/test_pair_risk_v1_discoverable.py."""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from pair_risk_v1 import pair_state, windows, describe, RISK, OK, UNKNOWN  # noqa: E402


def q(arc=None, voice=False):
    return {"arc": arc, "voice": voice}


def test_voice_vs_voice_is_risk():
    assert pair_state(q(0, True), q(0, True))[0] == RISK


def test_far_arcs_are_risk_near_arcs_ok():
    assert pair_state(q(0), q(3))[0] == RISK
    assert pair_state(q(0), q(2))[0] == RISK
    assert pair_state(q(0), q(1))[0] == OK and pair_state(q(5), q(0))[0] == OK


def test_voice_with_measurable_far_arc_is_risk():
    s, r = pair_state(q(0, True), q(3))
    assert s == RISK and "con voz" in r[0]


def test_voice_without_measurable_pitch_is_unknown_not_risk():          # R3
    # el caso q20: voz en A sin color confiable, sobre Morado confiable en B
    s, r = pair_state(q(None, True), q(4))
    assert s == UNKNOWN and "voz sin altura medible" in r[0]


def test_never_compatible_without_evidence_on_both_sides():            # R1
    for a in (q(None), q(None, True)):
        assert pair_state(a, q(2))[0] != OK
        assert pair_state(q(2), a)[0] != OK


def test_ranking_never_puts_risk_above_no_risk():                      # R4
    rng = random.Random(0)
    for _ in range(300):
        mk = lambda: q(rng.choice([None, 0, 1, 2, 3, 4, 5]), rng.random() < 0.2)
        A = [mk() for _ in range(rng.randint(8, 20))]
        B = [mk() for _ in range(rng.randint(8, 20))]
        ws = windows(A, B, blend=rng.randint(2, 4))
        seen_risk = False
        for w in ws:
            if w["riesgos"]:
                seen_risk = True
            else:
                assert not seen_risk


def test_best_window_is_found_and_described():
    A = [q(0)] * 6 + [q(3)] * 4 + [q(0)] * 4          # salida de A: arco 0 al final
    B = [q(3)] * 4 + [q(0)] * 8                        # B arranca en 3, después 0
    best = windows(A, B, blend=4)[0]
    assert best["riesgos"] == 0 and best["desconocidos"] == 0
    assert "Sin riesgo, con evidencia" in describe(best)
