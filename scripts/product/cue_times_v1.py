"""
Tiempos de cue derivados del ORIGEN por índice de grilla (nunca por aritmética
de tiempo), y un verificador independiente.

Principio: unified_phase.resolve() decide el origen (índice de beat en la
grilla PQTZ de Rekordbox). Los cues se obtienen como grid[índice]; así es
imposible que caigan fuera de la grilla o antes del tiempo cero. El verificador
(check_cues) NO consulta al resolvedor: comprueba invariantes por su cuenta.
Si falla, es un error del sistema (va al registro de errores), no una bandera
para el DJ ni algo que se "deje pasar".

Garantías (test_cue_times.py):
  T1. Todo cue derivado es exactamente un beat de la grilla y >= 0.
  T2. El índice de cada cue respeta la fase del origen (≡ origen mod BAR).
  T3. Si el compás 1 del origen cae antes del primer beat de la grilla, el cue
      inicial va al primer compás 1 EXISTENTE (nunca a tiempo negativo).
  T4. check_cues es independiente del resolvedor y detecta: cue fuera de
      grilla, cue negativo, cue con fase incorrecta; y diagnostica el
      desfase en pulsos (p. ej. -1.00 = error de "uno de más/de menos").
"""
import numpy as np
from phase_anchors_v1 import BAR
from plan_texts_v1 import PTXT  # noqa: E402

CUADRATURA = 32
TOL_S = 0.002          # sólo redondeo numérico: los cues derivados son exactos


def first_bar_index(origin):
    """Menor índice >= 0 congruente con el origen (mod BAR)."""
    return origin % BAR


def derive_cue_times(grid, origin, section_starts):
    """grid: tiempos de beat (s) de PQTZ. origin: índice de beat (puede ser < 0
    o > 0). section_starts: inicios de sección en cuadraturas (0 = PHA 000).
    Devuelve lista de (índice, tiempo)."""
    out = []
    for q in section_starts:
        idx = origin + q * CUADRATURA
        if q == 0 and idx < 0:
            idx = first_bar_index(origin)                         # T3
        if not (0 <= idx < len(grid)):
            raise IndexError(PTXT.cue_times_v1.cuadratura_indice_fuera_de_la(q, idx))
        out.append((idx, float(grid[idx])))
    return out


def diagnose(t, grid):
    """Desfase de un tiempo respecto de la grilla, en pulsos (extrapolando la
    grilla hacia atrás si hace falta)."""
    grid = np.asarray(grid)
    ib = float(np.median(np.diff(grid)))
    return (t - grid[0]) / ib


def check_cues(grid, origin, cue_times):
    """Verificador independiente. Devuelve lista de problemas (vacía = ok)."""
    grid = np.asarray(grid)
    problems = []
    for t in cue_times:
        if t < 0:
            problems.append({"tiempo": t, "problema": "negativo",
                             "pulsos_desde_primer_beat": round(diagnose(t, grid), 3)})
            continue
        j = int(np.argmin(np.abs(grid - t)))
        if abs(grid[j] - t) > TOL_S:
            problems.append({"tiempo": t, "problema": "fuera_de_grilla",
                             "pulsos_desde_primer_beat": round(diagnose(t, grid), 3)})
        elif (j - origin) % BAR != 0:
            problems.append({"tiempo": t, "problema": "fase_incorrecta",
                             "pulsos_desde_compás": (j - origin) % BAR})
    return problems
