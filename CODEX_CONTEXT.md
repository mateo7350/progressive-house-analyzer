# Progressive House Analyzer - current context

Read this before work. The worktree is deliberately broad and dirty: preserve
unrelated changes; do not commit automatically. `src/` is production/frozen
unless explicitly requested; `frontend/` is the actively developed app (see
`CLAUDE.md`). The original `main.py` analyzer was removed on 2026-09-27.
Research lives in `scripts/` and `output/`.

## Product boundary

The product describes/classifies a timed map. The DJ interprets it and mixes.
Do not create mix recommendations, compatibility percentages, automatic mixing,
or hidden final scores. Keep source evidence, event presence, functional role,
texture, local energy and global energy separate. A separated source does not
prove a role; a GM program does not prove a musical function.

## Global Rating ★1–★5 (closed)

- **Product target:** Global Rating ★1–★5 only. ★1 denotes material for the
  earliest / lowest narrative-intensity area; ★5 denotes material appropriate
  very near a set peak/climax.
- **Function categories:** deprecated for product output. Do not predict,
  display, or evaluate Warm/Groove/Peak as product categories.
- **Existing labelled library:** legacy labels may be migrated with the frozen
  mapping `legacy_global_level 1–3 -> ★1`, `4–6 -> ★2`, `7–9 -> ★3`,
  `10–12 -> ★4`, `13–15 -> ★5`. This migration was independently validated
  on 28 anchors (within ±1: 92.86%, MAE: 0.607, QWK: 0.771, Spearman: 0.787).
- **New unseen tracks:** Rating remains manual source of truth. Automatic exact
  ★ prediction is closed: fixed-feature ranking/calibration and direct weighted
  ordinal tests did not meet the preregistered automation criteria. Do not
  reopen with more ordinal classifiers, threshold tuning, resampling, new
  embeddings, pretrained mood models, TenseMusic, DSP feature searches, or
  further model architectures.
- **Automatic descriptors:** `acoustic_intensity` (DJ Tagger
  `effective_energy`), arousal, danceability, and engagement may remain as
  auxiliary descriptive/assistant features only. They are not automatic Global
  Rating.

## Current V1 direction

Recommended architecture: **master -> frozen beat lattice -> independent
continuous source-evidence lanes -> explicitly named broad combinations ->
compressed visual map**. Do not silently convert evidence into active layers,
events, PAD/Lead/etc.

The next blocker is an auditable V1 evidence contract/map using existing lanes:
exact lane names, units, provenance caveats, aggregation and permitted
combinations. It requires no new model. See
`output/architecture_review_post_pocs.md`.

## Timing and structure

- **LF Clock V1 + Anchor V2:** strong common timing axis. Anchor V2 improved
  all 12/12 evaluable holdout3 tracks (median phase MAE 24.10 -> 7.68 ms). It
  only corrects global phase; fall back to V1 if unavailable.
- Beat continuity is sufficient for stable 4/4. Global Beat-1 remains
  provisional (9/14 discovery); do not tune now.
- Current harmonic/timbral structure is a coarse research baseline, not EDM
  function labels. Structure F1 is limited and varies strongly by track.
- Energy V3 is research-only; local energy is not comparable across tracks.
- All-In-One is native-Windows blocked by legacy NATTEN/toolchain. EDMFormer
  lacks verified public weights; EDM-98 audio is not self-contained.

## Evidence lanes available now

- **Vocal:** SingingVoiceDetection/keums is a frozen strong development
  candidate. It supports temporal vocal evidence, not vocal role. Final human
  validation and weights-license review are pending.
- **Melody:** Melodic SegNet `1 - P(no_melody)` means predominant-melody
  existence only. It is not intensity, foreground prominence, Lead or tension.
- **Rhythm:** MDX23C DrumSep provides kick, snare, hi-hat, ride, crash and tom
  source-energy evidence. RMS/activity is not discrete hit/presence. Exact
  checkpoint license remains unknown.
- **Low-end:** htdemucs_ft bass stem/RMS supports broad bass evidence. Known
  shared-low/bleed remains; the fixed kick/bass presence composite did not
  improve over raw stem evidence. Checkpoint license remains unknown.
- **Harmonic background:** HPSS harmonic energy/ratio, chroma and sustain are
  descriptive context only. They do not detect PAD, Chords or Harmony.

The useful V1 categories are broad and explicit: Rhythm, Low-end, Vocal,
Melody evidence and Harmonic-background evidence. Candidate combinations are
descriptive (`K+B`, `K+B+RHYTHM`, `K+B+VOCAL`,
`K+B+MELODY_EVIDENCE`, plus optional subdued harmonic context), not functional
claims.

## Unified Layer Map status

Original map: `output/unified_layer_map/`. Three frozen master fragments use a
beat lattice with continuous evidence. All rows remain evidence, not active
layers. Its source lanes are VOCAL, MELODY, four HARMONIC descriptors, and
DrumSep/htdemucs source-energy channels.

Lane8 before 0:37 already has similar lower snare-like hits in SOLO SNARE; do
not treat 0:37 as a SNARE failure. `prezi_final.pdf` is conceptual project
context; its absence locally does not block a session.

## Closed branches - do not retune/reopen the same formulation

- **PAD functional V1/V1.1:** failed sanity. One-bar persistence reduced state
  flicker but did not recover semantics. Do not tune features, thresholds,
  smoothing or train from this feedback; do not integrate PAD.
- **PAD external GT:** BabySlakh Synth-Pad MIDI does not generalize; Signal Dat
  is a useful but weak proxy without bundled audio; Slakh full release is
  blocked by distribution cost.
- **CLAP zero-shot:** poor semantic signal for frozen transition and PAD/Lead
  proxy checks.
- **AudioSep-Hive PAD:** runs on RTX 4070 Laptop 8 GB but did not isolate PAD;
  conservative DrumSep cleaning did not help. Retain only as future technology.
- **AudioSep source/timbre -> YourMT3+:** 0/3 candidates produced cleaner or
  stabler events than Demucs Other. Close this combination.
- **Transition FX master transfer:** isolated directionality POC was promising,
  but three-way forced classification lacks NONE and failed as master presence.
- **Harmonic numeric research:** stopped; CENS/HPCP did not resolve prior false
  accepts. Do not reopen with chords/Essentia/new feature sweeps.

## Research-only / blocked candidates

- OpenL3 is only a possible future encoder, not a validated functional detector;
  keep Bass on htdemucs_ft specialist.
- YourMT3+ has useful descriptive MIDI/event outputs (mixed results on broad
  Other stems), but GM families are not roles; GPL code/mixed training data make
  commercial use yellow.
- ADTOF evidence was useful but its port/weights provenance is unsuitable for
  commercial integration. STAR Drums is data, not a runnable detector;
  Riley/Dixon inherits ADTOF; Separate-and-Detect is Windows/8-GB blocked.
- No local harmonic/melodic stem is more specific than Demucs Other. MVSep Mega
  requires >=16 GB VRAM and has unresolved weight terms.
- Banquet has relevant synth classes but weights/training provenance and a clean
  official query prevent integration.

## V1 element-map contract (frozen)

`output/v1_element_map_contract/` defines eleven named lanes, their raw source,
native units, lattice aggregation, failure modes and allowed product claim.
Only `VOCAL` is a relatively strong semantic candidate; all remaining emitted
lanes retain `_EVIDENCE`. Every lane is `CONTINUOUS_ONLY`: no new LOW/MID/HIGH,
OFF/ON, active-layer or combination threshold exists. Percussion subtypes stay
diagnostic; a future aggregate `P^` is preferred for product combinations but is
not implemented. Harmonic-background is auxiliary only and never PAD/Chords.
Current combination text must remain `COMBINATION NOT YET DISCRETIZED`.
The next blocker is a validated discretization contract, not a new model.

## Guardrails

Do not use PQTZ/PSSI/ANLZ as production inputs. No fresh thresholds, feature
fusion or role detector without a frozen protocol and independent validation.
No model installs/downloads or extensive data acquisition without explicit
authorization. Preserve experimental outputs and environments. See
`output/architecture_review_post_pocs.md` for the current classification and
product recommendation.
