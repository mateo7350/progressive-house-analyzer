"""
Selección óptima de memory cues bajo presupuesto fijo (límite duro de Rekordbox).

Problema: dada la secuencia real de colores por cuadratura, mostrar a lo sumo K
secciones (K memory cues) minimizando el ERROR PERCEPTUAL TOTAL: cuánto se
aleja el color mostrado del color real, cuadratura por cuadratura.

Es segmentación óptima constante-por-tramos con K segmentos (Bellman 1961;
mismo problema que los histogramas V-óptimos), resuelta por programación
dinámica. El error se mide siempre contra la secuencia REAL, no contra los
saltos locales, así que encadenar fusiones "chicas" no puede esconder un
cambio grande.

Etiquetas:
  0..5  -> arcos del círculo de quintas (anillo: 0 y 5 son vecinos)
  'N'   -> neutro (sin confianza armónica suficiente)
  'V'   -> voz (prioridad absoluta: nunca se oculta ni se inventa)
"""
from math import inf

NEUTRAL, VOICE = "N", "V"

# Costo de mostrar un arco cuando el real está a d pasos en el anillo.
# Superlineal: un opuesto (d=3) es choque claro; un vecino (d=1) es matiz.
DIST_COST = {0: 0.0, 1: 1.0, 2: 3.0, 3: 8.0}
NEUTRAL_OVER_COLOR = 2.0   # mostrar "sin restricción" donde hay un color real
COLOR_OVER_NEUTRAL = 0.5   # mostrar un color sobre material amodal (casi inocuo)


def ring_dist(a, b):
    d = abs(a - b) % 6
    return min(d, 6 - d)


def cost(shown, true):
    if shown == true:
        return 0.0
    if VOICE in (shown, true):
        return inf                      # la voz nunca se fusiona
    if true == NEUTRAL:
        return COLOR_OVER_NEUTRAL
    if shown == NEUTRAL:
        return NEUTRAL_OVER_COLOR
    return DIST_COST[ring_dist(shown, true)]


def compress(seq, K=10, weights=None):
    """seq: lista de etiquetas por cuadratura. weights: peso por cuadratura
    (p.ej. confianza del ajuste, o más peso en intro/outro donde se mezcla).
    Devuelve (secciones, costo) con secciones = [(inicio, fin_excl, etiqueta)]."""
    n = len(seq)
    w = weights or [1.0] * n

    # Costo de mostrar seq[i:j] como UNA sección. La etiqueta mostrada debe
    # ser una que realmente aparece en el tramo: nunca se inventa un color.
    seg = [[(inf, None)] * (n + 1) for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n + 1):
            best = (inf, None)
            for lab in set(seq[i:j]):
                c = sum(w[t] * cost(lab, seq[t]) for t in range(i, j))
                if c < best[0]:
                    best = (c, lab)
            seg[i][j] = best

    # dp[k][j] = mejor costo cubriendo seq[:j] con exactamente k secciones
    dp = [[inf] * (n + 1) for _ in range(K + 1)]
    back = [[None] * (n + 1) for _ in range(K + 1)]
    dp[0][0] = 0.0
    for k in range(1, K + 1):
        for j in range(1, n + 1):
            for i in range(k - 1, j):
                c = dp[k - 1][i] + seg[i][j][0]
                if c < dp[k][j]:
                    dp[k][j], back[k][j] = c, i

    k_best = min(range(1, K + 1), key=lambda k: (dp[k][n], k))
    out, j = [], n
    for k in range(k_best, 0, -1):
        i = back[k][j]
        out.append((i, j, seg[i][j][1]))
        j = i
    out.reverse()
    # fusionar secciones contiguas con la misma etiqueta (no gastan cue)
    merged = []
    for s in out:
        if merged and merged[-1][2] == s[2]:
            merged[-1] = (merged[-1][0], s[1], s[2])
        else:
            merged.append(s)
    return merged, dp[k_best][n]


def hidden_report(seq, sections):
    """Lista lo que quedó oculto: (cuadratura, real, mostrado, distancia)."""
    rep = []
    for i, j, lab in sections:
        for t in range(i, j):
            if seq[t] != lab:
                d = (ring_dist(lab, seq[t])
                     if isinstance(lab, int) and isinstance(seq[t], int) else "N")
                rep.append((t, seq[t], lab, d))
    return rep


def natural_sections(seq):
    out = []
    for t, lab in enumerate(seq):
        if out and out[-1][2] == lab:
            out[-1] = (out[-1][0], t + 1, lab)
        else:
            out.append((t, t + 1, lab))
    return out
