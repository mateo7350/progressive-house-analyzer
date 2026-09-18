from __future__ import annotations

import json
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "basic_pitch_harmonic_poc_v1"


def triplet(values):
    return f"min {min(values):.6f}; median {np.median(values):.6f}; max {max(values):.6f}"


def main():
    data = json.loads((OUT / "audit_data.json").read_text(encoding="utf-8"))
    provenance = json.loads((OUT / "provenance.json").read_text(encoding="utf-8"))
    q = data["quadrature_summaries"]
    low = [x["low_mean_note_activation"] for x in q]
    high = [x["mid_high_mean_note_activation"] for x in q]
    low_top = ", ".join(f"Q{x['quadrature']:02d} ({x['low_mean_note_activation']:.5f})" for x in sorted(q, key=lambda x: x['low_mean_note_activation'], reverse=True)[:4])
    high_top = ", ".join(f"Q{x['quadrature']:02d} ({x['mid_high_mean_note_activation']:.5f})" for x in sorted(q, key=lambda x: x['mid_high_mean_note_activation'], reverse=True)[:4])
    report = f"""# Basic Pitch — Harmonic MVP POC V1

## Scope

One official Spotify Basic Pitch inference over the frozen Rezident WAV. This is a raw signal audit only: no classifier, product threshold, state, schema, Rekordbox, or musical-role claim was created.

## Frozen timing

- Artifact: `{provenance['timing_artifact']}`
- Axis: `{provenance['timing_axis']}`
- Beat count: {provenance['beat_count']}; complete 32-beat quadratures: {provenance['quadrature_count']}.
- Quadrature starts were selected directly at `beat_times_seconds[32*n]`; no timing was recalculated.

## Runtime and model

- Package: `basic-pitch 0.4.0`; Python 3.11.8 isolated environment `.venv-basic-pitch`.
- Official included model: `icassp_2022/nmp.onnx`; SHA-256 `{provenance['model_sha256']}`.
- Runtime actually used: `{provenance['runtime']}`; elapsed {provenance['elapsed_seconds']:.3f} s.
- Basic Pitch frame output: `model_output['note']`, shape {provenance['note_shape']} at {provenance['frame_rate_hz']} fps. The complete official raw tensors (`note`, `onset`, `contour`) are preserved in `basic_pitch_model_output_raw.npz`.
- Code license: Apache-2.0. Weights: the ONNX model is bundled as a file in the official Apache-2.0 PyPI distribution; no separate model-specific license file was present in that distribution.

## Diagnostic register visualization

- One non-product split: C3 / MIDI 48 / 130.813 Hz.
- LOW aggregates A0–B2 note activation; MID/HIGH aggregates C3–C8 note activation.
- No cutoff was selected for the product and no activation values were binarized.

## Quadrature summaries

- LOW mean activation: {triplet(low)}. Highest: {low_top}.
- MID/HIGH mean activation: {triplet(high)}. Highest: {high_top}.

The visual audit is intentionally the decision point. It asks whether LOW follows audible bass while MID/HIGH better follows non-bass tonal material. Numerical amplitude alone does not establish harmonic relevance.

## Audit

Open `audit.html` directly with `file://`. It embeds all data needed for rendering, uses the original master only for playback, and keeps the frozen quadrature timeline. Wheel over the timeline zooms horizontally; Shift+wheel scrolls; click seeks.
"""
    (OUT / "report.md").write_text(report, encoding="utf-8")


if __name__ == '__main__':
    main()
