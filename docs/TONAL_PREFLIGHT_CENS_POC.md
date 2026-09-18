# Tonal Preflight CENS/HPCP-like POC

## Result

**C — LITTLE/NO VALUE. STOP HARMONIC NUMERIC RESEARCH.**

The single frozen representation did not solve the mandatory central cases P02
and P05. It preserved obvious positive controls and retained P08/P09 rejection,
but that is insufficient under the predeclared stop rule.

## Frozen representation

```text
MASTER-derived frozen A/B WAV
  → mono → HPSS harmonic (margin 1)
  → librosa tuning estimate on harmonic signal
  → 36-bin/octave CQT, C1, seven octaves
  → energy fold: 7 octaves × 12 pitch classes × 3 sub-bins
  → frame-relative power + log1p(10*x)
  → frame L1 normalization
  → fixed CENS quantization at 0.05/0.10/0.20/0.40
  → Hann smoothing, 41 frames
  → frame L2 normalization
  → median within each of 32 equal frozen beat intervals
  → beat L2 normalization
```

This is project code using librosa/NumPy/SciPy. It does not copy Essentia, use
chord recognition, checkpoints, weights, or new dependencies. Raw frame and beat
profiles are preserved.

Estimated tuning is applied to the CQT basis. Full-fragment deviations ranged
approximately from -12.7 to +15.7 cents. The two-half spread is recorded as a
cheap stability diagnostic and ranged 0.3–27.0 cents; it is not used as a gate.

## Descriptive evidence

Per beat: pitch-class cosine, intersection/union overlap and Tonnetz distance.
The report stores median/mean/P10 cosine, median overlap, mean Tonnetz distance,
and count/longest run where cosine is below the predeclared diagnostic value
0.60. It also stores all representational shifts -6…+6 without selecting one or
changing audio. These are descriptors, not a combined or productive score.

| Pair | Baseline median | New median | New P10 | Beats <0.60 | Longest run |
|---|---:|---:|---:|---:|---:|
| P01 | 0.777 | 0.587 | 0.382 | 16 | 6 |
| P02 | 0.941 | 0.831 | 0.744 | 2 | 2 |
| P03 | 0.777 | 0.613 | 0.459 | 16 | 5 |
| P04 | 0.778 | 0.570 | 0.289 | 20 | 14 |
| P05 | 0.933 | 0.835 | 0.680 | 2 | 1 |
| P06 | 0.738 | 0.683 | 0.470 | 5 | 3 |
| P07 | 0.761 | 0.508 | 0.278 | 20 | 10 |
| P08 | 0.648 | 0.478 | 0.304 | 23 | 5 |
| P09 | 0.695 | 0.601 | 0.366 | 16 | 8 |
| P10 | 0.890 | 0.740 | 0.467 | 9 | 6 |

P02/P05 remain broad tonal accepts. Their zero-shift medians remain high and
theoretical shifts +4/+5 do not reveal disagreement; they increase it further.
P08 and P09 remain rejected. This confirms that a stricter tonal profile can
accentuate some differences, but it cannot separate the exact clashes that
contaminate the central false accepts.

## Positive controls

`SELF` and recomputed `GAIN_MINUS_6DB` controls for P02_A, P05_A and P10_A all
returned median/P10 cosine 1.0 and zero beats below 0.60. No transformed audio
was written. These validate deterministic/gain-invariant behavior, not general
harmonic compatibility.

## Decision for Melody Pair

Do not add this representation to production and do not try another numerical
harmony feature/model. Construct the next development Melody pairs through
manual section selection and prepared A+B **HUMAN_HARMONY_PASS**. Only then may
the pair enter melodic-competition labeling. Numeric survival never means
harmonically compatible.

Artifacts: `output/tonal_preflight_cens_poc/` (`report.json`, ten PNG diagnostics,
ten raw NPZ files and `manifest.json`). No new pair or audio was created.
