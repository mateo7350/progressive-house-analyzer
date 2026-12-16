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


def natural_sections(seq):
    out = []
    for t, lab in enumerate(seq):
        if out and out[-1][2] == lab:
            out[-1] = (out[-1][0], t + 1, lab)
        else:
            out.append((t, t + 1, lab))
    return out
