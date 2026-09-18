"""Compute raw beat-synchronous vocal evidence for the two-track technical probe."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import sys

import librosa
import matplotlib.pyplot as plt
import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.audio_loader import load_audio
from src.beat_anchor import apply_anchor_shift, select_frozen_shift
from src.beat_clock import build_frozen_lf_lattice


ROOT = Path("output/layer_vocal_probe")
TRACKS = {
    "deadly_valentine": {
        "audio": Path("audio/newaudiosv3/Layton Giordani & Bart Skils - Deadly Valentine.mp3"),
        "role": "positive_control_clear_vocal",
        "prefix": "Layton Giordani & Bart Skils - Deadly Valentine",
    },
    "neurotransmitter": {
        "audio": Path("audio/newaudiosv3/Ruben Karapetyan - Neurotransmitter (Extended Mix).mp3"),
        "role": "negative_control_instrumental",
        "prefix": "Ruben Karapetyan - Neurotransmitter (Extended Mix)",
    },
}
EPS = np.finfo(np.float64).tiny


def find_stem(prefix, label):
    matches = list((ROOT / "stems").glob(f"{prefix}_({label})_*.wav"))
    if len(matches) != 1:
        raise RuntimeError(f"Expected one {label} stem for {prefix}, found {matches}")
    return matches[0]


def mono_at_rate(path, sample_rate):
    signal, source_rate = sf.read(path, always_2d=True, dtype="float32")
    signal = np.mean(signal, axis=1)
    if source_rate != sample_rate:
        signal = librosa.resample(signal, orig_sr=source_rate, target_sr=sample_rate)
    return signal


def summarize(values):
    return {
        "min": float(np.min(values)),
        "p05": float(np.percentile(values, 5)),
        "p25": float(np.percentile(values, 25)),
        "median": float(np.median(values)),
        "p75": float(np.percentile(values, 75)),
        "p95": float(np.percentile(values, 95)),
        "max": float(np.max(values)),
        "mean": float(np.mean(values)),
    }


def main():
    results = {}
    evidence_root = ROOT / "evidence"
    diagnostics_root = ROOT / "diagnostics"
    evidence_root.mkdir(parents=True, exist_ok=True)
    diagnostics_root.mkdir(parents=True, exist_ok=True)
    for track_id, item in TRACKS.items():
        mixture, sample_rate = load_audio(item["audio"])
        mixture = np.asarray(mixture, dtype=np.float32)
        v1 = build_frozen_lf_lattice(mixture, sample_rate)
        probabilities = np.load(ROOT / "activations" / f"{item['audio'].stem}.npy")
        shift, _, _ = select_frozen_shift(v1["beat_times"], v1["period_seconds"], probabilities)
        clock = apply_anchor_shift(v1, shift)
        vocals_path = find_stem(item["prefix"], "Vocals")
        instrumental_path = find_stem(item["prefix"], "Instrumental")
        vocals = mono_at_rate(vocals_path, sample_rate)
        instrumental = mono_at_rate(instrumental_path, sample_rate)
        length = min(len(mixture), len(vocals), len(instrumental))
        mixture, vocals, instrumental = mixture[:length], vocals[:length], instrumental[:length]
        beats = clock["beat_times"]
        midpoints = (beats[:-1] + beats[1:]) / 2
        edges = np.concatenate(([max(0.0, beats[0] - clock["period_seconds"] / 2)], midpoints, [min(length / sample_rate, beats[-1] + clock["period_seconds"] / 2)]))
        rows = []
        for index, beat in enumerate(beats):
            start = max(0, int(round(edges[index] * sample_rate)))
            end = min(length, int(round(edges[index + 1] * sample_rate)))
            energies = [float(np.mean(signal[start:end].astype(np.float64) ** 2)) for signal in (vocals, mixture, instrumental)]
            vocal_e, mixture_e, instrumental_e = energies
            rows.append({
                "beat_index": index,
                "beat_time_seconds": float(beat),
                "cell_start_seconds": float(edges[index]),
                "cell_end_seconds": float(edges[index + 1]),
                "vocal_rms_linear": float(np.sqrt(vocal_e)),
                "vocal_rms_dbfs": float(10 * np.log10(max(vocal_e, EPS))),
                "vocal_to_mixture_energy_ratio": float(vocal_e / max(mixture_e, EPS)),
                "vocal_to_mixture_db": float(10 * np.log10(max(vocal_e, EPS) / max(mixture_e, EPS))),
                "vocal_to_instrumental_energy_ratio": float(vocal_e / max(instrumental_e, EPS)),
                "vocal_to_instrumental_db": float(10 * np.log10(max(vocal_e, EPS) / max(instrumental_e, EPS))),
            })
        csv_path = evidence_root / f"{track_id}_per_beat.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        metrics = {key: np.array([row[key] for row in rows]) for key in rows[0] if key not in {"beat_index", "beat_time_seconds", "cell_start_seconds", "cell_end_seconds"}}
        strongest = np.argsort(metrics["vocal_to_mixture_db"])[-10:][::-1]
        results[track_id] = {
            "role": item["role"], "duration_seconds": length / sample_rate,
            "sample_rate": sample_rate, "bpm": clock["bpm"], "period_seconds": clock["period_seconds"],
            "lf_anchor_seconds": v1["anchor_seconds"], "anchor_v2_shift_seconds": shift,
            "anchor_v2_seconds": clock["anchor_seconds"], "beat_count": len(rows),
            "evidence": {key: summarize(value) for key, value in metrics.items()},
            "strongest_vocal_to_mixture_beats": [
                {"beat_index": int(i), "time_seconds": float(beats[i]), "ratio_db": float(metrics["vocal_to_mixture_db"][i]), "vocal_rms_dbfs": float(metrics["vocal_rms_dbfs"][i])}
                for i in strongest
            ],
            "files": {"mixture": str(item["audio"]), "vocals": str(vocals_path), "instrumental": str(instrumental_path), "per_beat_csv": str(csv_path)},
        }
        fig, axes = plt.subplots(3, 1, figsize=(14, 8), sharex=True)
        times = beats
        axes[0].plot(times, metrics["vocal_rms_dbfs"], lw=0.8); axes[0].set_ylabel("Vocal RMS dBFS")
        axes[1].plot(times, metrics["vocal_to_mixture_db"], lw=0.8); axes[1].set_ylabel("Vocal / mix dB")
        axes[2].plot(times, metrics["vocal_to_instrumental_db"], lw=0.8); axes[2].set_ylabel("Vocal / inst dB"); axes[2].set_xlabel("seconds")
        fig.suptitle(f"{item['prefix']} — raw beat-synchronous evidence")
        fig.tight_layout(); fig.savefig(diagnostics_root / f"{track_id}_raw_evidence.png", dpi=140); plt.close(fig)
    positive = results["deadly_valentine"]["evidence"]
    negative = results["neurotransmitter"]["evidence"]
    results["cross_control_contrast_db"] = {
        name: {stat: positive[name][stat] - negative[name][stat] for stat in ("median", "p75", "p95", "mean")}
        for name in ("vocal_rms_dbfs", "vocal_to_mixture_db", "vocal_to_instrumental_db")
    }
    (ROOT / "summary.json").write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
