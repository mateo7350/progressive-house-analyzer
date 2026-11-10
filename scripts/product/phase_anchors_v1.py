"""
Fase de compás por anclas (inicio del track + regresos del kick).

Convención: la grilla de Rekordbox da los tiempos de beat y su numeración;
el beat 0 de la grilla es el "compás 1" según Rekordbox. La FASE de un punto
es (beat_real_del_compás_1 - beat_grilla) mod BAR: un número 0..3. Se reporta
también en forma con signo mínima (3 -> -1), pero +3 y -1 son LA MISMA FASE.

Garantías (verificadas en tests/test_phase_anchors_v1.py):
  P1. Aritmética modular: dos desfases congruentes mod BAR nunca se tratan
      como desacuerdo.
  P2. Un ancla de kick sólo es válida si (a) el kick estuvo ausente, incluso
      fuera de grilla, durante >= MIN_GAP beats antes; (b) vuelve en una racha
      regular de >= MIN_RUN kicks sobre la grilla (tolerancia TOL s); y (c) otra
      capa marca el mismo beat (bajo, crash o cambio armónico: `markers`). Sin
      (c), un pickup de kicks en los tiempos 3-4 se confundiría con el compás 1.
  P3. Nunca votación entre tramos: una mayoría lejana no corrige una medición
      local. Sólo anclas del MISMO tramo se comparan entre sí.
  P4. Dos anclas consecutivas que discrepan generan un quiebre SOLO si hay un
      quiebre localizado entre ellas (`breaks`: beat y salto de fase
      detectados por otro medio) cuyo salto explica exactamente la diferencia.
      Si no, lo que queda entre ellas es INDETERMINADO: no se corrige.
  P5. Cada cue sale con estado: confirmado (entre dos anclas que coinciden),
      extrapolado (cubierto por una sola ancla) o indeterminado.

2026-10-18: módulo llevado tal cual a scripts/product/ (solo el nombre de
archivo cambia, para integrarlo al resto del código de producción) - la
lógica, las garantías P1-P5 y los parámetros no se tocaron. El detector de
"quiebres localizados" (`breaks`) queda explícitamente FUERA de esta
implementación: nadie en producción llama a resolve_phase() con un `breaks`
no vacío todavía - si algún día se construye un detector de quiebres real,
se integra como un tercer insumo de lectura, nunca inventando uno sintético
para forzar un desacuerdo a "confirmado". Ver tests/test_phase_anchors_v1.py.
"""
from dataclasses import dataclass
import numpy as np

BAR = 4
MIN_GAP = 4          # beats sin kick antes del regreso (un compás)
MIN_RUN = 8          # kicks regulares seguidos tras el regreso (dos compases)
TOL = 0.030          # s: tolerancia kick-beat
MARKER_TOL = 0.060   # s: tolerancia marcador-beat


def signed(phase, bar=BAR):
    p = phase % bar
    return p - bar if p > bar // 2 else p


@dataclass
class Anchor:
    beat: int          # índice de beat de grilla donde está el compás 1 real
    kind: str          # 'inicio' o 'kick'

    @property
    def phase(self):
        return (-self.beat) % BAR   # cuánto hay que mover la grilla


ANCHOR_TOLERANCE_MS = 60.0  # same frozen tolerance review_flags.evaluate_phrase_rule already uses


def inicio_anchor(beats: np.ndarray, grid: list[dict], first_audible_ms: float | None) -> "Anchor | None":
    """The 'inicio' anchor: valid only when the first audible sound lands on a REAL beat_in_bar==1 within the
    frozen tolerance. 2026-10-28: moved here from kick_anchor_review_v1.py (same logic, untouched) so any
    caller that only needs this - no kick detection, no librosa - doesn't have to import that module's
    librosa/rhythm_kick_floor dependencies. kick_anchor_review_v1._inicio_anchor is now a thin alias."""
    if first_audible_ms is None:
        return None
    nearest = int(np.argmin(np.abs(beats - first_audible_ms / 1000.0)))
    bib = next((b["beat_in_bar"] for b in grid if abs(b["time_ms"] - beats[nearest] * 1000.0) < 1), None)
    offset_ms = abs(beats[nearest] * 1000.0 - first_audible_ms)
    if bib == 1 and offset_ms <= ANCHOR_TOLERANCE_MS:
        return Anchor(nearest, "inicio")
    return None


def _on_grid(beats, kicks, tol=TOL):
    beats = np.asarray(beats)
    idx = np.searchsorted(beats, kicks)
    on, off = set(), []
    for k, i in zip(kicks, idx):
        cands = [j for j in (i - 1, i) if 0 <= j < len(beats)]
        j = min(cands, key=lambda j: abs(beats[j] - k))
        if abs(beats[j] - k) <= tol:
            on.add(j)
        else:
            off.append(k)
    return on, np.asarray(off)


def find_kick_anchors(beats, kicks, markers=(), min_gap=MIN_GAP, min_run=MIN_RUN, corroborate=None):
    """corroborate: función b -> bool (ver local_marker.make_corroborator).
    Si se pasa, reemplaza a la lista global `markers` en P2c."""
    beats = np.asarray(beats, float)
    on, off = _on_grid(beats, np.asarray(kicks, float))
    markers = np.asarray(markers, float)
    anchors = []
    for b in range(min_gap, len(beats) - min_run + 1):
        if b not in on:
            continue
        if any(j in on for j in range(b - min_gap, b)):
            continue                                        # P2a: no hubo hueco
        t0, t1 = beats[b - min_gap], beats[b]
        if np.any((off > t0 - TOL) & (off < t1 - TOL)):
            continue                                        # P2a: fill fuera de grilla
        if not all(j in on for j in range(b, b + min_run)):
            continue                                        # P2b: racha regular
        ok = (corroborate(b) if corroborate is not None
              else np.any(np.abs(markers - beats[b]) <= MARKER_TOL))
        if not ok:
            continue                                        # P2c: corroboración
        anchors.append(Anchor(b, "kick"))
    return anchors


def resolve_phase(anchors, n_beats, breaks=()):
    """anchors: anclas válidas (incluida la de inicio si el sistema la tiene).
    breaks: [(beat, salto)] quiebres localizados por otro detector.
    Devuelve una lista de tramos (inicio, fin_excl, fase|None, estado)."""
    a = sorted(anchors, key=lambda x: x.beat)
    if not a:
        return [(0, n_beats, None, "indeterminado")]
    segs = []
    # antes de la primera ancla: extrapolado desde ella
    if a[0].beat > 0:
        segs.append((0, a[0].beat, a[0].phase, "extrapolado"))
    for x, y in zip(a, a[1:]):
        if x.phase == y.phase:                              # P1: mod BAR
            segs.append((x.beat, y.beat, x.phase, "confirmado"))
            continue
        brk = [(b, d) for b, d in breaks
               if x.beat < b <= y.beat and (x.phase + d) % BAR == y.phase]
        if len(brk) == 1:                                   # P4: quiebre explicado
            b = brk[0][0]
            segs.append((x.beat, b, x.phase, "extrapolado"))
            segs.append((b, y.beat, y.phase, "extrapolado"))
        else:                                               # P3/P4: no se vota
            segs.append((x.beat, y.beat, None, "indeterminado"))
    segs.append((a[-1].beat, n_beats, a[-1].phase, "extrapolado"))
    return _merge(segs)


def _merge(segs):
    out = []
    for s in segs:
        if s[1] <= s[0]:
            continue
        if out and out[-1][2:] == s[2:] and out[-1][1] == s[0]:
            out[-1] = (out[-1][0], s[1], s[2], s[3])
        else:
            out.append(s)
    return out


def anchor_support(anchors):
    """Soporte de cada ancla = cantidad de anclas en su racha de anclas
    CONSECUTIVAS que coinciden en fase (mod BAR). Una fase respaldada por varias
    anclas que coinciden no se vuelve 'de una sola fuente' por quedar al final
    del tema."""
    a = sorted(anchors, key=lambda x: x.beat)
    sup, i = {}, 0
    while i < len(a):
        j = i
        while j + 1 < len(a) and a[j + 1].phase == a[i].phase:
            j += 1
        for k in range(i, j + 1):
            sup[a[k].beat] = j - i + 1
        i = j + 1
    return sup


def needs_review(anchors, segs, cue_beat):
    """KICK_ANCHOR_UNCONFIRMED corregida: sólo si la fase que se aplica en ese
    punto descansa en UNA sola ancla y esa ancla es de kick. No cambia ninguna
    fase: sólo decide si se pide confirmación."""
    ph, st = cue_phase(segs, cue_beat)
    if st != "extrapolado" or ph is None:
        return False
    a = sorted(anchors, key=lambda x: x.beat)
    sup = anchor_support(a)
    before = [x for x in a if x.beat <= cue_beat]
    src = before[-1] if before else a[0]          # ancla de la que se extrapola
    return sup[src.beat] == 1 and src.kind == "kick"


def cue_phase(segs, cue_beat):
    """Fase y estado para un cue ubicado en el beat de grilla `cue_beat`."""
    for s, e, ph, st in segs:
        if s <= cue_beat < e:
            return (None if ph is None else signed(ph)), st
    return None, "indeterminado"
