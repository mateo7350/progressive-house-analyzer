# Local Harmonic Preflight for Melody Pairs

## Decision

Result: **B — the local MIR baseline is useful for rejection and diagnosis,
but an explicit pretrained chord representation is needed before regenerating
Melody Pair stimuli.**

Principle: `GLOBAL KEY COMPATIBILITY != LOCAL HARMONIC COMPATIBILITY`.
Similarity is also not compatibility: different chords may be consonant or
functionally compatible, while broad chroma vectors may look similar despite
audible clashes in chord function, voicing, melody, or progression phase.

The 10 existing pairs are contaminated human-failed development negatives.
They are not melodic GT and not fresh validation.

## Implemented baseline

```text
frozen A/B WAV
  -> mono -> HPSS harmonic
  -> frame-level CQT chroma (raw preserved)
  -> mean within each of 32 beat intervals
  -> L2-normalized beat chroma trajectory
  -> same-beat chroma, Tonnetz and beat-to-beat change descriptors
```

A fixed representational audit rolls B's chroma by each integer semitone from
-6 through +6. Every complete trajectory is reported; no shift is selected and
no pitch-shifted audio is rendered. It is not global-fragment cosine matching.

On the 10 human-failed negatives, disagreement is clearest in P08/P09 and
substantial in P06/P07/P03. P01/P04 remain questionable after global-root
transposition. P02/P05/P10 retain high broad-chroma agreement despite failing
by ear. Only P02/P03/P06 rank the frozen chroma position first among 13 shifts;
median beat-to-beat agreement is near zero throughout (-0.113 to +0.081).

The baseline exposes disagreement and invalid transpose assumptions, but cannot
safely emit `NUMERICALLY_ACCEPTED`. Without positive human-harmony controls, a
threshold would be circular.

## External reuse-first audit

No component was installed or executed.

| Candidate | Representation / resolution | Checkpoint and input | Windows / cost | Licenses | Concrete role |
|---|---|---|---|---|---|
| [Essentia HPCP + ChordsDetectionBeats](https://essentia.upf.edu/reference/std_ChordsDetectionBeats.html) | HPCP frames and chords between supplied beats; deterministic DSP | No checkpoint; mixture or prepared harmonic signal | Low CPU; official Python bindings unsupported natively on Windows, WSL/C++ viable | AGPL-3.0 or commercial; no weights | Transparent beat-aligned reference; official docs describe chord estimation as naive |
| [madmom-infer DeepChroma/CNN + CRF](https://github.com/openmirlab/madmom-infer#chord-recognition) | Deep chroma `(frames,12)` and major/minor segments at 10 fps | Pinned official madmom CNN/CRF weights; mixture | Pure NumPy/current Python: plausible native Windows, modest compute | Code BSD-2-Clause; weights CC BY-NC-SA 4.0, non-commercial | Lowest-friction explicit chord trajectory development probe |
| [Omnizart Chord / Harmony Transformer](https://music-and-culture-technology-lab.github.io/omnizart-doc/chord/api.html) | Chord + chord-change sequence; CSV labels with start/end; 26 classes | Published `chord_v2`; polyphonic WAV, internal chroma | TensorFlow/Keras + madmom/vamp; heavier and risky on native Windows | Code MIT; weights license UNKNOWN | Stronger chord/change research candidate if isolated preflight passes |
| [BTC-ISMIR19](https://github.com/jayg996/BTC-ISMIR19) | CQT sequence -> Transformer -> maj/min or large-vocabulary chord timeline | Repo contains `btc_model.pt` and `btc_model_large_voca.pt`; mixture | Old PyTorch/librosa stack; isolated Windows compatibility work needed | Code MIT; weights license UNKNOWN | Direct pretrained trajectory candidate, gated by legacy stack/license |

Historical preferred probe (now completed): **madmom-infer chord trajectories**,
with Essentia HPCP/beat chords as the transparent reference. The later result
and viability gate below supersede this shortlist; neither is approved for
production. Omnizart and BTC remain deferred historical candidates.

## Required states and pipeline

- `NUMERICALLY_ACCEPTED`: only after a frozen numerical rule exists.
- `HUMAN_HARMONY_PASS`: prepared A+B is audibly harmonically valid.
- `HUMAN_HARMONY_FAIL`: tonal/chord clash or transformation artifact.

Only `HUMAN_HARMONY_PASS` may enter Melody Competition GT.

```text
candidate sections
  -> global key coarse filter
  -> local harmonic representation at raw + beat resolution
  -> local harmonic preflight over aligned trajectories
  -> tempo / beat / loudness preparation
  -> human harmony preflight
  -> PAIR VALID FOR MELODIC COMPETITION AUDIT
```

Minimum next experiment: run one explicit pretrained chord representation on
the same 10 negatives plus a small set of deliberately assembled development
positive controls, freeze raw chord evidence, and test whether it fixes the
broad-chroma false accepts. Do not regenerate Melody Pair GT first.

## Madmom-infer chord probe result

The explicit probe was completed at revision
`a3419d4043abeb8cdb73c1f678f93cc1c1016a52`, using both DeepChroma+CRF and
CNN-feature+CRF views at 10 fps. Result: **C — LITTLE/NO VALUE**. It explains
P10 but not P02/P05, and its strong chord-level acceptance of P08 contradicts
the clearest local-chroma/human negative. P07 yields insufficient interpretable
chord evidence. The output is therefore diagnostic only and is not added to the
preflight pipeline. Full evidence: `output/melody_chord_probe/`.

Next reuse-first candidate: transparent Essentia HPCP/ChordsDetectionBeats,
subject to its AGPL/commercial license gate and without installation yet.

## Viability gate after the chord probe

The audit selected **ROUTE C: permissive tonal DSP + mandatory human preflight**. Essentia is useful as a research reference, but its beat-chord estimator is experimental/naive, native Windows Python is unsupported, and an AGPL or commercial license is required. It is not the next installation.

Explicit chord recognition is no longer a prerequisite. The next bounded POC is one fixed, tuning-aware CENS/HPCP-like trajectory using permissive dependencies already available, evaluated only as a conservative rejection aid. Full gate: `docs/HARMONIC_PREFLIGHT_VIABILITY_GATE.md`.

## CENS/HPCP-like POC result

The single permitted trajectory completed with **C — LITTLE/NO VALUE**. It
preserved six self/gain controls and rejection evidence for P08/P09, but P02 and
P05 remained high-similarity false accepts (medians 0.831/0.835; only two beats
each below the frozen diagnostic cosine 0.60). The mandatory stop rule is active.

Do not add another tonal feature or chord model. Future Melody pairs must be
selected manually and receive `HUMAN_HARMONY_PASS` on their prepared A+B before
melodic-competition annotation. Full result:
`docs/TONAL_PREFLIGHT_CENS_POC.md`.
