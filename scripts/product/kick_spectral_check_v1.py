"""P2d - espectro corto de corroboración adicional para anclas de kick (2026-10-19, especificación de Opus
descrita en prosa, implementada aquí; no hay archivo de spec/tests externos para este punto, a diferencia de
hmm_resolve/blind_test/phase_anchors/local_marker).

Idea: el primer golpe de la racha regular que ya pasó P2a/P2b/P2c puede, igual, ser un golpe DISTINTO del resto
de la racha (un adorno tonal, un fill, un crash con cola grave) que por azar cae on-grid y corrobora. Un golpe de
kick real suena igual, golpe a golpe, dentro de la misma racha: comparar el espectro corto del primer golpe
contra la mediana espectral de los 8 golpes siguientes (banda 30-500Hz, ~50ms desde el onset) debería darle una
correlación alta; un golpe distinto, baja.

El umbral se fija ANTES de mirar ningún caso dudoso - ver scripts/research_archive/calibrate_kick_spectral_p2d_v1.py
para cómo se calibró (percentil 5 de las correlaciones de las 64 anclas ya confirmadas como buenas, nunca
ajustado mirando el caso malo). THRESHOLD queda como constante de módulo, igual que todo lo demás en
phase_anchors_v1/local_marker_v1 - no se re-calibra sin un nuevo lote de datos reales.
"""
import numpy as np

WINDOW_SECONDS = 0.050
BAND_HZ = (30.0, 500.0)


def onset_spectrum(y, sr, t, window=WINDOW_SECONDS, band=BAND_HZ):
    """Magnitud espectral (sin fase) de una ventana corta desde el tiempo `t`, restringida a `band` Hz.
    None si la ventana cae fuera del audio o es demasiado corta para un FFT útil."""
    i0 = int(t * sr)
    i1 = i0 + int(window * sr)
    seg = y[i0:i1]
    if len(seg) < int(window * sr):
        return None
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    f = np.fft.rfftfreq(len(seg), 1 / sr)
    sel = (f >= band[0]) & (f <= band[1])
    return spec[sel]


def first_hit_correlation(y, sr, beats, b, min_run):
    """Correlación (Pearson) entre el espectro corto del primer golpe de la racha en el beat `b` y la mediana
    espectral de los `min_run - 1` golpes siguientes de la misma racha. None si no se pudo medir (ventana fuera
    de rango en alguno de los golpes)."""
    first = onset_spectrum(y, sr, beats[b])
    if first is None:
        return None
    others = []
    for j in range(b + 1, b + min_run):
        if j >= len(beats):
            break
        spec = onset_spectrum(y, sr, beats[j])
        if spec is not None:
            others.append(spec)
    if not others:
        return None
    median_spec = np.median(np.array(others), axis=0)
    if np.std(first) == 0 or np.std(median_spec) == 0:
        return 0.0
    return float(np.corrcoef(first, median_spec)[0, 1])


def corroborates_p2d(y, sr, beats, b, min_run, threshold):
    """True si el primer golpe de la racha en `b` pasa P2d (nunca se corre al golpe siguiente - un rechazo acá
    tira abajo el ancla entera, no se reintenta con otro candidato)."""
    corr = first_hit_correlation(y, sr, beats, b, min_run)
    return corr is not None and corr >= threshold
