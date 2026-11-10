"""
Desempate de cuadraturas Tipo B por contexto temporal.

Garantías de diseño (verificadas en tests/test_hmm_resolve_v1.py):
  G1. Nunca inventa: la salida de una cuadratura B está en su conjunto de
      candidatos C_t o queda sin resolver (None -> neutro).
  G2. Nunca toca Tipo A, voz ni cuadraturas con color confiable.
  G3. La evidencia propia dentro de C_t NO decide: los candidatos de una B son
      equiprobables por definición (ya empataban); sólo decide el contexto.
  G4. Si el contexto no decide con claridad (posterior < tau), queda sin
      resolver. No hay desempate por orden de índice ni por diferencias de
      ruido (0.468 vs 0.463).
  G5. Determinístico, sin dependencia del orden de procesamiento: todas las B
      de un tramo se calculan juntas en una sola pasada (forward-backward), y
      una B resuelta nunca se usa como contexto de otra.
  G6. El contexto no cruza fronteras estructurales: una racha de >= max_gap
      cuadraturas sin información armónica (Tipo A / voz) corta la cadena.

Se usa forward-backward (posterior por cuadratura) y NO Viterbi: en Viterbi
quedarse en el mismo arco no cuesta nada a través de tramos sin información,
así que un color se propagaría indefinidamente ("rellenar"). Con posteriores,
la información se diluye sola en cada paso sin evidencia.

2026-10-17: módulo llevado tal cual a scripts/product/ (solo el nombre de archivo
cambia, para integrarlo al resto del código de producción) - la lógica, las
garantías G1-G6 y los parámetros no se tocaron. Ver tests/test_hmm_resolve_v1.py.

APAGADO POR DEFECTO (2026-10-17) - HARM_ENABLE_CONTEXT_RESOLVE.
La prueba de comparación a ciegas (scripts/product/blind_test_v1.py, sesión real
de 26 ensayos, semilla 20261017, ver output/blind_test_session_v1/ y
docs/HMM_CONTEXT_RESOLVE_BLIND_TEST_2026-10-17.md) dio veredicto INCONCLUSO:
los controles discriminaron bien (6/6 decisivos correctos, p=0.016), pero la
consistencia de las 3 repeticiones ocultas falló (1/3, se necesitan >=2/3) -
la prueba en sí no pasó su propio chequeo de confiabilidad, así que NO juzga
al HMM en ninguna dirección (ni lo valida ni lo rechaza). Además, "ninguna
combina" salió casi el doble de seguido en los casos HMM (47%) que en los
controles (25%), con los controles igual de discriminantes - consistente con
que esas cuadraturas tengan una ambigüedad armónica real (lo cual el propio
diseño ya anticipaba: son Tipo B porque el sistema no tenía una señal clara
para empezar), no con un defecto del montaje de la prueba.

Mientras esto no se resuelva (repetir la prueba con más controles/mejor
consistencia, u otra validación independiente), este módulo se queda
implementado y probado (los 12 tests G1-G7 siguen corriendo) pero SIN NINGÚN
LLAMADOR DE PRODUCCIÓN: ningún caller real invoca resolve()/apply() sobre
cues reales (ver harmonic_compat_color_v1.py, que no importa este módulo).
Las 15 cuadraturas que el HMM había resuelto en la medición siguen en Neutro
en los datos reales (nunca se escribieron) - confirmado 2026-10-17, no hubo
nada que revertir. (2026-11-10: el flag HARM_ENABLE_CONTEXT_RESOLVE que
antes vivía acá se borró - nunca tuvo un consumidor real que lo chequeara,
así que no gateaba nada; la regla sigue siendo la misma, solo que ahora la
hace cumplir la ausencia de un caller en vez de un flag sin lector.)
"""
import numpy as np

N_ARCS = 6

CONF, TYPE_A, TYPE_B, VOICE = "conf", "A", "B", "V"


def estimate_q(types, cands, lo=0.02, hi=0.5):
    """Probabilidad de cambio de arco entre cuadraturas consecutivas, estimada
    SOLO con pares consecutivos confiables. Se fija antes, no se ajusta para
    resolver más casos."""
    pairs = changes = 0
    for t in range(1, len(types)):
        if types[t - 1] == CONF and types[t] == CONF:
            pairs += 1
            changes += next(iter(cands[t - 1])) != next(iter(cands[t]))
    q = changes / pairs if pairs else 0.1
    return float(np.clip(q, lo, hi))


def _segments(types, max_gap):
    """Corta el track en tramos separados por rachas de >= max_gap
    cuadraturas no informativas (A o voz)."""
    segs, start, run = [], 0, 0
    for t, ty in enumerate(types):
        if ty in (TYPE_A, VOICE):
            run += 1
            if run == max_gap:
                end = t - max_gap + 1
                if end > start:
                    segs.append((start, end))
                start = None
        else:
            if start is None:
                start = t
            run = 0
    if start is not None and start < len(types):
        segs.append((start, len(types)))
    return segs


def _posteriors(types, cands, q):
    n = len(types)
    E = np.ones((n, N_ARCS))
    for t in range(n):
        if types[t] in (CONF, TYPE_B):        # A y voz: emisión uniforme
            E[t] = 0.0
            E[t, list(cands[t])] = 1.0        # G3: candidatos equiprobables
    T = np.full((N_ARCS, N_ARCS), q / (N_ARCS - 1))
    np.fill_diagonal(T, 1 - q)
    a = np.zeros((n, N_ARCS)); b = np.ones((n, N_ARCS))
    a[0] = E[0] / E[0].sum()
    for t in range(1, n):
        a[t] = (a[t - 1] @ T) * E[t]; a[t] /= a[t].sum()
    for t in range(n - 2, -1, -1):
        b[t] = T @ (E[t + 1] * b[t + 1]); b[t] /= b[t].sum()
    p = a * b
    return p / p.sum(1, keepdims=True)


def _support_distance(types, cands, s, e, t, arc):
    """Distancia a la cuadratura CONFIABLE más cercana (dentro del tramo) cuyo
    arco es `arc`. Las B resueltas no cuentan (G5)."""
    d = [abs(u - t) for u in range(s, e)
         if types[u] == CONF and arc in cands[u]]
    return min(d) if d else None


def resolve(types, cands, q=None, tau=0.8, max_gap=2, max_dist=2):
    """G7. Soporte cercano: una B sólo se resuelve a un arco si hay una
    cuadratura CONFIABLE de ese mismo arco a <= max_dist cuadraturas. Sin esto,
    una cadena de empates entre los mismos dos candidatos deja pasar el color de
    una sola confiable lejana a toda la cadena (rellenar disfrazado).

    types: lista de CONF/A/B/V por cuadratura.
    cands: lista de sets de arcos (0..5). CONF: un solo arco. B: >= 2 arcos.
           A y V: se ignora.
    Devuelve dict {t: (arco|None, posterior_del_mejor)} SOLO para las B.
    Todo lo demás no se toca (G2)."""
    if q is None:
        q = estimate_q(types, cands)
    out = {t: (None, 0.0) for t, ty in enumerate(types) if ty == TYPE_B}
    for s, e in _segments(types, max_gap):
        p = _posteriors(types[s:e], cands[s:e], q)
        for i in range(e - s):
            t = s + i
            if types[t] != TYPE_B:
                continue
            c = sorted(cands[t])
            pc = p[i, c] / p[i, c].sum()         # posterior entre candidatos
            k = int(np.argmax(pc))
            unique = np.sum(np.isclose(pc, pc[k])) == 1
            ok = pc[k] >= tau and unique
            if ok:
                d = _support_distance(types, cands, s, e, t, c[k])
                ok = d is not None and d <= max_dist
            out[t] = (c[k] if ok else None, float(pc[k]))
    return out


def apply(types, labels, cands, **kw):
    """labels: etiqueta actual por cuadratura (arco, 'N' o 'V').
    Devuelve etiquetas nuevas; sólo cambian B resueltas (G1, G2)."""
    res = resolve(types, cands, **kw)
    new = list(labels)
    for t, (arc, _) in res.items():
        new[t] = arc if arc is not None else labels[t]
    return new, res
