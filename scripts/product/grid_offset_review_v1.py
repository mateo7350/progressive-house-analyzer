"""Grid-offset review (2026-10-28, redone 2026-12-23): where the REAL audio's kicks fall against the Rekordbox grid, and what
kind of problem that is. Pure numbers in, numbers out: no words in this module (the plan stores these numbers and the
screens build the sentences from them, outside the plan fingerprint).

PHA never writes the grid. A track is only FLAGGED here; fixing it happens in Rekordbox and the person comes back
("Corregí la grilla" re-exports the grid, the plan is recomputed, this measurement runs again and the flag closes when the
offset is gone).

What is measured: the signed distance (ms) between detected kick onsets, during REGULAR groove runs only (8 or more
consecutive beats that each have a kick within 0.45 of a beat of the grid, no stray kick inside the run), and the nearest grid
beat. The run rule is a reconstruction (the 2026-10-28 script was never committed); it reproduces that measurement
(2026-12-22: 185 tracks in common, median difference 0.2 ms, none above 20 ms).

Three corrections applied before anything is judged:
  * the detector's own lag, DETECTOR_BIAS_MS (measured once over 86,127 onsets, 2026-10-28): +6.7 ms, subtracted;
  * the MP3 decoder delay: Rekordbox's grid for an MP3 is placed on audio that still has the encoder delay (1105 samples)
    that the decoder PHA uses has already dropped. Measured 2026-12-22 on the real library: MP3 median -16.9 ms against WAV
    +8.1 ms, a difference of 25.0 ms; 1105 samples at 44.1 kHz is 25.06 ms. Added back for .mp3 (`decoder_delay_ms`);
    a format whose delay is unknown is NOT measured (never guessed);
  * nothing else: no per-track tuning.

The ambiguous band is narrow on purpose: past 0.45 of a beat the nearest beat is the other one, so a kick 0.46 of a beat early
is read as 0.54 late. Only offsets between AMBIGUOUS_BEAT_FRACTION and the run window reach the ambiguous verdict.

What the offset says (`kind`, only when flagged):
  corregible   - the same in the beginning, middle and end thirds and tight inside them: the grid is simply shifted;
                 `proposed_first_beat_ms` says where its first beat should be.
  otro_problema - it changes along the track (the tempo is off) or jumps (MAD): moving the grid is not the answer.
  ambiguo      - the offset is close to half a beat: the "kicks" may be the off-beat, so no position is proposed.

Thresholds are the ones in use before (50 ms; MAD 15 ms, three times the real maximum of ~5 ms). SEGMENT_SPREAD_MS (15) and
AMBIGUOUS_BEAT_FRACTION (0.4) are new and not validated against a real drifting or half-beat example: the two real flagged
tracks (Melted Pot, Crossing Souls) are both corregible with segment medians within 2 ms.
"""
import statistics
from pathlib import Path

import numpy as np

DETECTOR_BIAS_MS = 6.7
THRESHOLD_MS = 50.0
DISPERSION_MS = 15.0
SEGMENT_SPREAD_MS = 15.0
AMBIGUOUS_BEAT_FRACTION = 0.4
MIN_SEGMENT_KICKS = 5
RUN_BEATS = 8
RUN_WINDOW_BEAT_FRACTION = 0.45      # 220 ms at 122 BPM (the 2026-10-28 measurement used 200 ms)
NEGATIVE_SLACK_MS = 5.0
MP3_DELAY_SAMPLES = 1105
NO_DELAY_FORMATS = (".wav", ".aif", ".aiff", ".flac")
SEGMENT_NAMES = ("inicio", "medio", "fin")

FIXABLE, OTHER_PROBLEM, AMBIGUOUS = "corregible", "otro_problema", "ambiguo"


def decoder_delay_ms(path: str, sample_rate: float) -> float | None:
    """How much later Rekordbox's audio is than the audio PHA decodes, for this file format. None = unknown format."""
    ext = Path(path).suffix.lower()
    if ext == ".mp3":
        return MP3_DELAY_SAMPLES / float(sample_rate) * 1000.0
    if ext in NO_DELAY_FORMATS:
        return 0.0
    return None


def regular_run_samples(kicks, beats) -> list[tuple[float, float]]:
    """[(time_s, signed offset ms)] for the kicks inside regular groove runs: kick time minus the nearest grid beat."""
    kicks, beats = np.asarray(kicks, float), np.asarray(beats, float)
    if not len(kicks) or len(beats) < 2:
        return []
    window_ms = RUN_WINDOW_BEAT_FRACTION * float(np.median(np.diff(beats))) * 1000.0
    idx = np.searchsorted(beats, kicks)
    off = np.empty(len(kicks))
    near = np.empty(len(kicks), dtype=int)
    for n, (k, i) in enumerate(zip(kicks, idx)):
        j = min((j for j in (i - 1, i) if 0 <= j < len(beats)), key=lambda j: (abs(beats[j] - k), j))
        off[n], near[n] = (k - beats[j]) * 1000.0, j
    on_beat: dict[int, list[tuple[float, float]]] = {}
    for n in range(len(kicks)):
        if abs(off[n]) <= window_ms:
            on_beat.setdefault(int(near[n]), []).append((float(kicks[n]), float(off[n])))
    window = window_ms / 1000.0
    out: list[tuple[float, float]] = []
    run: list[int] = []
    for b in range(len(beats) + 1):
        if b in on_beat:
            run.append(b)
            continue
        if len(run) >= RUN_BEATS:
            lo, hi = beats[run[0]] - window, beats[run[-1]] + window
            stray = (kicks > lo) & (kicks < hi) & (np.abs(off) > window_ms)
            if not stray.any():
                out += [s for r in run for s in on_beat[r]]
        run = []
    return out


def _calibrated(values: list[float], delay_ms: float) -> float:
    return statistics.median(values) - DETECTOR_BIAS_MS + delay_ms


def review(samples: list[tuple[float, float]], span: tuple[float, float], beat_ms: float, first_beat_ms: float,
           delay_ms: float = 0.0) -> dict:
    """``samples``: regular_run_samples(); ``span``: (first beat s, last beat s) of the grid, split in thirds."""
    if not samples:
        return {"unmeasurable": True, "why": "sin_kicks_regulares"}
    t0, t1 = span
    third = (t1 - t0) / 3.0
    parts: list[list[float]] = [[], [], []]
    for t, o in samples:
        parts[min(2, max(0, int((t - t0) / third))) if third > 0 else 0].append(o)
    segments = [{"name": n, "n": len(p), "median_ms": round(_calibrated(p, delay_ms), 1)}
                for n, p in zip(SEGMENT_NAMES, parts) if len(p) >= MIN_SEGMENT_KICKS]
    if len(segments) < 2:
        return {"unmeasurable": True, "why": "pocos_kicks_por_tramo"}
    offsets = [o for _t, o in samples]
    median = statistics.median(offsets)
    calibrated = median - DETECTOR_BIAS_MS + delay_ms
    mad = statistics.median([abs(o - median) for o in offsets])
    spread = max(s["median_ms"] for s in segments) - min(s["median_ms"] for s in segments)
    reach = max([abs(calibrated)] + [abs(s["median_ms"]) for s in segments])
    flagged = reach > THRESHOLD_MS
    out = {"unmeasurable": False, "calibrated_ms": round(calibrated, 1), "mad_ms": round(mad, 1), "n": len(offsets),
           "segments": segments, "segment_spread_ms": round(spread, 1), "flagged": flagged}
    if not flagged:
        return out
    if abs(calibrated) >= AMBIGUOUS_BEAT_FRACTION * beat_ms:
        out["kind"] = AMBIGUOUS
    elif spread > SEGMENT_SPREAD_MS or mad >= DISPERSION_MS:
        out["kind"] = OTHER_PROBLEM
    else:
        out["kind"] = FIXABLE
        proposed = first_beat_ms + calibrated
        if -NEGATIVE_SLACK_MS <= proposed < 0:
            proposed = 0.0               # rounding noise around the very start
        while proposed < 0:
            proposed += beat_ms          # a first beat before the start of the audio: the next one
        out["proposed_first_beat_ms"] = round(proposed, 1)
        out["first_beat_ms"] = round(first_beat_ms, 1)
    return out


def review_track(kicks, grid: list[dict], delay_ms: float | None) -> dict:
    """One track: kick onsets (s) + Rekordbox grid rows + the decoder delay of its format (None = unknown format)."""
    if delay_ms is None:
        return {"unmeasurable": True, "why": "formato_sin_medir"}
    times = sorted(b["time_ms"] for b in grid)
    if len(times) < 16:
        return {"unmeasurable": True, "why": "grilla_corta"}
    beats = np.array(times) / 1000.0
    beat_ms = float(np.median(np.diff(times)))
    return review(regular_run_samples(kicks, beats), (float(beats[0]), float(beats[-1])), beat_ms, float(times[0]), delay_ms)
