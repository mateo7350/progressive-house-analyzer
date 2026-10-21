"""Verificaciones de unified_phase.py (diseño de Opus, 2026-10-21, usado tal cual como especificación ejecutable).
NO MODIFICAR estos cuerpos de test - solo el import cambia (scripts/product/unified_phase_v1.py en vez del
unified_phase.py original) para integrarlo al resto del código de producción."""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from phase_anchors_v1 import Anchor, BAR  # noqa: E402
from unified_phase_v1 import resolve, PHRASE, BLOCK, INFO, NONE  # noqa: E402

S, K = "inicio", "kick"


# ---------- una sola ancla nunca corrige (U2, U5) ----------
def test_single_start_anchor_against_rekordbox_never_corrects():
    d = resolve([Anchor(1, S)], o_cur=0)
    assert d.origin == 0 and d.bar_status == "insuficiente" and d.severity == BLOCK


def test_single_kick_anchor_against_rekordbox_never_corrects():
    d = resolve([Anchor(97, K)], o_cur=0)
    assert d.origin == 0 and d.severity == BLOCK


def test_single_anchor_keeps_current_origin_even_if_pipeline_already_moved():
    # hoy el pipeline ya usa el ancla de inicio (o_cur=1): no se toca
    d = resolve([Anchor(1, S)], o_cur=1)
    assert d.origin == 1 and d.delta == 0


# ---------- dos fuentes corrigen ----------
def test_start_plus_kick_agree_corrects_bar_visibly():
    d = resolve([Anchor(1, S), Anchor(97, K)], o_cur=0)
    assert d.origin % BAR == 1 and d.bar_status == "autocorregido"
    assert d.severity == INFO and "Corregido" in d.message          # U6
    assert abs(d.delta) <= BAR // 2                                  # U7


def test_anchor_agreeing_with_rekordbox_confirms_without_flag():
    d = resolve([Anchor(96, K)], o_cur=0)
    assert d.origin == 0 and d.bar_status == "confirmado" and d.severity == NONE


def test_plus3_and_minus1_are_the_same_bar():                        # U1
    d = resolve([Anchor(3, S), Anchor(-1 + 100, K)], o_cur=0)
    assert d.bar_status == "autocorregido" and d.origin % BAR == 3


# ---------- conflicto ----------
def test_bar_conflict_blocks_and_skips_phrase():                    # U3, U5
    d = resolve([Anchor(0, S), Anchor(97, K), Anchor(193, K)], o_cur=0)
    assert d.bar_status == "conflicto" and d.phrase_status == "no_evaluada"
    assert d.origin == 0 and d.severity == BLOCK


# ---------- compás resuelto, frase según evidencia ----------
def test_bar_ok_phrase_two_kicks_agree_moves_by_whole_bars():
    # kicks en 104 y 136: ≡ 8 (mod 16); compás ≡ 0
    d = resolve([Anchor(0, S), Anchor(104, K), Anchor(136, K)], o_cur=0)
    assert d.phrase_status == "autocorregido" and d.origin % PHRASE == 8
    assert d.origin % BAR == 0                                       # U3
    assert abs(d.delta) <= PHRASE // 2


def test_bar_ok_phrase_kicks_disagree_keeps_bar_and_blocks_only_if_rule_fails():
    an = [Anchor(0, S), Anchor(96, K), Anchor(104, K)]               # ≡0 y ≡8
    d_ok = resolve(an, o_cur=0, phrase_rule_ok=True)
    d_bad = resolve(an, o_cur=0, phrase_rule_ok=False)
    for d in (d_ok, d_bad):
        assert d.phrase_status == "conflicto" and d.origin == 0
    assert d_ok.severity == NONE and d_bad.severity == BLOCK


def test_bar_correction_stays_visible_when_phrase_blocks():         # U6
    d = resolve([Anchor(1, S), Anchor(97, K)], o_cur=0, phrase_rule_ok=False)
    assert d.bar_status == "autocorregido" and d.severity == BLOCK
    assert "Corregido" in d.message and "frase" in d.message


def test_single_kick_never_corrects_phrase():
    d = resolve([Anchor(0, S), Anchor(104, K)], o_cur=0)              # una sola ancla de frase
    assert d.phrase_status == "insuficiente" and d.origin == 0


def test_start_anchor_never_votes_phrase():                          # U4
    # inicio ≡ 4 (mod 16) y dos kicks ≡ 0: la frase sigue a los kicks
    d = resolve([Anchor(4, S), Anchor(96, K), Anchor(128, K)], o_cur=0)
    assert d.origin % PHRASE == 0


def test_no_anchors_is_informative_and_unchanged():
    d = resolve([], o_cur=0)
    assert d.origin == 0 and d.severity == INFO


# ---------- propiedades sobre casos aleatorios ----------
def _random_case(rng):
    n = rng.randint(0, 4)
    an = []
    if rng.random() < 0.7:
        an.append(Anchor(rng.randint(0, 6), S))
    for _ in range(n):
        an.append(Anchor(rng.randint(8, 400), K))
    return an, rng.choice([0, 1, 2, 3, 16, 33])


def test_properties_random():
    rng = random.Random(0)
    for _ in range(5000):
        an, o = _random_case(rng)
        d = resolve(an, o_cur=o, phrase_rule_ok=rng.random() < 0.5)
        if d.origin != o:
            # U2: respaldo >= 2 y ningún ancla discrepa en compás
            bars = {a.beat % BAR for a in an}
            assert len(bars) == 1
            p = bars.pop()
            assert d.origin % BAR == p
            assert len(an) + (p == 0) >= 2
            # U3: si la frase movió más que el compás, hay >= 2 kicks que coinciden
            kicks = [a for a in an if a.kind == K]
            if d.phrase_status == "autocorregido":
                assert len(kicks) >= 2 and len({a.beat % PHRASE for a in kicks}) == 1
                assert d.origin % PHRASE == kicks[0].beat % PHRASE
            assert d.severity in (INFO, BLOCK) and "Corregido" in d.message   # U6
            assert abs(d.delta) <= PHRASE // 2                       # U7
        if d.bar_status in ("conflicto", "insuficiente"):
            assert d.origin == o and d.severity == BLOCK            # U5


def test_order_independence():                                       # U8
    rng = random.Random(1)
    for _ in range(1000):
        an, o = _random_case(rng)
        sh = an[:]; rng.shuffle(sh)
        assert resolve(an, o) == resolve(sh, o)


def test_idempotent_after_applying_correction():
    # aplicar la corrección y volver a resolver no debe moverlo otra vez
    rng = random.Random(2)
    for _ in range(2000):
        an, o = _random_case(rng)
        d1 = resolve(an, o)
        d2 = resolve(an, d1.origin)
        assert d2.origin == d1.origin and d2.delta == 0
