"""Descriptive PAD-function sanity check from frozen Unified Layer Map signals only.

No audio decoding, model inference, training, thresholds, score, or classifier.
"""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "pad_function_poc"
SIGNALS = (
    "harmonic_sustain_100ms",
    "harmonic_energy_dbfs",
    "harmonic_to_mixture_ratio",
    "chroma_persistence_500ms",
    "melody_probability",
    "kick_onset_strength",
    "hh_onset_strength",
    "vocal_probability",
)

# All interval roles are carried from prior artifacts; no listening or new labels.
INTERVALS = (
    dict(id="deadly_harmonic_candidate", track="deadly_valentine", start=74.462, end=84.462,
         label="PAD_CANDIDATE", source="pad_master_transfer: harmonic-background candidate"),
    dict(id="neuro_harmonic_candidate", track="neurotransmitter", start=125.376, end=135.376,
         label="PAD_CANDIDATE", source="pad_master_transfer: harmonic-background candidate"),
    dict(id="lane8_harmonic_candidate", track="lane8", start=153.669, end=163.669,
         label="PAD_CANDIDATE", source="pad_master_transfer: harmonic-background candidate"),
    dict(id="deadly_impact_fx", track="deadly_valentine", start=90.0, end=100.0,
         label="FX_IMPACT_CONTRAST", source="pad_master_transfer / fx_poc1: human-audited impact interval"),
    dict(id="neuro_riser_fx", track="neurotransmitter", start=145.0, end=155.0,
         label="FX_RISER_CONTRAST", source="pad_master_transfer / fx_poc1: human-audited RISER/UPLIFTER interval"),
    dict(id="lane8_melody_evidence", track="lane8", start=138.30822980487977, end=153.66822755707508,
         label="MELODY_EVIDENCE_CONTRAST", source="human_harmony_preflight lane8_2: pre-existing high melody-existence evidence"),
    dict(id="lane8_vocal_clara", track="lane8", start=96.0, end=112.0,
         label="VOCAL_CLARA_CONTRAST", source="layer_vocal_exp1: user-supplied VOCAL_CLARA interval"),
    dict(id="lane8_snare_activity", track="lane8", start=107.86823129251701, end=111.86823129251701,
         label="DRUM_ACTIVITY_CONTRAST", source="unified_layer_map/activity_poc: documented snare-entry-before window"),
)


def weighted_mean(values: np.ndarray, starts: np.ndarray, ends: np.ndarray, start: float, end: float) -> float:
    overlap = np.maximum(0.0, np.minimum(ends, end) - np.maximum(starts, start))
    valid = (overlap > 0) & np.isfinite(values)
    return float(np.sum(values[valid] * overlap[valid]) / np.sum(overlap[valid])) if np.any(valid) else float("nan")


def summarize(item: dict) -> dict:
    archive = np.load(ROOT / "output" / "unified_layer_map" / f"{item['track']}.npz")
    starts, ends = archive["beat_start_seconds"], archive["beat_end_seconds"]
    row = dict(item)
    for signal in SIGNALS:
        row[signal] = weighted_mean(archive[signal], starts, ends, item["start"], item["end"])
    # There is no frozen FX trajectory channel on the three masters. Keep this
    # as provenance, not an inferred numeric feature.
    row["fx_evidence"] = (
        "documented FX contrast" if item["label"].startswith("FX_") else "not available as frozen master trajectory"
    )
    row["notes"] = "selection is development evidence, not ground truth"
    return row


def fmt(value: float) -> str:
    return "" if not np.isfinite(value) else f"{value:.6f}"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = [summarize(item) for item in INTERVALS]
    fields = ("id", "track", "start", "end", "label", "source", *SIGNALS, "fx_evidence", "notes")
    with (OUT / "summary.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: fmt(row[key]) if key in SIGNALS else row[key] for key in fields})

    values = {signal: np.array([row[signal] for row in rows], dtype=float) for signal in SIGNALS}
    pad = np.array([row["label"] == "PAD_CANDIDATE" for row in rows])
    def means(signal: str) -> str:
        return f"PAD candidates {np.mean(values[signal][pad]):.4f}; contrasts {np.mean(values[signal][~pad]):.4f}"

    report = f"""# PAD function: feature sanity check

## Scope

This diagnostic reads frozen beat-level values from `output/unified_layer_map/*.npz`.
It performs overlap-duration-weighted means over the pre-existing beat support for
each interval. It does not decode audio, run a model, infer a new stem, normalize
per track, apply thresholds, make a PAD score, fit a classifier, or claim ground
truth/accuracy. `melody_probability` is described only as **evidence of
predominant melody** (`1-P(no_melody)`).

## Signals (8)

`harmonic_sustain_100ms`, `harmonic_energy_dbfs`,
`harmonic_to_mixture_ratio`, `chroma_persistence_500ms`,
`melody_probability`, `kick_onset_strength`, `hh_onset_strength`, and
`vocal_probability`. All are raw frozen units; no per-track normalization was
applied. FX trajectory descriptors were not calculated on these masters, so FX
appears only as documented contrast provenance, not a numeric feature.

## Interval table

| Interval | Existing label | Sustain | Harmonic energy dBFS | Harmonic ratio | Chroma persistence | Melody existence | Kick onset | HH onset | Vocal | FX evidence | Notes |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
"""
    for row in rows:
        report += (
            f"| {row['track']} {row['start']:.3f}-{row['end']:.3f} | {row['label']} | "
            f"{row['harmonic_sustain_100ms']:.3f} | {row['harmonic_energy_dbfs']:.2f} | "
            f"{row['harmonic_to_mixture_ratio']:.3f} | {row['chroma_persistence_500ms']:.3f} | "
            f"{row['melody_probability']:.3f} | {row['kick_onset_strength']:.3f} | "
            f"{row['hh_onset_strength']:.3f} | {row['vocal_probability']:.3f} | "
            f"{row['fx_evidence']} | {row['source']} |\n"
        )
    report += f"""

## Descriptive observations (not a rule)

- Sustain: {means('harmonic_sustain_100ms')}. It is high for two PAD candidates
  and lower for the Neuro FX riser, but the Deadly impact retains similar sustain;
  therefore sustain is **partial**, not independently separating.
- Harmonicity: energy is {means('harmonic_energy_dbfs')}; ratio is
  {means('harmonic_to_mixture_ratio')}; chroma persistence is
  {means('chroma_persistence_500ms')}. The three PAD candidates are consistently
  high in ratio/persistence, but the Deadly impact is also high. Harmonicity is
  **partial** by itself.
- Rhythm/transients: kick onset is {means('kick_onset_strength')}; HH onset is
  {means('hh_onset_strength')}. Lane8 PAD candidate is a documented rhythm break,
  while Deadly/Neuro PAD candidates retain groove. These are useful context but
  provide **partial** separation across all three candidates.
- Predominant melody: {means('melody_probability')}. The pre-existing Lane8
  melody-evidence contrast is higher than every PAD candidate, so it **helps** for
  that contrast. It does not distinguish PAD from the FX contrasts and is not a
  continuous prominence score.
- Vocal: {means('vocal_probability')}. The `VOCAL_CLARA` contrast is higher than
  the Neuro/Lane8 PAD candidates, while the Deadly PAD candidate is also elevated;
  vocal evidence **partially** removes this confound.
- FX: both FX contrast intervals are previously human-audited, but no frozen FX
  trajectory feature exists on master. The raw harmonic/sustain rows make the
  Neuro riser distinct; the Deadly impact remains harmonic/sustained. Thus FX is
  **not evaluable as a dedicated master signal** in this POC.

## Conclusion

The descriptive pattern is promising only as a conjunction to validate later:
stable harmonic background plus low predominant-melody/vocal evidence, with
rhythm interpreted as context rather than a veto. No single measurement separates
all PAD candidates from all documented contrasts. The principal confound is a
harmonic, reverberant transition/impact (and, more generally, simultaneous groove
under a true PAD), which can retain high HPSS ratio, chroma persistence and
sustain. Selection also reused harmonic/low-melody evidence, so this is a
descriptive sanity check with circularity risk, not independent validation, a PAD
detector, or a proposed formula.
"""
    (OUT / "report.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
