"""PAD-function diagnostic v2 using frozen map signals and existing master WAVs.

The only newly summarized quantities are the two spectral-flux trajectory
summaries already used verbatim by the transition-directionality POC. No model,
separator, threshold, score, or classifier is used.
"""
from __future__ import annotations

import csv
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from scipy.stats import theilslopes


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "pad_function_poc_v2"
MAP_SIGNALS = (
    "harmonic_sustain_100ms", "harmonic_energy_dbfs",
    "harmonic_to_mixture_ratio", "chroma_persistence_500ms",
    "melody_probability", "kick_onset_strength", "hh_onset_strength",
    "vocal_probability",
)
CONTEXT_START = {"deadly_valentine": 57.576848072562356, "neurotransmitter": 123.37553287981859, "lane8": 74.86823129251701}

# Roles and bounds were already documented in the cited artifacts. They remain
# development contrasts, never independent ground truth.
INTERVALS = (
    dict(id="deadly_harmonic_candidate", track="deadly_valentine", start=74.462, end=84.462, label="PAD_CANDIDATE", source="pad_master_transfer: harmonic-background candidate"),
    dict(id="neuro_harmonic_candidate", track="neurotransmitter", start=125.376, end=135.376, label="PAD_CANDIDATE", source="pad_master_transfer: harmonic-background candidate"),
    dict(id="lane8_harmonic_candidate", track="lane8", start=153.669, end=163.669, label="PAD_CANDIDATE", source="pad_master_transfer: harmonic-background candidate"),
    dict(id="deadly_impact_fx", track="deadly_valentine", start=90.0, end=100.0, label="FX_IMPACT_CONTRAST", source="pad_master_transfer / fx_poc1: human-audited impact interval"),
    dict(id="neuro_riser_fx", track="neurotransmitter", start=145.0, end=155.0, label="FX_RISER_CONTRAST", source="pad_master_transfer / fx_poc1: human-audited RISER/UPLIFTER interval"),
    dict(id="lane8_melody_evidence_2", track="lane8", start=138.30822980487977, end=153.66822755707508, label="MELODY_EVIDENCE_CONTRAST", source="human_harmony_preflight lane8_2: existing high melody-existence evidence"),
    dict(id="lane8_vocal_clara", track="lane8", start=96.0, end=112.0, label="VOCAL_CLARA_CONTRAST", source="layer_vocal_exp1: user-supplied VOCAL_CLARA interval"),
    dict(id="lane8_snare_activity", track="lane8", start=107.86823129251701, end=111.86823129251701, label="DRUM_ACTIVITY_CONTRAST", source="activity_poc: documented snare-entry-before window"),
    dict(id="deadly_impact_peak", track="deadly_valentine", start=106.0, end=111.95138321995465, label="FX_IMPACT_PEAK_CONTRAST", source="fx_poc1: window enclosing documented strongest impact onset at 108.190 s"),
    dict(id="lane8_reverse_build", track="lane8", start=176.0, end=199.74822081366105, label="FX_REVERSE_BUILD_CONTRAST", source="fx_poc1: documented reverse/build-up candidate; bounded by existing map coverage"),
    dict(id="lane8_melody_evidence_1", track="lane8", start=76.86823879609852, end=92.22823654829385, label="MELODY_EVIDENCE_CONTRAST", source="human_harmony_preflight lane8_1: existing melody-existence evidence"),
    dict(id="neuro_kick_pre_shared", track="neurotransmitter", start=140.98529496345844, end=156.59506692460863, label="GROOVE_KICK_CONTRAST", source="activity_poc: documented kick pre-shared window"),
)


def weighted_mean(values, starts, ends, start, end):
    weight = np.maximum(0.0, np.minimum(ends, end) - np.maximum(starts, start))
    valid = (weight > 0) & np.isfinite(values)
    return float(np.sum(values[valid] * weight[valid]) / np.sum(weight[valid]))


def trajectory_summaries(track: str, start: float, end: float) -> tuple[float, float]:
    # Same n_fft/hop and positive spectral-flux expression as the frozen
    # transition directionality POC; source is the already prepared MASTER WAV.
    audio, sr = sf.read(ROOT / "output" / "unified_layer_map" / "audio" / f"{track}.wav", always_2d=True)
    y = np.mean(audio, axis=1).astype(np.float32)
    n_fft, hop = 2048, 512
    mag = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop, center=True))
    flux = np.r_[0.0, np.sqrt(np.sum(np.maximum(np.diff(mag, axis=1), 0.0) ** 2, axis=0))]
    log_rms = np.log(np.maximum(librosa.feature.rms(S=mag)[0], 1e-10))
    times = librosa.frames_to_time(np.arange(mag.shape[1]), sr=sr, hop_length=hop, n_fft=n_fft) + CONTEXT_START[track]
    use = (times >= start) & (times < end)
    return float(theilslopes(flux[use], times[use])[0]), float(theilslopes(log_rms[use], times[use])[0])


def summarize(item):
    data = np.load(ROOT / "output" / "unified_layer_map" / f"{item['track']}.npz")
    row = dict(item)
    for key in MAP_SIGNALS:
        row[key] = weighted_mean(data[key], data["beat_start_seconds"], data["beat_end_seconds"], item["start"], item["end"])
    row["spectral_flux_theil_slope_per_second"], row["log_rms_theil_slope_per_second"] = trajectory_summaries(item["track"], item["start"], item["end"])
    row["notes"] = "development evidence / not ground truth"
    return row


def f(v):
    return f"{v:.6f}" if isinstance(v, float) else v


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = [summarize(x) for x in INTERVALS]
    features = (*MAP_SIGNALS, "spectral_flux_theil_slope_per_second", "log_rms_theil_slope_per_second")
    fields = ("id", "track", "start", "end", "label", "source", *features, "notes")
    with (OUT / "summary.csv").open("w", newline="", encoding="utf-8") as fp:
        w = csv.DictWriter(fp, fieldnames=fields); w.writeheader()
        for row in rows: w.writerow({k: f(row[k]) for k in fields})

    report = """# PAD function: feature sanity check v2

## Scope and method

Twelve development intervals reuse only the frozen Unified Layer Map values and
prepared master WAVs. The eight map signals keep their prior overlap-duration
weighted beat means and raw units; no per-track normalization is applied. The
only two added signals are `spectral_flux_theil_slope_per_second` and
`log_rms_theil_slope_per_second`, computed identically for every interval
from existing master WAVs using the transition POC's STFT 2048/hop 512 positive
spectral flux and log-RMS series with its pre-defined Theil-slope summary.

No audio model, separation, labels from listening, threshold, weight, score or
classifier was used. `melody_probability` means only evidence of **predominant
melody** (`1-P(no_melody)`), never a prominence score. Every label below is prior
development evidence, not ground truth.

## Features (10)

`harmonic_sustain_100ms`, `harmonic_energy_dbfs`,
`harmonic_to_mixture_ratio`, `chroma_persistence_500ms`,
`melody_probability`, `kick_onset_strength`, `hh_onset_strength`,
`vocal_probability`, `spectral_flux_theil_slope_per_second`, and
`log_rms_theil_slope_per_second`.

## Table

| Interval | Existing label | Sustain | Harmonic dBFS / ratio / chroma | Melody evidence | Kick / HH onset | Vocal | Flux slope / log-RMS slope | Provenance |
|---|---|---:|---|---:|---|---:|---|---|
"""
    for r in rows:
        report += (f"| {r['track']} {r['start']:.3f}-{r['end']:.3f} | {r['label']} | {r['harmonic_sustain_100ms']:.3f} | "
                   f"{r['harmonic_energy_dbfs']:.2f} / {r['harmonic_to_mixture_ratio']:.3f} / {r['chroma_persistence_500ms']:.3f} | "
                   f"{r['melody_probability']:.3f} | {r['kick_onset_strength']:.3f} / {r['hh_onset_strength']:.3f} | {r['vocal_probability']:.3f} | "
                   f"{r['spectral_flux_theil_slope_per_second']:.3f} / {r['log_rms_theil_slope_per_second']:.3f} | {r['source']} |\n")
    report += """

## Descriptive reading

- **FX contrasts.** The Neuro riser is contradicted by lower sustain/ratio. The
  Deadly impact-peak is the hard case: its harmonicity, sustain, melody and
  vocal rows look PAD-like, while its large positive flux slope is the available
  contradiction. Flux/log-RMS trajectories do not consistently distinguish every
  riser or reverse build from every PAD candidate at these interval durations;
  they are therefore partial evidence, not a standalone transition veto.
- **Melodic/harmonic contrasts.** Both pre-existing Lane8 melody-evidence
  windows exceed all three PAD candidates in `melody_probability`. They may stay
  harmonic and sustained, so melody evidence—not harmonicity—is what contradicts
  their PAD-like aspect.
- **Groove.** The documented kick/snare windows demonstrate that rhythmic
  evidence can be high in a non-PAD interval, but the Deadly/Neuro PAD candidates
  also carry groove. Rhythm is contextual evidence, not a reliable veto.
- **Near-PAD false positives.** (1) Deadly impact peak: harmonic ratio/chroma/
  sustain and low melody/vocal look PAD-like; flux slope contradicts it. (2)
  Deadly impact window: harmonicity overlaps, but melody/vocal and flux are
  higher. (3) a true PAD over groove remains unresolved by kick/HH activity
  alone. Lane8 reverse build is contradicted mainly by its higher melody/vocal,
  not consistently by the two directionality summaries.

## Decision

**NEED_MORE_EVIDENCE.** The interpretable pattern remains promising: sustained,
harmonic and temporally stable material with low predominant-melody/vocal evidence
is descriptively different from the selected difficult contrasts. But the
contrast set was selected partly with these same channels, transition behavior is
summarized from only a few development excerpts, and the hardest harmonic FX and
PAD-with-groove cases still make any immediate rule vulnerable to overfit. This
does not define a formula or a detector.
"""
    (OUT / "report.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
