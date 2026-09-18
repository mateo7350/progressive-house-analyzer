# Harmonic Preflight — viability gate

## Decision

**ROUTE C — do not continue pretrained/explicit chord recognition now. Use permissive tonal DSP plus mandatory human harmonic preflight.**

The narrow goal is rejecting locally incompatible 32-beat fragments before a Melody+Melody audit, not solving harmony or producing a compatibility score.

## Frozen madmom finding

`madmom-infer` remains **C — LITTLE/NO VALUE** and outside the pipeline. Its major/minor/no-chord vocabulary collapses extensions, suspensions, inversions and modal/ambiguous harmony. Hard labels can agree while voicing, local function, melody notes or progression phase clash. P02/P05 remained false accepts; P08 contradicted the strongest baseline negative; P07 lacked interpretable chord evidence.

## Essentia audit

| Component | Output | Assessment |
|---|---|---|
| `HPCP` | Per-frame k×12 harmonic pitch-class profile from spectral peaks; tuning, harmonics, weighting and normalization are configurable | Useful transparent tonal representation; plausible for electronic music but not genre-guaranteed |
| `ChordsDetectionBeats` | One chord and strength per interval between supplied beat ticks, using median or starting-frame HPCP | Fits our lattice, but upstream marks it experimental and describes the chord method as naive |
| `KeyExtractor` | Key, scale and strength from frame analysis → spectral peaks → HPCP → profile correlation | Can analyze a local window, but summarizes tonal center rather than compatibility |
| Other tonal descriptors | Tuning, key profiles, chord histogram and change rate | Diagnostic only; none certifies that two fragments mix cleanly |

Official tutorials and command-line extractors exist. These are deterministic DSP algorithms with no checkpoint. Expected cost is modest CPU, but it was not benchmarked here.

Windows: C++ and extractors can run after cross-compilation/custom build, but native Windows Python bindings are unsupported. WSL, Docker, Linux CLI or MinGW C++ are viable research routes, with added deployment complexity.

## License and commercial risk

Essentia code is AGPLv3; UPF offers a proprietary/commercial license. Incorporating or linking its runtime into a proprietary distributed or network-served product can trigger source-availability/copyleft obligations. A process boundary is not by itself a safe licensing conclusion. Commercial licensing and dependency review would be prudent. This is technical risk assessment, not legal advice.

Internal research without distribution or a user-facing service materially reduces product-distribution risk, but does not permit copying implementation code into a proprietary product. Published algorithms and mathematical principles may be independently reimplemented without Essentia source, subject to provenance, possible patents and legal review. “Same concept” must not mean translated/copied AGPL source.

The audited tonal DSP uses no weights. Essentia ML models have separate non-commercial/proprietary licensing and are out of scope.

## Permissive alternatives

1. **librosa (ISC) + NumPy/SciPy:** already available and Windows-compatible. Extend the frozen HPSS/CQT path with CENS, tuning-aware/high-resolution pitch classes, robust beat statistics and change alignment. No weights.
2. **Independent HPCP-like DSP on NumPy/SciPy (BSD):** spectral peaks, tuning estimate, harmonic weighting and k×12 pitch classes from published principles, without Essentia source. More engineering, but auditable provenance.
3. **nnAudio (MIT):** optional GPU CQT/VQT front end. It offers no chord or compatibility semantics and is not currently better than librosa for this small gate.
4. **Basic Pitch (Apache-2.0 code):** note events could be auxiliary, but polyphonic transcription does not guarantee chord compatibility and separate weight/data rights remain unresolved. Do not promote.

Chordino/NNLS-Chroma and many chord packages are GPL-family or inherit non-permissive dependencies. Current pretrained alternatives tend toward unknown/NC weights or legacy stacks. `torchcrepe`/predominant F0 is not suitable because one dominant pitch cannot represent polyphonic harmony.

## Explicit chords are not required

A local tonal trajectory retains pitch-class mass, tuning, ambiguity, extensions, common tones and temporal changes that hard chord labels discard. Minimum gate:

```text
global key = coarse filter only
  → frozen local harmonic audio
  → tuning-aware CQT/CENS or independent HPCP-like trajectory
  → beat-synchronous robust comparison/change alignment
  → conservative numerical rejection only
  → HUMAN_HARMONY_PASS on prepared A+B
  → Melody Pair competition audit
```

No numerical acceptance: surviving DSP only makes a pair eligible for human preflight.

## Stop rule and next POC

Do not resume explicit chord-model research unless a candidate has permissive code, commercially usable weights or none, a modern viable stack, richer output than major/minor/no-chord, and a credible mechanism for fixing P02/P05 without breaking P08/P09.

Minimum next POC: on contaminated development only, compare the frozen baseline with **one fixed tuning-aware CENS/HPCP-like trajectory**, using the same 10 negatives plus a few manually verified same-track/compatible-section positive controls. No grid search and no score. If it does not visibly improve rejection while preserving positives, stop numerical harmony work and construct future Melody pairs through manual harmonic selection/preflight.

No component was installed, downloaded or executed for this audit.

## Primary references

- Essentia HPCP: https://essentia.upf.edu/reference/std_HPCP.html
- Essentia ChordsDetectionBeats: https://essentia.upf.edu/reference/std_ChordsDetectionBeats.html
- Essentia KeyExtractor: https://essentia.upf.edu/reference/std_KeyExtractor.html
- Essentia installation/Windows: https://essentia.upf.edu/installing.html
- Essentia licensing: https://essentia.upf.edu/licensing_information.html
- librosa CENS: https://librosa.org/doc/main/generated/librosa.feature.chroma_cens.html
- librosa ISC license: https://github.com/librosa/librosa/blob/main/LICENSE.md
