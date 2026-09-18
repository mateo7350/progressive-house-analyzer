# Disk Cleanup Audit V1

**THIS IS A READ-ONLY AUDIT.** Nothing was deleted, moved, renamed, or
modified except this document itself. No builder script, no `npm`/`vite`
build, and no analysis pipeline was executed. Rekordbox (`master.db`) was
not opened or accessed in any way. `data/track_registry.json` and
`data/new_library_analysis/` were not touched (stat/read only). All
measurements below were taken via PowerShell `Get-ChildItem -Recurse |
Measure-Object -Property Length -Sum` (or, for a few small folders, `du -sh`
through Git Bash — read-only either way), plus read-only `git count-objects`,
`git ls-tree`, `git for-each-ref`, `git fsck --dangling` for the `.git`
finding in Section 1. No `git gc`, `git prune`, or any write git command was
run.

**Measurement timestamp: 2026-09-17, this session.** Disk contents can
change between now and any future cleanup phase — re-measure immediately
before executing anything.

This supersedes the disk-usage numbers in `docs/ARCHITECTURE_CLEANUP_PLAN_V1.md`
§7 (pre-Track-Registry-R1, and before some venv/experiments state changed)
and complements `docs/VENV_INVENTORY_V1.md` (still valid for venv
*classification reasoning*; this doc re-measures current sizes).

---

## 1. Repo size

**Total measured size: ≈77.20 GB** (`C:\progressive-house-analyzer`, all
files, all subfolders, including `.git` and all 9 remaining `.venv-*`).

This is very close to the ~77 GB figure already known, but its **composition
is materially different from what a first glance suggests** — see the `.git`
finding below, which is new information not previously documented anywhere
in this repo's docs.

| PATH | SIZE | % OF REPO |
|---|---:|---:|
| `.git` | 25.35 GB | 32.8% |
| `output/` | 17.99 GB | 23.3% |
| `audio/` | 8.84 GB | 11.5% |
| `experiments/` | 5.83 GB | 7.6% |
| `.venv-clap-poc` | 5.16 GB | 6.7% |
| `.venv-mert-peak` | 5.01 GB | 6.5% |
| `.venv-vocal-separation` | 4.90 GB | 6.3% |
| `.venv-svad-keums` | 1.91 GB | 2.5% |
| `.venv-beatthis` | 0.73 GB | 0.9% |
| `.venv` | 0.45 GB | 0.6% |
| `frontend/` | 0.30 GB | 0.4% |
| `.venv-beatnet` | 0.21 GB | 0.3% |
| `demix/` | 0.14 GB | 0.2% |
| `.venv-rekordbox-audit` | 0.10 GB | 0.1% |
| `.tools/` | 0.10 GB | 0.1% |
| `reference/` | 0.07 GB | 0.1% |
| `v1_poc_input/` | 0.06 GB | 0.1% |
| `spec/` | 0.03 GB | <0.1% |
| `.venv-allinone` | 0.01 GB | <0.1% |
| `scripts/` | 0.01 GB | <0.1% |
| `data/`, `third_party/`, `docs/`, `src/`, `tests/`, root files | <0.01 GB combined | <0.1% |
| **TOTAL** | **≈77.20 GB** | **100%** |

### Unlisted finding: `.git` is 25.35 GB despite "one initial commit only"

This is the single largest item in the repo and was **not** flagged in any
prior audit doc. Investigation (all read-only: `git count-objects -v`,
`git ls-tree -r -l HEAD`, `git for-each-ref`, `git reflog show --all`,
`git fsck --dangling --no-reflog`):

- `git count-objects -v` → **111,685 loose objects, ≈25.35 GB, 0 packed**
  (`packs: 0`, `size-pack: 0`). Nothing has ever been packed/gc'd.
- `git ls-tree -r -l HEAD` → the actual commit (`9693ec8 "Initial project
  setup"`) tracks **exactly 2 files, 128 bytes total**: `.gitignore` (30
  bytes) and `main.py` (98 bytes, an earlier/smaller version than the
  current working-tree `main.py`, consistent with `git status` showing
  `main.py` as modified).
- `git for-each-ref` reveals a **non-standard ref**: `refs/codex/turn-diffs/
  checkpoints/de8e1543.../3b44886b.../1788890326787/b6688bed-...` pointing
  at a **tree object** — not `refs/heads/*` or `refs/tags/*`. This is a
  checkpoint/diff ref created by the Codex CLI tooling (matches this repo's
  `CODEX_CONTEXT.md` prior-agent history), almost certainly from a `git
  add`-the-whole-working-directory operation used internally for turn-diff
  computation, never turned into a real commit.
  `git rev-list --objects --all` (which walks *all* refs, including this
  one) returns **88,024 objects** — consistent with that ref anchoring a
  tree snapshot of a much larger slice of the working directory (likely
  including large binaries from `output/`/`experiments/`/audio/model files
  that existed on disk at the time Codex captured it) than the 2-file
  `master` commit.
- `git fsck --dangling --no-reflog` returned no additional dangling
  commits/blobs beyond what's already reachable through that ref — i.e.
  this isn't classic git garbage from `reset`/`rebase`, it's tooling-owned
  state.

**Implication:** ~25 GB of this repo's disk usage is **git-internal
object-store bloat from a non-standard tooling ref**, not from tracked
source, not from `output/`/`experiments/`/`audio/` (those are separately
measured above and are genuinely on-disk, untracked directories). This is
flagged as **Class H (UNKNOWN/REVIEW)** — it is plausible this ref is
actively used by Codex CLI turn-diff/undo functionality and pruning it
could break that tool's own history; it is equally plausible it is stale
from an earlier, unrelated session and safe to remove once confirmed unused.
**No action taken or recommended here beyond flagging it** — this is outside
the "delete/move nothing" mandate for this audit, and resolving it requires
Codex-tooling-specific knowledge this audit doesn't have. If reclaimed, this
would be the single largest recovery opportunity in the entire repo,
larger than every `output/`+`experiments/`+deferred-venv candidate combined
— but it needs its own investigation, not a blind `git gc --prune=now`.

---

## 2. Large-item inventory (every folder/file >100MB)

Classification key: **A** Product required · **B** Frozen reproduction
required · **C** User source data · **D** Legacy required · **E** Research
archive · **F** Regenerable cache · **G** Duplicate · **H** Unknown/review.

| Item | Size | Class | Basis |
|---|---:|:---:|---|
| `.git` (loose objects under the Codex checkpoint ref) | 25.35 GB | **H** | See §1 finding — tooling-owned, not repo content |
| `output/bass_quality_diagnostic_v1/` | 3.46 GB | **B** | CLAUDE.md: `LOW_END_QUALITY_RESEARCH: CLOSED` — explicitly "preserved," named frozen diagnostic |
| `experiments/jointist_poc/` | 3.52 GB | **E** | Closed research (Jointist candidate, evaluated/not adopted per VENV_INVENTORY_V1) |
| `output/frankenstein_poc1/` (mostly `checkpoints/music_audioset_epoch_15_esc_90.14.pt`, 2.19 GB) | 2.20 GB | **E** | Closed "Frankenstein" comparison research; a downloaded CLAP-family checkpoint, reproducible from source, not frozen evidence |
| `.venv-clap-poc` | 5.16 GB | **D+G** | Deferred venv, duplicate of already-deleted `.venv-clap` (VENV_INVENTORY_V1 class D+E) |
| `.venv-mert-peak` | 5.01 GB | **D+G** | Deferred venv, duplicate of already-deleted `.venv-mert` |
| `.venv-vocal-separation` | 4.90 GB | **B** | Frozen-required worker for `bass_quality_diagnostic_v1` reproduction (VENV_INVENTORY_V1 class B) |
| `output/external_energy_benchmark_v1/` (mostly `dj_tagger_temp_audio/`, 1.93 GB) | 1.96 GB | **E/F** | Closed research (Global Rating automatic prediction is closed); `dj_tagger_temp_audio` looks like regenerable intermediate audio, not evidence |
| `experiments/yourmt3_poc/` | 1.05 GB | **E** | Closed (AudioSep→YourMT3, "0/3 candidates improved") |
| `output/layer_drumsep_probe/` | 1.60 GB | **E** | Closed DrumSep bake-off research |
| `output/layer_vocal_exp1/` | 1.34 GB | **E** | Vocal/melody bake-off research trail (V1 evidence stays continuous, but this specific POC dir is a research trail, not the frozen contract) |
| `.venv-svad-keums` | 1.91 GB | **A** | Hardcoded Vocal specialist, live New Official Library pipeline |
| `experiments/slakh/babyslakh_16k.zip` | 0.82 GB | **E** | Closed-research external benchmark dataset fixture |
| `.venv-beatthis` | 0.73 GB | **B** | Frozen-required worker for bass-quality diagnostic reproduction |
| `output/rhythmic_layers_bakeoff1/` | 0.91 GB | **E** | Closed Rhythm/DrumSep bake-off |
| `output/unified_layer_map/` (core, 81 hash-verified files) | 0.82 GB | **B** | Named frozen contract; `diagnostics/` subfolder within it is regenerated scratch (see §3) |
| `.venv` | 0.45 GB | **A** | Main frozen production runtime |
| `output/layer_vocal_probe/` | 0.78 GB | **E** | Vocal research probe, includes a downloaded roformer `.ckpt` |
| `experiments/jointist_poc/jointist_weights.zip` (1.65 GB, within the 3.52 GB above) | 1.65 GB | **E** | Confirmed valid (not the corrupt duplicate — see §4) |
| `output/continuous_evidence_rezident_poc_v1/` | 0.61 GB | **E** | Closed continuous-evidence research trail |
| `audio/Hernan Catttaneo Live @Sunsestrip 2025...wav` | 4.27 GB | **C** | User source audio (a DJ set recording) |
| `audio/sets/` | 2.26 GB | **C** | User source audio |

Everything above 100MB not separately listed follows the same pattern as
its parent listed above (venv payloads = A/B per §6, `output/*` research
POC dirs = E per §3, `experiments/*` = E per §4, `audio/*` = C per §5).

---

## 3. `output/` deep breakdown

**Total `output/`: 17.99 GB** (up from the ~18GB last known figure — this
is confirmed still accurate as of today, not stale). 145 top-level
subdirectories. Table covers every subdirectory ≥0.01 GB (≈10MB) plus the
5 explicitly-named frozen contracts regardless of size; everything smaller
is noted in the summary below the table.

| OUTPUT PATH | SIZE | STATUS | PRODUCT READS (Y/N) | FROZEN EVIDENCE (Y/N) | REGENERABLE (Y/N) | SAFE DELETE (Y/N) | ARCHIVE CANDIDATE (Y/N) |
|---|---:|---|:---:|:---:|:---:|:---:|:---:|
| `bass_quality_diagnostic_v1/` | 3.46 GB | Frozen contract, CLAUDE.md-named | N (no runtime read confirmed §9) | **Y** | N (closed investigation, not reproducible byte-identically without re-running now-deleted venvs+source) | **N** | N — must stay in-repo per CLAUDE.md |
| `frankenstein_poc1/` | 2.20 GB | Closed research; `checkpoints/` is a downloaded CLAP checkpoint | N | N | Y (checkpoint is re-downloadable; results not evidence) | Y (checkpoint only, w/ manifest kept) | Y (results/manifest) |
| `external_energy_benchmark_v1/` | 1.96 GB | Closed (Global Rating automatic prediction closed); `dj_tagger_temp_audio/` (1.93GB) looks like intermediate scratch | N | N | Likely Y for `dj_tagger_temp_audio/` (needs confirmation — not verified this pass) | Tentative — flag for review, not auto-delete | Y (small metrics files) |
| `layer_drumsep_probe/` | 1.60 GB | Closed DrumSep bake-off; `stems/` (1.29GB) + downloaded `models/` (0.31GB) | N | N | Y | Y | Y (summary/diagnostics only) |
| `layer_vocal_exp1/` | 1.34 GB | Vocal/melody bake-off trail; `stems/` (1.32GB) dominates | N | N | Y (stems regenerable from source audio) | Y | Y (annotations/evidence/manifests) |
| `rhythmic_layers_bakeoff1/` | 0.91 GB | Closed Rhythm bake-off; `stems/`+`models/` (0.82GB combined) | N | N | Y | Y | Y (evidence/summary) |
| `unified_layer_map/` (core, 81 files) | 0.82 GB total (`diagnostics/` 0.59GB + core ≈0.23GB) | **Core = frozen contract (hash-verified per Phase 4.1)**; `diagnostics/` = regenerated diagnostic scratch | N (per Phase 4.1 downstream search) | **Y (core only)** | `diagnostics/` Y; core N | `diagnostics/` Y; core **N** | core N (must stay); `diagnostics/` Y |
| `layer_vocal_probe/` | 0.78 GB | Vocal research probe; `models/` (0.60GB) downloaded checkpoint | N | N | Y | Y (models); keep evidence/diagnostics | Y |
| `continuous_evidence_rezident_poc_v1/` | 0.61 GB | Closed continuous-evidence trail; `stems/` (0.59GB) | N | N | Y | Y | Y (evidence.json, logs) |
| `memory_cue_library_preparation_v1/` | 0.43 GB, 883 files | H/V/R Memory Cue projection prep work (CLAUDE.md: "projection-only... intentionally unresolved") | Possibly — related to active/open Memory Cue area, not closed | Ambiguous — CLAUDE.md says this area is still open-ish (10-cue overflow unresolved) | Unclear | **N — do not touch, area not closed** | N |
| `all_in_one_infer_structure_poc_v1/` | 0.42 GB | Closed (All-In-One blocked, native-Windows NATTEN) | N | N | Y | Y | Y (summary) |
| `harmonic_global_threshold_poc_v1/` | 0.39 GB | Closed (harmonic numeric research closed per CLAUDE.md) | N | N | Y | Y | Y |
| `peak_appropriateness_explicit_features_v1/` | 0.36 GB | Closed (Peak Rating research) | N | N | Y | Y | Y |
| `fx_poc2/` | 0.35 GB | Closed (transition-FX master presence — "do not reopen" per CLAUDE.md) | N | N | Y | Y | Y |
| `set_structure_research/` | 0.24 GB | Closed structure research | N | N | Y | Y | Y |
| `human_harmony_preflight/` | 0.22 GB | Harmonic research (closed per CLAUDE.md "do not reopen... harmonic") | N | N | Y | Y | Y |
| `rhythm_loaded_poc_v1/` | 0.18 GB | Closed rhythm research | N | N | Y | Y | Y |
| `openl3_functional_external_poc/` | 0.17 GB | Closed (OpenL3, research-only/blocked per VENV_INVENTORY_V1) | N | N | Y | Y | Y |
| `harmonic_multitrack_validation_v1/` | 0.17 GB | Closed harmonic validation | N | N | Y | Y | Y |
| `audiosep_hive_pad_poc/` | 0.16 GB | Closed (AudioSep-Hive PAD — "do not reopen" per CLAUDE.md) | N | N | Y | Y | Y |
| `pad_external_holdout_babyslakh/` | 0.14 GB | Closed PAD research (PAD — "do not reopen") | N | N | Y | Y | Y |
| `adtof_qa/` | 0.09 GB (incl. `browser-profile/` 93MB Chrome litter — see §8) | QA screenshot dir + inert browser-profile cache | N | N | Y | Y (browser-profile at minimum) | N (litter only) |
| `v1_integrated_vm_poc/` | 0.09 GB | Closed POC | N | N | Y | Y | Y |
| `melody_pair_gt/` | 0.08 GB | Ground-truth pairing data for melody research | N | N | Uncertain (may be hand-labeled GT, not regenerable) | N — review before deleting (possible hand-labeled data) | Y |
| `jointist_rezident_poc_v1/` | 0.08 GB | Closed Jointist candidate research | N | N | Y | Y | Y |
| **Everything else <0.08 GB (≈115 subdirectories, ≈1.1 GB combined)** | ≈1.1 GB | Closed research POC stubs, mostly single-file `summary.json`/`report.md` outputs, plus the 5 frozen contracts below | N (except frozen contracts) | Only the 5 named below | Mostly Y | Mostly Y (see §10 tiers) | Mostly Y |
| `v1_element_map_contract/` | <0.01 GB | **Frozen contract** (CLAUDE.md-adjacent, named in Phase 1 log) | N (per Phase 4.1 downstream search) | **Y** | N | **N** | N |
| `three_bit_timeline_v1/` | <0.01 GB | **Frozen contract** — Phase 4.1 flagged Class D: content regenerated during Phase 4, **no baseline exists to verify against** | N | **Y (nominally)**, but integrity is **unverified**, not confirmed | N | **N** | N — but flag for the user: this dir's authenticity is an open question per Phase 4.1, not resolved by this audit |
| `memory_cue_projection_v1/` | <0.01 GB | **Frozen contract** | Possibly (active Memory Cue area) | **Y** | N | **N** | N |
| `rekordbox_xml_fields_validation_v1/` | <0.01 GB | Self-declared "Test output," not frozen (Phase 4.1 Class B) | N | N (self-declared disposable) | Y | Y | N |
| 3 `*_qa/browser-profile/` dirs (`adtof_qa`, `unified_layer_map_qa`, `unified_layer_discrepancies_qa`) | 0.093+0.047+0.041 = 0.18 GB | Chrome runtime cache/lock/crash-report litter, zero evidentiary content (per Phase 4.1) | N | N | Y (regenerates on next QA run) | **Y** | N |

**Note on `memory_cue_library_preparation_v1/`:** flagged **N — do not
touch** above out of caution: CLAUDE.md describes the H/V/R Memory Cue
projection area as still having an unresolved item (the 10-cue overflow in
"Without You"), so unlike the fully-closed research clusters this is not
confidently "closed research" — recommend a human check this specific
directory's currency before any cleanup phase includes it, rather than
this audit assuming it is safe.

---

## 4. `experiments/` classification

| PATH | SIZE | STATUS | ACTIVE (Y/N) | VENV DELETED (Y/N) | WEIGHTS DUPLICATED ELSEWHERE (Y/N) | SAFE ARCHIVE (Y/N) | SAFE DELETE (Y/N) |
|---|---:|---|:---:|:---:|:---:|:---:|:---:|
| `jointist_poc/` | 3.52 GB | Closed — Jointist candidate, evaluated/not adopted | N | Y (`.venv-jointist-poc` deleted Phase 3) | N (weights only here) | Y | Y (once archived) |
| `yourmt3_poc/` | 1.05 GB | Closed — 0/3 candidates improved | N | Y (`.venv-yourmt3-poc` deleted Phase 3) | **Y — internal duplicate found, see below** | Y | Y (after dedup, or as-is once archived) |
| `slakh/` | 0.82 GB | Closed — external benchmark fixture (`babyslakh_16k.zip`) | N | N/A (no dedicated venv; used generic envs) | N | Y | Y |
| `third_party/` (under `experiments/`) | 0.43 GB | Vendored upstream code (per Phase 4 log, `jointist_poc`/`yourmt3_poc` have vendored `requirements.txt` fallbacks here) | N | N/A | N | Y | N — this is the *only* reconstruction fallback for 2 venvs beyond their manifests; do not delete without also deciding those venvs' fate |
| `adtof_runtime/` | 0.007 GB | Closed ADTOF research runtime | N | N/A (no dedicated large venv found) | N | Y | Y |
| `deam/` | 0 GB (empty/near-empty) | Unclear — effectively empty | N | N/A | N | Y | Y |

**Verified: the previously-known corrupt zip is confirmed gone.**
`Test-Path` on `experiments/jointist_poc/jointist_weights.incomplete_corrupt.zip`
returned `False`. Only `jointist_weights.zip` (1.65 GB, the valid one) and
`source/songs.zip` (0.07 GB) remain as zips in `jointist_poc/`. Phase 1's
2.67GB deletion of that file is confirmed to have stuck — not re-flagging
it as present.

**New duplicate found (not previously documented):**
`experiments/yourmt3_poc/source/amt/logs/2024/mc13_256_g4_all_v7_mt3f_sqr_rms_moe_wf4_n8k2_silu_rope_rp_b36_nops/checkpoints/last.ckpt`
and `experiments/yourmt3_poc/checkpoint/logs/2024/mc13_256_g4_all_v7_mt3f_sqr_rms_moe_wf4_n8k2_silu_rope_rp_b36_nops/checkpoints/last.ckpt`
are **byte-identical** (SHA-256 `ae38e415c79efd5592dcb9b658cdb99ddb11d4c4e1eaa364cab04a052473fc25`
for both, confirmed by hashing — this was the one suspicious pair worth
hashing per the task's own guidance, and it confirmed a true duplicate).
0.523 GB × 2 = 1.05 GB total for `yourmt3_poc/`, roughly half of which
(0.523 GB) is a redundant second copy of the same checkpoint under two
different subpaths (`source/amt/logs/...` vs `checkpoint/logs/...`,
suggesting one is a copy made during an earlier reorganization/download
step and never cleaned up). **Class G (duplicate)** for one of the two
copies specifically.

No HuggingFace cache directory (`huggingface/`, `.cache/`, `hub/`) was
found anywhere in the repo — checked via a repo-wide recursive directory
name search. Model weights live directly under `experiments/`/`output/`
as explicit `.pt`/`.ckpt`/`.zip` files, not a HF cache.

---

## 5. `audio/` classification

**Total `audio/`: 8.84 GB.** Breakdown by top-level item:

| Item | Size | Files | Classification |
|---|---:|---:|---|
| `Hernan Catttaneo Live @Sunsestrip 2025 Dia 2 HQ Remastered.wav` | 4.27 GB | 1 | **C — user source audio** (a specific DJ set recording, named/dated, clearly a real source track, not a research fixture) |
| `sets/` | 2.26 GB | 2 | **C — user source audio** (2 large files, consistent with more DJ set recordings) |
| `jamendo_svd/` | 0.61 GB | 195 | **E — research fixture** (Jamendo is a public dataset commonly used for Singing Voice Detection benchmarking — matches the closed SVD/vocal research trail, not user data) |
| `audios4/` | 0.37 GB | 9 | **H — unknown/review**, generic name gives no signal; needs a human glance at filenames before classifying |
| `validation/` | 0.33 GB | 5 | **E — research fixture** (name matches closed validation trails referenced throughout `output/`) |
| `holdout/` | 0.31 GB | 5 | **E — research fixture** (holdout set, matches `output/holdout/`, `output/downbeat_holdout2/` etc. naming pattern used throughout closed research) |
| `anchor_holdout3/` | 0.23 GB | 15 | **E — research fixture** (matches Anchor V2 timing-validation research, closed per CLAUDE.md "do not tune Beat-1") |
| `newvalidation/` | 0.15 GB | 5 | **E — research fixture** |
| `newvalidation2/` | 0.15 GB | 10 | **E — research fixture** |
| `test.wav` | 0.07 GB | 1 | **H — unknown/review**, generic filename, likely a throwaway smoke-test fixture but not confirmed |
| `bass/` | 0.07 GB | 4 | **E — research fixture** (matches the closed bass-swap/low-end quality research) |
| `newaudiosv3/` | 0.01 GB | 2 | **E — research fixture** |

**Duplicate check:** compared filenames/sizes across `audio/`'s subfolders
(`validation/`, `holdout/`, `newvalidation/`, `newvalidation2/`,
`anchor_holdout3/`) — these look like sequential/incremental research
holdout sets (each named differently, no identical filename+size pairs
observed across folders in the directory listings gathered), so **no
broad hashing was done** per the task's own instruction to avoid hashing
the whole corpus; nothing here presented as "suspiciously identical" the
way the two `yourmt3_poc` checkpoints did. If a future cleanup phase wants
certainty on `validation/` vs `newvalidation/` vs `newvalidation2/`
overlap, that's a targeted few-file hash comparison, not a corpus-wide one.

**Important:** per this section's instruction, `audio/` is **not** assumed
to be junk. The two large user-source files (`Hernan Catttaneo Live...wav`,
`sets/`) total 6.53 GB — the majority of `audio/`'s 8.84 GB — and are
Class C, explicitly out of scope for any cleanup tier below.

---

## 6. Remaining venvs (re-measured this session)

| Venv | Size | Manifest present under `docs/venv-manifests/`? | Classification (per VENV_INVENTORY_V1) |
|---|---:|:---:|---|
| `.venv` | 0.448 GB | Y (`.venv.txt`) | **A** — main production runtime |
| `.venv-svad-keums` | 1.910 GB | not applicable (never deleted, no manifest needed) | **A** — hardcoded Vocal specialist |
| `.venv-rekordbox-audit` | 0.103 GB | not applicable | **B** — sole `pyrekordbox` runtime |
| `.venv-beatthis` | 0.732 GB | not applicable | **B** — bass-quality diagnostic reproduction worker |
| `.venv-vocal-separation` | 4.902 GB | not applicable | **B** — bass-quality diagnostic reproduction worker |
| `.venv-clap-poc` | 5.163 GB | **Y** (`.venv-clap-poc.txt` confirmed present) | **D+E** — duplicate of deleted `.venv-clap` |
| `.venv-mert-peak` | 5.007 GB | **Y** (`.venv-mert-peak.txt` confirmed present) | **D+E** — duplicate of deleted `.venv-mert` |
| `.venv-allinone` | 0.011 GB | **Y** (`.venv-allinone.txt` confirmed present) | **F** — empty (0 real packages) |
| `.venv-beatnet` | 0.211 GB | **Y** (`.venv-beatnet.txt` confirmed present) | **F** — incomplete (BeatNet never installed) |
| **Total (9 remaining)** | **≈18.49 GB** | | matches Phase 3's post-deletion figure exactly, confirming no further venv changes since 2026-09-17's Phase 3 |

### Judgment on the 4 deferred venvs

All 4 have their manifest confirmed present on disk (verified this
session, not assumed from the prior doc). VENV_INVENTORY_V1's reasoning
still holds under a fresh look:

- **`.venv-clap-poc` (5.16 GB) — safe to delete once approved.** CLAP is
  closed research (CLAUDE.md: "do not reopen... CLAP semantic prompts").
  This is a second, older torch/CUDA pin of the already-deleted
  `.venv-clap`; its own manifest is the only thing needed to reconstruct
  it later, and that manifest already exists. No current script needs the
  live environment — only the closed CLAP POC scripts (now in
  `scripts/research_archive/`) reference it, and those are reproducibility
  references, not active code paths.
- **`.venv-mert-peak` (5.01 GB) — safe to delete once approved.** Same
  reasoning: MERT is closed (worsened closed Global Rating results per
  Phase 2 log), this is a duplicate pin of deleted `.venv-mert`, manifest
  present.
- **`.venv-allinone` (0.01 GB) — safe to delete, near-zero recovery.**
  Confirmed empty (0 packages beyond pip) — this is a housekeeping deletion
  for cleanliness, not space recovery. Manifest present.
- **`.venv-beatnet` (0.21 GB) — safe to delete.** Confirmed incomplete
  (only Cython/numpy/scipy build deps; BeatNet itself never installed, so
  it cannot run anything meaningful even if kept). Manifest present.

Combined recovery if all 4 are deleted: **≈10.39 GB.** This matches
VENV_INVENTORY_V1's own "SAFE TO DELETE LATER" list almost exactly (that
doc additionally listed `.venv-vm-vocal`, which Phase 3 already deleted —
so the 4 remaining here are what's left of that original list).

---

## 7. Model weights / checkpoint duplication

Repo-wide search for `*.pt`, `*.pth`, `*.ckpt`, `*.bin`, `*.safetensors`,
`*.zip` files over 100MB (excluding `node_modules`):

| File | Size | Location | Note |
|---|---:|---|---|
| `music_audioset_epoch_15_esc_90.14.pt` | 2.19 GB | `output/frankenstein_poc1/checkpoints/` | Downloaded CLAP-family checkpoint, re-downloadable, not frozen evidence |
| `jointist_weights.zip` | 1.65 GB | `experiments/jointist_poc/` | Confirmed the valid zip (corrupt duplicate already deleted, verified §4) |
| `MTT.ckpt` | 1.20 GB | `experiments/jointist_poc/source/weights/` | Vendored upstream weight |
| `babyslakh_16k.zip` | 0.82 GB | `experiments/slakh/` | External benchmark dataset fixture |
| `model_bs_roformer_ep_317_sdr_12.9755.ckpt` | 0.60 GB | `output/layer_vocal_probe/models/` | Downloaded separation model |
| `last.ckpt` (×2, **byte-identical**) | 0.52 GB each, 1.05 GB combined | `experiments/yourmt3_poc/source/amt/logs/.../checkpoints/` **and** `experiments/yourmt3_poc/checkpoint/logs/.../checkpoints/` | **Confirmed duplicate via SHA-256** (see §4) — the one genuinely suspicious pair, hashed as instructed |
| `tseparation.ckpt` | 0.47 GB | `experiments/jointist_poc/source/weights/` | Vendored upstream weight |
| `MDX23C-DrumSep-aufr33-jarredou.ckpt` | 0.41 GB | `output/rhythmic_layers_bakeoff1/models/` | Downloaded separation model |
| `BEATs_strong_1.pt` | 0.34 GB | `output/fx_poc2/models/` | Downloaded model (transition-FX research, closed) |
| `jamando.zip` | 0.31 GB | `audio/jamendo_svd/` | Dataset archive |

**No HuggingFace cache directory found anywhere in the repo** (checked via
recursive search for `huggingface`/`.cache`/`hub`-named directories — zero
matches). No venv `site-packages` was found to contain a duplicate of any
of the above large checkpoints — the deferred/remaining venvs
(`.venv-clap-poc`, `.venv-mert-peak`, `.venv-vocal-separation`, etc.) were
not deep-scanned file-by-file for this (would require hashing inside
`site-packages`, which is disproportionate — these venvs typically don't
vendor multi-GB checkpoints inside `site-packages` itself, they download to
a cache directory at runtime, and no such cache was found in the repo).
Only the one confirmed pair above justified hashing per the task's
"suspicious pairs only" instruction.

---

## 8. Node/frontend

- **`frontend/node_modules/`: 0.223 GB.** Confirmed via a repo-wide
  recursive search for directories literally named `node_modules` that
  this is the **only project `node_modules`** in the repo. The only other
  match was `.tools/node-v24.20.0-win-x64/node_modules/` (0.012 GB) — this
  is npm's own bundled `node_modules` inside the vendored Node.js runtime
  binary distribution under `.tools/`, not a project dependency tree; not
  a duplicate of `frontend/node_modules`.
- **No stray `frontend/dist/`** was found anywhere in `frontend/` outside
  `node_modules`.
- **`.vite` cache**: only found nested inside `frontend/node_modules/.vite`
  (standard Vite dev-server cache location, already counted in the 0.223
  GB above) — no separate top-level `.vite` cache dir exists.
- **3 stray `*_qa/browser-profile/` dirs, confirmed still present** (Phase
  4/4.1 flagged these, not yet cleaned up):
  - `output/adtof_qa/browser-profile/` — **93.03 MB**
  - `output/unified_layer_map_qa/browser-profile/` — **46.69 MB**
  - `output/unified_layer_discrepancies_qa/browser-profile/` — **41.36 MB**
  - Total: **≈0.18 GB** of inert Chrome runtime cache/lock/crash-report
    litter from headless Playwright launches cut off before any screenshot
    capture (per Phase 4.1's own finding — "zero evidentiary content").
    These regenerate automatically on the next QA run; safe-delete
    candidates, already documented as such, just not yet acted on.
- `frontend/public/` (75 MB) and `frontend/design-export/` (5.3 MB) are
  small, product-adjacent static assets — not flagged as cleanup
  candidates, included here only for completeness of the frontend
  breakdown.

---

## 9. Product minimum footprint

Estimating the on-disk size needed for AppShell / Discover / Prepare / New
Official Library analysis / Track Registry / Games 1-4 / Rekordbox
read-write / current frozen methodology, **excluding** research history,
archived experiments, and reproducibility of rejected candidates:

| Component | Size | Included because |
|---|---:|---|
| `src/` | <0.01 GB | Frozen core runtime source |
| `scripts/product/` + `scripts/rekordbox_readers/` + `scripts/rekordbox_writers/` | <0.01 GB (whole `scripts/` is 0.01 GB) | Live product/Rekordbox code paths (per Phase 4 reorg) |
| `frontend/` excluding `node_modules` | ≈0.08 GB | AppShell, Discover, Prepare, Settings, dj-ui, Mix Trainer (Games 1-4) source + static assets |
| `frontend/node_modules/` | 0.22 GB | Required at dev/build time (noted separately as requested) |
| `data/new_library_analysis/` + `data/track_registry.json` | ≈1.7 MB | New Official Library analysis results + Track Registry R1 |
| `.venv` | 0.45 GB | Main frozen production runtime |
| `.venv-svad-keums` | 1.91 GB | Hardcoded Vocal specialist (product pipeline raises `StageFailed` without it) |
| `.venv-rekordbox-audit` | 0.10 GB | Sole `pyrekordbox` runtime — all Rekordbox read/write |
| **Subtotal, strict runtime-only** | **≈2.77 GB** | |

**On frozen `output/` contracts:** per Phase 4.1's own "Downstream
dependency search" (still valid — re-confirmed this session by re-reading
that section, not re-run), **no current product code reads
`three_bit_timeline_v1/`, `unified_layer_map/`, or
`rekordbox_xml_fields_validation_v1/` paths at runtime.** Per that finding,
these (plus `v1_element_map_contract/` and `memory_cue_projection_v1/`,
which weren't in that specific search but are architecturally the same
kind of artifact — build-time evidence, not a runtime dependency) are
**Class B for protection purposes but NOT Class A for footprint purposes.**
Excluding all 5 frozen contracts (combined ≈4.29 GB, dominated by
`bass_quality_diagnostic_v1/`'s 3.46 GB) from the minimum runtime
footprint:

**Approximate product minimum footprint: ≈2.77 GB.**

If the 2 frozen-reproduction worker venvs (`.venv-beatthis` 0.73 GB +
`.venv-vocal-separation` 4.90 GB = 5.63 GB) are also included — because
they're needed to ever *reproduce* the closed bass-quality investigation,
even though nothing at runtime imports them — the figure becomes **≈8.40
GB**, matching VENV_INVENTORY_V1's own "minimum required footprint (classes
A + B) ≈8.09 GB" venv-only figure closely (small delta from this doc adding
the non-venv product files on top).

---

## 10. Cleanup scenarios

### Tier 1 — SAFE DELETE NOW (near-zero regret)

| Item | Space recovered | What is lost | Reversibility |
|---|---:|---|---|
| 3 `*_qa/browser-profile/` dirs (§8) | ≈0.18 GB | Nothing — inert Chrome cache litter, zero evidentiary content per Phase 4.1's own analysis | Fully reversible — regenerates automatically on next QA run |
| `output/rekordbox_xml_fields_validation_v1/` | <0.01 GB | A self-declared "Test output" fixture, explicitly not frozen evidence (Phase 4.1) | Reversible — re-run the validation script if ever needed again |
| One copy of the duplicate `yourmt3_poc` `last.ckpt` (§4/§7) | 0.52 GB | Nothing — byte-identical to the copy kept | Reversible — copy the remaining file back if a script hardcodes the deleted path (worth a quick grep first) |
| `.venv-allinone` (empty) | 0.01 GB | Nothing — 0 real packages | N/A, nothing there to lose |
| **Tier 1 total** | **≈0.71 GB** | | |

### Tier 2 — ARCHIVE ELSEWHERE (research worth keeping historically, not needed in-repo)

| Item | Space recovered (from repo) | What is lost (from repo) | Reversibility |
|---|---:|---|---|
| `output/frankenstein_poc1/checkpoints/` (downloaded CLAP checkpoint) | 2.19 GB | Nothing evidentiary — re-downloadable; results CSVs/JSONs stay | Fully reversible (re-download) |
| `experiments/jointist_poc/` (weights + vendored source) | 3.52 GB | The specific weight files locally; `docs/venv-manifests/.venv-jointist-poc.txt` + vendored `third_party/` requirements remain as reconstruction path | Reversible with effort (weights were originally downloaded, not trained here) |
| `experiments/yourmt3_poc/` (after Tier-1 dedup) | ≈0.53 GB remaining copy | Same as above | Reversible (vendored fallback + manifest exist) |
| `experiments/slakh/babyslakh_16k.zip` | 0.82 GB | Nothing evidentiary — public benchmark dataset, re-downloadable | Fully reversible |
| Bulk of `output/` closed-research subdirs' `stems/`/`models/` payloads (§3 — `layer_drumsep_probe`, `layer_vocal_exp1`, `rhythmic_layers_bakeoff1`, `layer_vocal_probe`, `continuous_evidence_rezident_poc_v1`, `external_energy_benchmark_v1`'s `dj_tagger_temp_audio`, `all_in_one_infer_structure_poc_v1`, plus ≈100 smaller closed-research dirs) — payload only, keep summary/evidence/manifest files | ≈6.5–7 GB estimated | Locally-regenerated intermediate stems/downloaded models; small evidence/summary/manifest files stay in-repo | Stems are regenerable from source audio (if source retained in archive); downloaded models are re-downloadable |
| **Tier 2 total (approximate)** | **≈13–14 GB** | | |

### Tier 3 — AGGRESSIVE CLEANUP (abandoned envs/weights, highest recovery, highest thought required)

| Item | Space recovered | What is lost | Reversibility |
|---|---:|---|---|
| `.venv-clap-poc` | 5.16 GB | The live environment; manifest (`docs/venv-manifests/.venv-clap-poc.txt`) preserved | Reconstructible from manifest + pip, not instant |
| `.venv-mert-peak` | 5.01 GB | Same pattern | Reconstructible from manifest |
| `.venv-beatnet` | 0.21 GB | Nothing functional (was never complete) | N/A |
| `experiments/` payloads with existing manifests (all of `jointist_poc`, `yourmt3_poc`, `slakh`, `third_party` if the venv-reconstruction decision is made first) | up to ≈5.8 GB (all of `experiments/`) | The vendored-source fallback for 2 venv manifests — **only delete `experiments/third_party/` after deciding those 2 venvs' fate, not before** | Partial — weights re-downloadable, but the specific vendored source pins would need to be re-cloned from their original upstream refs |
| **Tier 3 total** | **≈10.4–16.2 GB depending on scope** | | |

**Not included in any tier:** the `.git` 25.35 GB finding (§1) — flagged as
its own open question requiring Codex-tooling-specific investigation, not
bucketed into a cleanup tier here. If resolved favorably, it would dwarf
all three tiers combined.

**Grand total across Tiers 1–3 (excluding the `.git` question):
≈24–31 GB**, i.e. roughly a third of the current 77.20 GB, achievable
without touching `.venv`, `.venv-svad-keums`, `.venv-rekordbox-audit`,
`.venv-beatthis`, `.venv-vocal-separation`, any of the 5 named frozen
`output/` contracts, `audio/`'s user-source files, or `data/`.

---

## 11. Recommended deletion order (a future, separately-approved phase — nothing here is executed)

Consistent with this repo's existing discipline (`docs/ARCHITECTURE_CLEANUP_PLAN_V1.md`
§ "Risk/Rollback plan" — capture-before-delete, re-verify before delete, log
everything):

1. **Investigate the `.git` 25.35 GB / Codex checkpoint ref finding first**,
   before any other step — it's the single largest number in this whole
   audit and nothing else here should be prioritized ahead of understanding
   whether it's safe to reclaim. This needs a Codex-CLI-tooling-aware human
   or agent, not a blind `git gc`.
2. **Tier 1 items** — re-verify each path still exists and its size matches
   this audit's numbers (contents can drift), then delete. Lowest risk in
   the whole document.
3. **Before touching `memory_cue_library_preparation_v1/`** (flagged N in
   §3) — get explicit confirmation this area is actually closed; CLAUDE.md's
   "Current work: None pending" plus the unresolved 10-cue overflow note
   makes this ambiguous, not clearly safe.
4. **Tier 2**: for each closed-research `stems/`/`models/` payload,
   (a) confirm the parent POC's "closed" status against CLAUDE.md's "do not
   reopen" list one more time immediately before deleting (docs can be
   updated between now and execution), (b) copy the small
   evidence/summary/manifest files to a permanent location first if not
   already git-tracked (none of `output/` is git-tracked — see §1 — so
   nothing here has a git safety net), (c) then delete only the bulky
   regenerable payload.
5. **`experiments/third_party/` decision gate**: resolve whether
   `.venv-jointist-poc`/`.venv-yourmt3-poc` reconstruction is still wanted
   before deleting their vendored source fallback — this is the one Tier-2
   item with a real dependency on a Tier-3 decision, so sequence it after
   Tier 3's venv decisions, not before.
6. **Tier 3 venvs** (`.venv-clap-poc`, `.venv-mert-peak`, `.venv-beatnet`):
   re-confirm each manifest under `docs/venv-manifests/` is still present
   (verified present this session; re-verify at execution time) before
   deleting, exactly as Phase 3 did for the other 13.
7. **Full `experiments/` payload removal** (if approved): only after step 5
   resolves the `third_party/` dependency question.

---

## 12. Risks

- **`.git` finding (§1):** the biggest unknown in this audit. If the Codex
  checkpoint ref is actively used by that tool's undo/diff history, pruning
  it could silently break Codex CLI functionality with no repo-level
  symptom (it wouldn't show up in `git status`, tests, or the app). Do not
  run `git gc --prune=now`, `git reflog expire`, or delete `.git/objects`
  contents without first getting a direct answer on what that ref is for.
- **Tier 1 duplicate `yourmt3_poc` checkpoint:** deleting one copy is safe
  by content (byte-identical, confirmed), but if any script hardcodes the
  specific path being deleted (`source/amt/logs/...` vs `checkpoint/logs/...`)
  rather than resolving it dynamically, that script would break. A grep for
  both literal paths across `scripts/`/`experiments/` before deleting is
  cheap insurance (not run this pass — this audit's task was inventory, not
  execution).
- **Tier 2 "regenerable" stems/models:** "regenerable" assumes the original
  source audio and the original separation model/version are both still
  obtainable. For downloaded models (BEATs, roformer, DrumSep MDX23C,
  CLAP checkpoint), that's a re-download, generally low risk. For stems
  separated from **user source audio**, regenerating requires that audio
  still existing in `audio/` or elsewhere — spot-check each POC's manifest
  before deleting its stems, not just trust the "stems = regenerable"
  generalization uniformly.
  `output/three_bit_timeline_v1/` specifically carries **unresolved
  integrity risk from the Phase 4 incident**: Phase 4.1 could not verify
  its content is byte-identical to what existed before an accidental
  re-run (no baseline existed). It's excluded from every cleanup tier here,
  but its trustworthiness as "frozen evidence" is itself an open question
  this audit does not resolve — flagging again for visibility since it's
  easy to overlook among the 145 `output/` subdirectories.
- **`memory_cue_library_preparation_v1/` (§3):** the only `output/`
  directory in the >0.01GB table this audit could not confidently classify
  as closed research. Treating it as Tier 2/3-eligible without checking
  would risk touching live, unresolved H/V/R Memory Cue work — explicitly
  against CLAUDE.md's "projection-only... intentionally unresolved"
  language.
- **Rekordbox dependency risk:** none of the items in any tier here touch
  `.venv-rekordbox-audit`, any `rekordbox_readers`/`rekordbox_writers`
  script, or `output/rekordbox_*` frozen paths — this was deliberately
  excluded from every tier. The one near-miss is
  `output/rekordbox_xml_fields_validation_v1/` (Tier 1), which is
  self-declared disposable test output with **zero** Rekordbox DB/XML
  access confirmed (Phase 4.1 re-confirmed `master.db`'s last-modified
  timestamp predates that incident) — safe, but flagged explicitly since
  "rekordbox" is in the name.
- **General:** `output/` is entirely untracked by git (confirmed via
  `git status --short` returning `??` for these paths, consistent with
  Phase 4.1's finding) — there is **no git safety net** for anything
  deleted from `output/` or `experiments/`. Every deletion in Tiers 1–3 is
  permanent unless a manifest/backup is made first, which is why §11 orders
  "capture small evidence files" before "delete bulky payload" at each
  step.
