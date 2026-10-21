"""
Resolvedor unificado de compás y frase. Reemplaza a PHASE_DISAGREEMENT,
PHRASE_NO_ANCHOR, EMPTY_INTRO y PHRASE_UNCERTAIN con UNA decisión y UNA bandera.

Modelo
------
Todo se expresa como "residuo de origen" sobre la grilla de Rekordbox
(beat 0 = compás 1 según Rekordbox):
  - un ancla en el beat b dice: el compás 1 real cae en beats ≡ b (mod BAR)
    y, si es ancla de frase, la frase 1 real cae en beats ≡ b (mod PHRASE).
  - Rekordbox dice: compás 1 ≡ 0 (mod BAR). No opina sobre frase.
  - o_cur: el origen de cuadraturas que hoy usa el pipeline (shift_beats).

Dos niveles, en orden estricto:
  1. COMPÁS (mod 4): votan ancla de inicio + anclas de kick + Rekordbox.
  2. FRASE (mod 16): SOLO si el compás quedó resuelto. Votan SOLO anclas de
     kick (la de inicio puede caer en una entrada de N compases).

Salida: un ORIGEN nuevo (o el mismo), nunca cues editados. El pipeline debe
recalcular cuadraturas, colores y cues desde ese origen.

Garantías (verificadas en test_unified_phase.py)
------------------------------------------------
U1. Aritmética modular única: residuos mod BAR / mod PHRASE; usa BAR de
    phase_anchors (no se reimplementa).
U2. El origen sólo cambia si el residuo nuevo está respaldado por >= 2 fuentes
    independientes que coinciden y NINGUNA ancla discrepa en ese nivel.
    Rekordbox cuenta sólo como fuente de SU propio residuo (0); nunca ayuda a
    alejarse de él.
U3. Jerarquía: la frase no se evalúa ni se corrige si el compás no quedó
    resuelto. Una corrección de frase se mueve en múltiplos de BAR: nunca
    altera el residuo de compás ya resuelto.
U4. El ancla de inicio vota compás, nunca frase.
U5. Evidencia insuficiente o en conflicto -> el origen queda EXACTAMENTE como
    o_cur (comportamiento actual) y hay bandera bloqueante.
U6. Toda autocorrección es visible (nota informativa), nunca silenciosa.
U7. Movimiento acotado: el nuevo origen es el más cercano a o_cur con el
    residuo resuelto; |Δ| <= BAR/2 por compás y <= PHRASE/2 en total.
U8. Determinístico e independiente del orden de las anclas.
"""
from dataclasses import dataclass, field
from phase_anchors_v1 import Anchor, BAR

PHRASE = 16          # 4 compases (validado: 93.8% de anclas de kick, mod 16)
MIN_SUPPORT = 2

BLOCK, INFO, NONE = "bloqueante", "informativa", "ninguna"


@dataclass
class Decision:
    origin: int                      # origen a usar (== o_cur si no se corrige)
    delta: int                       # origin - o_cur
    bar_status: str                  # confirmado | autocorregido | insuficiente | conflicto | sin_verificar
    phrase_status: str               # confirmado | autocorregido | insuficiente | conflicto | no_evaluada
    severity: str                    # bloqueante | informativa | ninguna
    message: str
    support: dict = field(default_factory=dict)


def _nearest(o_cur, residue, mod):
    """Valor ≡ residue (mod) más cercano a o_cur; empate -> hacia adelante (U8)."""
    base = o_cur - ((o_cur - residue) % mod)
    cands = [base, base + mod]
    return min(cands, key=lambda v: (abs(v - o_cur), -v))


def _agree(values):
    s = set(values)
    return next(iter(s)) if len(s) == 1 else None


def resolve(anchors, o_cur, phrase_rule_ok=True):
    """anchors: Anchor válidas (inicio y/o kick), beats de grilla de Rekordbox.
    o_cur: origen actual del pipeline (beats).
    phrase_rule_ok: resultado de evaluate_phrase_rule() del pipeline; decide
    si la falta de evidencia de frase bloquea o no (semántica de hoy)."""
    anchors = sorted(anchors, key=lambda a: (a.beat, a.kind))      # U8
    bar_votes = [a.beat % BAR for a in anchors]

    # ---------------- nivel 1: compás ----------------
    if not anchors:
        return Decision(o_cur, 0, "sin_verificar", "no_evaluada", INFO,
                        "Compás 1 según Rekordbox, sin ancla que lo verifique.",
                        {"compás": 0})
    p = _agree(bar_votes)
    if p is None:                                                 # U5
        return Decision(o_cur, 0, "conflicto", "no_evaluada", BLOCK,
                        "Las anclas no coinciden en dónde cae el compás 1: "
                        "escuchá y confirmá.", {"compás": len(anchors)})
    support = len(anchors) + (1 if p == 0 else 0)                  # U2
    if support < MIN_SUPPORT:                                     # U5
        return Decision(o_cur, 0, "insuficiente", "no_evaluada", BLOCK,
                        "Una sola ancla contradice el compás 1 de Rekordbox: "
                        "escuchá y confirmá.", {"compás": support})
    bar_origin = _nearest(o_cur, p, BAR)
    bar_status = "confirmado" if bar_origin == o_cur else "autocorregido"

    # ---------------- nivel 2: frase (U3, U4) ----------------
    kicks = [a for a in anchors if a.kind == "kick"]
    q = _agree([a.beat % PHRASE for a in kicks]) if kicks else None
    if kicks and q is None:
        phrase_status, origin = "conflicto", bar_origin
    elif len(kicks) >= MIN_SUPPORT:
        origin = _nearest(o_cur, q, PHRASE)
        phrase_status = "confirmado" if origin % PHRASE == bar_origin % PHRASE \
            and origin == bar_origin else "autocorregido"
    else:
        phrase_status, origin = "insuficiente", bar_origin

    corrected = origin != o_cur
    phrase_blocks = phrase_status in ("insuficiente", "conflicto") and not phrase_rule_ok
    notes = []
    if corrected:                                                  # U6: siempre visible
        notes.append(f"Corregido automáticamente: origen movido {origin - o_cur:+d} pulsos "
                     f"(respaldado por {support} fuentes en compás"
                     + (f" y {len(kicks)} en frase)." if phrase_status == "autocorregido"
                        else ")."))
    if phrase_blocks:
        notes.append("No pude confirmar dónde arranca la frase: escuchá y confirmá.")
    severity = BLOCK if phrase_blocks else (INFO if corrected else NONE)
    msg = " ".join(notes)
    return Decision(origin, origin - o_cur, bar_status, phrase_status, severity, msg,
                    {"compás": support, "frase": len(kicks)})
