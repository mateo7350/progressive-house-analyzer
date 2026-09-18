"""Stem-level diagnostic: is the low-end instability (found in the master-only
pass) traceable to the kick stem, the bass stem, both, or neither?

Read-only / diagnostic-only, per user scope:
    - Reuses the exact same active 32-beat quadratures already computed in
      output/bass_quality_diagnostic_v1/timelines/<track>.json - no new
      quadrature logic, no new bands.
    - Reuses the existing frozen separation pipeline exactly as already
      run in scripts/complete_continuous_evidence_rezident_poc_v1.py:
      htdemucs_ft (Bass) via output/layer_drumsep_probe/models and MDX23C
      DrumSep (Kick) via output/rhythmic_layers_bakeoff1/models. Both
      checkpoint sets are already cached locally; this script refuses to
      run rather than download anything if they are missing.
    - No modification to audio_separator, the cached checkpoints, or any
      frozen src/ component.
    - No score, classifier, or threshold. Output is descriptive only.

Cross-venv note: separation runs out-of-process in .venv-vocal-separation
(audio_separator + CUDA torch) via scripts/_bass_quality_stem_worker_v1.py;
feature extraction here runs in the root .venv (librosa), because those
two dependency sets are not installed together in any tracked venv in
this repo - the same split already used for Anchor V2.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import librosa
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DIAG_DIR = ROOT / "output" / "bass_quality_diagnostic_v1"
TIMELINES_DIR = DIAG_DIR / "timelines"
OUT_DIR = DIAG_DIR / "stem_analysis"
STEMS_DIR = OUT_DIR / "stems"
WORKER = Path(__file__).resolve().parent / "_bass_quality_stem_worker_v1.py"
VOCAL_SEP_PYTHON = ROOT / ".venv-vocal-separation" / "Scripts" / "python.exe"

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
AUDIO_DIR = ROOT / "audio" / "bass"

ENVELOPE_WINDOW_SECONDS = 0.100
ENVELOPE_HOP_SECONDS = 0.050


def db(power_ratio, floor=1e-12):
    return float(10 * np.log10(max(power_ratio, floor)))


def rms(x):
    x = np.asarray(x, dtype=np.float64)
    return float(np.sqrt(np.mean(np.square(x)))) if x.size else 0.0


def envelope_cv(x, sr):
    win = int(round(ENVELOPE_WINDOW_SECONDS * sr))
    hop = int(round(ENVELOPE_HOP_SECONDS * sr))
    if win < 2 or len(x) < win:
        return None
    values = np.asarray([rms(x[s : s + win]) for s in range(0, len(x) - win + 1, hop)])
    mean = float(np.mean(values))
    return float(np.std(values) / mean) if mean > 1e-9 else None


def crest_db(x):
    x = np.asarray(x, dtype=np.float64)
    r = rms(x)
    peak = float(np.max(np.abs(x))) if x.size else 0.0
    return db((peak / r) ** 2) if r > 1e-12 else None


def ensure_stems(track_id, audio_path, work_dir):
    kick_marker = work_dir / "result.json"
    if kick_marker.is_file():
        payload = json.loads(kick_marker.read_text(encoding="utf-8"))
        if payload.get("ok") and Path(payload["kick_path"]).is_file() and Path(payload["bass_path"]).is_file():
            return payload, None
    if not VOCAL_SEP_PYTHON.is_file():
        return None, f"{VOCAL_SEP_PYTHON} not found; cannot run stem separation"

    drums_out = work_dir / "drumsep_raw"
    demucs_out = work_dir / "htdemucs_ft_raw"
    try:
        completed = subprocess.run(
            [str(VOCAL_SEP_PYTHON), str(WORKER), str(audio_path), str(drums_out), str(demucs_out), str(kick_marker)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=2400,
        )
    except subprocess.TimeoutExpired as error:
        return None, f"separation worker timed out: {error}"

    if not kick_marker.is_file():
        return None, f"separation worker produced no output; returncode={completed.returncode} stderr={completed.stderr[-1500:]}"
    payload = json.loads(kick_marker.read_text(encoding="utf-8"))
    if not payload.get("ok"):
        return None, payload.get("error", "unknown separation error")
    return payload, None


def load_mono(path, target_sr):
    audio, sr = librosa.load(str(path), sr=None, mono=True)
    if sr != target_sr:
        audio = librosa.resample(audio, orig_sr=sr, target_sr=target_sr)
    return audio


def summarize(values):
    values = [v for v in values if v is not None and np.isfinite(v)]
    if not values:
        return {"median": None, "p25": None, "p75": None, "iqr": None, "n": 0}
    arr = np.asarray(values, dtype=np.float64)
    p25, median, p75 = np.percentile(arr, [25, 50, 75])
    return {"median": float(median), "p25": float(p25), "p75": float(p75), "iqr": float(p75 - p25), "n": int(arr.size)}


def pearson(a, b):
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    if len(a) < 3 or np.std(a) < 1e-12 or np.std(b) < 1e-12:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def process_track(track_id, meta, work_root):
    audio_path = AUDIO_DIR / meta["file"]
    timeline = json.loads((TIMELINES_DIR / f"{track_id}.json").read_text(encoding="utf-8"))
    quadratures = timeline["quadratures"]

    report = {"track_id": track_id, "label": meta["label"]}
    work_dir = work_root / track_id
    work_dir.mkdir(parents=True, exist_ok=True)
    payload, error = ensure_stems(track_id, audio_path, work_dir)
    if error:
        report["error"] = error
        return report, []

    sr = 44100
    kick = load_mono(payload["kick_path"], sr)
    bass = load_mono(payload["bass_path"], sr)
    report["kick_path"] = payload["kick_path"]
    report["bass_path"] = payload["bass_path"]

    rows = []
    for q in quadratures:
        i0, i1 = int(round(q["start_seconds"] * sr)), int(round(q["end_seconds"] * sr))
        kick_seg = kick[i0:i1]
        bass_seg = bass[i0:i1]
        if kick_seg.size < int(0.2 * sr) or bass_seg.size < int(0.2 * sr):
            continue
        kick_rms_v = rms(kick_seg)
        bass_rms_v = rms(bass_seg)
        rows.append(
            {
                "track_id": track_id,
                "label": meta["label"],
                "quadrature": q["quadrature"],
                "start_seconds": q["start_seconds"],
                "end_seconds": q["end_seconds"],
                "kick_rms": kick_rms_v,
                "kick_dbfs": db(kick_rms_v ** 2),
                "kick_envelope_cv": envelope_cv(kick_seg, sr),
                "kick_crest_db": crest_db(kick_seg),
                "bass_rms": bass_rms_v,
                "bass_dbfs": db(bass_rms_v ** 2),
                "bass_envelope_cv": envelope_cv(bass_seg, sr),
                "bass_crest_db": crest_db(bass_seg),
                "kick_bass_ratio_db": db((kick_rms_v ** 2) / max(bass_rms_v ** 2, 1e-12)) if bass_rms_v > 1e-12 else None,
                "master_low_30_150_rms": q["b_30_150_rms"],
            }
        )

    report["active_quadratures_analyzed"] = len(rows)
    if rows:
        report["corr_master_low_vs_bass_rms"] = pearson(
            [r["master_low_30_150_rms"] for r in rows], [r["bass_rms"] for r in rows]
        )
        report["corr_master_low_vs_kick_rms"] = pearson(
            [r["master_low_30_150_rms"] for r in rows], [r["kick_rms"] for r in rows]
        )
    return report, rows


def build_summary(rows):
    return {
        "kick_dbfs": summarize([r["kick_dbfs"] for r in rows]),
        "kick_dbfs_iqr_as_level_variability": summarize([r["kick_dbfs"] for r in rows])["iqr"],
        "kick_crest_db": summarize([r["kick_crest_db"] for r in rows]),
        "kick_envelope_cv": summarize([r["kick_envelope_cv"] for r in rows]),
        "bass_dbfs": summarize([r["bass_dbfs"] for r in rows]),
        "bass_crest_db": summarize([r["bass_crest_db"] for r in rows]),
        "bass_envelope_cv": summarize([r["bass_envelope_cv"] for r in rows]),
        "kick_bass_ratio_db": summarize([r["kick_bass_ratio_db"] for r in rows]),
    }


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    STEMS_DIR.mkdir(exist_ok=True)
    (OUT_DIR / "plots").mkdir(exist_ok=True)
    work_root = STEMS_DIR

    all_reports = {}
    all_rows = []
    all_summaries = {}

    for track_id, meta in TRACKS.items():
        print(f"[{track_id}] separating/analyzing stems ...", flush=True)
        report, rows = process_track(track_id, meta, work_root)
        all_reports[track_id] = report
        all_rows.extend(rows)
        all_summaries[track_id] = build_summary(rows) if rows else {}
        print(
            f"[{track_id}] done: {report.get('active_quadratures_analyzed', 0)} quadratures analyzed, "
            f"error={report.get('error')}",
            flush=True,
        )

    import csv

    if all_rows:
        with (OUT_DIR / "stem_quadrature_features.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(all_rows[0].keys()))
            writer.writeheader()
            writer.writerows(all_rows)

    metric_names = sorted({m for s in all_summaries.values() for m in s.keys() if isinstance(s.get(m), dict)})
    with (OUT_DIR / "stem_track_summary.csv").open("w", newline="", encoding="utf-8") as handle:
        fieldnames = ["track_id", "label", "metric", "median", "p25", "p75", "iqr", "n"]
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for track_id, meta in TRACKS.items():
            summary = all_summaries.get(track_id, {})
            for metric in metric_names:
                stats = summary.get(metric)
                if not isinstance(stats, dict):
                    continue
                writer.writerow({"track_id": track_id, "label": meta["label"], "metric": metric, **stats})
            writer.writerow(
                {
                    "track_id": track_id,
                    "label": meta["label"],
                    "metric": "corr_master_low_vs_bass_rms",
                    "median": all_reports[track_id].get("corr_master_low_vs_bass_rms"),
                    "p25": None,
                    "p75": None,
                    "iqr": None,
                    "n": None,
                }
            )
            writer.writerow(
                {
                    "track_id": track_id,
                    "label": meta["label"],
                    "metric": "corr_master_low_vs_kick_rms",
                    "median": all_reports[track_id].get("corr_master_low_vs_kick_rms"),
                    "p25": None,
                    "p75": None,
                    "iqr": None,
                    "n": None,
                }
            )

    comparison_rows = []
    for metric in metric_names:
        vals = {}
        for track_id in TRACKS:
            s = all_summaries.get(track_id, {}).get(metric)
            vals[track_id] = s["median"] if isinstance(s, dict) else None
            vals[f"{track_id}_iqr"] = s["iqr"] if isinstance(s, dict) else None
        weak_medians = [vals["closure"], vals["coaster"]]
        good_medians = [vals["running_in_circles"], vals["escape_velocity"]]
        weak_iqrs = [vals["closure_iqr"], vals["coaster_iqr"]]
        good_iqrs = [vals["running_in_circles_iqr"], vals["escape_velocity_iqr"]]
        median_sep = (
            None not in weak_medians
            and None not in good_medians
            and (max(good_medians) < min(weak_medians) or min(good_medians) > max(weak_medians))
        )
        iqr_sep = (
            None not in weak_iqrs
            and None not in good_iqrs
            and (max(good_iqrs) < min(weak_iqrs) or min(good_iqrs) > max(weak_iqrs))
        )
        comparison_rows.append(
            {
                "metric": metric,
                "closure_median": vals["closure"],
                "coaster_median": vals["coaster"],
                "running_in_circles_median": vals["running_in_circles"],
                "escape_velocity_median": vals["escape_velocity"],
                "closure_iqr": vals["closure_iqr"],
                "coaster_iqr": vals["coaster_iqr"],
                "running_in_circles_iqr": vals["running_in_circles_iqr"],
                "escape_velocity_iqr": vals["escape_velocity_iqr"],
                "median_separates_weak_vs_good": median_sep,
                "iqr_separates_weak_vs_good": iqr_sep,
            }
        )

    with (OUT_DIR / "weak_vs_good_stem_comparison.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(comparison_rows[0].keys()))
        writer.writeheader()
        writer.writerows(comparison_rows)

    (OUT_DIR / "run_report.json").write_text(json.dumps(all_reports, indent=2), encoding="utf-8")

    if all_rows:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        for track_id in TRACKS:
            track_rows = sorted([r for r in all_rows if r["track_id"] == track_id], key=lambda r: r["quadrature"])
            if not track_rows:
                continue
            qs = [r["quadrature"] for r in track_rows]
            fig, ax = plt.subplots(figsize=(10, 4))
            ax.plot(qs, [r["kick_dbfs"] for r in track_rows], label="kick stem", color="tab:red")
            ax.plot(qs, [r["bass_dbfs"] for r in track_rows], label="bass stem", color="tab:blue")
            ax.plot(qs, [db(r["master_low_30_150_rms"] ** 2) for r in track_rows], label="master 30-150 Hz", color="black", linestyle="--", linewidth=1)
            ax.set_title(f"{track_id} ({TRACKS[track_id]['label']}) - stem level per quadrature")
            ax.set_xlabel("quadrature")
            ax.set_ylabel("dBFS")
            ax.legend(fontsize=8)
            fig.tight_layout()
            fig.savefig(OUT_DIR / "plots" / f"{track_id}_stem_levels.png", dpi=130)
            plt.close(fig)

    print(json.dumps({tid: {"active_quadratures_analyzed": r.get("active_quadratures_analyzed"), "error": r.get("error")} for tid, r in all_reports.items()}, indent=2))


if __name__ == "__main__":
    main()
