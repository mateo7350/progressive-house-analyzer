# Migration handoff: Codex → Claude Code

**Date:** 2026-09-15  
**Repository:** `C:\progressive-house-analyzer`  
**Status:** documentation-only migration; no product logic was changed.

This document is the current operational handoff. `CODEX_CONTEXT.md` is
preserved as the broader historical context and remains mandatory reading.
Where they differ, this document is newer for Memory Cues and the pending
low-end discovery task.

## Read order and first-session discipline

1. Read `CODEX_CONTEXT.md`, then this document.
2. Inspect the exact files/outputs named for the task before changing code.
3. Preserve the worktree. Git history is active (see `CLAUDE.md`); research
   outputs and virtual environments stay outside Git. Do not auto-commit,
   clean, reset, delete, or reformat broadly.
4. Treat `src/` as frozen production unless the user explicitly authorizes a
   product change; `frontend/` is the actively developed app (see
   `CLAUDE.md`). Put new research in `scripts/` with materialized evidence in
   a new, named `output/` directory.
5. Do not write Rekordbox databases, install/download models, or acquire data
   without explicit user approval. Existing environments are evidence of past
   work, not permission or proof that they run.

## Product contract (frozen)

PHA is a DJ-analysis tool that **describes a timed map**. It does not make
mix decisions. Do not introduce mix recommendations, compatibility/conflict
percentages, automatic mixing, or a hidden aggregate score.

Keep these categories separate:

- source evidence (master, stem, model output);
- event/activity evidence;
- musical function/role;
- texture;
- local energy; and
- cross-track/global energy.

A separated stem is not ground truth for a role. A General-MIDI program label
is not ground truth for a musical function.

## Architecture and materialized pipelines

### Timing

`src/beat_clock.py` implements LF Clock V1: a stable, audio-derived
low-frequency beat lattice. `src/beat_anchor.py` applies Anchor V2 as one
global Beat This phase shift, with a controlled V1 fallback. Holdout3 improved
all 12 evaluable tracks (median phase MAE 24.10 → 7.68 ms). Beat continuity is
good enough for 4/4; global Beat-1 is provisional (9/14 discovery) and must
not be tuned now.

Key outputs: `output/downbeat_holdout2/`, `output/beatthis_anchor_study/`,
`output/audio_clock_validation/`, `output/audio_clock_multitrack_blind/`.

### Evidence map V1

The recommended architecture is:

`master → frozen beat lattice → independent continuous source-evidence lanes → explicitly named broad combinations → compressed visual map`

The frozen contract is in `output/v1_element_map_contract/`; the architecture
review is `output/architecture_review_post_pocs.md`. The materialized
development map is `output/unified_layer_map/`.

Available evidence lanes:

| Lane | Current meaning | Caveat |
|---|---|---|
| Vocal | SingingVoiceDetection/keums temporal evidence | strongest candidate, but not vocal role; final human validation and weights review pending |
| Melody | Melodic SegNet `1-P(no_melody)` | predominant-melody existence only; not foreground/Lead/tension |
| Rhythm | MDX23C DrumSep channel energy/activity | source-energy, not discrete hits; bleed and checkpoint-license uncertainty |
| Low-end | htdemucs_ft bass RMS/evidence | broad evidence only; shared low-end and bleed |
| Harmonic background | HPSS harmonic energy/ratio, chroma, sustain | descriptive context only; never PAD/Chords |

All product lanes remain continuous-only. Do not invent LOW/MID/HIGH, ON/OFF,
active-layer, or combination thresholds. Candidate broad combinations remain
descriptive only: `K+B`, `K+B+RHYTHM`, `K+B+VOCAL`,
`K+B+MELODY_EVIDENCE`, and optional subdued harmonic context. Current wording
must remain `COMBINATION NOT YET DISCRETIZED`.

### Legacy entry point and UI

The original command-line analyzer (`main.py`, `src/features.py`,
`src/visualization.py`, `src/frontend_export.py`) and its metrics viewer were
removed on 2026-09-27: the app no longer used them (they remain in Git
history). Names from that era such as `bass_presence` and Energy V3 predate
the current contract; they are not authority for new product semantics.
Scripts under `scripts/research_archive/` that imported `src.features` or
`src.frontend_export` can no longer run as-is. The root requirements are minimal
(`librosa`, `numpy`, `matplotlib`, `pyloudnorm`); specialist runtimes are kept
in separate `.venv-*` folders.

## Closed decisions — do not reopen

### Global Rating

Product target is manual global ★1–★5: ★1 is appropriate for the earliest/
lowest narrative-intensity area; ★5 is appropriate near set climax. Do not
emit deprecated Warm/Groove/Peak categories.

Historical labels can be migrated by the frozen mapping: legacy level 1–3 →
★1, 4–6 → ★2, 7–9 → ★3, 10–12 → ★4, 13–15 → ★5. The migration was checked
against 28 new human anchors: within ±1 92.86%, MAE 0.607, QWK 0.771,
Spearman 0.787. This validates label migration, **not** audio automation.

Automatic rating is closed. On 210 tracks, direct/fixed-feature experiments
collapsed toward the center: DJ Tagger only exact 46.19%, ±1 85.71%, MAE 0.686,
QWK 0.081; DJ Tagger+Essentia QWK 0.177; MERT worsened results. The last direct
ordinal formulation also failed preregistered automation criteria. Do not
retry classifiers, calibration/threshold tuning, resampling/SMOTE, embeddings,
mood models, DSP feature searches, or new model architectures for exact stars.
`effective_energy`, arousal, danceability, and engagement may be auxiliary
descriptors only.

### Failed research branches

- PAD functional V1/V1.1 and external-GT formulations: failed semantic sanity;
  persistence only reduced flicker.
- Harmonic numeric research (including CENS/HPCP/chords): stopped; do not
  reopen as PAD/Chords/compatibility research.
- CLAP semantic zero-shot: inadequate frozen semantic signal.
- AudioSep-Hive PAD: technical success, semantic failure; cleaned drums did
  not help.
- AudioSep source/timbre → YourMT3+: 0/3 selected candidates improved over
  Demucs Other; closed.
- Transition-FX master presence: isolated directionality did not transfer;
  forced classifier lacked NONE.
- Kick+Bass post-processed presence composite: no improvement over raw stem
  evidence and retained false continuity/shared-low saturation.

Research-only/blocked: ADTOF licensing/provenance; EDMFormer/EDM-98 missing
verified usable public weights; All-In-One native-Windows NATTEN/toolchain;
MVSep Mega needs ≥16 GB VRAM and unresolved terms; Banquet has unresolved
weights/provenance. Do not revive them absent a new user-directed project.

## Memory Cues / H-V-R work

This is a **projection simulation**, never a Rekordbox write. Inputs are the
five materialized timelines in `output/three_bit_timeline_v1/*/timeline.json`.
`scripts/build_three_bit_timeline_v1.py` creates frozen 32-beat quadrature
states `H|V|R` (Harmonic, Vocal, Rhythm-loaded). `src/memory_cue_projection.py`
and `scripts/build_memory_cue_projection_v1.py` project state-run boundaries.

Frozen behavior:

- First run is implicit; no cue at track start (including initial `000`).
- Each later state-run boundary becomes a projected cue; stable runs add none.
- `000` means total H/V/R drop and remains **GREEN** when entered later. This
  is intentionally useful and must not be removed/recolored.
- Every Vocal-bit boundary (`V=0↔1`) is protected. An A→B→A one-quadrature
  excursion can be omitted under >10 cue pressure only if neither boundary
  changes Vocal.
- Full timeline is source of truth. Projection compression never alters it.
- No color remapping and no `master.db` writes occurred.

Current audited result:

- 5 materialized timelines; 1 exceeds Rekordbox's 10 Memory Cue capacity.
- `M.O.S. & Michael Simon — Without You` has 12 projected cues when Vocal
  boundaries are protected. It has 8 protected Vocal transitions, 1 later
  GREEN drop, and 2 obvious non-vocal Tier-4 compression candidates.
- No global final overflow policy has been approved. If Tier 1+Tier 2 exceeds
 10, mark `NEEDS_MANUAL_REVIEW`; do not silently remove Vocal boundaries or
GREEN drops and do not auto-write a partial projection.

Evidence: `output/memory_cue_projection_v1/summary.json`,
`vocal_protection_audit.json`, and `green_rule_audit_v1/summary.json`.
The focused code test is `tests/test_memory_cue_projection_vocal_protection.py`
(six test methods). The prior run was reported passing; this migration session
could not execute the repo `.venv` interpreter because Windows returned
access denied, so treat current execution status as unverified rather than
repairing the environment without permission.

## CLOSED: bass-swap low-end quality discovery and correction (2026-09-15)

**Status: LOW_END_QUALITY_RESEARCH CLOSED. AUTOMATIC_CORRECTION: NO.
SOURCE_OF_TRUTH: HUMAN LISTENING.** Do not reopen this investigation
without a new, explicit user request. The subsections immediately below
are preserved as the original discovery brief (historical record of what
was asked); the outcome and frozen decision are recorded further down
under "Outcome and frozen decision".

This supersedes neither the V1 evidence contract nor the low-end guardrails.
It was a separate discovery diagnostic. The user's original target was:

> During a DJ bass swap into Track B, does B’s incoming low-end have enough
> body/weight/quality, or does it arrive weak, broken, or empty?

It is **not** low presence/occupancy, LOW_END_ACTIVE, Peak/Rating/Energy,
a classifier, a threshold, a formula, or a Rekordbox task.

Labels and inputs (`audio/bass/`):

| Label | Track file |
|---|---|
| weak/broken | `closure__extended_mix_.mp3` |
| weak/broken | `coaster___durante_remix_.mp3` |
| good/solid | `running_in_circles__dion_paola_aus_remix_.mp3` |
| good/solid | `escape_velocity__ezequiel_arias_remix___free_download_.mp3` |

`output/bass_quality_diagnostic_v1/` currently exists but is empty. No script,
features, plots, results, or conclusions were materialized. Do not claim that
this diagnostic has run.

When authorized to start it, first write a reproducible research script and
document an automatic low-end-active quadrature rule using the existing LF
Clock/Anchor (complete 32-beat quadratures only). Exclude incomplete residues,
technical silence, and clearly nonrepresentative intro/outro sections, but do
not hand-pick windows to support the labels. No per-track min–max normalization.

Required descriptive features per active quadrature:

- master spectral balance: broadband RMS/LUFS proxy; 30–60, 60–150, 150–300,
 30–150 Hz energy; dB gain-invariant ratios including low/broadband;
- low-end dynamics on 30–150 Hz: RMS, peak, crest, short-term variance,
 envelope stability;
- optional diagnostics from reusable existing HTDemucs Bass and MDX23C Kick:
 RMS, kick/bass ratio, relative contribution; state clearly that stems bleed;
- mono/stereo integrity in 30–150 and 30–80 Hz: correlation, Mid/Side energy,
 Side/Mid, stereo RMS, mono fold-down RMS and loss dB; and
- shape within 30–200 Hz: centroid, flatness, robust dominant region and/or
 slope if straightforward.

Aggregate median, p25, p75, IQR and within-track consistency. Produce the
requested CSVs and timelines under `output/bass_quality_diagnostic_v1/`, then
compare the two pairs descriptively. A feature is only a candidate if both good
examples fall on one side of both weak examples, or separation is plainly
visible. Maximum three candidate signals; no detector implementation.

### Outcome and frozen decision (2026-09-15)

**Discovery.** `scripts/run_bass_quality_diagnostic_v1.py` materialized the
brief above into `output/bass_quality_diagnostic_v1/` (per-quadrature CSVs,
timelines, plots). Median level/loudness and median spectral-balance ratios
did **not** separate WEAK from GOOD. The only descriptive separators were
temporal-instability signals in 30–150 Hz: envelope-CV, crest-factor IQR, and
30–60 Hz/broadband IQR (see `features_summary.csv`,
`weak_vs_good_stem_comparison.csv`).

**Drop localization.** `scripts/analyze_bass_quality_drop_v1.py`
(`output/bass_quality_diagnostic_v1/drop_analysis/`) found that large,
discrete low-end drop events do **not** separate WEAK from GOOD either — all
four tracks have normal breakdown/build structure. When a drop did occur,
sub (30–60 Hz) and body (60–150 Hz) always dropped together; no isolated
sub-only or body-only failure mode was observed.

**Stem diagnostic.** `scripts/run_bass_quality_stem_diagnostic_v1.py`
(`output/bass_quality_diagnostic_v1/stem_analysis/`, reusing the already-cached
htdemucs_ft Bass and MDX23C DrumSep Kick checkpoints, no new downloads) found
instability in **both** Kick and Bass stems for the WEAK pair (envelope-CV and
level/crest consistency), with Kick more tightly coupled to the master
low-band curve (r≈0.997–0.998 in all four tracks) than Bass (r≈0.83–0.95,
weaker and more track-dependent).

**Correction test v1** (`output/bass_quality_diagnostic_v1/correction_test_v1/`,
`scripts/run_bass_quality_correction_test_v1.py`): a single, conservative,
non-tuned full low-band (30–150 Hz) dynamics correction (2:1 soft-knee
downward compression, 50 ms attack/300 ms release, ≤3 dB max gain reduction,
no makeup gain, loudness-matched to <0.001 dB) was blind-A/B tested against
the untouched original on both WEAK tracks:

- `closure`: **corrected version preferred** in the blind human vote.
- `coaster`: **no meaningful difference** in the blind human vote, despite
  `coaster` receiving *more* average gain reduction than `closure`.

**Coaster stereo-integrity test**
(`output/bass_quality_diagnostic_v1/coaster_stereo_test_v1/`,
`scripts/run_coaster_stereo_correction_test_v1.py`): a follow-up, isolated
Mid/Side low-end stereo-narrowing correction (Side-only, gain-only, no
dynamics, no EQ, dynamics/loudness held mathematically identical) was
blind-A/B tested on `coaster` alone. Stereo-correlation and mono-fold-loss
metrics improved sharply and became far more consistent, but the blind human
vote was again **no meaningful difference**.

**Conclusion.** There is no evidence of a single, simple, generalizable
mechanism behind "weak/broken" low-end. `closure`'s issue responded to plain
low-band dynamics; `coaster`'s did not respond to either dynamics correction
or stereo-image stabilization tested here. A universal automatic correction
would require diagnosing a different cause per track and risks altering
already-healthy tracks. This is a closed, negative-but-informative result,
not an unfinished investigation.

**Frozen decision:**

- `LOW_END_QUALITY_DETECTION`: **NOT PRODUCTIZED**.
- `AUTOMATIC_BASS_CORRECTION`: **CLOSED**.
- `BASS_SWAP_WEAKNESS`: **MANUAL REVIEW** — the DJ's own listening remains
  the source of truth; no metric or automated judgment produced here
  replaces it.
- Do not reopen with additional correction families, iterative parameter
  tuning, per-track adaptive mastering, a classifier, a production
  threshold, or batch auto-fix, absent a new, explicit user request and a
  freshly frozen protocol.
- All diagnostic and correction-test outputs, including both WAV pairs and
  both `index.html` blind-A/B tools, are preserved as-is under
  `output/bass_quality_diagnostic_v1/`. No original audio, Rekordbox data, or
  frozen component was modified at any point in this investigation.

## Tests, commands, and constraints

Project tests live in `tests/` and are `unittest`-style:

- `test_analysis.py`, `test_unified_layer_map.py`,
  `test_memory_cue_projection_vocal_protection.py`,
  `test_perceptual_layer_model_v1_schema.py`, `test_percussive_activity_poc.py`,
  `test_rhythmic_energy_batch_v1.py`, `test_track_energy_poc_v1.py`,
  `test_adtof_poc.py`.

Use a verified interpreter, then run targeted tests before `python -m unittest
discover -s tests -v`. Do not silently switch/install an interpreter. The
frontend has `npm run build` in `frontend/`, but it is not required for the
pending audio diagnostic.

Relevant code: `src/beat_clock.py`, `src/beat_anchor.py`,
`src/memory_cue_projection.py`, `src/rekordbox_memorycue_colors.py`, and the
read-only `src/rekordbox_db6_readonly.py`. Relevant scripts are named in the
sections above. Existing POC scripts are historical evidence, not templates to
promote into production.

## Handoff completion checklist

- `CODEX_CONTEXT.md` was preserved unchanged.
- `CLAUDE.md` provides Claude Code’s automatic short contract.
- This document records current, frozen, failed, and pending work.
- No source/product logic, outputs, Rekordbox data, models, or dependencies
  were modified during the migration.
