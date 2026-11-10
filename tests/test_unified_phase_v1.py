"""Verificaciones de unified_phase.py (diseño de Opus, 2026-10-21, usado tal cual como especificación ejecutable).
NO MODIFICAR estos cuerpos de test - solo el import cambia (scripts/product/unified_phase_v1.py en vez del
unified_phase.py original) para integrarlo al resto del código de producción.

EXCEPCIÓN PUNTUAL, autorizada explícitamente por el usuario (2026-11-02, cierre del plan A4): se eliminó
el parámetro phrase_rule_ok de resolve() (una frase insuficiente/conflicto bloquea siempre, sin compuerta
externa) - los 3 tests que lo usaban se actualizaron al mínimo para reflejar eso, nunca para cambiar lo
que verifican."""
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
    # grilla arranca en pulso 1 (rb_bar_residue=0, el default) - el caso de siempre.
    d = resolve([Anchor(1, S)], o_cur=0)
    assert d.origin == 0 and d.bar_status == "insuficiente" and d.severity == BLOCK


# 2026-10-29: real case (Mago) - rb_bar_residue must be read from the grid's own first beat_in_bar==1, never
# assumed 0 and never substituted by o_cur (o_cur can come from the very anchor under test - using it as the
# "Rekordbox vote" would let a contradicting anchor confirm itself, exactly what U2 forbids). Same single,
# contradicting anchor (residue 0) against 3 different real grid start pulses - must stay "insuficiente" in
# every one, not just when the grid happens to start at pulse 1.
def test_single_start_anchor_against_rekordbox_never_corrects_grid_starts_at_pulse_2():
    d = resolve([Anchor(0, S)], o_cur=0, rb_bar_residue=3)
    assert d.origin == 0 and d.bar_status == "insuficiente" and d.severity == BLOCK


def test_single_start_anchor_against_rekordbox_never_corrects_grid_starts_at_pulse_3():
    d = resolve([Anchor(0, S)], o_cur=0, rb_bar_residue=2)
    assert d.origin == 0 and d.bar_status == "insuficiente" and d.severity == BLOCK


def test_single_start_anchor_against_rekordbox_never_corrects_grid_starts_at_pulse_4():
    d = resolve([Anchor(0, S)], o_cur=0, rb_bar_residue=1)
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


# 2026-10-29: real cases (Mago, Tomas Briski) - a single anchor that agrees with the grid's REAL first
# beat_in_bar==1 (not pulse 0) is genuinely 2 independent sources (grid + anchor) and must confirm, exactly
# like the pulse-1 case above - the fix must not make real confirmations harder, only stop false ones.
def test_single_anchor_agreeing_with_the_real_grid_residue_confirms_even_when_grid_does_not_start_at_pulse_1():
    d = resolve([Anchor(63, K)], o_cur=63, rb_bar_residue=3)  # Mago: anchor at beat%4==3, grid starts at pulse 2
    assert d.origin == 63 and d.bar_status == "confirmado" and d.severity == NONE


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


def test_bar_ok_phrase_kicks_disagree_keeps_bar_and_always_blocks():
    # 2026-11-02 (A4): sin phrase_rule_ok, una frase en conflicto bloquea siempre.
    an = [Anchor(0, S), Anchor(96, K), Anchor(104, K)]               # ≡0 y ≡8
    d = resolve(an, o_cur=0)
    assert d.phrase_status == "conflicto" and d.origin == 0
    assert d.severity == BLOCK


def test_bar_correction_stays_visible_when_phrase_blocks():         # U6
    # 2026-11-02 (A4): sin phrase_rule_ok, lo que bloquea la frase es un "conflicto" real (2 anclas de
    # frase que discrepan mod PHRASE) - no alcanza con "insuficiente" (ya no bloquea, ver test de arriba).
    # Beats 97 y 101 coinciden en compás (≡1 mod 4, igual que el ancla de inicio) pero discrepan en frase
    # (97 % 16 == 1, 101 % 16 == 5).
    d = resolve([Anchor(1, S), Anchor(97, K), Anchor(101, K)], o_cur=0)
    assert d.phrase_status == "conflicto"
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
        d = resolve(an, o_cur=o)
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


# ---------------------------------------------------------------------------------------------------------
# 2026-11-10 (Bloque C8, point 3 - a NEW section, never touching the specification bodies above): the real
# frase-consumer check requested after fix_frase_migration_v1.py corrected 3 real decisions that had been
# silently migrated as "compas" (migrate_human_decisions_v1.py dropped the shift_bars*BAR+shift_beats
# term entirely - invisible at compás granularity since that term is always a multiple of BAR, but wrong
# at frase granularity).
#
# A REAL GAP WAS FOUND WRITING THESE TESTS (not in any of the 3 real cases, confirmed separately against
# the real resolver, but structurally real): this module's own docstring claims "human_phrase_residue ...
# se mueve en múltiplos de PHRASE desde el bar_origin ya resuelto, nunca al revés" - but
# _nearest(bar_origin, human_phrase_residue % PHRASE, PHRASE) only guarantees the RESULT's residue mod
# PHRASE equals human_phrase_residue's own; since PHRASE is a multiple of BAR, that residue mod PHRASE
# ALSO fixes the result's residue mod BAR, to whatever human_phrase_residue's own mod-BAR part is - NOT
# necessarily bar_origin's. If a human_phrase_residue's own mod-BAR part ever disagreed with the already-
# confirmed compás, it would silently override it, exactly what U3 says can never happen. Never fixed
# inside resolve() itself (its own logic stays exactly as specified/tested everywhere else in this file) -
# guarded instead at the caller (harm_library_batch_v1.reconcile_frase_with_bar(), which runs the SAME
# real resolve() once, cheaply, before trusting a frase residue - see
# tests/test_harm_library_batch_v1.py::ReconcileFraseWithBarTests). These two tests document what resolve()
# itself actually does (the real, measured behavior), not the stronger invariant the docstring claims.
def test_human_phrase_residue_moves_the_bar_residue_to_its_own_not_bar_origins():
    # resolve()'s own real behavior: origin's residue mod BAR is human_phrase_residue's OWN mod-BAR part,
    # not bar_origin's - demonstrated with a phrase_residue (1) deliberately inconsistent with bar_residue
    # (0), which a caller must catch BEFORE calling resolve() this way (see reconcile_frase_with_bar()).
    d = resolve([], o_cur=50, human_bar_residue=0, human_phrase_residue=1)
    assert d.bar_status == "confirmado"
    assert d.origin % PHRASE == 1 % PHRASE
    assert d.origin % BAR == 1 % BAR  # NOT 0 - confirms the gap reconcile_frase_with_bar() guards against


def test_human_phrase_residue_consistent_with_bar_origin_behaves_as_documented():
    # the real Julian Millán case (2026-11-10, consistent in practice - confirmed against the real
    # resolver this round): when human_phrase_residue's own mod-BAR part DOES agree with the resolved
    # bar_origin's, the documented guarantee holds exactly as claimed.
    julian_millan_phrase_residue = 47 % PHRASE  # 15; 47 % BAR == 3
    for anchor_beat in (3, 7, 103, 207):  # all residue 3 mod BAR, consistent with the phrase residue above
        d = resolve([Anchor(anchor_beat, K), Anchor(anchor_beat, K)], o_cur=anchor_beat,
                   human_phrase_residue=julian_millan_phrase_residue)
        assert d.bar_status in ("confirmado", "autocorregido")
        assert d.origin % BAR == anchor_beat % BAR
        assert d.origin % PHRASE == julian_millan_phrase_residue % PHRASE
