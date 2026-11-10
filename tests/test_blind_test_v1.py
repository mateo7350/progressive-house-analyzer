"""Verificaciones de blind_test.py (diseño de Opus, 2026-10-17, usado tal cual como especificación ejecutable).
Correr con: python3 -m pytest -q, o vía tests/test_blind_test_v1_discoverable.py para `python -m unittest
discover`. NO MODIFICAR estos cuerpos de test - solo el import cambia (scripts/product/blind_test_v1.py en vez
del blind_test.py original) para integrarlo al resto del código de producción."""
import random
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from blind_test_v1 import (arc_chords, arc_positions, diatonic_set, arc_pad, render_pair,  # noqa: E402
                           build_session, analyze, ring_dist, fragment_window,
                           N_CONTROLS, N_REPEATS, MIN_REPEAT_GAP, SR, _rms)


# ---------- teoría: el pad representa al arco y sólo al arco ----------
def test_chords_belong_to_both_scales_of_arc():
    for off in (0, 1):
        for arc in range(6):
            p1, p2 = arc_positions(arc, off)
            both = diatonic_set(p1) & diatonic_set(p2)
            for chord in arc_chords(arc, off):
                assert set(chord) <= both


def test_pads_differ_only_by_transposition():
    # mismos intervalos internos en todos los arcos
    shapes = {tuple(sorted((n - c[0]) % 12 for n in c))
              for arc in range(6) for c in arc_chords(arc)}
    assert len(shapes) == 1                           # todas tríadas menores


def test_pad_spectrum_peaks_are_chord_notes():
    y = arc_pad(0, bpm=124)
    half = len(y) // 2
    seg = y[: half // 2]                              # primer acorde
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    freqs = np.fft.rfftfreq(len(seg), 1 / SR)
    band = (freqs > 120) & (freqs < 700)
    top = freqs[band][np.argsort(spec[band])[-3:]]
    pcs = {int(round(12 * np.log2(f / 440) + 69)) % 12 for f in top}
    assert pcs <= set(arc_chords(0)[0])


def test_equal_level_between_options():
    rng = np.random.default_rng(0)
    frag = rng.normal(0, 0.1, SR * 8)
    pads = [arc_pad(a, 124) for a in range(6)]
    for a in range(6):
        for b in range(6):
            A, B = render_pair(frag, pads[a], pads[b])
            f = frag[:len(A)]
            ra = A - (A @ f / (f @ f)) * f            # parte del pad en A
            rb = B - (B @ f / (f @ f)) * f            # parte del pad en B
            assert abs(_rms(ra) - _rms(rb)) / _rms(ra) < 0.03
            assert np.allclose(A @ f, B @ f, rtol=0.02)   # misma ganancia final


def test_fragment_window_is_4_bars_inside_cuadratura():
    s, e = fragment_window(10.0, 25.5, bpm=124)
    assert abs((e - s) - 4 * 4 * 60 / 124) < 1e-9 and s >= 10.0 and e <= 25.5


# ---------- sesión ----------
def _cases():
    rng = random.Random(1)
    hmm = []
    for i in range(15):
        a = rng.randrange(6)
        hmm.append({"id": f"h{i}", "arc_hmm": a, "arc_other": (a + rng.choice((2, 3))) % 6})
    pool = [{"id": f"c{i}", "arc_true": rng.randrange(6)} for i in range(30)]
    return hmm, pool


def test_session_structure_and_reproducibility():
    hmm, pool = _cases()
    s1, s2 = build_session(hmm, pool, 7), build_session(hmm, pool, 7)
    assert s1 == s2
    kinds = [t["kind"] for t in s1]
    assert kinds.count("hmm") == 15 and kinds.count("control") == N_CONTROLS
    assert kinds.count("repeat") == N_REPEATS
    for r in (t for t in s1 if t["kind"] == "repeat"):
        o = next(t for t in s1 if t["kind"] == "hmm" and t["case"] == r["case"])
        assert r["trial"] - o["trial"] >= MIN_REPEAT_GAP
        assert r["x_is_A"] != o["x_is_A"]


def test_control_foils_match_hmm_distances():
    hmm, pool = _cases()
    d_hmm = sorted({ring_dist(c["arc_hmm"], c["arc_other"]) for c in hmm})
    for t in build_session(hmm, pool, 3):
        if t["kind"] == "control":
            assert ring_dist(t["x"], t["y"]) in d_hmm


def test_A_B_balance():
    hmm, pool = _cases()
    s = [t for t in build_session(hmm, pool, 5) if t["kind"] in ("hmm", "control")]
    nA = sum(t["x_is_A"] for t in s)
    assert abs(nA - len(s) / 2) <= 1


# ---------- análisis: las tres situaciones que importan ----------
def _respond(session, f):
    return {t["trial"]: f(t) for t in session}


def pick(t, arc):
    return "A" if t["A"] == arc else "B"


def test_perfect_listener_validates():
    hmm, pool = _cases(); s = build_session(hmm, pool, 2)
    r = analyze(s, _respond(s, lambda t: pick(t, t["x"])))
    assert r["verdict"] == "HMM_VALIDADO"
    assert all(v[0] == "mantener" for v in r["por_caso"].values())


def test_random_listener_is_inconclusive_not_rejection():
    hmm, pool = _cases(); s = build_session(hmm, pool, 2)
    rng = random.Random(9)
    r = analyze(s, _respond(s, lambda t: rng.choice("AB")))
    assert r["verdict"] in ("INCONCLUSO", "HMM_DUDOSO", "HMM_VALIDADO", "HMM_RECHAZADO")
    # con un oyente al azar los controles casi nunca pasan:
    fails = 0
    for seed in range(200):
        rng = random.Random(seed)
        fails += analyze(s, _respond(s, lambda t: rng.choice("AB")))["verdict"] == "INCONCLUSO"
    assert fails >= 190


def test_good_ear_but_hmm_wrong_rejects():
    hmm, pool = _cases(); s = build_session(hmm, pool, 2)
    r = analyze(s, _respond(s, lambda t: pick(t, t["x"] if t["kind"] == "control" else t["y"])))
    assert r["verdict"] == "HMM_RECHAZADO"
    assert all(v[0] == "neutro" for v in r["por_caso"].values())


def test_both_ok_sends_case_to_neutral():
    hmm, pool = _cases(); s = build_session(hmm, pool, 2)
    target = hmm[0]["id"]
    r = analyze(s, _respond(s, lambda t: "both_ok" if t["case"] == target
                            else pick(t, t["x"])))
    assert r["por_caso"][target][0] == "neutro"
