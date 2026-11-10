"""
Corroboración P2c LOCAL: en vez de una lista global de "markers" (onsets
genéricos), se pregunta directamente en cada ancla candidata b:
"¿otra capa ENTRA exactamente en el beat b, y no 1-2 beats antes o después?"

Capas:
  - bajo: energía 50-200 Hz medida en la segunda mitad de cada beat (0.5-0.9),
    donde el transitorio del kick y el ducking del sidechain ya pasaron.
  - crash/aire: energía > 5 kHz en el beat completo.
Una capa corrobora b si su subida (compás después vs compás antes) es >= RISE_DB
y el máximo de esa subida, buscando en b-SEARCH..b+SEARCH, cae EN b.
Esto rechaza el pickup: si los kicks vuelven en el 3 y el bajo en el 1, la
subida máxima del bajo está 2 beats después del candidato.

2026-10-18: módulo llevado tal cual a scripts/product/ (solo el nombre de archivo
cambia, para integrarlo al resto del código de producción) - la lógica y los
parámetros (RISE_DB, SEARCH, bandas, fracciones de beat) no se tocaron.
Reemplaza el detector GENÉRICO de markers (un onset_detect global sobre la
curva de energía de todo el tema, que en la práctica encontraba muy pocos
picos - ver docs/PHASE_ANCHORS_LOCAL_MARKER_2026-10-18.md para el diagnóstico)
como fuente de P2c en scripts/product/phase_anchors_v1.find_kick_anchors(),
vía su nuevo parámetro `corroborate=`. Ver tests/test_local_marker_v1.py.
"""
import numpy as np

RISE_DB = 6.0
SEARCH = 2


def beat_band_energy(y, sr, beats, lo, hi, frac=(0.5, 0.9)):
    """Energía (dB) en la banda [lo, hi] Hz dentro de la fracción `frac` de
    cada beat. beats: tiempos de grilla (s)."""
    beats = np.asarray(beats, float)
    spb = np.median(np.diff(beats))
    out = np.full(len(beats), -120.0)
    for j, t in enumerate(beats):
        a = int((t + frac[0] * spb) * sr)
        b = int((t + frac[1] * spb) * sr)
        seg = y[a:b]
        if len(seg) < 64:
            continue
        spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2
        f = np.fft.rfftfreq(len(seg), 1 / sr)
        p = spec[(f >= lo) & (f <= hi)].sum() / len(seg)
        out[j] = 10 * np.log10(p + 1e-12)
    return out


def _rise(e, j, bar=4):
    if j - bar < 0 or j + bar > len(e):
        return -np.inf
    return np.mean(e[j:j + bar]) - np.mean(e[j - bar:j])


def entry_at(e, b, search=SEARCH, rise_db=RISE_DB):
    """True si la capa con energía por beat `e` entra exactamente en b."""
    js = range(b - search, b + search + 1)
    rises = {j: _rise(e, j) for j in js}
    best = max(rises, key=rises.get)
    return best == b and rises[b] >= rise_db


def make_corroborator(y, sr, beats):
    """Devuelve corroborate(b) -> bool, para pasar a find_kick_anchors."""
    bass = beat_band_energy(y, sr, beats, 50, 200, frac=(0.5, 0.9))
    air = beat_band_energy(y, sr, beats, 5000, sr / 2 - 1, frac=(0.0, 1.0))
    return lambda b: entry_at(bass, b) or entry_at(air, b)
