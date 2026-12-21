"""
Previsualización de blend entre dos temas, versión mínima.
Usa SOLO datos que el pipeline ya produce; no agrega detectores nuevos.

Entrada por cuadratura: {"arc": int|None, "voice": bool}
  arc  = arco CONFIABLE (de confidence_tier) o None (Neutro / tipo A / sin medir).
         En cuadraturas con voz es el arco de la mezcla completa (voz incluida),
         que el pipeline ya calcula aunque el color mostrado sea Voz.
  voice = hay voz en esa cuadratura.

Estado de cada par de cuadraturas superpuestas:
  riesgo       hay evidencia positiva de choque
  compatible   AMBOS lados tienen arco confiable y están a <= 1 paso, sin voz-voz
  desconocido  falta evidencia en algún lado

Garantías (test_pair_risk.py):
  R1. Nunca "compatible" si falta evidencia en cualquiera de los dos lados.
  R2. "riesgo" sólo con evidencia positiva: voz contra voz, o dos arcos
      confiables a >= 2 pasos (con o sin voz encima).
  R3. Voz sin altura medible contra un color confiable -> "desconocido", nunca
      "riesgo": la presencia de voz sola no es evidencia de choque.
  R4. Las ventanas se ordenan: sin riesgo y con más evidencia de compatibilidad
      primero; una ventana con riesgo nunca queda por encima de una sin riesgo.
"""
from cue_budget_v1 import ring_dist
from texts_v1 import TXT  # noqa: E402

RISK, OK, UNKNOWN = "riesgo", "compatible", "desconocido"


def pair_state(a, b):
    reasons = []
    if a["voice"] and b["voice"]:
        reasons.append("voz contra voz")
    if a["arc"] is not None and b["arc"] is not None and ring_dist(a["arc"], b["arc"]) >= 2:
        who = " (con voz)" if (a["voice"] or b["voice"]) else ""
        reasons.append(f"arcos a {ring_dist(a['arc'], b['arc'])} pasos{who}")
    if reasons:
        return RISK, reasons                                       # R2
    if a["arc"] is not None and b["arc"] is not None:
        return OK, []                                              # R1
    why = []
    for side, x in (("A", a), ("B", b)):
        if x["arc"] is None:
            why.append(f"{side}: {'voz sin altura medible' if x['voice'] else 'sin color confiable'}")
    return UNKNOWN, why                                            # R3


def windows(A, B, blend=4, tail=12, head=12):
    """Ventanas de blend alineadas a cuadratura: las `blend` cuadraturas de B
    que empiezan en j se superponen a las de A que empiezan en i. Se buscan
    i en las últimas `tail` de A y j en las primeras `head` de B."""
    out = []
    for i in range(max(0, len(A) - tail), len(A) - blend + 1):
        for j in range(0, min(head, len(B) - blend + 1)):
            states = [pair_state(A[i + k], B[j + k]) for k in range(blend)]
            n_risk = sum(s == RISK for s, _ in states)
            n_ok = sum(s == OK for s, _ in states)
            out.append({"A_desde": i, "B_desde": j, "riesgos": n_risk,
                        "compatibles": n_ok, "desconocidos": blend - n_risk - n_ok,
                        "detalle": states})
    out.sort(key=lambda w: (w["riesgos"] > 0, w["riesgos"], -w["compatibles"],
                            w["A_desde"], w["B_desde"]))          # R4
    return out


def describe(w, sec=16):
    t = lambda q: f"{q * sec // 60}:{q * sec % 60:02d}"
    if w["riesgos"]:
        motivos = sorted({r for s, rs in w["detalle"] if s == RISK for r in rs})
        head = "RIESGO: " + "; ".join(motivos)
    elif w["desconocidos"] == 0:
        head = TXT.pair_risk_v1.sin_riesgo_con_evidencia_en
    else:
        head = TXT.pair_risk_v1.sin_riesgo_detectado_de_cuadraturas(w['desconocidos'], len(w['detalle']))
    return f"A {t(w['A_desde'])} + B {t(w['B_desde'])}: {head}"
