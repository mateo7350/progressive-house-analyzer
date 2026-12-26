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


def _band_power_db(power: np.ndarray, freqs: np.ndarray, t: np.ndarray, lo_hz: float, hi_hz: float | None,
                   quadratures: list[dict]) -> list[list[float]]:
    """Per quadrature, the 8 per-bar energies (dB, absolute) of ``power`` restricted to [lo_hz, hi_hz) - shared
    binning for kick_bar_db and other_bands_bar_db, so both read the exact same HPSS decomposition the same way."""
    sel = (freqs >= lo_hz) & (freqs < hi_hz) if hi_hz is not None else (freqs >= lo_hz)
    band = power[sel].sum(0)
    out = []
    for q in quadratures:
        s0, s1 = float(q["start_seconds"]), float(q["end_seconds"])
        bar = (s1 - s0) / BARS_PER_QUADRATURE
        row = []
        for k in range(BARS_PER_QUADRATURE):
            frame = band[(t >= s0 + k * bar) & (t < s0 + (k + 1) * bar)]
            row.append(round(float(10 * np.log10((frame.mean() if len(frame) else 0.0) + 1e-12)), 2))
        out.append(row)
    return out


def _percussive_spectrum(audio_path: str | Path):
    """One HPSS decomposition, shared by kick_bar_db and other_bands_bar_db (same N_FFT/HOP) - never recomputed
    twice for the same track in one process. Returns (power, freqs, frame_times)."""
    import librosa
    y, sr = librosa.load(str(audio_path), sr=None, mono=True)
    _, perc = librosa.decompose.hpss(librosa.stft(y, n_fft=N_FFT, hop_length=HOP))
    power = np.abs(perc) ** 2
    freqs = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)
    t = librosa.frames_to_time(np.arange(power.shape[1]), sr=sr, hop_length=HOP)
    return power, freqs, t


# How many rows above the last one wanted the percussive separation reads: its median filter across frequency is 31 rows
# wide (librosa's default), 15 to each side.
HPSS_REACH = 16


def rows_to_separate(freqs: np.ndarray, below_hz: float) -> tuple[int, int]:
    """(rows wanted, rows the separation needs) for everything under ``below_hz``. Separating only those rows gives the
    wanted ones bit for bit as separating the whole spectrum, at a small fraction of the time."""
    wanted = int((freqs < below_hz).sum())
    return wanted, wanted + HPSS_REACH


def kick_band_energy(audio_path: str | Path):
    """(energy per frame of the percussive part under KICK_BAND_HZ, frame_times, sample rate)."""
    import librosa
    import audio_load_v1 as audio
    y, sr = audio.load(audio_path)
    wanted, needed = rows_to_separate(librosa.fft_frequencies(sr=sr, n_fft=N_FFT), KICK_BAND_HZ)
    _, perc = librosa.decompose.hpss(librosa.stft(y, n_fft=N_FFT, hop_length=HOP)[:needed])
    energy = (np.abs(perc) ** 2)[np.arange(perc.shape[0]) < wanted].sum(axis=0)  # a copy: rows add up in the same order
    return energy, librosa.frames_to_time(np.arange(energy.shape[0]), sr=sr, hop_length=HOP), sr


def kick_bar_db(audio_path: str | Path, quadratures: list[dict]) -> list[list[float]]:
    """Per quadrature, the 8 per-bar kick energies (dB, absolute) of ``audio_path``."""
    power, freqs, t = _percussive_spectrum(audio_path)
    return _band_power_db(power, freqs, t, 0.0, KICK_BAND_HZ, quadratures)


# "Posible filtro de kick" (docs/REVIEW_FLAGS_HUMAN_EAR_V1.md, flag 1): the three OTHER percussive bands, same HPSS
# decomposition and per-bar binning as the kick band above - only the frequency window differs.
OTHER_BANDS: dict[str, tuple[float, float | None]] = {"snare": (150.0, 2000.0), "hats": (2000.0, 6000.0), "shaker": (6000.0, None)}
BAND_STABLE_DB = 3.0  # "stay within 3 dB of their own track-normal level"
KICK_FADE_DROP_DB = 8.0  # "no one-bar drop of 8 dB or more on entering the run"


def other_bands_bar_db(audio_path: str | Path, quadratures: list[dict]) -> dict[str, list[list[float]]]:
    """Per quadrature, the 8 per-bar energies (dB) of each of OTHER_BANDS - one HPSS decomposition shared by the
    three bands (never kick, which is computed and stored separately by kick_bar_db)."""
    power, freqs, t = _percussive_spectrum(audio_path)
    return {name: _band_power_db(power, freqs, t, lo, hi, quadratures) for name, (lo, hi) in OTHER_BANDS.items()}


def kickless_runs(kick_db: list[list[float]]) -> list[tuple[int, int]]:
    """(start, end-exclusive) bar-index pairs of every run of >= KICK_MIN_BARS consecutive "without kick" bars
    (<= KICK_ABSENT_DB under the track's own median bar), over the whole flattened bar sequence."""
    flat = [v for row in kick_db for v in row]
    if not flat:
        return []
    med = float(np.median(flat))
    absent = [v - med <= KICK_ABSENT_DB for v in flat]
    runs = []
    i = 0
    while i < len(flat):
        j = i
        while j < len(flat) and absent[j]:
            j += 1
        if j - i >= KICK_MIN_BARS:
            runs.append((i, j))
        i = max(j, i + 1)
    return runs


def kickless_quadratures(kick_db: list[list[float]]) -> list[bool]:
    runs = kickless_runs(kick_db)
    inrun = [False] * sum(len(row) for row in kick_db)
    for i, j in runs:
        inrun[i:j] = [True] * (j - i)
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


# ---------------------------------------------------------------------------------------- "Posible filtro de kick"
def _runs_covering(quadrature_bar_range: tuple[int, int], runs: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Which of the TRUE runs (as kickless_runs found them, never clipped to one quadrature) overlap this
    quadrature's own bar range - a quadrature in the middle of a run must inherit the WHOLE run's pass/fail, not a
    fresh check starting at its own first bar (that would miss an abrupt drop that happened earlier in the run)."""
    q0, q1 = quadrature_bar_range
    return [r for r in runs if r[0] < q1 and r[1] > q0]


def _run_passes_criterion(run: tuple[int, int], kick_flat: list[float], other_flat: dict[str, list[float]], medians: dict[str, float]) -> bool:
    """One contiguous kickless run: every bar of the three other bands within BAND_STABLE_DB of its own track
    median, AND no one-bar drop of KICK_FADE_DROP_DB or more in kick right where the run starts (the bar before it,
    if any, compared to the run's own first bar) - a sudden cut is a breakdown/mute, not a filter fading in."""
    start, end = run
    for name, flat in other_flat.items():
        if any(abs(flat[i] - medians[name]) > BAND_STABLE_DB for i in range(start, end)):
            return False
    if start > 0 and (kick_flat[start - 1] - kick_flat[start]) >= KICK_FADE_DROP_DB:
        return False
    return True


def kick_filter_quadratures(quadratures: list[dict], kick_db: list[list[float]], other_bands_db: dict[str, list[list[float]]] | None,
                            activity: list[float]) -> list[bool]:
    """Per quadrature: True only where the kick floor (rule "e") actually changed the rhythm bit here (a quadrature
    whose activity the kick floor zeroed out AND where that zeroing flipped the result vs the plain jump rule) AND
    the quadrature's own kickless run looks like a filter - not a real drop: the other three percussive bands stay
    steady and the kick itself faded rather than cut. ``other_bands_db`` None (not computed for this track yet) ->
    every quadrature False, same as no evidence."""
    n = len(quadratures)
    if other_bands_db is None or n == 0:
        return [False] * n
    kickless = kickless_quadratures(kick_db)
    with_kick, without_kick = rhythm_bits_with_kick(activity, kick_db), rhythm_bits(activity)
    caused = [kickless[i] and with_kick[i] != without_kick[i] for i in range(n)]
    runs = kickless_runs(kick_db)
    kick_flat = [v for row in kick_db for v in row]
    other_flat = {name: [v for row in rows for v in row] for name, rows in other_bands_db.items()}
    medians = {name: float(np.median(flat)) for name, flat in other_flat.items()}
    bar_pos, bar_ranges = 0, []
    for row in kick_db:
        bar_ranges.append((bar_pos, bar_pos + len(row)))
        bar_pos += len(row)
    out = []
    for i in range(n):
        if not caused[i]:
            out.append(False)
            continue
        covering = _runs_covering(bar_ranges[i], runs)
        out.append(bool(covering) and all(_run_passes_criterion(r, kick_flat, other_flat, medians) for r in covering))
    return out


def kick_filter_windows(quadratures: list[dict], kick_db: list[list[float]], other_bands_db: dict[str, list[list[float]]] | None,
                        activity: list[float]) -> list[dict]:
    """Contiguous runs of kick_filter_quadratures() as {start_seconds, end_seconds, quadratures} windows - the
    "Posible filtro de kick" review flag's ``data``."""
    flagged = kick_filter_quadratures(quadratures, kick_db, other_bands_db, activity)
    out, i = [], 0
    while i < len(flagged):
        if not flagged[i]:
            i += 1
            continue
        j = i
        while j < len(flagged) and flagged[j]:
            j += 1
        out.append({"start_seconds": float(quadratures[i]["start_seconds"]), "end_seconds": float(quadratures[j - 1]["end_seconds"]),
                    "quadratures": [int(quadratures[k]["quadrature"]) for k in range(i, j)]})
        i = j
    return out


def kick_bars_payload(quadratures: list[dict], kick_db: list[list[float]], other_bands_db: dict[str, list[list[float]]] | None = None) -> dict:
    out = {"schema": KICK_BARS_SCHEMA, "quadrature_starts": [round(float(q["start_seconds"]), 3) for q in quadratures], "kick_db": kick_db}
    if other_bands_db is not None:
        out["other_bands_db"] = other_bands_db
    return out


def load_kick_bars(key: str, quadratures: list[dict], folder: Path | None = None) -> list[list[float]] | None:
    """Stored per-bar kick values for this exact quadrature grid, or None (missing, other grid, unreadable)."""
    d = _load_kick_bars_doc(key, quadratures, folder)
    return d["kick_db"] if d else None


def load_other_bands(key: str, quadratures: list[dict], folder: Path | None = None) -> dict[str, list[list[float]]] | None:
    """Stored per-bar energies of the three OTHER bands for this exact quadrature grid, or None (not computed for
    this track yet, missing, other grid, unreadable) - the kick filter flag simply does not fire without it."""
    d = _load_kick_bars_doc(key, quadratures, folder)
    other = d.get("other_bands_db") if d else None
    return other if other and set(other) == set(OTHER_BANDS) else None


def _load_kick_bars_doc(key: str, quadratures: list[dict], folder: Path | None) -> dict | None:
    for p in ([folder / "kick_bars.json"] if folder is not None else []) + [KICK_BARS_DIR / f"{key}.json"]:
        if not p.is_file():
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        starts = [round(float(q["start_seconds"]), 3) for q in quadratures]
        if d.get("schema") == KICK_BARS_SCHEMA and d.get("quadrature_starts") == starts and len(d.get("kick_db") or []) == len(starts):
            return d
    return None
