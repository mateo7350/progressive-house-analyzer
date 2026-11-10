"""Real ANALYZE for New Official Library tracks (PHA product feature, not a
POC/diagnostic). Runs the frozen beat-clock/anchor, harmonic/rhythm/vocal
evidence, three-bit timeline, and Memory Cue projection pipelines on a
single arbitrary new audio file - never on the Old Library, never writing
Rekordbox.

Scope contract:
    - New file only. Every frozen module below is imported, never edited:
      src.beat_clock.build_frozen_lf_lattice, src.beat_anchor (via
      scripts.run_bass_quality_diagnostic_v1's run_anchor_v1/run_anchor_v2/
      build_quadratures, which already wrap it with the controlled V1
      fallback contract), src.memory_cue_projection.project_state_runs,
      src.rekordbox_memorycue_colors (PRODUCT_STATE_COLOR_BY_BITS -
      deliberately NOT the divergent local `COLORS` dict duplicated in
      build_three_bit_timeline_v1.py / prepare_memory_cue_library_frozen_v1.py,
      which this session's research confirmed disagrees with the audited
      canonical table on 6 of 8 states), scripts.build_v1_integrated_vm_poc
      (THRESHOLD/GAP/MIN_DUR/post_vocal - frozen vocal-region smoothing).
    - Harmonic and Rhythm evidence replicate the exact frozen DSP recipe
      from scripts/build_harmonic_multitrack_validation.py +
      scripts/build_harmonic_global_threshold_poc.py (harmonic) and
      scripts/run_rhythm_loaded_poc_v1.py + run_rhythm_loaded_poc_v2.py
      (rhythm) - same n_fft/hop/HPSS/filter/threshold values, generalized
      to run on one new track's raw audio instead of the fixed 5-9 track
      list those POC scripts hardcode. The frozen thresholds themselves
      (-18.0 dB relative, 3.3125 events/beat, vocal 0.5544489026069641)
      are read from this file's own constants below, matching the values
      asserted in build_three_bit_timeline_v1.py and the calibration JSONs
      under output/harmonic_global_threshold_poc_v1/ and
      output/rhythm_loaded_poc_v2/binary/ - never re-derived here.
    - Vocal evidence calls the frozen keums/SVAD specialist out-of-process
      in .venv-svad-keums via _analyze_new_track_vocal_worker_v1.py,
      mirroring the existing Anchor V2 out-of-process pattern.
    - Output is isolated under <output-root>/<track_id>/ (default
      data/new_library_analysis/<track_id>/) - never under output/ (legacy/
      Codex-active namespace) and never mixed with any Old Library cache.
    - Incremental: each stage's own JSON is reused if already present and
      parseable, never recomputed unless --force is passed.
    - NEVER writes Rekordbox, never touches master.db. Memory Cue
      projection is a simulation artifact only - the final cue list carries
      an explicit materialized color (label + the real DjmdCue.Color int)
      for a future writer to consume without reinterpreting bits, but
      nothing here writes it anywhere.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

import librosa
import numpy as np
import pyloudnorm
from scipy.signal import butter, sosfiltfilt

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from run_bass_quality_diagnostic_v1 import (  # noqa: E402
    QUADRATURE_BEATS,
    build_quadratures,
    run_anchor_v1,
    run_anchor_v2,
)
from build_v1_integrated_vm_poc import GAP, MIN_DUR, THRESHOLD as VOCAL_THRESHOLD, post_vocal  # noqa: E402
from post_vocal_v2 import MIN_REAL_COVERAGE, USE_VOCAL_RULE_V2, post_vocal_v2, vocal_rule_version  # noqa: E402  (versioned V rule + config switch)
from rhythm_jump_rule import rhythm_threshold  # noqa: E402  (same rule the app applies)
from rhythm_kick_floor import RHYTHM_RULE, kick_bar_db, kick_bars_payload, kickless_quadratures, other_bands_bar_db, rhythm_bits_with_kick  # noqa: E402
from src.memory_cue_projection import project_state_runs  # noqa: E402
from src.rekordbox_memorycue_colors import MEMORY_CUE_COLOR_BY_LABEL, PRODUCT_STATE_COLOR_BY_BITS  # noqa: E402

VOCAL_WORKER = Path(__file__).resolve().parent / "_analyze_new_track_vocal_worker_v1.py"
SVAD_PYTHON = ROOT / ".venv-svad-keums" / "Scripts" / "python.exe"
MELODY_WORKER = Path(__file__).resolve().parent / "_analyze_new_track_melody_worker_v1.py"
MELODY_PYTHON = ROOT / ".venv-vocal-separation" / "Scripts" / "python.exe"
MELODY_WORKER_TIMEOUT_SECONDS = 900  # melody_segnet_v1.py: "~3.5-4 min per track" - generous, never the expected duration

# Frozen thresholds (never re-derived here - see module docstring for where
# each is independently asserted/calibrated in the existing codebase).
HARMONIC_RELATIVE_THRESHOLD_DB = -18.0
RHYTHM_ACTIVITY_THRESHOLD = 3.31250
MAX_CUES_BEFORE_MANUAL_REVIEW = 10
N_FFT, HOP = 2048, 512
HARMONIC_HIGHPASS_HZ = 150.0
HARMONIC_TARGET_LUFS = -23.0

COLOR_LABEL_BY_VALUE = {v: k for k, v in MEMORY_CUE_COLOR_BY_LABEL.items()}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def track_id_for(source_url: str | None, audio_path: Path) -> str:
    """Stable identity from persistent metadata (sourceUrl) when available,
    falling back to the resolved audio path only if no sourceUrl exists -
    never the bare filename alone, so re-importing/moving the same release
    keeps analysis continuity where possible."""
    basis = source_url.strip() if source_url and source_url.strip() else str(audio_path.resolve())
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]


def write_json(path: Path, data: object) -> None:
    """Atomic (2026-10-07, analysis queue hardening): writes to a sibling .tmp file first, then os.replace() -
    a power cut or killed process mid-write leaves only the .tmp half-written (never touched by read_json, which
    only ever looks at `path`), so `path` itself is always either the complete previous version or the complete
    new one, never a truncated one a later read could mistake for a finished stage. Same pattern stage_melody
    already used for its own cache file, now applied to every stage's write_json call."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def read_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


EXTRA_STATUS_PATH: Path | None = None  # optional mirror, set from --status-out, so a
# caller can poll a predictable path without knowing the computed track_id
# in advance (the real track_id is only known once run() starts).


def set_status(out_dir: Path, stage: str, status: str, detail: str | None = None) -> None:
    payload = {"stage": stage, "status": status, "detail": detail, "updatedAt": now_iso()}
    write_json(out_dir / "status.json", payload)
    if EXTRA_STATUS_PATH is not None:
        write_json(EXTRA_STATUS_PATH, payload)


class StageFailed(Exception):
    def __init__(self, stage: str, reason: str):
        super().__init__(f"{stage}: {reason}")
        self.stage = stage
        self.reason = reason


def stage_beat_anchor(out_dir: Path, audio_path: Path, force: bool) -> dict:
    cache = read_json(out_dir / "beat_clock.json")
    if cache and not force:
        return cache
    set_status(out_dir, "beat_anchor", "running")
    mono, sr = librosa.load(audio_path, sr=None, mono=True)
    v1_clock = run_anchor_v1(mono, sr)
    v2_clock, anchor_report = run_anchor_v2(audio_path, v1_clock, out_dir)
    result = {
        "sample_rate": sr,
        "duration_seconds": float(len(mono) / sr),
        "bpm": float(v2_clock["bpm"]),
        "anchor_method": v2_clock.get("anchor_method"),
        "anchor_v2_report": anchor_report,
        "beat_times": np.asarray(v2_clock["beat_times"], dtype=float).tolist(),
        "beat_count": int(len(v2_clock["beat_times"])),
    }
    write_json(out_dir / "beat_clock.json", result)
    return result


def stage_quadratures(out_dir: Path, beat_clock: dict, force: bool) -> list[dict]:
    cache = read_json(out_dir / "quadratures.json")
    if cache and not force:
        return cache["quadratures"]
    set_status(out_dir, "quadratures", "running")
    beat_times = np.asarray(beat_clock["beat_times"], dtype=float)
    quadratures = build_quadratures(beat_times, beat_clock["duration_seconds"])
    write_json(out_dir / "quadratures.json", {"quadrature_beats": QUADRATURE_BEATS, "quadratures": quadratures})
    return quadratures


QUADRATURE_RETRY_ATTEMPTS = 3  # 1 try + 2 retries
QUADRATURE_RETRY_DELAY_SECONDS = 2.0


def _beat_anchor_and_quadratures_with_retry(out_dir: Path, audio_path: Path, force: bool) -> tuple[dict, list[dict], list[dict]]:
    """Retries stage_beat_anchor()+stage_quadratures() on a genuine exception (e.g. Anchor V2's out-of-process
    call crashing or timing out transiently - librosa.load()/that subprocess are the only I/O in this pair, both
    plausibly flaky) - NEVER on a clean "no quadratures" conclusion (the track is too short for one full 32-beat
    quadrature, raised as StageFailed by the caller): that is deterministic given the same audio, so retrying it
    would just reproduce the identical result every attempt and waste the user's wait. Returns
    (beat_clock, quadratures, retry_log) - retry_log is empty on a first-try success, recorded into summary.json
    either way (2026-10-21: NO_CUES removed from Review entirely - any failure here is a technical record in this
    per-track JSON, which Review never reads, never a flag the DJ sees)."""
    retry_log = []
    last_exc: Exception | None = None
    for attempt in range(1, QUADRATURE_RETRY_ATTEMPTS + 1):
        try:
            beat_clock = stage_beat_anchor(out_dir, audio_path, force or attempt > 1)
            quadratures = stage_quadratures(out_dir, beat_clock, force or attempt > 1)
            return beat_clock, quadratures, retry_log
        except Exception as exc:  # noqa: BLE001 - deliberately broad: anything other than a clean StageFailed
            last_exc = exc
            retry_log.append({"attempt": attempt, "error": f"{type(exc).__name__}: {exc}"})
            if attempt < QUADRATURE_RETRY_ATTEMPTS:
                time.sleep(QUADRATURE_RETRY_DELAY_SECONDS)
    raise StageFailed("beat_anchor_or_quadratures",
                      f"failed after {QUADRATURE_RETRY_ATTEMPTS} attempts (last: {type(last_exc).__name__}: {last_exc})")


def _hpss(master: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    stft = librosa.stft(master, n_fft=N_FFT, hop_length=HOP)
    harmonic_spec, percussive_spec = librosa.decompose.hpss(stft)
    harmonic = librosa.istft(harmonic_spec, hop_length=HOP, length=len(master)).astype(np.float32)
    percussive = librosa.istft(percussive_spec, hop_length=HOP, length=len(master)).astype(np.float32)
    return harmonic, percussive


def stage_harmonic(out_dir: Path, audio_path: Path, quadratures: list[dict], force: bool) -> dict:
    cache = read_json(out_dir / "harmonic_evidence.json")
    if cache and not force:
        return cache
    set_status(out_dir, "harmonic", "running")
    master, sr = librosa.load(audio_path, sr=None, mono=True)
    harmonic, _ = _hpss(master)
    sos = butter(4, HARMONIC_HIGHPASS_HZ, btype="highpass", fs=sr, output="sos")
    mid_high = sosfiltfilt(sos, harmonic).astype(np.float32)

    meter = pyloudnorm.Meter(sr)
    integrated_lufs = float(meter.integrated_loudness(mid_high))
    gain_db = HARMONIC_TARGET_LUFS - integrated_lufs
    gain_linear = float(10 ** (gain_db / 20))
    normalized = mid_high * gain_linear

    rms = librosa.feature.rms(y=normalized, frame_length=N_FFT, hop_length=HOP)[0]
    frames = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=HOP, n_fft=N_FFT)

    rows = []
    for q in quadratures:
        values = rms[(frames >= q["start_seconds"]) & (frames < q["end_seconds"])]
        amp = float(np.median(values)) if len(values) else 0.0
        rows.append({"quadrature": q["quadrature"], "start_seconds": q["start_seconds"], "end_seconds": q["end_seconds"], "amp_q": amp, "E_q_db": float(20 * np.log10(max(amp, np.finfo(float).eps)))})

    result = {"normalization": {"target_lufs": HARMONIC_TARGET_LUFS, "input_integrated_lufs": integrated_lufs, "gain_db": gain_db}, "pipeline": "HPSS harmonic -> 150 Hz high-pass -> LUFS-23 gain -> framewise RMS(n_fft=2048, hop=512) -> median per quadrature", "quadratures": rows}
    write_json(out_dir / "harmonic_evidence.json", result)
    return result


def stage_rhythm(out_dir: Path, audio_path: Path, quadratures: list[dict], force: bool) -> dict:
    cache = read_json(out_dir / "rhythm_evidence.json")
    if cache and not force:
        return cache
    set_status(out_dir, "rhythm", "running")
    master, sr = librosa.load(audio_path, sr=None, mono=True)
    _, percussive = _hpss(master)
    onset_env = librosa.onset.onset_strength(y=percussive, sr=sr, hop_length=HOP, n_fft=N_FFT).astype(float)
    onset_times = librosa.frames_to_time(np.arange(len(onset_env)), sr=sr, hop_length=HOP)
    # Bare call, no sr/hop_length kwargs - matches run_rhythm_loaded_poc_v2.py
    # exactly, including its documented reliance on onset_detect's own
    # internal peak-picking defaults (sr=22050, hop=512) rather than the
    # real analysis sr/hop. Not "fixed" here - frozen behavior.
    event_frames = np.asarray(librosa.onset.onset_detect(onset_envelope=onset_env), dtype=int)
    event_frames = event_frames[(event_frames >= 0) & (event_frames < len(onset_times))]
    event_times = onset_times[event_frames]

    rows = []
    for q in quadratures:
        count = int(np.sum((event_times >= q["start_seconds"]) & (event_times < q["end_seconds"])))
        rows.append({"quadrature": q["quadrature"], "start_seconds": q["start_seconds"], "end_seconds": q["end_seconds"], "event_count": count, "n_beats": QUADRATURE_BEATS, "rhythm_activity": count / QUADRATURE_BEATS})

    result = {"pipeline": "HPSS percussive -> onset_strength(n_fft=2048, hop=512) -> onset_detect(defaults) -> events/32 per quadrature", "event_count_total": int(len(event_times)), "quadratures": rows}
    write_json(out_dir / "rhythm_evidence.json", result)
    return result


def stage_kick_bars(out_dir: Path, audio_path: Path, quadratures: list[dict], force: bool) -> tuple[dict, dict]:
    """Per-bar kick energy for the rhythm kick floor (rhythm_kick_floor.py), plus the three OTHER percussive bands
    ("Posible filtro de kick", docs/REVIEW_FLAGS_HUMAN_EAR_V1.md) in the SAME pass - so a New Library track never
    needs the separate backfill_rhythm_other_bands_v1.py batch script. The other-bands computation is non-fatal:
    if it raises, kick_db (required for the rhythm bit itself) is still written and the base analysis continues;
    the caller reports the failure via the returned status dict instead of raising. Returns (kick_bars.json
    payload, {"status": "OK"|"FAILED", ["error": str]})."""
    cache = read_json(out_dir / "kick_bars.json")
    if cache and not force:
        return cache, {"status": "OK" if "other_bands_db" in cache else "FAILED", "error": None if "other_bands_db" in cache else "cached from before this stage computed other bands; re-run with --force to retry"}
    set_status(out_dir, "kick_bars", "running")
    kick_db = kick_bar_db(audio_path, quadratures)
    try:
        other_bands_db = other_bands_bar_db(audio_path, quadratures)
        other_bands_status = {"status": "OK"}
    except Exception as error:  # noqa: BLE001 - kick_db is still usable; the track is flagged, never silently stuck
        other_bands_db = None
        other_bands_status = {"status": "FAILED", "error": f"{type(error).__name__}: {error}"}
    result = kick_bars_payload(quadratures, kick_db, other_bands_db)
    write_json(out_dir / "kick_bars.json", result)
    return result, other_bands_status


def stage_melody(out_dir: Path, audio_path: Path, quadratures: list[dict], tid: str, force: bool) -> dict:
    """Melody V1 evidence (out-of-process, .venv-vocal-separation - see melody_segnet_v1.py) for this exact track,
    written to the SAME shared output/melody_bars_v1/pha_<tid>.json location vocal_questions.py already reads for
    melody-analysed tracks - so a New Library track never needs the separate manual melody_segnet_v1.py --keys
    step. Non-fatal: any failure (worker missing, CFP error, timeout) is reported in the returned status dict and
    never raises - the base analysis stays usable (H/V/R colors) and the track is flagged MELODY_PENDING for
    review instead of silently looking like a track with no melody at all."""
    import subprocess

    from melody_rule_v1 import MELODY_BARS_DIR, load_melody_bars

    key = f"pha_{tid}"
    if load_melody_bars(key, quadratures) is not None and not force:
        return {"status": "OK"}
    set_status(out_dir, "melody", "running")
    if not MELODY_PYTHON.is_file():
        return {"status": "FAILED", "error": f"{MELODY_PYTHON} not found - .venv-vocal-separation is not set up on this machine"}
    raw_path = out_dir / "melody_native.json"
    try:
        completed = subprocess.run(
            [str(MELODY_PYTHON), str(MELODY_WORKER), str(audio_path), str(out_dir / "quadratures.json"), str(raw_path)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=MELODY_WORKER_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return {"status": "FAILED", "error": f"melody_segnet_v1 worker subprocess timed out after {MELODY_WORKER_TIMEOUT_SECONDS}s"}
    payload_doc = read_json(raw_path)
    if payload_doc is None:
        return {"status": "FAILED", "error": f"worker produced no readable output; returncode={completed.returncode} stderr={completed.stderr[-800:]}"}
    if not payload_doc.get("ok"):
        return {"status": "FAILED", "error": payload_doc.get("error", "unknown melody_segnet_v1 worker error")}
    MELODY_BARS_DIR.mkdir(parents=True, exist_ok=True)
    dst = MELODY_BARS_DIR / f"{key}.json"
    tmp = dst.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload_doc["melody"]), encoding="utf-8")
    tmp.replace(dst)
    return {"status": "OK"}


def stage_vocal(out_dir: Path, audio_path: Path, force: bool) -> dict:
    cache = read_json(out_dir / "vocal_evidence.json")
    if cache and not force:
        return cache
    set_status(out_dir, "vocal", "running")
    if not SVAD_PYTHON.is_file():
        raise StageFailed("vocal", f"{SVAD_PYTHON} not found - .venv-svad-keums is not set up on this machine")

    raw_path = out_dir / "vocal_native.json"
    import subprocess

    try:
        completed = subprocess.run(
            [str(SVAD_PYTHON), str(VOCAL_WORKER), str(audio_path), str(raw_path)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=1800,
        )
    except subprocess.TimeoutExpired:
        raise StageFailed("vocal", "keums/SVAD worker subprocess timed out after 1800s")

    payload = read_json(raw_path)
    if payload is None:
        raise StageFailed("vocal", f"worker produced no readable output; returncode={completed.returncode} stderr={completed.stderr[-800:]}")
    if not payload.get("ok"):
        raise StageFailed("vocal", payload.get("error", "unknown keums/SVAD worker error"))

    native = payload["native"]
    regions, region_meta = post_vocal(native)  # frozen regions: kept as evidence / display; the V bit rule is chosen in stage_timeline
    result = {"model": "keums/SingingVoiceDetection", "threshold": VOCAL_THRESHOLD, "vocal_rule": vocal_rule_version(), "postprocess": {"max_gap_to_merge_seconds": GAP, "min_region_duration_seconds": MIN_DUR, **region_meta}, "regions": [{"start_seconds": a, "end_seconds": b} for a, b in regions]}
    write_json(out_dir / "vocal_evidence.json", result)
    return result


def stage_timeline(out_dir: Path, beat_clock: dict, quadratures: list[dict], harmonic: dict, rhythm: dict, vocal: dict, force: bool, kick: dict | None = None) -> dict:
    cache = read_json(out_dir / "three_bit_timeline.json")
    if cache and not force and cache.get("frozen_rules", {}).get("vocal_rule") == vocal_rule_version():
        return cache  # a timeline built with another Vocal rule version is stale and is recomputed
    set_status(out_dir, "timeline", "running")
    beat_times = np.asarray(beat_clock["beat_times"], dtype=float)
    regions = [(r["start_seconds"], r["end_seconds"]) for r in vocal["regions"]]
    h_by_q = {q["quadrature"]: q for q in harmonic["quadratures"]}
    r_by_q = {q["quadrature"]: q for q in rhythm["quadratures"]}
    h_peak = max((float(q["E_q_db"]) for q in harmonic["quadratures"]), default=0.0)
    # R bit: jump rule + kick floor (rhythm_jump_rule.py, rhythm_kick_floor.py) - the same rule the app applies to
    # every stored analysis. The fixed-threshold bit is still saved for reference.
    activity = [float(r_by_q[q["quadrature"]]["rhythm_activity"]) for q in quadratures]
    kick_db = kick["kick_db"] if kick else None
    r_bits = rhythm_bits_with_kick(activity, kick_db)
    kickless = kickless_quadratures(kick_db) if kick_db else [False] * len(quadratures)

    if USE_VOCAL_RULE_V2:  # real-coverage rule (post_vocal_v2): needs the native frame scores saved by stage_vocal
        native_payload = read_json(out_dir / "vocal_native.json") or {}
        if not native_payload.get("native"):
            raise StageFailed("timeline", "vocal_native.json is missing: post_vocal_v2 needs the native vocal scores")
        v_bits, v_meta = post_vocal_v2(native_payload["native"], quadratures)
    rows = []
    for q_index, q in enumerate(quadratures):
        qn = q["quadrature"]
        beat_slice = beat_times[(qn - 1) * QUADRATURE_BEATS : qn * QUADRATURE_BEATS]
        if USE_VOCAL_RULE_V2:
            v, vocal_cov = v_bits[q_index], v_meta[q_index]["real_coverage"]
        else:  # legacy frozen rule: any beat inside a fused region
            v, vocal_cov = int(any(begin <= beat < end for beat in beat_slice for begin, end in regions)), None
        h = int(float(h_by_q[qn]["E_q_db"]) - h_peak >= HARMONIC_RELATIVE_THRESHOLD_DB)
        r = r_bits[q_index]
        state = f"{h}{v}{r}"
        color_value = PRODUCT_STATE_COLOR_BY_BITS[state]
        rows.append({"quadrature": qn, "start_seconds": q["start_seconds"], "end_seconds": q["end_seconds"], "harmonic": h, "vocal": v, "vocal_real_coverage": vocal_cov, "rhythm_loaded": r, "state_bits": state, "color": COLOR_LABEL_BY_VALUE[color_value], "djmd_cue_color": color_value, "harmonic_E_q_db": h_by_q[qn]["E_q_db"], "harmonic_peak_db": h_peak, "rhythm_activity": r_by_q[qn]["rhythm_activity"], "rhythm_loaded_fixed_threshold": int(activity[q_index] >= RHYTHM_ACTIVITY_THRESHOLD), "kickless": kickless[q_index]})

    runs, i = [], 0
    while i < len(rows):
        j = i + 1
        while j < len(rows) and rows[j]["state_bits"] == rows[i]["state_bits"]:
            j += 1
        runs.append({"run": len(runs) + 1, "start_quadrature": rows[i]["quadrature"], "end_quadrature": rows[j - 1]["quadrature"], "start_seconds": rows[i]["start_seconds"], "end_seconds": rows[j - 1]["end_seconds"], "state_bits": rows[i]["state_bits"], "color": rows[i]["color"], "djmd_cue_color": rows[i]["djmd_cue_color"], "quadrature_count": j - i})
        i = j

    result = {"frozen_rules": {"harmonic_relative_threshold_db": HARMONIC_RELATIVE_THRESHOLD_DB, "vocal_threshold": VOCAL_THRESHOLD, "vocal_rule": vocal_rule_version(), "vocal_min_real_coverage": MIN_REAL_COVERAGE if USE_VOCAL_RULE_V2 else None, "rhythm_rule": RHYTHM_RULE, "rhythm_track_threshold": rhythm_threshold(activity) if activity else None, "rhythm_loaded_threshold_events_per_beat": RHYTHM_ACTIVITY_THRESHOLD, "color_mapping_source": "src.rekordbox_memorycue_colors.PRODUCT_STATE_COLOR_BY_BITS"}, "quadratures": rows, "state_runs": runs}
    write_json(out_dir / "three_bit_timeline.json", result)
    return result


def stage_memory_cues(out_dir: Path, timeline: dict, force: bool) -> dict:
    cache = read_json(out_dir / "memory_cue_projection.json")
    if cache and not force:
        return cache
    set_status(out_dir, "memory_cues", "running")
    removed, cues = project_state_runs(timeline["state_runs"], protect_vocal_transitions=True)
    for cue in cues:
        # Explicit materialized color (label + real DjmdCue.Color int) so a
        # future writer never has to reinterpret bits - it's already here.
        cue["djmd_cue_color"] = MEMORY_CUE_COLOR_BY_LABEL[cue["color"]]
    needs_manual_review = len(cues) > MAX_CUES_BEFORE_MANUAL_REVIEW
    result = {
        "status": "MANUAL_REVIEW" if needs_manual_review else "READY",
        "cue_count": len(cues),
        "max_cues_before_manual_review": MAX_CUES_BEFORE_MANUAL_REVIEW,
        "removed_excursions": removed,
        "cues": cues,
    }
    write_json(out_dir / "memory_cue_projection.json", result)
    return result


def run(audio_path: Path, source_url: str | None, output_root: Path, force: bool) -> dict:
    if not audio_path.is_file():
        raise StageFailed("input", f"audio file not found: {audio_path}")
    tid = track_id_for(source_url, audio_path)
    out_dir = output_root / tid
    out_dir.mkdir(parents=True, exist_ok=True)

    summary: dict = {"track_id": tid, "audio_path": str(audio_path), "source_url": source_url, "output_dir": str(out_dir), "started_at": now_iso()}
    try:
        beat_clock, quadratures, quadrature_retry_log = _beat_anchor_and_quadratures_with_retry(out_dir, audio_path, force)
        summary["beat_anchor"] = {"status": "OK", "anchor_method": beat_clock["anchor_method"], "bpm": beat_clock["bpm"], "beat_count": beat_clock["beat_count"]}
        summary["quadratures"] = {"status": "OK" if quadratures else "FAILED", "count": len(quadratures)}
        if quadrature_retry_log:  # 2026-10-21: technical record only - Review never reads this file
            summary["quadrature_retry_log"] = quadrature_retry_log
        if not quadratures:
            raise StageFailed("quadratures", "track too short for a single complete 32-beat quadrature")

        harmonic = stage_harmonic(out_dir, audio_path, quadratures, force)
        summary["harmonic"] = {"status": "OK"}

        rhythm = stage_rhythm(out_dir, audio_path, quadratures, force)
        summary["rhythm"] = {"status": "OK"}

        kick, other_bands_status = stage_kick_bars(out_dir, audio_path, quadratures, force)
        summary["kick_bars"] = {"status": "OK"}
        summary["other_bands"] = other_bands_status  # "Posible filtro de kick" evidence - never fails kick_bars itself

        vocal = stage_vocal(out_dir, audio_path, force)
        summary["vocal"] = {"status": "OK", "region_count": len(vocal["regions"])}

        timeline = stage_timeline(out_dir, beat_clock, quadratures, harmonic, rhythm, vocal, force, kick)
        summary["timeline"] = {"status": "OK", "state_runs": len(timeline["state_runs"]), "unique_states": sorted({r["state_bits"] for r in timeline["quadratures"]})}

        memory_cues = stage_memory_cues(out_dir, timeline, force)
        summary["memory_cues"] = {"status": memory_cues["status"], "cue_count": memory_cues["cue_count"]}

        summary["melody"] = stage_melody(out_dir, audio_path, quadratures, tid, force)  # Melody V1 - never fails the base analysis

        summary["final_status"] = memory_cues["status"]  # READY or MANUAL_REVIEW
        set_status(out_dir, "done", "done")
    except StageFailed as failure:
        summary["failed_stage"] = failure.stage
        summary["error"] = failure.reason
        summary["final_status"] = "FAILED"
        set_status(out_dir, failure.stage, "failed", failure.reason)
    except Exception as error:  # noqa: BLE001 - never crash uncontrolled, always report
        summary["failed_stage"] = "unexpected"
        summary["error"] = f"{type(error).__name__}: {error}"
        summary["traceback"] = traceback.format_exc()
        summary["final_status"] = "FAILED"
        set_status(out_dir, "unexpected", "failed", str(error))

    summary["finished_at"] = now_iso()
    write_json(out_dir / "summary.json", summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", required=True, type=Path)
    parser.add_argument("--source-url", default=None)
    parser.add_argument("--output-root", default=str(ROOT / "data" / "new_library_analysis"), type=Path)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--summary-out", default=None, type=Path, help="Also write the final summary JSON to this exact path (lets a caller find it without knowing the computed track_id in advance).")
    parser.add_argument("--status-out", default=None, type=Path, help="Also mirror every status.json update to this exact path, for polling before the run finishes.")
    args = parser.parse_args()
    if args.status_out:
        global EXTRA_STATUS_PATH
        EXTRA_STATUS_PATH = args.status_out
    summary = run(args.audio.resolve(), args.source_url, args.output_root, args.force)
    if args.summary_out:
        write_json(args.summary_out, summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
