"""Rhythm bit, kick floor ("e", user decision 2026-09-30) - the ONE implementation shared by the New Library analyzer
(analyze_new_library_track_v1) and the app (vocal_questions.with_rhythm_rule).

In this library (progressive house and its derivatives) the kick carries the groove: a stretch without it is always a
fill, pre-drop or breakdown, never a groove led by something else. The rhythm activity count alone could not tell a
dense break (e.g. Gentleman (DJ) - Whispers, quadrature 8: snare/clap hits, kick 12 dB down) from a groove. So:

  - per BAR (1/8 of a quadrature), the kick energy = mean power of the HPSS percussive part below 150 Hz, in dB,
    relative to the track's own median bar;
  - a bar is "without kick" at <= -6 dB; only runs of >= 5 consecutive such bars count (shorter gaps are production
    detail and the groove continues);
  - a quadrature with at least half of its bars (4 of 8) inside such a run gets rhythm activity 0; every other
    quadrature keeps its stored rhythm_activity;
  - the result goes through the unchanged "jump" rule (rhythm_jump_rule.rhythm_bits).

Per-bar kick values are computed once per track and stored (output/rhythm_kick_bars_v1/<key>.json for the existing
library, kick_bars.json in a New Library analysis folder). Without them a track keeps the plain jump rule.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from rhythm_jump_rule import rhythm_bits

RHYTHM_RULE = "jump_kick_v1"
KICK_BAND_HZ = 150.0
KICK_ABSENT_DB = -6.0
KICK_MIN_BARS = 5
BARS_PER_QUADRATURE = 8
N_FFT, HOP = 2048, 512
ROOT = Path(__file__).resolve().parents[2]
KICK_BARS_DIR = ROOT / "output" / "rhythm_kick_bars_v1"
KICK_BARS_SCHEMA = "pha_kick_bars_v1"


def kick_bar_db(audio_path: str | Path, quadratures: list[dict]) -> list[list[float]]:
    """Per quadrature, the 8 per-bar kick energies (dB, absolute) of ``audio_path``."""
    import librosa
    y, sr = librosa.load(str(audio_path), sr=None, mono=True)
    _, perc = librosa.decompose.hpss(librosa.stft(y, n_fft=N_FFT, hop_length=HOP))
    power = np.abs(perc) ** 2
    freqs = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)
    band = power[freqs < KICK_BAND_HZ].sum(0)
    t = librosa.frames_to_time(np.arange(power.shape[1]), sr=sr, hop_length=HOP)
    out = []
    for q in quadratures:
        s0, s1 = float(q["start_seconds"]), float(q["end_seconds"])
        bar = (s1 - s0) / BARS_PER_QUADRATURE
        row = []
        for k in range(BARS_PER_QUADRATURE):
            sel = band[(t >= s0 + k * bar) & (t < s0 + (k + 1) * bar)]
            row.append(round(float(10 * np.log10((sel.mean() if len(sel) else 0.0) + 1e-12)), 2))
        out.append(row)
    return out


def kickless_quadratures(kick_db: list[list[float]]) -> list[bool]:
    flat = [v for row in kick_db for v in row]
    if not flat:
        return []
    med = float(np.median(flat))
    absent = [v - med <= KICK_ABSENT_DB for v in flat]
    inrun = [False] * len(flat)
    i = 0
    while i < len(flat):
        j = i
        while j < len(flat) and absent[j]:
            j += 1
        if j - i >= KICK_MIN_BARS:
            inrun[i:j] = [True] * (j - i)
        i = max(j, i + 1)
    out, pos = [], 0
    for row in kick_db:
        out.append(sum(inrun[pos:pos + len(row)]) >= len(row) / 2)
        pos += len(row)
    return out


def rhythm_bits_with_kick(activity: list[float], kick_db: list[list[float]] | None) -> list[int]:
    """R bits: activity of kickless quadratures set to 0, then the jump rule. ``kick_db`` None -> plain jump rule."""
    if kick_db is None:
        return rhythm_bits(activity)
    kickless = kickless_quadratures(kick_db)
    return rhythm_bits([0.0 if k else a for a, k in zip(activity, kickless)])


def rhythm_edges_with_kick(activity: list[float], kick_db: list[list[float]] | None) -> list[bool]:
    """rhythm_jump_rule.rhythm_edges on the SAME activity rhythm_bits_with_kick feeds the jump rule."""
    from rhythm_jump_rule import rhythm_edges
    if kick_db is None:
        return rhythm_edges(activity)
    kickless = kickless_quadratures(kick_db)
    return rhythm_edges([0.0 if k else a for a, k in zip(activity, kickless)])


def kick_bars_payload(quadratures: list[dict], kick_db: list[list[float]]) -> dict:
    return {"schema": KICK_BARS_SCHEMA, "quadrature_starts": [round(float(q["start_seconds"]), 3) for q in quadratures], "kick_db": kick_db}


def load_kick_bars(key: str, quadratures: list[dict], folder: Path | None = None) -> list[list[float]] | None:
    """Stored per-bar kick values for this exact quadrature grid, or None (missing, other grid, unreadable)."""
    for p in ([folder / "kick_bars.json"] if folder is not None else []) + [KICK_BARS_DIR / f"{key}.json"]:
        if not p.is_file():
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        starts = [round(float(q["start_seconds"]), 3) for q in quadratures]
        if d.get("schema") == KICK_BARS_SCHEMA and d.get("quadrature_starts") == starts and len(d.get("kick_db") or []) == len(starts):
            return d["kick_db"]
    return None
