"""Raw beat-synchronous diagnostics for the two-track drumsep feasibility probe."""
from __future__ import annotations

import csv
import json
import sys
from itertools import combinations
from pathlib import Path

import librosa
import matplotlib.pyplot as plt
import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.audio_loader import load_audio
from src.beat_anchor import apply_anchor_shift, select_frozen_shift
from src.beat_clock import build_frozen_lf_lattice

ROOT = Path("output/layer_drumsep_probe")
ACTIVATIONS = Path("output/layer_vocal_probe/activations")
STEMS = ("kick", "snare", "hihat", "cymbals", "toms")
TRACKS = {
    "deadly_valentine": {
        "audio": Path("audio/newaudiosv3/Layton Giordani & Bart Skils - Deadly Valentine.mp3"),
        "prefix": "Layton Giordani & Bart Skils - Deadly Valentine",
    },
    "neurotransmitter": {
        "audio": Path("audio/newaudiosv3/Ruben Karapetyan - Neurotransmitter (Extended Mix).mp3"),
        "prefix": "Ruben Karapetyan - Neurotransmitter (Extended Mix)",
    },
}
EPS = np.finfo(np.float64).tiny


def mono(path, sr=None):
    y, source_sr = sf.read(path, always_2d=True, dtype="float32")
    y = np.mean(y, axis=1)
    if sr is not None and source_sr != sr:
        y = librosa.resample(y, orig_sr=source_sr, target_sr=sr)
        source_sr = sr
    return y, source_sr


def aggregate_cells(values, frame_times, edges):
    result = []
    for start, end in zip(edges[:-1], edges[1:]):
        selected = values[(frame_times >= start) & (frame_times < end)]
        result.append(float(np.mean(selected)) if len(selected) else 0.0)
    return np.asarray(result)


def stats(values):
    return {k: float(v) for k, v in zip(
        ("min", "p05", "p25", "median", "p75", "p95", "max", "mean"),
        (*np.percentile(values, (0, 5, 25, 50, 75, 95, 100)), np.mean(values)),
    )}


def corr(a, b):
    return float(np.corrcoef(a, b)[0, 1]) if np.std(a) > 0 and np.std(b) > 0 else 0.0


def spectral_fraction(y, sr, low, high):
    power = np.abs(librosa.stft(y, n_fft=2048, hop_length=512)) ** 2
    frequencies = librosa.fft_frequencies(sr=sr, n_fft=2048)
    return float(np.sum(power[(frequencies >= low) & (frequencies < high)]) / max(np.sum(power), EPS))


def main():
    evidence_dir = ROOT / "evidence"; plots_dir = ROOT / "diagnostics"
    evidence_dir.mkdir(parents=True, exist_ok=True); plots_dir.mkdir(parents=True, exist_ok=True)
    report = {"method": {"thresholds": False, "classifier": False, "tuning": False}, "tracks": {}}
    for track_id, item in TRACKS.items():
        master, sr = load_audio(item["audio"]); master = np.asarray(master, dtype=np.float32)
        drum_path = next((ROOT / "stems").glob(f"{item['prefix']}_(Drums)_htdemucs_ft.wav"))
        drums, _ = mono(drum_path, sr)
        subs = {name: mono(ROOT / "stems" / f"{track_id}_drumsep" / f"{name}.wav", sr)[0] for name in STEMS}
        length = min([len(master), len(drums), *[len(x) for x in subs.values()]])
        master, drums = master[:length], drums[:length]; subs = {k: v[:length] for k, v in subs.items()}
        v1 = build_frozen_lf_lattice(master, sr)
        probabilities = np.load(ACTIVATIONS / f"{item['audio'].stem}.npy")
        shift, _, _ = select_frozen_shift(v1["beat_times"], v1["period_seconds"], probabilities)
        clock = apply_anchor_shift(v1, shift); beats = clock["beat_times"]
        mids = (beats[:-1] + beats[1:]) / 2
        edges = np.concatenate(([max(0, beats[0] - clock["period_seconds"] / 2)], mids, [min(length / sr, beats[-1] + clock["period_seconds"] / 2)]))
        hop = 256; frame_times = librosa.frames_to_time(np.arange(1 + length // hop), sr=sr, hop_length=hop)
        drum_energy = []
        for start, end in zip(edges[:-1], edges[1:]):
            a, b = max(0, int(start * sr)), min(length, int(end * sr)); drum_energy.append(float(np.mean(drums[a:b].astype(float) ** 2)))
        drum_energy = np.asarray(drum_energy)
        curves = {}
        rows = []
        for name, signal in subs.items():
            energy = []
            for start, end in zip(edges[:-1], edges[1:]):
                a, b = max(0, int(start * sr)), min(length, int(end * sr)); energy.append(float(np.mean(signal[a:b].astype(float) ** 2)))
            energy = np.asarray(energy)
            onset = librosa.onset.onset_strength(y=signal, sr=sr, hop_length=hop)
            onset_times = librosa.frames_to_time(np.arange(len(onset)), sr=sr, hop_length=hop)
            curves[name] = {"rms": np.sqrt(energy), "ratio": energy / np.maximum(drum_energy, EPS), "onset": aggregate_cells(onset, onset_times, edges)}
        # Existing-signal sanity comparators, descriptive only.
        master_onset = librosa.onset.onset_strength(y=master, sr=sr, hop_length=hop)
        master_times = librosa.frames_to_time(np.arange(len(master_onset)), sr=sr, hop_length=hop)
        transient = aggregate_cells(master_onset, master_times, edges)
        percussion = librosa.effects.hpss(master)[1]
        percussion_onset = librosa.onset.onset_strength(y=percussion, sr=sr, hop_length=hop)
        hpss = aggregate_cells(percussion_onset, librosa.frames_to_time(np.arange(len(percussion_onset)), sr=sr, hop_length=hop), edges)
        mag = np.abs(librosa.stft(master, n_fft=2048, hop_length=hop)); freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)
        lf = np.mean(np.maximum(np.diff(np.log1p(mag[(freqs >= 30) & (freqs <= 180)]), axis=1, prepend=0), 0), axis=0)
        lf_curve = aggregate_cells(lf, librosa.frames_to_time(np.arange(len(lf)), sr=sr, hop_length=hop), edges)
        for i, beat in enumerate(beats):
            row = {"beat_index": i, "beat_time_seconds": float(beat), "lf_onset": lf_curve[i], "master_transient": transient[i], "hpss_percussion_onset": hpss[i]}
            for name in STEMS:
                row.update({f"{name}_rms": curves[name]["rms"][i], f"{name}_to_drums_energy_ratio": curves[name]["ratio"][i], f"{name}_onset": curves[name]["onset"][i]})
            rows.append(row)
        csv_path = evidence_dir / f"{track_id}_per_beat.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=rows[0].keys()); writer.writeheader(); writer.writerows(rows)
        matrices = {kind: {f"{a}__{b}": corr(curves[a][kind], curves[b][kind]) for a, b in combinations(STEMS, 2)} for kind in ("rms", "onset")}
        # Fixed beat-vs-half-beat sampling is a sanity check, not an optimized decision rule.
        kick_onset_frame = librosa.onset.onset_strength(y=subs["kick"], sr=sr, hop_length=hop)
        kt = librosa.frames_to_time(np.arange(len(kick_onset_frame)), sr=sr, hop_length=hop)
        beat_sample = np.interp(beats, kt, kick_onset_frame); half_sample = np.interp(beats + clock["period_seconds"] / 2, kt, kick_onset_frame)
        hihat_onset_frame = librosa.onset.onset_strength(y=subs["hihat"], sr=sr, hop_length=hop)
        ht = librosa.frames_to_time(np.arange(len(hihat_onset_frame)), sr=sr, hop_length=hop)
        hh_beat = np.interp(beats, ht, hihat_onset_frame); hh_half = np.interp(beats + clock["period_seconds"] / 2, ht, hihat_onset_frame)
        track_report = {
            "duration_seconds": length / sr, "bpm": clock["bpm"], "beat_count": len(beats), "anchor_v2_shift_seconds": shift,
            "stem_distributions": {name: {kind: stats(values) for kind, values in curves[name].items()} for name in STEMS},
            "pairwise_correlations": matrices,
            "kick_sanity": {"onset_vs_lf_onset_correlation": corr(curves["kick"]["onset"], lf_curve), "onset_vs_master_transient_correlation": corr(curves["kick"]["onset"], transient), "onset_vs_hpss_percussion_correlation": corr(curves["kick"]["onset"], hpss), "beat_vs_halfbeat_onset_mean_ratio": float(np.mean(beat_sample) / max(np.mean(half_sample), EPS))},
            "hihat_sanity": {"energy_fraction_6_12khz": spectral_fraction(subs["hihat"], sr, 6000, 12000), "energy_fraction_below_2khz": spectral_fraction(subs["hihat"], sr, 0, 2000), "beat_vs_halfbeat_onset_mean_ratio": float(np.mean(hh_beat) / max(np.mean(hh_half), EPS))},
            "files": {"drums": str(drum_path), "substem_directory": str(ROOT / "stems" / f"{track_id}_drumsep"), "per_beat": str(csv_path)},
        }
        report["tracks"][track_id] = track_report
        fig, axes = plt.subplots(6, 1, figsize=(15, 12), sharex=True)
        axes[0].plot(beats, np.sqrt(drum_energy)); axes[0].set_ylabel("drums RMS")
        for ax, name in zip(axes[1:], STEMS):
            ax.plot(beats, curves[name]["rms"], label="RMS", lw=.8); ax.plot(beats, curves[name]["onset"] / max(np.max(curves[name]["onset"]), EPS) * max(np.max(curves[name]["rms"]), EPS), label="onset (scaled)", lw=.7); ax.set_ylabel(name); ax.legend(loc="upper right", fontsize=7)
        axes[-1].set_xlabel("seconds"); fig.suptitle(f"{item['prefix']} — drumsep raw evidence on stable lattice"); fig.tight_layout(); fig.savefig(plots_dir / f"{track_id}_evidence.png", dpi=140); plt.close(fig)
    (ROOT / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))

if __name__ == "__main__": main()
