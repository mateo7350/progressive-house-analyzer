"""Read-only audio probe: where does the audible music start? (numpy + stdlib ``wave``; ffmpeg for other formats).

librosa/soundfile are not installed in .venv-rekordbox-audit, so this reads
the first ~20 s of a PCM WAV directly and, for anything else (mp3, flac...),
decodes the first ~20 s with the ffmpeg already on PATH (nothing is installed
or downloaded). Results are cached by (path, mtime, size) in
output/review_cache/audio_probe.json. Unreadable formats return None (= unknown,
never flagged).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "output" / "review_cache" / "audio_probe.json"
WINDOW_MS = 10
ANALYZE_SECONDS = 20
AUDIBLE_REL = 0.05  # window RMS >= 5% of the loudest-5% window of the first 20 s (~ -26 dB)
STRONG_ONSET_REL_DB = -15.0  # window RMS >= this many dB below the p95 window (~17.8% of p95)


def first_audible_ms_from_samples(mono: np.ndarray, sample_rate: int) -> float | None:
    """Start (ms) of the first window whose RMS is >= AUDIBLE_REL x p95 window RMS."""
    win = max(1, int(sample_rate * WINDOW_MS / 1000))
    n = len(mono) // win
    if n < 2:
        return None
    rms = np.sqrt((mono[: n * win].reshape(n, win) ** 2).mean(axis=1))
    ref = float(np.percentile(rms, 95))
    if ref <= 1e-6:
        return None
    hits = np.nonzero(rms >= AUDIBLE_REL * ref)[0]
    return float(hits[0] * WINDOW_MS) if len(hits) else None


def first_strong_onset_ms_from_samples(mono: np.ndarray, sample_rate: int) -> float | None:
    """Start (ms) of the first window whose level is >= STRONG_ONSET_REL_DB relative to the p95 window RMS.

    Separate from AUDIBLE_REL/first_audible_ms_from_samples (never shared, never retuned): that rule is deliberately
    loose (~-26 dB) and used as a phase anchor elsewhere; a faint noise/breath intro can still cross it. This rule
    is stricter, meant only to find where a track's first SECTION cue should sit - the first window with real
    musical content, not just the first non-silent one."""
    win = max(1, int(sample_rate * WINDOW_MS / 1000))
    n = len(mono) // win
    if n < 2:
        return None
    rms = np.sqrt((mono[: n * win].reshape(n, win) ** 2).mean(axis=1))
    ref = float(np.percentile(rms, 95))
    if ref <= 1e-6:
        return None
    thr = ref * (10.0 ** (STRONG_ONSET_REL_DB / 20.0))
    hits = np.nonzero(rms >= thr)[0]
    return float(hits[0] * WINDOW_MS) if len(hits) else None


def _read_wav_head(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        ch, width, sr = w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(min(w.getnframes(), sr * ANALYZE_SECONDS))
    if width == 2:
        x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 3:
        b = np.frombuffer(raw, dtype=np.uint8)
        b = b[: len(b) // 3 * 3].reshape(-1, 3)
        x = ((b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16)) << 8 >> 8)
        x = x.astype(np.float32) / 8388608.0
    elif width == 4:
        x = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"unsupported sample width {width}")
    x = x[: len(x) // ch * ch].reshape(-1, ch).mean(axis=1)
    return x, sr


FFMPEG_RATE = 22050


def _read_with_ffmpeg(path: Path) -> tuple[np.ndarray, int]:
    """First ANALYZE_SECONDS as mono float32 via the system ffmpeg (handles mp3 encoder delay)."""
    exe = shutil.which("ffmpeg")
    if not exe:
        raise ValueError("ffmpeg not available")
    proc = subprocess.run([exe, "-v", "error", "-t", str(ANALYZE_SECONDS), "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(FFMPEG_RATE), "-"],
                          capture_output=True, timeout=120)
    if proc.returncode != 0 or not proc.stdout:
        raise ValueError("ffmpeg could not decode the file")
    return np.frombuffer(proc.stdout, dtype="<i2").astype(np.float32) / 32768.0, FFMPEG_RATE


def first_audible_ms(path: str | Path, use_cache: bool = True) -> float | None:
    p = Path(path)
    if not p.is_file():
        return None
    st = p.stat()
    key = f"v2|{p.resolve().as_posix().lower()}|{st.st_mtime_ns}|{st.st_size}"  # v2: mp3/other formats now decoded with ffmpeg
    cache = {}
    if use_cache and CACHE.is_file():
        try:
            cache = json.loads(CACHE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
    if key in cache:
        return cache[key]
    try:
        value = first_audible_ms_from_samples(*_read_wav_head(p))
    except (wave.Error, ValueError, OSError, EOFError):
        try:
            value = first_audible_ms_from_samples(*_read_with_ffmpeg(p))
        except (ValueError, OSError, subprocess.SubprocessError):
            value = None
    if use_cache:
        cache[key] = value
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(cache), encoding="utf-8")
    return value


def first_strong_onset_ms(path: str | Path, use_cache: bool = True) -> float | None:
    p = Path(path)
    if not p.is_file():
        return None
    st = p.stat()
    key = f"strong_onset_v1|{p.resolve().as_posix().lower()}|{st.st_mtime_ns}|{st.st_size}"
    cache = {}
    if use_cache and CACHE.is_file():
        try:
            cache = json.loads(CACHE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
    if key in cache:
        return cache[key]
    try:
        value = first_strong_onset_ms_from_samples(*_read_wav_head(p))
    except (wave.Error, ValueError, OSError, EOFError):
        try:
            value = first_strong_onset_ms_from_samples(*_read_with_ffmpeg(p))
        except (ValueError, OSError, subprocess.SubprocessError):
            value = None
    if use_cache:
        cache[key] = value
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(cache), encoding="utf-8")
    return value
