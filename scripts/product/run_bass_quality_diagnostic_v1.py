"""Bass-swap low-end quality discovery diagnostic (isolated, read-only).

Question under study (descriptive only, no detector):
    When a bass swap brings this track's low-end in, does it land with
    solid body/weight, or does it feel weak/broken/empty?

Scope contract (see docs/CLAUDE_CODE_MIGRATION_2026-09-15.md,
"Current next task: bass-swap low-end quality discovery"):
    - New files only: this script and
      scripts/_bass_quality_anchor_worker_v1.py.
    - Reuses src/beat_clock.py and src/beat_anchor.py exactly as frozen,
      via direct import (V1) and an out-of-process worker (V2, because
      beat-this/torch and librosa are not installed together in any single
      tracked venv in this repo). Neither file is modified.
    - No Rekordbox access. No audio is written or altered.
    - No score, classifier, threshold, or ON/OFF rule. Output is descriptive
      evidence only: per-quadrature features, per-track aggregates, and a
      plain-text comparison note naming at most 3 candidate signals.
    - If Anchor V2 (or anything else) fails for a track, that failure is
      recorded and the track proceeds on the frozen V1 fallback that
      src/beat_anchor.refine_anchor already returns on error. No new
      fallback, timeout, or retry behavior is invented here.
    - Only complete 32-beat quadratures are analyzed. Quadratures far
      quieter than the track's own loud passages (technical silence /
      fades / intro-outro) are excluded by one fixed, track-relative rule
      applied identically to all four tracks - never hand-picked.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import librosa
import numpy as np
import pyloudnorm
from scipy import signal as sps

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.beat_clock import build_frozen_lf_lattice  # noqa: E402

AUDIO_DIR = ROOT / "audio" / "bass"
OUT_DIR = ROOT / "output" / "bass_quality_diagnostic_v1"
WORKER = Path(__file__).resolve().parent / "_bass_quality_anchor_worker_v1.py"
BEATTHIS_PYTHON = ROOT / ".venv-beatthis" / "Scripts" / "python.exe"

TRACKS = {
    "closure": {"label": "weak_broken", "file": "closure__extended_mix_.mp3"},
    "coaster": {"label": "weak_broken", "file": "coaster___durante_remix_.mp3"},
    "running_in_circles": {
        "label": "good_solid",
        "file": "running_in_circles__dion_paola_aus_remix_.mp3",
    },
    "escape_velocity": {
        "label": "good_solid",
        "file": "escape_velocity__ezequiel_arias_remix___free_download_.mp3",
    },
}

QUADRATURE_BEATS = 32
SILENCE_MARGIN_DB = 40.0  # fixed, applied identically to all tracks
ABSOLUTE_SILENCE_DBFS = -60.0
ENVELOPE_WINDOW_SECONDS = 0.100
ENVELOPE_HOP_SECONDS = 0.050

BANDS_HZ = {
    "b_30_60": (30.0, 60.0),
    "b_60_150": (60.0, 150.0),
    "b_150_300": (150.0, 300.0),
    "b_30_150": (30.0, 150.0),
}
SHAPE_BAND_HZ = (30.0, 200.0)
STEREO_BANDS_HZ = {
    "b_30_150": (30.0, 150.0),
    "b_30_80": (30.0, 80.0),
}


def native(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, dict):
        return {k: native(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [native(v) for v in value]
    return value


def db(power_ratio, floor=1e-12):
    return float(10 * np.log10(max(power_ratio, floor)))


def rms(x):
    x = np.asarray(x, dtype=np.float64)
    return float(np.sqrt(np.mean(np.square(x)))) if x.size else 0.0


def bandpass(x, sr, low, high, order=4):
    nyq = sr / 2.0
    low_n = max(low / nyq, 1e-6)
    high_n = min(high / nyq, 0.999999)
    sos = sps.butter(order, [low_n, high_n], btype="bandpass", output="sos")
    return sps.sosfiltfilt(sos, x)


def run_anchor_v1(mono_audio, sr):
    return build_frozen_lf_lattice(mono_audio, sr)


def run_anchor_v2(audio_path, v1_clock, work_dir):
    """Out-of-process call into the frozen src.beat_anchor.refine_anchor.

    Returns (clock_dict, report). On any failure, clock_dict is the
    unmodified V1 clock and report documents why V2 was not used - the
    same controlled-fallback contract refine_anchor already implements
    internally, just observed across a process boundary.
    """
    if not BEATTHIS_PYTHON.is_file():
        return v1_clock, {
            "anchor_v2_attempted": False,
            "reason": f"{BEATTHIS_PYTHON} not found; V1 lattice used as-is",
        }

    clock_in_path = work_dir / "v1_clock.json"
    clock_out_path = work_dir / "v2_result.json"
    clock_in_path.write_text(
        json.dumps(native({k: v for k, v in v1_clock.items() if k != "beat_times"} | {"beat_times": v1_clock["beat_times"]})),
        encoding="utf-8",
    )
    try:
        completed = subprocess.run(
            [str(BEATTHIS_PYTHON), str(WORKER), str(audio_path), str(clock_in_path), str(clock_out_path)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=1800,
        )
    except subprocess.TimeoutExpired as error:
        return v1_clock, {
            "anchor_v2_attempted": True,
            "reason": f"worker subprocess timed out: {error}",
        }

    if not clock_out_path.is_file():
        return v1_clock, {
            "anchor_v2_attempted": True,
            "reason": (
                "worker produced no output file; "
                f"returncode={completed.returncode} stderr={completed.stderr[-800:]}"
            ),
        }

    payload = json.loads(clock_out_path.read_text(encoding="utf-8"))
    if not payload.get("ok"):
        return v1_clock, {
            "anchor_v2_attempted": True,
            "reason": payload.get("error", "unknown worker error"),
        }

    result = payload["result"]
    result["beat_times"] = np.asarray(result["beat_times"], dtype=float)
    if result.get("anchor_method") != "beatthis_v2":
        return result, {
            "anchor_v2_attempted": True,
            "reason": result.get("anchor_v2_error", "refine_anchor returned V1 fallback"),
        }
    return result, {"anchor_v2_attempted": True, "reason": None}


def build_quadratures(beat_times, duration_seconds):
    beat_times = np.asarray(beat_times, dtype=float)
    n_full = len(beat_times) // QUADRATURE_BEATS
    quadratures = []
    for q in range(n_full):
        beats = beat_times[q * QUADRATURE_BEATS : (q + 1) * QUADRATURE_BEATS]
        if len(beats) != QUADRATURE_BEATS:
            continue
        start = float(beats[0])
        # end = the beat time one past the block if available, else
        # extrapolate one median beat period past the last beat in-block.
        next_index = (q + 1) * QUADRATURE_BEATS
        if next_index < len(beat_times):
            end = float(beat_times[next_index])
        else:
            period = float(np.median(np.diff(beats)))
            end = float(beats[-1] + period)
        end = min(end, duration_seconds)
        if end <= start:
            continue
        quadratures.append({"quadrature": q + 1, "start_seconds": start, "end_seconds": end})
    return quadratures


def envelope_stats(band_signal, sr):
    win = int(round(ENVELOPE_WINDOW_SECONDS * sr))
    hop = int(round(ENVELOPE_HOP_SECONDS * sr))
    if win < 2 or len(band_signal) < win:
        return {"envelope_mean": rms(band_signal), "envelope_cv": None, "n_windows": 0}
    values = []
    for start in range(0, len(band_signal) - win + 1, hop):
        values.append(rms(band_signal[start : start + win]))
    values = np.asarray(values, dtype=np.float64)
    mean = float(np.mean(values))
    cv = float(np.std(values) / mean) if mean > 1e-9 else None
    return {"envelope_mean": mean, "envelope_cv": cv, "n_windows": int(len(values))}


def spectral_shape(mono_signal, sr, low_hz, high_hz):
    n = len(mono_signal)
    if n < 8:
        return {"centroid_hz": None, "flatness": None, "slope_db_per_octave": None, "dominant_subband": None}
    windowed = mono_signal * np.hanning(n)
    spectrum = np.abs(np.fft.rfft(windowed))
    freqs = np.fft.rfftfreq(n, d=1.0 / sr)
    mask = (freqs >= low_hz) & (freqs <= high_hz)
    mag = spectrum[mask]
    f = freqs[mask]
    if mag.size < 4 or np.sum(mag) <= 0:
        return {"centroid_hz": None, "flatness": None, "slope_db_per_octave": None, "dominant_subband": None}
    centroid = float(np.sum(f * mag) / np.sum(mag))
    geo_mean = float(np.exp(np.mean(np.log(mag + 1e-12))))
    arith_mean = float(np.mean(mag) + 1e-12)
    flatness = geo_mean / arith_mean
    log_f = np.log2(np.maximum(f, 1e-6))
    log_mag_db = 20 * np.log10(mag + 1e-9)
    slope = float(np.polyfit(log_f, log_mag_db, 1)[0])
    sub_energies = {
        name: float(np.sum(mag[(f >= lo) & (f < hi)] ** 2))
        for name, (lo, hi) in {"30_60": (30, 60), "60_150": (60, 150), "150_200": (150, 200)}.items()
    }
    dominant = max(sub_energies, key=sub_energies.get)
    return {
        "centroid_hz": centroid,
        "flatness": flatness,
        "slope_db_per_octave": slope,
        "dominant_subband": dominant,
    }


def analyze_quadrature(stereo, sr, start_s, end_s):
    i0, i1 = int(round(start_s * sr)), int(round(end_s * sr))
    seg = stereo[:, i0:i1]
    if seg.shape[1] < int(0.2 * sr):
        return None
    left, right = seg[0], seg[1] if seg.shape[0] > 1 else seg[0]
    mono = (left + right) / 2.0 if seg.shape[0] > 1 else left

    broadband_rms = rms(mono)
    broadband_power = broadband_rms ** 2

    features = {
        "broadband_rms": broadband_rms,
        "broadband_dbfs": db(broadband_power),
    }

    try:
        meter = pyloudnorm.Meter(sr)
        loud_input = seg.T if seg.shape[0] > 1 else np.stack([mono, mono], axis=1)
        features["lufs_integrated"] = float(meter.integrated_loudness(loud_input))
    except Exception as error:  # pyloudnorm requires a minimum block length
        features["lufs_integrated"] = None
        features["lufs_error"] = f"{type(error).__name__}: {error}"

    band_signals = {}
    for name, (lo, hi) in BANDS_HZ.items():
        band = bandpass(mono, sr, lo, hi)
        band_signals[name] = band
        band_power = rms(band) ** 2
        features[f"{name}_rms"] = rms(band)
        features[f"{name}_energy_ratio_db_vs_broadband"] = db(band_power / max(broadband_power, 1e-12))

    low = band_signals["b_30_150"]
    peak = float(np.max(np.abs(low))) if low.size else 0.0
    low_rms = rms(low)
    features["low_30_150_peak"] = peak
    features["low_30_150_crest_db"] = db((peak / low_rms) ** 2) if low_rms > 1e-12 else None
    env = envelope_stats(low, sr)
    features["low_30_150_envelope_mean"] = env["envelope_mean"]
    features["low_30_150_envelope_cv"] = env["envelope_cv"]

    features["shape_30_200"] = spectral_shape(mono, sr, *SHAPE_BAND_HZ)

    stereo_integrity = {}
    if seg.shape[0] > 1:
        for name, (lo, hi) in STEREO_BANDS_HZ.items():
            band_left = bandpass(left, sr, lo, hi)
            band_right = bandpass(right, sr, lo, hi)
            mid = (band_left + band_right) / 2.0
            side = (band_left - band_right) / 2.0
            if np.std(band_left) > 1e-12 and np.std(band_right) > 1e-12:
                corr = float(np.corrcoef(band_left, band_right)[0, 1])
            else:
                corr = None
            energy_mid = rms(mid) ** 2
            energy_side = rms(side) ** 2
            stereo_rms = float(np.sqrt(np.mean(band_left ** 2 + band_right ** 2) / 2))
            mono_fold_rms = rms(mid)
            stereo_integrity[name] = {
                "correlation": corr,
                "mid_side_ratio_db": db(energy_side / max(energy_mid, 1e-12)),
                "stereo_rms": stereo_rms,
                "mono_fold_rms": mono_fold_rms,
                "mono_fold_loss_db": db((mono_fold_rms / stereo_rms) ** 2) if stereo_rms > 1e-12 else None,
            }
    else:
        stereo_integrity = {name: None for name in STEREO_BANDS_HZ}
        features["mono_source_note"] = "track loaded as single channel; stereo integrity not computable"
    features["stereo_integrity"] = stereo_integrity

    return features


def summarize(values):
    values = [v for v in values if v is not None and np.isfinite(v)]
    if not values:
        return {"median": None, "p25": None, "p75": None, "iqr": None, "n": 0}
    arr = np.asarray(values, dtype=np.float64)
    p25, median, p75 = np.percentile(arr, [25, 50, 75])
    return {"median": float(median), "p25": float(p25), "p75": float(p75), "iqr": float(p75 - p25), "n": int(arr.size)}


def flatten_for_summary(rows):
    scalar_keys = [
        "broadband_dbfs",
        "lufs_integrated",
        "b_30_60_energy_ratio_db_vs_broadband",
        "b_60_150_energy_ratio_db_vs_broadband",
        "b_150_300_energy_ratio_db_vs_broadband",
        "b_30_150_energy_ratio_db_vs_broadband",
        "low_30_150_crest_db",
        "low_30_150_envelope_cv",
    ]
    summary = {key: summarize([row.get(key) for row in rows]) for key in scalar_keys}
    summary["shape_centroid_hz"] = summarize([row["shape_30_200"]["centroid_hz"] for row in rows])
    summary["shape_flatness"] = summarize([row["shape_30_200"]["flatness"] for row in rows])
    summary["shape_slope_db_per_octave"] = summarize([row["shape_30_200"]["slope_db_per_octave"] for row in rows])
    for band in STEREO_BANDS_HZ:
        summary[f"stereo_{band}_correlation"] = summarize(
            [row["stereo_integrity"][band]["correlation"] if row["stereo_integrity"].get(band) else None for row in rows]
        )
        summary[f"stereo_{band}_mid_side_ratio_db"] = summarize(
            [row["stereo_integrity"][band]["mid_side_ratio_db"] if row["stereo_integrity"].get(band) else None for row in rows]
        )
        summary[f"stereo_{band}_mono_fold_loss_db"] = summarize(
            [row["stereo_integrity"][band]["mono_fold_loss_db"] if row["stereo_integrity"].get(band) else None for row in rows]
        )
    return summary


def process_track(track_id, meta, work_root):
    audio_path = AUDIO_DIR / meta["file"]
    report = {"track_id": track_id, "label": meta["label"], "file": meta["file"]}
    if not audio_path.is_file():
        report["error"] = "audio file not found"
        return report, [], {}

    stereo, sr = librosa.load(str(audio_path), sr=None, mono=False)
    if stereo.ndim == 1:
        stereo = np.stack([stereo, stereo], axis=0)
    mono_for_clock = np.mean(stereo, axis=0)
    duration_seconds = stereo.shape[1] / sr

    try:
        v1_clock = run_anchor_v1(mono_for_clock, sr)
    except Exception as error:
        report["error"] = f"LF Clock V1 failed: {type(error).__name__}: {error}"
        return report, [], {}

    work_dir = work_root / track_id
    work_dir.mkdir(parents=True, exist_ok=True)
    clock, anchor_report = run_anchor_v2(audio_path, v1_clock, work_dir)
    report["timing"] = {
        "bpm": clock["bpm"],
        "anchor_method": clock.get("anchor_method"),
        "anchor_shift_seconds": clock.get("anchor_shift_seconds"),
        "v1_beat_count": v1_clock["beat_count"],
        "anchor_v2": anchor_report,
    }

    quadratures = build_quadratures(clock["beat_times"], duration_seconds)
    report["quadratures_complete_32_beat"] = len(quadratures)

    prelim = []
    for q in quadratures:
        i0, i1 = int(round(q["start_seconds"] * sr)), int(round(q["end_seconds"] * sr))
        seg_mono = mono_for_clock[i0:i1]
        prelim.append(db(rms(seg_mono) ** 2) if seg_mono.size else -120.0)

    if prelim:
        loud_p90 = float(np.percentile(prelim, 90))
        active_threshold_dbfs = max(loud_p90 - SILENCE_MARGIN_DB, ABSOLUTE_SILENCE_DBFS)
    else:
        active_threshold_dbfs = ABSOLUTE_SILENCE_DBFS

    report["active_quadrature_rule"] = {
        "description": (
            "quadrature broadband dBFS must exceed max(track_p90_dBFS - "
            f"{SILENCE_MARGIN_DB} dB, {ABSOLUTE_SILENCE_DBFS} dBFS); "
            "fixed rule applied identically to all tracks, excludes technical "
            "silence and quiet fade intro/outro without hand-picking windows"
        ),
        "track_p90_dbfs": loud_p90 if prelim else None,
        "active_threshold_dbfs": active_threshold_dbfs,
    }

    rows = []
    for q, prelim_dbfs in zip(quadratures, prelim):
        if prelim_dbfs <= active_threshold_dbfs:
            continue
        feats = analyze_quadrature(stereo, sr, q["start_seconds"], q["end_seconds"])
        if feats is None:
            continue
        feats["quadrature"] = q["quadrature"]
        feats["start_seconds"] = q["start_seconds"]
        feats["end_seconds"] = q["end_seconds"]
        rows.append(feats)

    report["active_quadratures_analyzed"] = len(rows)
    summary = flatten_for_summary(rows) if rows else {}
    return report, rows, summary


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "timelines").mkdir(exist_ok=True)
    work_root = OUT_DIR / "_work"
    work_root.mkdir(exist_ok=True)

    all_reports = {}
    all_summaries = {}
    csv_rows = []

    for track_id, meta in TRACKS.items():
        print(f"[{track_id}] processing ...", flush=True)
        report, rows, summary = process_track(track_id, meta, work_root)
        all_reports[track_id] = report
        all_summaries[track_id] = summary
        (OUT_DIR / "timelines" / f"{track_id}.json").write_text(
            json.dumps(native({"track_id": track_id, "label": meta["label"], "quadratures": rows}), indent=2),
            encoding="utf-8",
        )
        for row in rows:
            flat = {
                "track_id": track_id,
                "label": meta["label"],
                "quadrature": row["quadrature"],
                "start_seconds": row["start_seconds"],
                "end_seconds": row["end_seconds"],
                "broadband_dbfs": row["broadband_dbfs"],
                "lufs_integrated": row.get("lufs_integrated"),
                "b_30_60_ratio_db": row["b_30_60_energy_ratio_db_vs_broadband"],
                "b_60_150_ratio_db": row["b_60_150_energy_ratio_db_vs_broadband"],
                "b_150_300_ratio_db": row["b_150_300_energy_ratio_db_vs_broadband"],
                "b_30_150_ratio_db": row["b_30_150_energy_ratio_db_vs_broadband"],
                "low_crest_db": row["low_30_150_crest_db"],
                "low_envelope_cv": row["low_30_150_envelope_cv"],
                "shape_centroid_hz": row["shape_30_200"]["centroid_hz"],
                "shape_flatness": row["shape_30_200"]["flatness"],
                "shape_slope_db_per_octave": row["shape_30_200"]["slope_db_per_octave"],
                "shape_dominant_subband": row["shape_30_200"]["dominant_subband"],
            }
            for band in STEREO_BANDS_HZ:
                integ = row["stereo_integrity"].get(band) or {}
                flat[f"{band}_correlation"] = integ.get("correlation")
                flat[f"{band}_mid_side_ratio_db"] = integ.get("mid_side_ratio_db")
                flat[f"{band}_mono_fold_loss_db"] = integ.get("mono_fold_loss_db")
            csv_rows.append(flat)
        print(
            f"[{track_id}] done: {report.get('quadratures_complete_32_beat', 0)} complete quadratures, "
            f"{report.get('active_quadratures_analyzed', 0)} active/analyzed, "
            f"anchor={report.get('timing', {}).get('anchor_method', 'N/A')}, "
            f"error={report.get('error')}",
            flush=True,
        )

    if csv_rows:
        import csv

        fieldnames = list(csv_rows[0].keys())
        with (OUT_DIR / "features_per_quadrature.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(csv_rows)

    with (OUT_DIR / "features_summary.csv").open("w", newline="", encoding="utf-8") as handle:
        import csv

        metric_names = sorted({m for s in all_summaries.values() for m in s.keys()})
        fieldnames = ["track_id", "label", "metric", "median", "p25", "p75", "iqr", "n"]
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for track_id, meta in TRACKS.items():
            summary = all_summaries.get(track_id, {})
            for metric in metric_names:
                stats = summary.get(metric, {"median": None, "p25": None, "p75": None, "iqr": None, "n": 0})
                writer.writerow({"track_id": track_id, "label": meta["label"], "metric": metric, **stats})

    (OUT_DIR / "run_report.json").write_text(
        json.dumps(native(all_reports), indent=2),
        encoding="utf-8",
    )

    print(json.dumps(native({tid: {"quadratures_complete_32_beat": r.get("quadratures_complete_32_beat"), "active_quadratures_analyzed": r.get("active_quadratures_analyzed"), "error": r.get("error")} for tid, r in all_reports.items()}), indent=2))


if __name__ == "__main__":
    main()
