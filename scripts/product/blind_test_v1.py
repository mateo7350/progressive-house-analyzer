"""
Prueba de comparación a ciegas para validar las cuadraturas resueltas por HMM.

Qué se valida: "¿con cuál de dos referencias armónicas combina mejor este
fragmento?". Es exactamente la pregunta de compatibilidad que el sistema
responde, sin pedir identificar notas.

Diseño (cada parámetro está fijado acá, no se ajusta mirando resultados):
  - Ensayos HMM: TODAS las cuadraturas resueltas por HMM. Arco elegido vs el
    candidato competidor (el segundo en posterior).
  - Controles positivos: N_CONTROLS cuadraturas CONFIABLES (no B), arco real vs
    un arco señuelo a la misma distancia en el anillo que los pares HMM. Miden
    si la prueba discrimina para este oyente; sin controles, un resultado
    "en contra" del HMM no se puede interpretar.
  - Repeticiones ocultas: N_REPEATS ensayos HMM repetidos con A/B invertido,
    separados al menos MIN_REPEAT_GAP ensayos del original. Miden consistencia.
  - Referencia por arco: pad sintético con dos tríadas MENORES (vi y iii de la
    primera posición del arco), 2 compases cada una. Ambas tríadas pertenecen a
    las DOS escalas diatónicas del arco. Mismo timbre, misma calidad de acorde,
    misma voz para todos los arcos: entre A y B sólo cambia la transposición.
  - Fragmento: 4 compases alineados a la grilla, centrados en la cuadratura.
  - Mezcla: pad a PAD_DB respecto del RMS del fragmento; A y B con la misma
    ganancia final (sin diferencia de volumen entre opciones).
  - Respuestas: 'A', 'B', 'both_ok' (las dos combinan), 'both_bad' (ninguna).

2026-10-17: módulo llevado tal cual a scripts/product/ (solo el nombre de archivo
cambia, para integrarlo al resto del código de producción) - la lógica y los
parámetros no se tocaron. Ver tests/test_blind_test_v1.py.
"""
import math
import random
import numpy as np

SR = 44100
N_CONTROLS = 8
N_REPEATS = 3
MIN_REPEAT_GAP = 5
N_BARS = 4
PAD_DB = -6.0
ALPHA = 0.05

# ---------------------------------------------------------------- teoría ----
def arc_positions(arc, offset=0):
    """Posiciones del círculo de quintas (0..11) que cubre el arco 0..5.
    `offset` = el emparejamiento elegido en el pipeline (0 o 1)."""
    p = (offset + 2 * arc) % 12
    return p, (p + 1) % 12


def major_tonic(position):
    return (7 * position) % 12


def diatonic_set(position):
    t = major_tonic(position)
    return {(t + i) % 12 for i in (0, 2, 4, 5, 7, 9, 11)}


def arc_chords(arc, offset=0):
    """Dos tríadas menores (vi, iii de la primera posición). Pitch classes."""
    t = major_tonic(arc_positions(arc, offset)[0])
    vi = [(t + 9) % 12, (t + 0) % 12, (t + 4) % 12]
    iii = [(t + 4) % 12, (t + 7) % 12, (t + 11) % 12]
    return [vi, iii]


def ring_dist(a, b):
    d = abs(a - b) % 6
    return min(d, 6 - d)


# --------------------------------------------------------------- síntesis ---
def _voice(pcs, lo=48, hi=64):
    """Voicing en registro medio (C3..E4), raíz abajo, sin graves."""
    root = pcs[0]
    m = lo + ((root - lo) % 12)
    notes = [m]
    for pc in pcs[1:]:
        n = notes[-1] + ((pc - notes[-1]) % 12 or 12)
        notes.append(n)
    while notes[-1] > hi + 7:
        notes = [n - 12 for n in notes]
    return notes


def _tone(midi, dur, tuning_cents, sr):
    f0 = 440.0 * 2 ** ((midi - 69 + tuning_cents / 100.0) / 12)
    t = np.arange(int(dur * sr)) / sr
    y = np.zeros_like(t)
    for k in range(1, 13):                       # aditivo, brillo suave
        if f0 * k > 0.45 * sr:
            break
        for det in (-0.06, 0.06):                # leve chorus, determinístico
            y += (1 / k) * math.exp(-k / 5) * np.sin(2 * np.pi * f0 * k * (1 + det / 100) * t)
    return y


def _envelope(n, sr, attack=0.3, release=0.3):
    env = np.ones(n)
    a, r = int(attack * sr), int(release * sr)
    env[:a] = np.linspace(0, 1, a)
    env[n - r:] = np.linspace(1, 0, r)
    return env


def arc_pad(arc, bpm, tuning_cents=0.0, offset=0, n_bars=N_BARS, sr=SR):
    """Pad de referencia del arco: 2 compases vi + 2 compases iii, afinado al
    track (`tuning_cents` = la desviación que ya estima el pipeline)."""
    bar = 4 * 60.0 / bpm
    half = n_bars // 2
    out = []
    for chord in arc_chords(arc, offset):
        dur = half * bar
        seg = sum(_tone(m, dur, tuning_cents, sr) for m in _voice(chord))
        out.append(seg * _envelope(len(seg), sr))
    y = np.concatenate(out)
    return y / (np.sqrt(np.mean(y ** 2)) + 1e-12)


def _rms(x):
    return float(np.sqrt(np.mean(x ** 2)) + 1e-12)


def render_pair(fragment, pad_a, pad_b, pad_db=PAD_DB):
    """Mezcla fragmento+pad para A y B con la MISMA ganancia final."""
    n = min(len(fragment), len(pad_a), len(pad_b))
    fr = fragment[:n]
    g = _rms(fr) * 10 ** (pad_db / 20)
    a = fr + g * pad_a[:n] / _rms(pad_a[:n])
    b = fr + g * pad_b[:n] / _rms(pad_b[:n])
    peak = max(np.abs(a).max(), np.abs(b).max())
    k = 0.89 / peak if peak > 0.89 else 1.0       # -1 dBFS, igual para ambos
    return a * k, b * k


def fragment_window(cuad_start_s, cuad_end_s, bpm, n_bars=N_BARS):
    """(inicio, fin) en segundos: n_bars compases centrados en la cuadratura,
    alineados a compás desde el inicio de la cuadratura (grilla de Rekordbox)."""
    bar = 4 * 60.0 / bpm
    n_in = int((cuad_end_s - cuad_start_s) // bar)
    first = max(0, (n_in - n_bars) // 2)
    s = cuad_start_s + first * bar
    return s, s + n_bars * bar


# ---------------------------------------------------------------- sesión ----
def build_session(hmm_cases, control_pool, seed):
    """hmm_cases: [{'id', 'arc_hmm', 'arc_other'}]   (las 15 resueltas)
    control_pool: [{'id', 'arc_true'}]               (cuadraturas confiables)
    Devuelve la lista ordenada de ensayos. Reproducible con `seed`."""
    rng = random.Random(seed)
    dists = [ring_dist(c["arc_hmm"], c["arc_other"]) for c in hmm_cases]
    trials = []
    for i, c in enumerate(hmm_cases):
        trials.append({"kind": "hmm", "case": c["id"], "x": c["arc_hmm"],
                       "y": c["arc_other"], "hmm_first": i % 2 == 0})
    pool = list(control_pool)
    rng.shuffle(pool)
    for j, c in enumerate(pool[:N_CONTROLS]):
        d = dists[j % len(dists)]
        foil = (c["arc_true"] + rng.choice((-d, d))) % 6
        trials.append({"kind": "control", "case": c["id"], "x": c["arc_true"],
                       "y": foil, "hmm_first": j % 2 == 0})
    rng.shuffle(trials)
    # balance exacto: la mitad con el arco "x" (HMM o real) como opción A
    for k, t in enumerate(trials):
        t["x_is_A"] = t.pop("hmm_first")
    reps = rng.sample([t for t in trials if t["kind"] == "hmm"], N_REPEATS)
    for r in reps:
        orig = trials.index(r)
        rep = dict(r, kind="repeat", x_is_A=not r["x_is_A"])
        pos = rng.randrange(orig + MIN_REPEAT_GAP, len(trials) + 1) \
            if orig + MIN_REPEAT_GAP <= len(trials) else len(trials)
        trials.insert(pos, rep)
    for k, t in enumerate(trials):
        t["trial"] = k
        t["A"], t["B"] = (t["x"], t["y"]) if t["x_is_A"] else (t["y"], t["x"])
    return trials


# --------------------------------------------------------------- análisis ---
def _binom_p(k, n):
    """P(X >= k) con X ~ Bin(n, 0.5)."""
    return sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n if n else 1.0


def _wilson_low(k, n, z=1.645):
    if n == 0:
        return 0.0
    p = k / n
    den = 1 + z * z / n
    c = p + z * z / (2 * n)
    return (c - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / den


def _chosen(t, resp):
    if resp == "A":
        return t["A"]
    if resp == "B":
        return t["B"]
    return resp                                   # 'both_ok' / 'both_bad'


def analyze(trials, responses):
    """responses: {trial_index: 'A'|'B'|'both_ok'|'both_bad'}"""
    ch = {t["trial"]: _chosen(t, responses[t["trial"]]) for t in trials}

    ctrl = [t for t in trials if t["kind"] == "control"]
    c_dec = [t for t in ctrl if isinstance(ch[t["trial"]], int)]
    c_ok = sum(ch[t["trial"]] == t["x"] for t in c_dec)
    controls_pass = len(c_dec) >= 6 and _binom_p(c_ok, len(c_dec)) <= ALPHA

    first = {t["case"]: ch[t["trial"]] for t in trials if t["kind"] == "hmm"}
    reps = [t for t in trials if t["kind"] == "repeat"]
    consistent = {t["case"]: ch[t["trial"]] == first[t["case"]] for t in reps}
    consistency_pass = sum(consistent.values()) >= N_REPEATS - 1

    per_case, k, n = {}, 0, 0
    for t in (t for t in trials if t["kind"] == "hmm"):
        c = ch[t["trial"]]
        if isinstance(c, int):
            n += 1
            k += c == t["x"]
        agree = c == t["x"] and consistent.get(t["case"], True)
        per_case[t["case"]] = ("mantener" if agree else "neutro",
                               {True: "coincide", False: "otro_arco"}.get(c == t["x"], c)
                               if isinstance(c, int) else c)

    if not (controls_pass and consistency_pass):
        verdict = "INCONCLUSO"        # la prueba no discrimina: no se juzga al HMM
        action = "no cambiar nada; ajustar la prueba (ver controles/consistencia)"
    elif n and _binom_p(k, n) <= ALPHA and _wilson_low(k, n) > 0.5:
        verdict = "HMM_VALIDADO"
        action = "mantener los casos que coinciden; los demás a neutro"
    elif n == 0 or k / n <= 0.5:
        verdict = "HMM_RECHAZADO"
        action = "revertir TODAS las resoluciones del HMM a neutro"
    else:
        verdict = "HMM_DUDOSO"
        action = "mantener sólo los casos que coinciden; revisar con más datos"

    return {"verdict": verdict, "action": action,
            "controles": f"{c_ok}/{len(c_dec)} decisivos correctos "
                         f"(p={_binom_p(c_ok, len(c_dec)):.3f})",
            "consistencia": f"{sum(consistent.values())}/{len(reps)}",
            "hmm": f"{k}/{n} decisivos coinciden (p={_binom_p(k, n):.3f}, "
                   f"cota inf. 90%={_wilson_low(k, n):.2f})",
            "por_caso": per_case}
