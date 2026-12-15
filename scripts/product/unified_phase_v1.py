"""
Resolvedor unificado de compás y frase. Reemplaza a PHASE_DISAGREEMENT,
PHRASE_NO_ANCHOR, EMPTY_INTRO y PHRASE_UNCERTAIN con UNA decisión y UNA bandera.

Modelo
------
Todo se expresa como "residuo de origen" sobre la grilla de Rekordbox:
  - un ancla en el beat b dice: el compás 1 real cae en beats ≡ b (mod BAR)
    y, si es ancla de frase, la frase 1 real cae en beats ≡ b (mod PHRASE).
  - Rekordbox dice: compás 1 ≡ ``rb_bar_residue`` (mod BAR) - el resto real del
    PRIMER pulso con beat_in_bar == 1 de la grilla PQTZ, nunca asumido 0 (2026-
    10-29: bug real encontrado - la grilla no siempre empieza su numeración en
    un compás 1; ver el caso real de Mago, con rb_bar_residue == 3). No opina
    sobre frase.
  - o_cur: el origen de cuadraturas que hoy usa el pipeline (shift_beats) -
    NUNCA se usa como sustituto de rb_bar_residue: o_cur puede venir de un
    ancla (p. ej. la de inicio), y si esa misma ancla contradice a Rekordbox,
    compararla contra sí misma le daría un voto de Rekordbox falso - una sola
    ancla podría autoconfirmarse con soporte 2, justo lo que U2 prohíbe.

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
    Rekordbox cuenta sólo como fuente de SU propio residuo real
    (``rb_bar_residue``, leído de la grilla - nunca 0 fijo, nunca ``o_cur``);
    nunca ayuda a alejarse de él.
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


def resolve(anchors, o_cur, rb_bar_residue=0, human_bar_residue=None,
           human_phrase_residue=None):
    """anchors: Anchor válidas (inicio y/o kick), beats de grilla de Rekordbox.
    o_cur: origen actual del pipeline (beats).
    rb_bar_residue: resto (mod BAR) del PRIMER pulso con beat_in_bar == 1 de
    la grilla PQTZ real - el voto de Rekordbox (2026-10-29). Default 0 por
    compatibilidad con grillas que de verdad empiezan su numeración en compás
    1 (la mayoría) - TODO llamador real debe pasarlo explícito, leído de la
    grilla, nunca derivado de o_cur (ver docstring del módulo, U2).

    human_bar_residue / human_phrase_residue (2026-11-02, plan A3): una decisión humana cerrada
    (human_decisions_v1) entra como una fuente MÁS, con prioridad por nivel - no como un atajo que
    salta el resolvedor (reemplaza build_harm_plan_v1.human_origin_override, el mismo patrón de lógica
    paralela que se viene evitando toda la sesión). Si se pasa human_bar_residue, el compás queda
    "confirmado" directamente con ese resto - ni anclas ni soporte mínimo hacen falta (una decisión
    humana vale más que 2 anclas de acuerdo, por diseño: el usuario escuchó). human_phrase_residue hace
    lo mismo a nivel frase, sin tocar el resto de compás ya fijado (U3: la corrección de frase nunca
    altera el resto de compás - un resto humano de frase se mueve en múltiplos de PHRASE desde el
    bar_origin ya resuelto, nunca al revés).

    2026-11-02 (plan A4, cierre): ``phrase_rule_ok`` fue ELIMINADO - una frase "insuficiente"/"conflicto"
    ahora bloquea SIEMPRE (BLOCK), directamente desde phrase_status, sin ninguna compuerta externa. Antes,
    evaluate_phrase_rule() (un mecanismo de tiempo/snap más viejo, separado de este resolvedor) podía
    suprimir el bloqueo cuando encontraba su propia alineación - ese camino paralelo ya no existe acá; si
    evaluate_phrase_rule() todavía resuelve algo útil para un tema SIN unified_phase (ver
    rekordbox_sync.py), es un mecanismo aparte, no una entrada de este resolvedor."""
    anchors = sorted(anchors, key=lambda a: (a.beat, a.kind))      # U8
    bar_votes = [a.beat % BAR for a in anchors]

    # ---------------- nivel 1: compás ----------------
    if human_bar_residue is not None:
        bar_origin = _nearest(o_cur, human_bar_residue % BAR, BAR)
        bar_status = "confirmado"
        support = {"compás": len(anchors), "fuente_compás": "humano"}
    elif not anchors:
        return Decision(o_cur, 0, "sin_verificar", "no_evaluada", INFO,
                        "Compás 1 según Rekordbox, sin ancla que lo verifique.",
                        {"compás": 0})
    else:
        p = _agree(bar_votes)
        if p is None:                                                 # U5
            # 2026-11-04 (Bloque D point 1b, A4 round): bar_candidate_rb is still a real candidate even
            # here (Rekordbox's own vote) - bar_candidate_anchor stays None because the anchors disagree
            # among THEMSELVES (there is no single "the anchor says X" to offer); bar_votes is kept for a
            # Review question that wants to show the raw disagreement rather than just "no hay segundo
            # candidato". Purely additive to ``support`` - never changes which branch is taken or why.
            return Decision(o_cur, 0, "conflicto", "no_evaluada", BLOCK,
                            "Las anclas no coinciden en dónde cae el compás 1: "
                            "escuchá y confirmá.",
                            {"compás": len(anchors), "bar_candidate_rb": rb_bar_residue % BAR,
                             "bar_candidate_anchor": None, "bar_votes": bar_votes})
        n_support = len(anchors) + (1 if p == rb_bar_residue % BAR else 0)  # U2
        if n_support < MIN_SUPPORT:                                   # U5
            # Same point: the real 2-candidate pair agreed in the A4 round - Rekordbox's own vote vs. what
            # the (insufficiently-supported) anchor itself says - so Review can ask "¿cuál es el real?"
            # with both real numbers, never just a blocked status with no way forward.
            return Decision(o_cur, 0, "insuficiente", "no_evaluada", BLOCK,
                            "Una sola ancla contradice el compás 1 de Rekordbox: "
                            "escuchá y confirmá.",
                            {"compás": n_support, "bar_candidate_rb": rb_bar_residue % BAR,
                             "bar_candidate_anchor": p})
        bar_origin = _nearest(o_cur, p, BAR)
        bar_status = "confirmado" if bar_origin == o_cur else "autocorregido"
        support = {"compás": n_support, "fuente_compás": "anclas"}

    # ---------------- nivel 2: frase (U3, U4) ----------------
    kicks = [a for a in anchors if a.kind == "kick"]
    if human_bar_residue is not None:
        # U3 (2026-12-14, real bug): a kick on another downbeat than the one the person answered cannot vote frase -
        # two of them agreeing used to move the origin off the answered compás, silently
        kicks = [a for a in kicks if a.beat % BAR == bar_origin % BAR]
    if human_phrase_residue is not None:
        origin = _nearest(bar_origin, human_phrase_residue % PHRASE, PHRASE)
        phrase_status = "confirmado"
        support["fuente_frase"] = "humano"
    else:
        phrase_votes = [a.beat % PHRASE for a in kicks]
        q = _agree(phrase_votes) if kicks else None
        if kicks and q is None:
            phrase_status, origin = "conflicto", bar_origin
        elif len(kicks) >= MIN_SUPPORT:
            origin = _nearest(o_cur, q, PHRASE)
            phrase_status = "confirmado" if origin % PHRASE == bar_origin % PHRASE \
                and origin == bar_origin else "autocorregido"
        else:
            phrase_status, origin = "insuficiente", bar_origin
        support["fuente_frase"] = "anclas"
        if kicks:
            # 2026-11-11 (Opus checkpoint, point 1/6: reactivating a real frase question in Review): the
            # raw per-kick votes, same role bar_votes already plays for compás - without this, a real
            # "conflicto" has no candidates to show a user ("¿cuál es la frase real?"), only the fact that
            # kicks disagree. Only meaningful for the anclas path (a human vote already settled it).
            support["phrase_votes"] = phrase_votes

    corrected = origin != o_cur
    # 2026-11-02 (A4): sin compuerta externa, bloquea SOLO "conflicto" (anclas de frase que de verdad
    # discrepan - hay algo concreto para preguntar: "¿cuál es?"). "insuficiente" (pocas o ninguna ancla de
    # frase - el caso más común, la mayoría de los temas no tiene >=2 kicks de acuerdo) NO bloquea: no hay
    # nada resolvible que preguntar, bloquear ahí sería mostrar una pregunta que no va a ningún lado (misma
    # regla que ya rige la lista de Review: "solo entra lo que se puede resolver").
    phrase_blocks = phrase_status == "conflicto"
    notes = []
    if corrected:                                                  # U6: siempre visible
        fuente_desc = ("confirmación humana" if human_bar_residue is not None else f"{support['compás']} fuentes en compás")
        notes.append(f"Corregido automáticamente: origen movido {origin - o_cur:+d} pulsos "
                     f"(respaldado por {fuente_desc}"
                     + (f" y {len(kicks)} en frase)." if phrase_status == "autocorregido"
                        else ")."))
    if phrase_blocks:
        notes.append("No pude confirmar dónde arranca la frase: escuchá y confirmá.")
    severity = BLOCK if phrase_blocks else (INFO if corrected else NONE)
    msg = " ".join(notes)
    support["frase"] = len(kicks)
    return Decision(origin, origin - o_cur, bar_status, phrase_status, severity, msg, support)
