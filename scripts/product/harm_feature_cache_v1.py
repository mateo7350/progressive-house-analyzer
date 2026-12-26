"""harm_feature_cache_v1 (2026-11-04, Bloque D point 1d). Caches the two genuinely expensive, purely
audio-dependent pieces build_harm_plan() computes every run - build_harm_plan_v1.compute_anchors() (kick
onset detection + HPSS corroborator + inicio/kick anchors) and harmonic_compat_color_v1.analyze_track()
(HPSS + per-band chroma over the whole track) - keyed by exactly the inputs that can change their result
(audio content + the few other real inputs for anchors; audio content alone for the track chroma). Never
windows, native_vocal or any human decision - those cannot change either function's result, which is
precisely why caching them is safe and the whole point of this module.

Without this, D10's own fingerprint-based skip (a VIGENTE plan is never recomputed) only helps when
NOTHING changed; the real, common case this fixes is the opposite - a single new "voz"/"compas" answer,
or an unrelated code change elsewhere, used to force a full ~90s re-analysis of the SAME audio from
scratch, because build_harm_plan() itself never writes to disk (by design - see NoWriteTests) and so had
nothing to reuse across runs. This module is the caller-side cache build_harm_plan_v1.py's own
precomputed_anchors/precomputed_track parameters were added for.

Pickle, not JSON - a HarmonicColorTrack/anchor list holds numpy arrays and small dataclasses, with no
existing JSON encoding in this project and no reason to invent one. Local-only, produced and consumed by
this same codebase, never untrusted input - same trust model as every other file this project writes
under data/."""
from __future__ import annotations

import hashlib
import os
import pickle
import sys
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

DEFAULT_CACHE_DIR = ROOT / "data" / "harm_feature_cache"

# 2026-11-10 (Opus correction): the cache key must be audio + EXTRACTOR VERSION + its own parameters -
# NEVER the whole build_harm_plan_v1/HARM_CODE_FILES code fingerprint (that is harm_plan_store_v1's own,
# separate key, for deciding whether a STORED PLAN is still vigente - a code change unrelated to anchor-
# finding or chroma extraction must never empty this cache). These two strings are bumped BY HAND exactly
# when the corresponding extractor's own algorithm or parameters change - compute_anchors() (kick onset
# detection, phase_anchors_v1 thresholds, the HPSS corroborator) and harmonic_compat_color_v1.analyze_track
# (N_FFT/HOP/band edges, HPSS, chroma_cqt). Anything else in the codebase changing does not touch these.
ANCHORS_EXTRACTOR_VERSION = "v1"
TRACK_EXTRACTOR_VERSION = "v1"
KICKS_EXTRACTOR_VERSION = "v1"      # 2026-12-23: kick onsets alone, for the grid-offset review (the same detector compute_anchors uses)


def _key(parts: tuple) -> str:
    return hashlib.sha256(repr(parts).encode("utf-8")).hexdigest()


def cache_dir(override: Path | None = None) -> Path:
    d = override or DEFAULT_CACHE_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def has(cache_name: str, key_parts: tuple, directory: Path | None = None) -> bool:
    return (cache_dir(directory) / f"{cache_name}_{_key(key_parts)}.pkl").is_file()


def get_or_compute(cache_name: str, key_parts: tuple, compute: Callable[[], object],
                   directory: Path | None = None) -> tuple[object, bool]:
    """Returns (result, was_cached). A corrupt/unreadable cache entry is treated as a miss - recomputed
    and overwritten, never a crash (the whole cache is disposable; losing an entry only costs time, never
    correctness, since every entry is reproducible from its own key_parts)."""
    path = cache_dir(directory) / f"{cache_name}_{_key(key_parts)}.pkl"
    if path.is_file():
        try:
            return pickle.loads(path.read_bytes()), True
        except Exception:  # noqa: BLE001 - corrupt/incompatible cache entry, never fatal
            pass
    result = compute()
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_bytes(pickle.dumps(result))
    try:
        tmp.replace(path)
    except PermissionError:  # Windows, while another process reads the same entry: it holds the same result
        tmp.unlink(missing_ok=True)
    return result, False


def _anchors_params() -> tuple:
    """The real, current parameter values compute_anchors() depends on (phase_anchors_v1's own thresholds)
    - included directly, not just a hand-bumped version string, so a parameter TUNE that nobody remembers
    to version-bump still invalidates the cache automatically."""
    import phase_anchors_v1 as pa
    return (pa.BAR, pa.MIN_GAP, pa.MIN_RUN, pa.TOL, pa.MARKER_TOL, pa.ANCHOR_TOLERANCE_MS)


def _track_params() -> tuple:
    import harmonic_compat_color_v1 as hc
    return (hc.N_FFT, hc.HOP, hc.LOW_BAND_HZ, hc.MIDHIGH_BAND_HZ)


def anchors_key(audio_sha256: str, grid_fingerprint: str, cue0_ms: float, first_audible_ms: float | None) -> tuple:
    return ("anchors", ANCHORS_EXTRACTOR_VERSION, _anchors_params(), audio_sha256, grid_fingerprint,
           round(float(cue0_ms), 3), None if first_audible_ms is None else round(float(first_audible_ms), 3))


def kicks_key(audio_sha256: str) -> tuple:
    import rhythm_kick_floor as kf
    return ("kicks", KICKS_EXTRACTOR_VERSION, (kf.KICK_BAND_HZ, kf.HOP), audio_sha256)


def track_key(audio_sha256: str) -> tuple:
    return ("track", TRACK_EXTRACTOR_VERSION, _track_params(), audio_sha256)
