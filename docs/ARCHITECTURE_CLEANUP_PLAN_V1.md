# Architecture Cleanup Plan V1

**Status: AUDIT APPROVED. PHASE 1 (zero-risk hygiene) EXECUTED. PHASE 2
(venv audit) EXECUTED — audit only, zero venvs touched. PHASE 3 (delete
13 verified closed-research venvs) EXECUTED — ≈30.21GB reclaimed. PHASE 4
(scripts/ reorganization) EXECUTED, with two disclosed incidents during
regression testing — see the Phase 4 log for full detail. PHASE 4.1
(frozen-output integrity audit) EXECUTED — read-only, no restoration
performed. PHASE 5 (frontend/Mix Trainer reorganization) EXECUTED — clean
regression, no logic changed.**
Phases 6-10 remain unexecuted, pending their own separate approval. This
supersedes nothing — `docs/cleanup_audit_v1_DRAFT.md` (a prior, narrower
audit of `scripts/` + `output/`) remains valid and is incorporated here as
the primary source for those two trees' fine-grained bucketing. This
document adds: `frontend/`, `src/`, `data/`, `audio/`, `experiments/`,
`.venv-*` disk accounting, Rekordbox integration grouping, Trainer
structure, a Track Registry proposal, a target tree, and migration phases.

## PHASE 1 EXECUTION LOG (zero-risk hygiene cleanup)

Executed this turn. Scope: exactly the 7 candidate categories the user
approved from section 6/7 below, nothing added. Before deletion, each
candidate was re-checked against `git status`, source imports (`scripts/`,
`src/`), docs, and Vite/package config; anything not cleanly verified was
left in place rather than deleted.

**DELETED:**
- `scripts/__pycache__/` (76K) — stale bytecode cache, no source references.
- `src/__pycache__/` (30K) — stale bytecode cache, no source references.
- `experiments/jointist_poc/jointist_weights.incomplete_corrupt.zip` (2.67GB
  / 2,666,689,092 bytes) — confirmed corrupt duplicate of the valid
  `jointist_weights.zip` (1.77GB) in the same folder; grepped `scripts/`,
  `src/`, and `docs/` for `incomplete_corrupt` — zero references outside
  this plan document itself.

**RETAINED AFTER RECHECK (candidates that turned out not to exist / already
absent — not deleted because there was nothing to delete):**
- Loose `output/yourmt3_event_features_poc_v1_*.log`/`.err` files — searched
  `output/` root; not present (only `output/yourmt3_event_features_poc_v1/`
  the directory itself, and `output/yourmt3_candidate_audit.md`, both KEEP).
- Top-level `debug_audit.py`, `debug_energy_components.py`,
  `debug_energy_zones.py`, `debug_onset_stats.py`, `debug_rhythm_audit.py`,
  `debug_rhythm_check.py`, `synthetic_audit.py` — none found at repo root.
- Playwright QA screenshot dumps (`output/adtof_qa/`,
  `output/percussive_activity_qa/`, `output/human_harmony_qa/`,
  `output/human_harmony_v2_qa/`, `output/unified_layer_discrepancies_qa/`,
  `output/unified_layer_map_qa/`) — none found under `output/`.

These three categories were listed as candidates in the prior audit pass
but do not exist on disk today (likely already cleared in an earlier,
unlogged session). No action was needed or taken.

**MOVED TO REVIEW (found to exist, but judged too ambiguous for a
zero-risk pass — left untouched):**
- The 7 near-single-file `output/` stub dirs (`openl3_bass_diagnostic/`,
  `openl3_functional_inventory/`, `openl3_separability_poc/`,
  `pad_functional_data_research/`, `rekordbox_db6_schema_audit_v1/`,
  `energy_tonal_dimension_audit_v1/`, `transition_directionality_poc/`).
  Each still holds exactly one file (`summary.json`/`inventory.json`/
  `report.md`/`report-source.md`), and each is still the documented output
  of a live-in-`scripts/` (archived, not deleted) producer script
  (`run_openl3_bass_diagnostic.py`, `run_transition_directionality_poc.py`,
  etc.). `docs/cleanup_audit_v1_DRAFT.md` itself flagged these as
  "borderline — verify against the matching `.md` conclusion before
  deleting," which is more analysis than a hygiene pass covers. Per this
  turn's instruction ("si algún candidato resulta dudoso: no borrarlo"),
  left in place for a future, explicitly-scoped review.

**DISK RECLAIMED:** ~2.67GB (2,666,795,092 bytes: 2,666,689,092 for the
corrupt zip + 106,496 for the two `__pycache__` dirs).

**GITIGNORE CHANGES:** None. `__pycache__/` and `*.pyc` were already
present in `.gitignore`. The QA-screenshot and runtime-log patterns the
user authorized adding "if missing" were not added, since the directories/
files they would match do not currently exist — adding a pattern for
something absent, with no confirmed stable naming convention, was judged a
"when in doubt, don't" case rather than an obvious-junk case.

**REGRESSION VALIDATION:**
- TypeScript: `npx tsc -b --noEmit` in `frontend/` — clean, zero errors.
- Python: `python -m unittest tests.test_memory_cue_projection_vocal_protection -v`
  — 6/6 pass. `python -m unittest discover -s tests -v` — 63 tests, OK
  (1 skipped, pre-existing skip unrelated to this cleanup).
- AppShell: `frontend/app.html`, `frontend/src/app/AppShell.tsx`,
  `MixTrainerApp.tsx` all present and untouched.
- Games 1-4: `QuadratureCountGame.tsx`, `PivotMatchGame.tsx`,
  `FreePivotEnergyGame.tsx`, `FullMixPlanningGame.tsx` all present and
  untouched.
- New Library data: `data/new_library_analysis/754bff2c192b1136/` intact,
  13 files including `section_ground_truth.json`.
- Frozen outputs: `output/v1_element_map_contract/`,
  `output/unified_layer_map/`, `output/three_bit_timeline_v1/`,
  `output/memory_cue_projection_v1/`, `output/bass_quality_diagnostic_v1/`
  all present and untouched.

**FILES MODIFIED:** `docs/ARCHITECTURE_CLEANUP_PLAN_V1.md` (this section
added). No other file was edited; `.gitignore` was reviewed but not
changed.

No architecture reorganization, no folder moves, no import changes, no
venv changes, and no audio/output/experiments bulk changes occurred this
turn — only the deletions and verification logged above.

---

## PHASE 2 EXECUTION LOG (virtual environment audit)

Executed this turn. Scope: read-only audit of all 22 `.venv*` directories
(~48.7GB). **No venv was deleted, moved, or modified. No package was
installed, updated, or removed. No productive/source code was touched.**
Full detail lives in `docs/VENV_INVENTORY_V1.md` (summary + findings +
candidates) and `docs/venv-manifests/<venv-name>.txt` (one manifest per
venv: size, Python version, full package list, every reference found in
the repo, purpose, classification). This log summarizes that work.

**Method:** captured `python --version` + `pip freeze` directly from each
venv's own interpreter (`.venv-djtagger-wsl` is a WSL/Linux venv and could
not run `pip freeze` from this Windows host, so its packages were
enumerated via `*.dist-info` directory names instead). Cross-referenced
every venv name against `scripts/`, `src/`, `docs/`, `frontend/devserver/`,
`.bat`/`.ps1`/`.cmd` files, and `CODEX_CONTEXT.md`.

**Classification result (22 total, ≈48.7GB):**
- **A. PRODUCTIVE REQUIRED (2, 2.36GB):** `.venv` (main frozen core
  runtime), `.venv-svad-keums` (hardcoded Vocal specialist in the live
  New Official Library pipeline — `scripts/analyze_new_library_track_v1.py`
  raises `StageFailed` if it's missing).
- **B. FROZEN REQUIRED (3, 5.73GB):** `.venv-rekordbox-audit` (the *only*
  venv with `pyrekordbox` — every Rekordbox reader and every guarded
  live-writer runs under it), `.venv-beatthis` and `.venv-vocal-separation`
  (out-of-process workers needed to reproduce the closed-but-preserved
  `output/bass_quality_diagnostic_v1/`).
- **C. LEGACY REQUIRED:** none found as a distinct category this pass —
  the legacy Rekordbox surface shares `.venv-rekordbox-audit` with the
  live-write cluster, already covered under B.
- **D. RESEARCH CLOSED (12 pure + 2 also tagged E, ≈34.8GB):**
  `.venv-allinone-infer`, `.venv-audiosep-hive`, `.venv-basic-pitch`,
  `.venv-clap`, `.venv-djtagger-wsl`, `.venv-drumsep`,
  `.venv-jointist-poc`, `.venv-madmom-chords`, `.venv-madmom-infer`,
  `.venv-mert`, `.venv-openl3`, `.venv-vm-vocal`, `.venv-yourmt3-poc`,
  plus `.venv-clap-poc` and `.venv-mert-peak` (also E).
- **E. DUPLICATE/REDUNDANT (2, 10.17GB):** `.venv-clap-poc` (older
  torch/CUDA pin of `.venv-clap`), `.venv-mert-peak` (different pin of
  `.venv-mert`, used for the Peak-appropriateness POC).
- **F. UNKNOWN (2, 0.22GB):** `.venv-allinone` (empty — only pip
  installed, abandoned predecessor of `.venv-allinone-infer`),
  `.venv-beatnet` (incomplete — only Cython/numpy/scipy build deps, the
  BeatNet package itself was never installed).

**Key discovery worth flagging explicitly:** `src/beat_anchor.py` (frozen,
imported by production `main.py`) imports `beat_this` in-process, but the
main `.venv`'s `pip freeze` confirms `beat-this` is NOT installed there —
so in normal production execution, Anchor V2's BeatThis refinement always
raises `ModuleNotFoundError` and gracefully falls back to the V1 lattice.
This is the literal mechanism behind `CLAUDE.md`'s "V1 fallback is
intentional." `.venv-beatthis` is exercised only by explicit
research/diagnostic scripts that call it out-of-process, not by the
production path itself.

**Reproducibility:** only 3 of 22 venvs had a root-level requirements file
before this audit (`.venv`, `.venv-beatthis`, `.venv-madmom-infer`); 2 more
have a vendored-upstream fallback under `experiments/`
(`.venv-jointist-poc`, `.venv-yourmt3-poc`). The other 17 now have their
exact `pip freeze` captured for the first time in
`docs/venv-manifests/*.txt` — this is an inventory snapshot, not a
promoted production requirements file; no `requirements-*.txt` was created
this turn.

**Space recovery estimate (not executed):**
- Conservative (12 unambiguous RESEARCH CLOSED envs only): ≈28.3GB
- Aggressive (+ both duplicate pairs + the 2 empty/incomplete envs): ≈40.6GB
- Minimum required footprint (classes A + B): ≈8.09GB

**Consolidation proposal (not implemented):** highest-confidence candidate
is `.venv-madmom-chords` + `.venv-madmom-infer` (nearly identical, 3
packages each, same closed branch, differ only in `madmom-infer` source
ref) — pending human confirmation both refs produce identical results.
`.venv-clap`/`.venv-clap-poc` and `.venv-mert`/`.venv-mert-peak` are
lower-confidence candidates for archiving-the-manifest-only (keep the
newer build, drop the payload of the older, once approved). No
cross-framework (torch↔tensorflow) merging is proposed anywhere.

**Files created this phase:** `docs/VENV_INVENTORY_V1.md`,
`docs/venv-manifests/` (22 files, one per venv).

**Files modified this phase:** `docs/ARCHITECTURE_CLEANUP_PLAN_V1.md`
(this section).

No venv was deleted, moved, or modified. No package was installed,
updated, or removed. No productive code was changed.

---

## PHASE 3 EXECUTION LOG (delete verified closed-research venvs)

Executed this turn. Scope: exactly the 13 venvs whose Phase 2 reconciliation
was explicitly re-verified and approved (see the corrected count/list — the
Phase 2 report originally miscounted 12/28.3GB; the reconciliation pass
confirmed the correct set was 13/≈30.22GB). Manifests for all 13 were
confirmed present under `docs/venv-manifests/` before any deletion.
No process from this repo's venvs was found running beforehand. The KEEP
set (`.venv`, `.venv-svad-keums`, `.venv-rekordbox-audit`, `.venv-beatthis`,
`.venv-vocal-separation`) and the four explicitly-deferred venvs
(`.venv-clap-poc`, `.venv-mert-peak`, `.venv-allinone`, `.venv-beatnet`)
were confirmed present, untouched, both before and after.

**DELETED (13, all `DELETED AFTER MANIFEST CAPTURE`):**

| Venv | Size (measured at delete time) | Original purpose | Reason for deletion | Deletion date | Historical script references (preserved, not deleted) | Manifest |
|---|---:|---|---|---|---|---|
| `.venv-allinone-infer` | 5.0G | All-In-One structure inference candidate | Research closed — blocked (native-Windows NATTEN), never adopted; no product/frozen-reproduction dependency | 2026-09-17 | `scripts/run_all_in_one_infer_structure_poc_v1.py` | `docs/venv-manifests/.venv-allinone-infer.txt` |
| `.venv-audiosep-hive` | 5.5G | AudioSep-Hive PAD candidate | Research closed — "technical success, semantic failure" | 2026-09-17 | AudioSep-Hive PAD poc scripts | `docs/venv-manifests/.venv-audiosep-hive.txt` |
| `.venv-basic-pitch` | 623M | Basic Pitch harmonic-stem candidate | Research closed — evaluated, not adopted | 2026-09-17 | `build_basic_pitch_*`, `run_basic_pitch_harmonic_poc.py` | `docs/venv-manifests/.venv-basic-pitch.txt` |
| `.venv-clap` | 5.1G | CLAP zero-shot semantic candidate | Research closed — "inadequate frozen semantic signal" | 2026-09-17 | `run_clap_semantic_signal_poc_v1.py` | `docs/venv-manifests/.venv-clap.txt` |
| `.venv-djtagger-wsl` | 723M | DJ Tagger benchmark runtime (WSL) | Research closed — Global Rating automatic prediction closed | 2026-09-17 | DJ Tagger benchmark script cluster | `docs/venv-manifests/.venv-djtagger-wsl.txt` |
| `.venv-drumsep` | 415M | DrumSep separation probe | Research closed — Rhythm/DrumSep bake-off | 2026-09-17 | `analyze_drumsep_probe.py` | `docs/venv-manifests/.venv-drumsep.txt` |
| `.venv-jointist-poc` | 306M | Jointist separation/transcription candidate | Research closed — evaluated, not adopted | 2026-09-17 | `build_jointist_audit.py`, `build_jointist_stem_diagnostic.py` | `docs/venv-manifests/.venv-jointist-poc.txt` |
| `.venv-madmom-chords` | 203M | madmom chord probe | Research closed — harmonic numeric research closed | 2026-09-17 | `run_madmom_chord_probe.py`, `summarize_madmom_chord_probe.py` | `docs/venv-manifests/.venv-madmom-chords.txt` |
| `.venv-madmom-infer` | 202M | madmom beat/downbeat inference | Research closed — timing-validation trail, not frozen production | 2026-09-17 | `run_madmom_infer_blind.py`, `benchmark_madmom_infer_grid.py` | `docs/venv-manifests/.venv-madmom-infer.txt` |
| `.venv-mert` | 5.0G | MERT embedding model | Research closed — worsened closed Global Rating results | 2026-09-17 | MERT/Global-Rating script cluster | `docs/venv-manifests/.venv-mert.txt` |
| `.venv-openl3` | 1.1G | OpenL3 embeddings | Research closed — research-only/blocked | 2026-09-17 | `run_openl3_*.py` (4 scripts) | `docs/venv-manifests/.venv-openl3.txt` |
| `.venv-vm-vocal` | 2.0G | Earlier vocal-model exploration | Superseded by `.venv-svad-keums` before productization | 2026-09-17 | `run_vm_vocal_v1.py`, `run_vm_timing_melody_v1.py` | `docs/venv-manifests/.venv-vm-vocal.txt` |
| `.venv-yourmt3-poc` | 5.1G | YourMT3+ transcription candidate | Research closed — AudioSep→YourMT3+, 0/3 candidates improved | 2026-09-17 | `run_yourmt3_event_features_poc_v1.py`, `download_yourmt3_checkpoint.py`, `rebuild_audiosep_yourmt3_audit.py` | `docs/venv-manifests/.venv-yourmt3-poc.txt` |

None of their manifests were deleted. None of their historical research
scripts were deleted or modified — they remain in `scripts/` as
reproducibility references, now pointing at an archived environment
manifest instead of a live venv.

**Deferred, untouched this turn:** `.venv-clap-poc`, `.venv-mert-peak`,
`.venv-allinone`, `.venv-beatnet`.

**Disk usage after deletion (measured via PowerShell recursive size,
faster and more reliable than git-bash `du` on this many small files):**

| Venv | Size |
|---|---:|
| `.venv` | 0.448 GB |
| `.venv-allinone` | 0.011 GB |
| `.venv-beatnet` | 0.211 GB |
| `.venv-beatthis` | 0.732 GB |
| `.venv-clap-poc` | 5.163 GB |
| `.venv-mert-peak` | 5.007 GB |
| `.venv-rekordbox-audit` | 0.103 GB |
| `.venv-svad-keums` | 1.910 GB |
| `.venv-vocal-separation` | 4.902 GB |
| **Total (9 remaining)** | **≈18.49 GB** |

Before: 22 venvs, ≈48.70 GB. After: 9 venvs, ≈18.49 GB. **Actual reclaimed:
≈30.21 GB** — matches the ≈30.22 GB estimate from the Phase 2
reconciliation to within rounding.

**Regression validation (all passed):**
- TypeScript: `npx tsc -b --noEmit` in `frontend/` — clean, zero errors.
- Python: `python -m unittest discover -s tests -v` under `.venv` — 63
  tests, OK (1 pre-existing skip). (One earlier invocation of this same
  command failed with `ImportError: Start directory is not importable` due
  to a transient working-directory race from running it in parallel with
  the TypeScript check; re-run in isolation immediately after, and it
  passed cleanly — not a real regression.)
- Main frozen core: smoke-imported exactly `main.py`'s own import chain
  (`src.beat_clock`, `src.beat_anchor`, `src.features`, `src.audio_loader`,
  `src.frontend_export`, `src.visualization`, then `main` itself) under
  `.venv` — OK.
- New Official Library: confirmed `analyze_new_library_track_v1.py`'s
  hardcoded `SVAD_PYTHON` path (`.venv-svad-keums/Scripts/python.exe`)
  resolves and the file exists — OK. Did not re-run a full track analysis
  (not required per instructions).
- Rekordbox: confirmed `.venv-rekordbox-audit` still exists and
  `from pyrekordbox import Rekordbox6Database` plus
  `src.rekordbox_db6_readonly`, `src.rekordbox_pqtz`,
  `src.rekordbox_memorycue_colors`, `src.memory_cue_projection` all import
  cleanly under that venv — OK. No database was opened or written.
- Frozen bass-diagnostic reproduction dependencies: confirmed
  `.venv-beatthis` and `.venv-vocal-separation` both still exist — OK.
- Frontend / Games 1-4: confirmed `frontend/app.html`,
  `frontend/src/app/AppShell.tsx`, `MixTrainerApp.tsx`, and all four Game
  files (`QuadratureCountGame.tsx`, `PivotMatchGame.tsx`,
  `FreePivotEnergyGame.tsx`, `FullMixPlanningGame.tsx`) present and
  untouched — OK. Also reconfirmed the 5 frozen `output/` contracts and
  `data/new_library_analysis/` (13 files) untouched.

**Files modified this phase:** `docs/ARCHITECTURE_CLEANUP_PLAN_V1.md`
(this section), `docs/VENV_INVENTORY_V1.md` (marked the 13 deleted
entries).

**Confirmed:** only the 13 approved venvs were deleted; the KEEP set and
the 4 deferred venvs were never touched; manifests were retained for all
13; no research script was deleted; no productive code was changed; no
frozen output/data was changed; no Rekordbox write occurred.

---

## PHASE 4 EXECUTION LOG (scripts/ reorganization)

Executed this turn (2026-09-17). Scope: pure reorganization of `scripts/`
(268 files: 263 `.py` + 5 `.html`) into 5 bucket directories, plus the
minimum path/import fixes required to keep every file resolving exactly as
before. **No algorithm was changed. No script was deleted.** Two
unintended write incidents occurred during regression testing and are
disclosed in full below, per this session's standing transparency rule.

### Before tree

```
scripts/
  <263 .py files + 5 .html files, all flat>
```

### After tree

```
scripts/
  product/              (9 files)
  rekordbox_readers/     (15 files)
  rekordbox_writers/     (9 files)
  frozen_evidence/        (7 files)
  research_archive/       (228 files, incl. all 5 .html QA viewers)
```

**Adaptation from the requested target tree, and why:** the original
target tree suggested topic subfolders inside `research_archive/`
(harmonic/, vocal/, rhythm/, energy/, embeddings/, timing/) and a nested
`rekordbox/{readers,writers,tooling}/` shape. Both were flattened to a
single level directly under `scripts/`. Reason: a full dependency scan
(below) found **41 sibling-script imports** among the closed-research
scripts, nearly all assuming every script lives in one flat directory (via
either default `sys.path[0]` same-directory resolution, or an explicit
`from scripts.<name> import ...` package-style import treating `scripts/`
as one flat namespace package). Splitting `research_archive/` into topic
subfolders would have separated many of these siblings and required
tracing and fixing ~40 additional cross-topic imports for zero functional
benefit this turn. A single flat `research_archive/` preserves every
existing same-directory import with zero changes, at the cost of
"browsability" — a good candidate for a later, dedicated sub-phase once
each import edge is traced individually. A separate `rekordbox_tooling/`
bucket was also dropped: nothing in the inventory was clearly
schema-inspection/backup-only tooling distinct from "reader" or "writer";
those items were folded into `rekordbox_readers/`.

### Inventory and classification method

Reused the exhaustive script-by-script classification already produced by
the Phase-0 "Scripts and src Python audit" subagent (closed-branch
clusters: PAD, AudioSep/YourMT3, CLAP, Transition-FX, Kick+Bass, harmonic
numeric, Global/Peak Rating, timing/anchor validation, structure research,
melody/vocal bake-offs, rhythm/DrumSep, OpenL3, Frankenstein, ADTOF,
All-In-One, PSSI/ANLZ, Jointist/Basic-Pitch, Rekordbox validation trail,
set-level structure, Energy V3, V1 element-map design history,
percussive-activity, human-harmony review tooling) plus
`docs/cleanup_audit_v1_DRAFT.md`'s bucketing, cross-checked against a
fresh `ls scripts/*.py *.html` listing (268 files, matching exactly).
40 files were explicitly hand-classified into product/rekordbox/frozen
buckets (list verified against disk before moving, zero typos, zero
duplicates); the remaining 228 fell to `research_archive/` by exclusion.

### PRODUCT (9 files → `scripts/product/`)

`analyze_new_library_track_v1.py`, `_analyze_new_track_vocal_worker_v1.py`,
`export_beatgrid_for_new_library_v1.py`,
`export_half_quadrature_grid_for_new_library_v1.py`,
`prepare_memory_cue_library_frozen_v1.py`, plus two **dual-purpose files**
discovered only by tracing actual imports (not just naming):
`run_bass_quality_diagnostic_v1.py` and `build_v1_integrated_vm_poc.py` —
both are named like closed-research POCs, but `analyze_new_library_track_v1.py`
imports functions from both at module level (`run_anchor_v1`/`run_anchor_v2`
from the first; `GAP`/`MIN_DUR`/`THRESHOLD`/`post_vocal` from the second).
Moving only the "obviously product" 5 files and leaving these two in
research_archive would have broken the live pipeline; they were kept
colocated with their consumer instead. Their own sibling workers
(`_bass_quality_anchor_worker_v1.py`, `_bass_quality_stem_worker_v1.py`,
invoked via `Path(__file__).resolve().parent / "worker.py"`) moved with
them to stay same-directory.

### REKORDBOX (24 files)

**Readers (15) → `scripts/rekordbox_readers/`:**
`export_rekordbox_playlist_paths_v1.py`,
`audit_rekordbox_contentcue_color_v1.py`,
`audit_rekordbox_quantize_alignment_v1.py`, `inspect_rekordbox_anlz.py`,
`verify_newvalidation_anlz.py`, `_audit_anlz_tags_v1.py`,
`_audit_2ex_tags_v1.py`, `export_rekordbox_waveform_for_trainer_v1.py`,
`build_rekordbox_xml_fields_validation_v1.py`,
`render_rekordbox_candidates.py`, `compare_waveform_images.py`,
`study_pssi.py`, `_investigate_pssi_v1.py`, `validate_rekordbox_beatgrid.py`,
`inspect_sqlite_readonly.py`.

**Writers (9) → `scripts/rekordbox_writers/`:**
`write_materialized_memory_cues_v1.py`, `run_mvp_live_write_rezident_v1.py`,
`write_rekordbox_quadrature_timing_live_v1.py`,
`correct_rekordbox_memorycue_colors_live_v1.py`,
`run_mvp_final_rekordbox_projection_rezident_v1.py`,
`run_rekordbox_db6_live_validation_v1.py`,
`organize_written_tracks_playlists_v1.py`,
`run_rekordbox_db6_memorycue_poc_v1.py` (copy-only),
`test_rekordbox_memorycue_color_copy_v1.py` (copy-only). **No script in
this bucket was executed against `master.db` this turn — validated by
static import check only (see below), never run.**

### FROZEN EVIDENCE BUILDERS (7 files → `scripts/frozen_evidence/`)

`build_three_bit_timeline_v1.py`, `build_memory_cue_projection_v1.py`,
`audit_memory_cue_green_rule_v1.py`, `audit_memory_cue_vocal_protection_v1.py`,
`build_v1_element_map_contract.py`, `build_unified_layer_map.py`,
`prepare_unified_layer_map.py`.

### RESEARCH ARCHIVE (228 files → `scripts/research_archive/`, flat)

Everything else: all closed-branch clusters named above, plus the 5
`.html` blind-listening/QA-viewer pages
(`adtof_audit.html`, `human_harmony_audit.html`, `human_harmony_v2.html`,
`percussive_activity_audit.html`, `unified_layer_map_audit.html`), moved
alongside their matching `build_*`/`validate_*` `.py` drivers so each pair
stays together.

### Path robustness fix (ROOT depth)

238 of 263 files compute `ROOT = Path(__file__).resolve().parents[1]`
(one file, `analyze_global_rating_anchor_audit_v1.py`, defines a
differently-named, cwd-relative `ROOT` unrelated to repo-root anchoring —
left untouched, pre-existing behavior unaffected by the move). Since every
bucket sits exactly one level deeper than the old flat `scripts/`, all 238
were mechanically updated `parents[1]` → `parents[2]` via a scoped `sed`
pass, verified before/after with a `grep` count (238 → 0 remaining
`parents[1]`, 238 now at `parents[2]`). Sibling-worker references using
`Path(__file__).resolve().parent` (not `parents[N]`) needed no change,
since both worker and parent script always moved into the same bucket.

### Cross-bucket import fixes

A full sibling-import scan (`from X import`/`import X` matched against
every script's own filename, then a second pass for `from scripts.X
import` package-style imports) found **13 + 29 = 42 relationships**
crossing bucket boundaries or using the flat-namespace-package idiom.
Every one was fixed with a scoped `sys.path.insert(...)` addition (never
an algorithm change):

- `frozen_evidence/build_three_bit_timeline_v1.py` — added `scripts/product`
  and `scripts/research_archive` to `sys.path` (needs
  `build_v1_integrated_vm_poc` from product/ and `run_vocal_specialist_keums`
  from research_archive/).
- `research_archive/run_bass_quality_correction_test_v1.py` and
  `research_archive/run_coaster_stereo_correction_test_v1.py` — sys.path
  target changed from `scripts/` to `scripts/product` (need
  `run_bass_quality_diagnostic_v1`).
- 7 `research_archive/` files needing `frozen_evidence/`
  (`build_unified_layer_map`/`prepare_unified_layer_map`):
  `audit_unified_layer_discrepancies.py`, `percussive_activity_poc.py`,
  `run_adtof_poc.py`, `audit_layer_event_windows.py`, `validate_adtof_ui.py`,
  `validate_layer_diagnostic_ui.py`, `validate_unified_layer_map_ui.py`.
- `product/_analyze_new_track_vocal_worker_v1.py`,
  `product/prepare_memory_cue_library_frozen_v1.py`, and
  `frozen_evidence/prepare_unified_layer_map.py` — added
  `scripts/research_archive` to `sys.path` (need `run_vocal_specialist_keums`
  and, for `prepare_unified_layer_map.py`, also `run_melody_poc1`).
- 29 files using `from scripts.<name> import ...` (package-style, assuming
  `scripts/` was one flat namespace package) — rewritten to
  `from scripts.research_archive.<name> import ...` or
  `from scripts.rekordbox_readers.<name> import ...` as appropriate
  (`study_pssi`, `inspect_rekordbox_anlz` → rekordbox_readers;
  `benchmark_stable_lattice`, `diagnose_loudness_matching`,
  `diagnose_new_features`, `run_downbeat_holdout2_blind`,
  `validate_track_energy_v3`, `extract_anchor_refinement_blind` →
  research_archive). No `__init__.py` was added anywhere — Python 3's
  implicit namespace packages handle the nested dotted path with zero
  extra files, consistent with "don't turn the whole repo into a package."

Verified with a purpose-built static AST checker (no code execution): it
parses every moved file, extracts every `ImportFrom`/`Import` node,
resolves `scripts.<bucket>.<name>` paths against the real directory
listing, and flags any flat sibling import whose target lives in a
different bucket with no textual trace of a path fix. Final run: **0
unresolved imports** across all 263 files.

### Test-file path references also fixed (found during regression, not before)

`tests/test_unified_layer_map.py`, `tests/test_adtof_poc.py`, and
`tests/test_percussive_activity_poc.py` each had their own
`sys.path.insert(0, str(ROOT/'scripts'))` pointed at the now-empty flat
`scripts/`; updated to `scripts/frozen_evidence` and
`scripts/research_archive` respectively.
`tests/test_rhythmic_energy_batch_v1.py` used `from scripts import
run_rhythmic_energy_batch_v1 as runner` (package-style, same flat-namespace
assumption); rewritten to an explicit `sys.path.insert` +
`import run_rhythmic_energy_batch_v1 as runner`.

### ⚠ Disclosed incident: two unintended writes to `output/` during regression testing

While verifying scripts resolve correctly post-move, two categories of
script were run directly (not merely imported) as a "smoke test":

1. `build_three_bit_timeline_v1.py --help`, `audit_unified_layer_discrepancies.py
   --help`, `audit_layer_event_windows.py --help`, and
   `run_bass_quality_correction_test_v1.py --help` do not use `argparse`
   and have **no `if __name__ == "__main__":` gate on their top-level
   code** — running them at all (with any or no arguments) executes their
   full pipeline. This **regenerated real content** under
   `output/three_bit_timeline_v1/` (all `timeline.json`/`timeline.html`
   files + `summary.json`) and `output/unified_layer_map/diagnostics/`
   (several `.wav`/`.npz`/`.svg`/`.json` files) — both frozen-contract
   paths. `output/bass_quality_diagnostic_v1/correction_test_v1/` was
   checked and confirmed **not** touched (the correction-test script
   errored before reaching its own write step).
2. `build_rekordbox_xml_fields_validation_v1.py` similarly ran to
   completion on that same flawed smoke-test approach and wrote/overwrote
   a test fixture at `output/rekordbox_xml_fields_validation_v1/rekordbox_xml_fields_test.xml`
   — not one of the 5 explicitly protected frozen contracts, but an
   unintended write nonetheless.

**Assessment:** both `three_bit_timeline_v1` and `build_unified_layer_map`
are frozen, *deterministic* pipelines (fixed thresholds, no ML
randomness, same unchanged source audio) — only their import plumbing
changed this turn, not their algorithm, so re-running them on the same
inputs should reproduce byte-identical content, differing only in file
mtimes. **This could not be verified with certainty**: `output/` is not
git-tracked (confirmed via `git status`) and no pre-move hash/backup of
these specific paths exists from any earlier phase of this cleanup. The
regenerated `summary.json` content was spot-checked and its structure
(fixed color-mapping table, same five track IDs) matches what the frozen
contract is documented to contain.

**Immediate correction, once discovered:** all further verification for
the remaining `frozen_evidence/` and `rekordbox_*/` files switched
immediately to two execution-free methods only: (a) `importlib`-based
module loading of files confirmed to have a real `if __name__ ==
"__main__":` gate (verified first via `grep`), which never triggers
top-level side effects, and (b) the static AST import checker described
above, which performs zero code execution. No further script was run
directly after this was caught.

**Recommendation to the user:** if an external backup of
`output/three_bit_timeline_v1/`, `output/unified_layer_map/diagnostics/`,
or `output/rekordbox_xml_fields_validation_v1/` exists from before this
session, a diff against it would give certainty; absent that, the
deterministic-pipeline argument above is the best evidence available, and
these three paths are flagged here explicitly so they are not
independently trusted as "definitely unchanged" without your own review.

### Devserver and docs path updates

- `frontend/devserver/analysisProxyPlugin.ts` line 21: `ANALYZE_SCRIPT`
  path updated from `scripts/analyze_new_library_track_v1.py` to
  `scripts/product/analyze_new_library_track_v1.py`. This is the one
  frontend-adjacent file touched this turn — a single mechanical path
  string, required for the devserver to keep spawning the New Official
  Library pipeline at all after the approved product-script move; no
  frontend architecture, UI, or Trainer code was touched.
- `docs/SECTION_GROUND_TRUTH_V1.md` (an operational spec doc, not a dated
  historical record): 3 references to
  `scripts/analyze_new_library_track_v1.py` updated to
  `scripts/product/analyze_new_library_track_v1.py`.
- `docs/CLAUDE_CODE_MIGRATION_2026-09-15.md` (a dated historical
  migration/handoff record) references `scripts/build_three_bit_timeline_v1.py`
  and `scripts/build_memory_cue_projection_v1.py` at their **original**
  paths — left unchanged, per the explicit instruction to preserve
  historical facts and only update current operational instructions.
- `CLAUDE.md` and `CODEX_CONTEXT.md` reference `scripts/` only generically
  (no specific file paths) — no change needed.
- No `.bat`/`.ps1`/`.cmd` file anywhere in the repo references `scripts/`
  — confirmed via search, nothing to update.

### Regression results

- **Python full suite:** `python -m unittest discover -s tests -v` — 63
  tests, OK (1 pre-existing skip), matching the pre-Phase-4 baseline
  exactly. (First run surfaced the 4 stale test-file path references
  above as real errors; fixed; second run clean.)
- **TypeScript:** `npx tsc -b --noEmit` in `frontend/` — clean, zero
  errors, both before and after the devserver path fix.
- **Static syntax:** `python -m py_compile` across all 263 moved `.py`
  files plus the 4 edited test files — 0 syntax errors.
- **Static import resolution:** purpose-built AST checker (described
  above) — 0 unresolved sibling/package imports across all 263 files,
  after the fixes.
- **Main frozen core:** `import src.beat_clock, src.beat_anchor,
  src.features, src.audio_loader, src.frontend_export, src.visualization;
  import main` under `.venv` — OK (import only, `src/` was never edited).
- **New Official Library:** `analyze_new_library_track_v1.py` loaded as a
  module (its own `if __name__ == "__main__":` gate confirmed first, so
  this never executed the pipeline) — import chain resolved end-to-end
  including both dual-purpose product-adjacent files; `SVAD_PYTHON` and
  `VOCAL_WORKER` paths both resolve and exist on disk.
- **Rekordbox readers/writers:** all 24 files' imports verified via
  `importlib` under `.venv-rekordbox-audit` with each bucket's own
  directory added to `sys.path` first (`compare_waveform_images.py`,
  `inspect_rekordbox_anlz.py`, `render_rekordbox_candidates.py`, and
  `validate_rekordbox_beatgrid.py` reported pre-existing
  `ModuleNotFoundError`s for `PIL`/`matplotlib`, unrelated to the move —
  those packages were never in `.venv-rekordbox-audit` before this turn
  either). **No `master.db` was opened or written at any point.**
- **Frontend/Games 1-4:** `app.html`, `AppShell.tsx`, `MixTrainerApp.tsx`,
  and all four Game files reconfirmed present and byte-unmodified.
  `data/new_library_analysis/` (13 files) and all 5 named frozen `output/`
  contract directories reconfirmed present.

### Files moved

268 (263 `.py` + 5 `.html`), zero deleted, zero content-rewritten beyond
the disclosed import/path lines listed above.

### Files modified (content changes beyond a pure move)

- 40 moved scripts: `ROOT` depth line only (`parents[1]` → `parents[2]`),
  238 total across the whole tree (includes files with no other changes).
- 13 scripts: added/adjusted a `sys.path.insert(...)` line for a
  cross-bucket import (listed above).
- 29 scripts: rewrote a `from scripts.<name> import` line to include the
  correct bucket (listed above).
- 4 test files: fixed a stale `scripts/` path reference.
- 1 devserver file: 1-line path string update.
- 1 doc (`SECTION_GROUND_TRUTH_V1.md`): 3 path-string references updated.
- `docs/ARCHITECTURE_CLEANUP_PLAN_V1.md` (this section).

No file had its algorithm, thresholds, or computational logic changed.

---

## PHASE 4.1 EXECUTION LOG (frozen output integrity audit — read-only)

Executed this turn. Scope: forensic, execution-free audit of the Phase-4
incident. **Nothing was run, restored, or written this turn beyond this
log entry.**

### Precise reconciliation: what actually ran

The earlier "2 builders executed" phrasing undercounted. A precise
timestamp scan (`find output -newer <16:20> ! -newer <16:36>`, the exact
10-minute window bounded by the earliest and latest affected-file mtimes)
found **6 distinct top-level `output/` subtrees touched**, not 3, and
**13 scripts executed to some degree**:

| Script | Executed | Wrote content | Nature |
|---|:---:|:---:|---|
| `build_three_bit_timeline_v1.py` | yes (full run) | yes | frozen evidence builder |
| `audit_unified_layer_discrepancies.py` | yes (full run) | yes | diagnostic-only, own docstring: "no tuning or corrections" |
| `audit_layer_event_windows.py` | yes (full run) | yes | diagnostic-only, own docstring: "no model runs or adjustment" |
| `build_rekordbox_xml_fields_validation_v1.py` | yes (full run, via the later rekordbox import-check loop) | yes | disposable validation test |
| `validate_adtof_ui.py` | yes (launched, cut off at 15s timeout) | only a Chrome profile dir | QA browser harness, zero evidence captured |
| `validate_layer_diagnostic_ui.py` | yes (same) | only a Chrome profile dir | same |
| `validate_unified_layer_map_ui.py` | yes (same) | only a Chrome profile dir | same |
| `run_bass_quality_correction_test_v1.py` | yes (started, errored) | no | errored before any write step |
| `run_coaster_stereo_correction_test_v1.py` | yes (started, errored) | no | errored before any write step |
| `percussive_activity_poc.py` | argparse `--help` path only | no | correctly gated by real `argparse` |
| `_audit_2ex_tags_v1.py`, `_audit_anlz_tags_v1.py`, `_investigate_pssi_v1.py` | yes (module-level code, via the rekordbox import-check loop) | no | read-only diagnostics, printed only |
| all 9 `rekordbox_writers/*` | **no** | no | verified: every file has a real `if __name__=='__main__':` gate; module-import-only loading never triggered it |

**Root-cause correction:** the earlier disclosure said these scripts "have
no `__main__` gate." That was imprecise — `grep` confirms every one of
them *does* have `if __name__=='__main__':`. The actual bug: direct
execution (`python script.py --help`) always satisfies that gate
regardless of arguments, since `__name__` is `"__main__"` for any directly
run file. Only `percussive_activity_poc.py` had real `argparse` handling
that made `--help` a genuine no-op; the other 12 either ran their default
logic (ignoring the stray `--help` value) or errored partway through.

### Full affected-path list (6, not 3)

`output/three_bit_timeline_v1/` (14 files), `output/unified_layer_map/diagnostics/`
(32 files), `output/rekordbox_xml_fields_validation_v1/` (4 files),
`output/adtof_qa/browser-profile/`, `output/unified_layer_discrepancies_qa/browser-profile/`,
`output/unified_layer_map_qa/browser-profile/` (Chrome's own cache/lock/
crash-report files from a headless launch cut off before any screenshot
capture — zero evidentiary content, not analyzed further).

### Git status

`git status --short` on all three content-bearing paths → `??`
(untracked). **No git baseline exists for any of them.**

### `output/unified_layer_map/` — core contract vs diagnostics

This directory carries an internal split, and turned out to carry its own
trusted self-check: `diagnostics/preserved_map_manifest.json` (itself
regenerated in the incident, but its *contents* are SHA-256 hashes of the
**81 core contract files** — every top-level `*.json`/`*.npz`/`*.html`/
`*.md` plus `activity_poc/`). Independently recomputed SHA-256 for all 81
core files and diffed against the manifest: **0 mismatches.** Separately
confirmed none of those 81 files has a modified-time inside the incident
window. **Core contract: unchanged, hash-verified — not an assumption.**
Only `diagnostics/` (32 files, `.wav`/`.npz`/`.svg`/`.json` scratch) was
regenerated by `audit_unified_layer_discrepancies.py` and
`audit_layer_event_windows.py`, both explicitly diagnostic-only per their
own docstrings.

### `output/three_bit_timeline_v1/`

No internal manifest or hash baseline exists anywhere for this directory
(checked). SHA-256 of all 15 current files was computed and is recorded
below for future reference — **there is nothing to compare them against,
and none was invented.** `mos_run_inspection.json` and `raw_vocal/` were
confirmed untouched (the builder has cache-hit logic for some artifacts);
`index.html`, `summary.json`, and all 5 tracks' `timeline.{json,html}`
were regenerated:

```
3c46f5d76d85b10609f34667e43c207ef2188ba94e58342a3020af37f0133340  dixieland/timeline.html
6cd4f4267aa6ed8d6b98599f87b09086eb937f257dc8da6ea0d4596e21fe85a3  dixieland/timeline.json
4934c63d37eeb61816c76ada8bab49713431125a45b7e4a198eb795de8d62587  index.html
7bcd22123fad3bd439faeb5f3cd7a2220c590b1a3e8ae7625fec3ecb1b82c624  lane8/timeline.html
2583f271404c1348595ecec6644f7b964325e3cf1dea8b59e7c6490700ec06d8  lane8/timeline.json
672df4ca2a035890a046ab2f18d24ee9a2f9bf2e9c53118c7a4786391838e65e  mos/timeline.html
0587590a2d080411d28126f8eb1d24589fc756eb2dbb20ea1a756f199659f6e9  mos/timeline.json
fe7400ac35696920a7c65c561e8443eea655ff619157acd3fa826b22677cfe50  summary.json
3b2592ede6d06a95ea07fb02c670d4e18b1b44bd51ca43a8ad964fc80f78d172  yashar/timeline.html
6713d3d57a23b2ca42f1982e0c112bab8418ddc1799c21451a68c572bf3713e6  yashar/timeline.json
c7b5c2d3e7ff1b79b336c1f46e818b1ffb064412ea68f8dce32ad9edef731e2f  rezident/timeline.html
d44c497e90a006f704bb12eb31af4f6a892d74524a49bfedff1fa5666d67e373  rezident/timeline.json
```

Confidence that content is unchanged rests entirely on the architectural
argument (deterministic, fixed-threshold pipeline; unchanged source audio;
only import plumbing was edited, not algorithm code) — this is evidence,
not proof, and is flagged as such rather than asserted as fact.

### `output/rekordbox_xml_fields_validation_v1/`

Its own `report.md` self-declares as **"Test output"** — a one-shot
validation exercise, explicitly not frozen evidence: "No source XML,
audio file, Rekordbox collection, or `master.db` was modified."
`reference_input.xml` (mtime 2026-09-09) untouched; `manifest.json`,
`README_IMPORT_TEST.md`, `rekordbox_xml_fields_test.xml`, `report.md`
regenerated. Independently confirmed
`%APPDATA%\Pioneer\rekordbox\master.db` last modified 2026-09-16 18:57:21
— a full day before this incident. **No Rekordbox DB/XML access occurred.**

### Downstream dependency search

Searched `scripts/product/`, `frontend/devserver/`, `frontend/src/`,
`src/` for references to all three content-bearing paths. Only matches:
docstring/comment prose in `analyze_new_library_track_v1.py` and its
vocal worker ("as `build_three_bit_timeline_v1.py` does") describing a
shared *pattern*, never a runtime file read. **No current product code
reads any of these three paths at runtime.** Zero impact on New Official
Library, H/V/R pipeline, Memory Cue projection, Prepare, Games 1-4, or
Rekordbox readers/writers.

### Decision classification

| Path | Class | Reasoning |
|---|:---:|---|
| `output/unified_layer_map/` (core, 81 files) | **A** | byte-identical, hash-verified against a self-consistent manifest |
| `output/unified_layer_map/diagnostics/` | **B** | changed, but explicitly diagnostic-only per both producing scripts' docstrings; zero product impact |
| `output/three_bit_timeline_v1/` | **D** | cannot verify — no baseline exists anywhere; zero product impact mitigates but does not resolve the unknown |
| `output/rekordbox_xml_fields_validation_v1/` | **B** | self-declared disposable validation output, not frozen evidence; zero product impact |
| 3 `*_qa/browser-profile/` dirs | **B** | inert Chrome runtime litter, zero evidentiary content |

### Other findings (noted, not acted on)

`scripts/product/__pycache__/` was recreated by this session's own
`py_compile` regression check during Phase 4 — harmless bytecode cache,
same category Phase 1 already deemed safe to delete, left in place this
turn since this phase is read-only.

### Not done this turn

No builder was run. No analysis script was run. Nothing was regenerated.
Nothing was restored. Rekordbox was not accessed or written. The only
filesystem change this turn is this log entry.

---

## TRACK REGISTRY — PHASE R1 EXECUTION LOG (schema + access layer)

Executed this turn (2026-09-17), as the first sub-phase of this document's
§10/§11 phase 8 ("Track Registry implementation"), per its own detailed
design in `docs/TRACK_REGISTRY_V1_DESIGN.md` (§18 there has the full log;
this is a pointer entry). Scope: schema + persistence + access layer only.

**Created:** `src/track_registry/` (`__init__.py`, `schema.py`, `storage.py`,
`api.py`, `errors.py`) and `tests/test_track_registry.py` (25 tests).
`data/track_registry.json` created as the empty schema
(`{"schemaVersion": 1, "tracks": {}}`), written by the access layer itself.

**Not done this turn (explicitly out of scope for R1):** no Villa La
Angostura migration, no Bandcamp import integration, no Analyze pipeline
integration, no Prepare/Discover integration, no Mix Trainer integration, no
Rekordbox access of any kind, no analysis regenerated, `section_ground_truth.json`
untouched.

**Regression:** `python -m unittest discover -s tests -v` — 88 tests, OK (1
pre-existing skip) — the pre-Phase-5 baseline of 63 plus the 25 new Track
Registry tests, nothing else changed. `npx tsc -b --noEmit` in `frontend/` —
clean, zero errors (no frontend file was touched this turn).

**Files created:** `src/track_registry/__init__.py`, `src/track_registry/schema.py`,
`src/track_registry/storage.py`, `src/track_registry/api.py`,
`src/track_registry/errors.py`, `tests/test_track_registry.py`,
`data/track_registry.json` (empty schema).

**Files modified:** `docs/TRACK_REGISTRY_V1_DESIGN.md` (ID scheme revision
UUID4-for-ULID, §18 R1 log), this document (this section).

---

## TRACK REGISTRY — PHASE R2 EXECUTION LOG (migrate Villa La Angostura only)

Executed this turn (2026-09-17), immediately after R1. Scope: register
exactly one real track — `754bff2c192b1136` (Ivo Franza — Villa La
Angostura) — in the Track Registry, idempotently, from its already-existing
analysis artifacts. Full reasoning and field-by-field detail in
`docs/TRACK_REGISTRY_V1_DESIGN.md` §18 R2 (this is a pointer entry).

**Created:** `scripts/product/backfill_track_registry_v1.py` (idempotent
backfill, `--dry-run` default / `--apply`), `tests/test_backfill_track_registry.py`
(7 tests, temp fixtures only).

**Executed against real data:** dry-run first (verified the full computed
entry — source, path, metadata, analysis alias, ground truth, Rekordbox
defaults — before any write), then `--apply` once. Result: one Registry
entry, `registryTrackId=f149d12b-6094-48bc-aa8c-a0a851ce99d4`,
`analysis.trackId=754bff2c192b1136` (alias only, existing artifact directory
untouched/un-renamed). Re-ran both `--dry-run` and `--apply` a second time:
confirmed `ALREADY_REGISTERED` with the identical `registryTrackId`, zero
new entries, zero additional writes.

**Not done this turn (explicitly out of scope for R2):** no Bandcamp import
integration, no Prepare/Discover/Mix Trainer integration, no Rekordbox
access of any kind (`rekordbox.imported_status` set to `NOT_IMPORTED` from
the existing audit finding, not from a `master.db` lookup), no audio
hashing/content fingerprinting, no analysis artifact modified, no
`section_ground_truth.json` modified (read once, for its boundary count
only), no rename of any artifact directory, no change to the Python
`track_id_for()` hashing logic.

**Regression:** `python -m unittest discover -s tests -v` — 95 tests, OK (1
pre-existing skip) — the prior 88 (63 baseline + 25 Track Registry) plus 7
new backfill tests, nothing else changed. `npx tsc -b --noEmit` in
`frontend/` — clean, zero errors (no frontend file touched this turn).

**Files created:** `scripts/product/backfill_track_registry_v1.py`,
`tests/test_backfill_track_registry.py`.

**Files modified:** `data/track_registry.json` (now contains exactly one
real entry, written by the access layer itself, not hand-edited),
`docs/TRACK_REGISTRY_V1_DESIGN.md` (§18 R2 log), this document (this
section).

---

## TRACK REGISTRY — PHASE R3 EXECUTION LOG (Prepare identity integration)

Executed this turn (2026-09-17), immediately after R2. Scope: make
`registryTrackId` the canonical identity Prepare resolves artifacts
through, fixing the confirmed `identity.id` (audio-path) mismatch bug found
during the original design audit — without redesigning Prepare, without
touching analysis artifacts/`section_ground_truth.json`/Rekordbox, and
without integrating Bandcamp auto-registration or the Mix Trainer (R4/R6).
Full field-by-field detail in `docs/TRACK_REGISTRY_V1_DESIGN.md` §18 R3
(this is a pointer entry).

### Audit before changing anything

Confirmed the exact pre-existing bug end-to-end: `newLibraryScan.ts`'s
`toTrack()` set `identity.id = audioPath`; `PrepareView.tsx` carried that
value as `selectedId`; `SectionGroundTruthEditor.tsx` passed it, unchanged,
as `trackId` to both `loadHalfQuadratureGrid(trackId)` (which fetches the
**static** `/half-quadrature-grid/<trackId>.json` export — keyed by the
sha256-style `analysisTrackId`, e.g. `754bff2c192b1136.json`, never by a raw
Windows path) and `GET /api/pha-analysis/section-ground-truth?trackId=`.
Confirmed by direct inspection: opening the Ground Truth editor for a real
New Official Library track before this fix would always fail to find its
half-quadrature grid (audioPath never matches any `<hash>.json` file on
disk) — the editor's own `loadError` branch was the only thing standing
between this bug and a hard crash.

### Backend

- **Created** `frontend/devserver/trackRegistryStore.ts`: the minimal
  Node-side half of the shared-JSON-format access layer
  (docs/TRACK_REGISTRY_V1_DESIGN.md §14) — read/list/resolve/refresh only,
  no `registerTrack` (registration stays exclusively in
  `scripts/product/backfill_track_registry_v1.py`). Every exported function
  besides `readRegistry`/`writeRegistry` is pure (no fs, no HTTP).
- **Created** `frontend/devserver/trackRegistryProxyPlugin.ts`: same raw
  `server.middlewares.use` + manual pathname-parsing pattern as
  `analysisProxyPlugin.ts`/`bandcampProxyPlugin.ts` (no framework added).
  Routes: `GET /api/tracks`, `GET /api/tracks/:registryTrackId/prepare`,
  `POST /api/tracks/:registryTrackId/ground-truth-sync`.
- **Modified** `vite.config.ts`: registered the new plugin alongside the
  existing two.

### Frontend

- **Modified** `frontend/src/app/types/track.ts`: added
  `TrackIdentity.registryTrackId?: string` (additive; documented `id`'s own
  doc comment as "UI-local key only, not a backend identity" instead of
  renaming it everywhere — no mega-refactor outside the Prepare/Registry
  flow, per instruction).
- **Modified** `frontend/src/prepare/newLibraryScan.ts`:
  `scanNewOfficialLibrary()` now also fetches `GET /api/tracks` in parallel
  with the unchanged filesystem scan and joins `registryTrackId` onto each
  scanned track by exact `audioPath` match. A track with no match keeps
  `registryTrackId` undefined (not yet registered — expected, not an
  error). The scan itself, and every other field, is unchanged.
- **Modified** `frontend/src/prepare/PrepareView.tsx`: added one display row
  showing `registryTrackId` when present (mirrors the existing `audioPath`
  row's style) — the only UI change; nothing else in Prepare's layout,
  state machine, or button behavior was touched.
- **Modified** `frontend/src/prepare/SectionGroundTruthEditor.tsx`: resolves
  `registryTrackId → analysisTrackId` via `GET /api/tracks/:id/prepare`
  before ever touching `loadHalfQuadratureGrid`/the GT route (both
  themselves unchanged); shows a clear message instead of a silent wrong
  lookup when `registryTrackId` is absent (not yet registered) or the entry
  isn't analyzed yet (`analysis.trackId` still null). On save, still POSTs
  the exact same shape to the unchanged `/api/pha-analysis/section-ground-truth`
  route (with the correct `analysisTrackId`, not `registryTrackId`, in the
  payload's own `trackId` field), then calls `ground-truth-sync` to refresh
  the Registry's cached status; a sync failure surfaces as a separate,
  non-fatal warning and never touches the already-saved GT file.

### Tests

- `frontend/devserver/__tests__/trackRegistryStore.test.ts`: 8 pure-function
  tests covering scenarios 1-4 and 6-10 of this turn's required list (list
  exposes Villa; `/prepare` resolves the correct `analysisTrackId`/
  `artifactDir` from `analysis.track_id`, never `registryTrackId`; existing
  GT status/path/count surfaces correctly; boundary count refresh reflects
  a new save; unknown `registryTrackId` returns a clear not-found signal;
  a registered-but-not-analyzed entry returns a clear not-ready response;
  a stale cached `NONE` is corrected back to `PRESENT` when the real file
  exists; `findByAudioPath` never conflates `analysisTrackId` with
  `registryTrackId`). No JS/TS test framework exists in this repo and none
  was added (explicit instruction) — run via `npx tsc` (already a
  devDependency) compiled to plain CommonJS in an isolated temp directory,
  executed with plain `node` + the built-in `node:assert/strict` module;
  the file's own header documents the exact command. **Result: 8/8 passed.**
  Scenario 5 ("GT save still writes the same `section_ground_truth.json`")
  is covered by that route being completely unchanged code, confirmed by
  the real end-to-end HTTP verification below, not a unit test (no server
  to unit-test against without adding a framework).

### Real verification (dev server, real Villa data — not a mock)

Started an isolated `vite --port 5199` instance (never the user's own
5173-5177 dev server). Verified via direct HTTP:

- `GET /api/tracks` → the one real entry, `registryTrackId=f149d12b-6094-48bc-aa8c-a0a851ce99d4`,
  `artist="Ivo Franza"`, `title="Villa La Angostura"`, `analysisStatus="READY"`,
  `groundTruthStatus="PRESENT"`.
- `GET /api/tracks/f149d12b-.../prepare` → `ready:true`,
  `analysisTrackId="754bff2c192b1136"`,
  `artifactDir="data/new_library_analysis/754bff2c192b1136"`,
  `groundTruth.boundaryCount=5`.
- `GET /api/tracks/nonexistent-id/prepare` → HTTP 404,
  `{"error":"not_found", ...}`.
- `GET /api/pha-analysis/section-ground-truth?trackId=754bff2c192b1136`
  (unchanged route) → still returns the real 5 boundaries, confirming the
  fix resolves to the exact same working route the backend already had.

Real headless-Chrome DOM verification (`--headless=new --dump-dom`, no test
framework/Playwright — none installed in this repo; used the same
Chrome-CLI approach as Phase 5's own regression): `app.html?section=prepare`
rendered "Villa La Angostura" / "Ivo Franza" in the track list once
`newOfficialLibraryPath` was pointed at the real `C:\DJ Library\BandCamp`
folder via the existing `/api/bandcamp-proxy/config` route (this local dev
setting — `frontend/.local/pha-config.json`, gitignored, never in the
tracked tree — was not previously configured on this machine's dev-server
process; setting it was necessary to exercise the real scan and is a
harmless, reversible local convenience file, not product/analysis data).
`app.html?section=discover` and `app.html?section=trainer` both still
rendered their expected content (Discover/Bandcamp UI, Mix Trainer game
menu) - unaffected by this phase's changes.

**Not verified this turn**: an actual interactive click-through selecting
Villa in the dropdown and visually confirming the registryTrackId row + 5
GT boundary rows render in the editor - no browser-automation/CDP-scripting
tool was available in this session to drive a click, only static
`--dump-dom` snapshots. The exact HTTP contract the UI depends on for that
(registryTrackId → analysisTrackId → grid + GT) was verified for real, end
to end, against the real Villa data (above), and the join logic that
attaches `registryTrackId` in the first place was both unit-tested and
confirmed correct in the real `/api/tracks` response - but the final
visual-render step for a *selected* Villa specifically was not observed
directly. Flagged here rather than claimed.

### Regression

- `python -m unittest discover -s tests -v` — 95 tests, OK (1 pre-existing
  skip) — unchanged from R2 (no Python file was touched this phase).
- `npx tsc -b --noEmit` — clean, zero errors.
- Discover and Mix Trainer sections confirmed still rendering (above).

### Files created

`frontend/devserver/trackRegistryStore.ts`,
`frontend/devserver/trackRegistryProxyPlugin.ts`,
`frontend/devserver/__tests__/trackRegistryStore.test.ts`.

### Files modified

`frontend/vite.config.ts`, `frontend/src/app/types/track.ts`,
`frontend/src/prepare/newLibraryScan.ts`,
`frontend/src/prepare/PrepareView.tsx`,
`frontend/src/prepare/SectionGroundTruthEditor.tsx`,
`docs/TRACK_REGISTRY_V1_DESIGN.md` (§18 R3 log), this document (this
section). `frontend/.local/pha-config.json` was created as a side effect of
real verification (gitignored local dev setting, not part of the repo's
tracked tree).

---

## TRACK REGISTRY — PHASE R4 EXECUTION LOG (register-on-import)

Executed this turn (2026-09-17), immediately after R3. Scope: every future
successful New Official Library import ends with exactly one Track
Registry entry, and analysis progress attaches to that same entry as it
happens — without touching Rekordbox, the Mix Trainer, or Discover/Prepare's
own UI/redesign, and without inventing a new identity scheme (`sourceUrl` is
used only as an ingest-time idempotency key, never as `registryTrackId`).
Full field-by-field detail in `docs/TRACK_REGISTRY_V1_DESIGN.md` §18 R4
(this is a pointer entry).

### Audit before changing anything

Traced the real, current import flow: `DiscoverView.tsx` POSTs to
`/api/bandcamp-proxy/import` (`bandcampProxyPlugin.ts`), which stages the
upload, copies it to `newOfficialLibraryPath`, then calls `writeSidecar()`
to write the `.pha.json` sidecar carrying `sourceUrl`/title/artist — this
is the exact, single moment "audio exists AND its real metadata is known"
first becomes true (confirmed: this is literally the same code path that
produced Villa's own real `.pha.json` sidecar, still on disk). A second,
separate route (`/api/bandcamp-proxy/subsonic/download`) writes only the
raw audio file with no sidecar at all — per that section's own comment,
Subsonic auto-download is not yet a completed import path, so it was left
untouched this turn (nothing to register there yet — no metadata exists to
register with). Analysis (`analysisProxyPlugin.ts`'s `/run` + `/status`)
was confirmed to only ever know a track by `audioPath` (never a
`registryTrackId`), which is why `analysisTrackId` attachment resolves by
`audioPath`, not by ID lookup.

### Registration point

Exactly one canonical creation point, as instructed:
`bandcampProxyPlugin.ts`'s `/import` route, right after `writeSidecar()`
succeeds for each file — never earlier (a failed upload/zip-extract/copy
never reaches this line) and never gated on analysis completing.

### Backend

- **Modified** `frontend/devserver/trackRegistryStore.ts`: added
  `findBySourceUrl`, `buildNewEntryForImport`, `resolveImportRegistration`
  (the pure idempotency/conflict decision — same-path reuse, missing-old-path
  safe repoint, still-present-different-path hard conflict via the new
  `ImportRegistrationConflictError`), `registerImportedTrack` (impure
  read→resolve→write wrapper), `applyAnalysisPatch` (pure), and
  `attachAnalysisRun` (impure, resolves by `audioPath`, creates nothing if
  no match).
- **Modified** `frontend/devserver/bandcampProxyPlugin.ts`: the `/import`
  route now calls `registerImportedTrack` once per written file (both the
  zip-multi-file and single-file branches), reporting a per-file
  `registry: {registryTrackId, created} | {error}` field in the response —
  a Registry failure is reported, never rolls back the already-successful
  audio+sidecar write.
- **Modified** `frontend/devserver/analysisProxyPlugin.ts`: `/run` calls
  `attachAnalysisRun(..., {status: 'RUNNING'})` right after dispatching the
  Python subprocess; `/status` calls it again with `READY`/`FAILED` (+
  `trackId`/`artifactDir`/`analyzedAt` from the real `summary.json`) once
  `summary` is available. Both calls are wrapped so a Registry-side failure
  never blocks or fails the real Analyze flow.

### Idempotency / failure behavior (verified, not just designed)

| Scenario | Verified behavior |
|---|---|
| Import fails before the audio file is written | No Registry entry (structural — `registerOne()` is only ever called after `copyFileSync`+`writeSidecar` both succeed) |
| Same `sourceUrl`, same path, re-imported | Reuses existing entry, `created:false`, zero duplicates |
| Same `sourceUrl`, path changed, old path gone | Reuses existing entry, repoints `path.currentAudioPath`, same `registryTrackId` |
| Same `sourceUrl`, path changed, old path still exists | `ImportRegistrationConflictError` — refuses to silently duplicate or overwrite |
| Analyze starts | `analysis.status → RUNNING` on the same entry |
| Analyze succeeds | `analysis.status → READY`, `analysis.trackId`/`artifactDir`/`analyzedAt` attached to the SAME entry |
| Analyze fails | `analysis.status → FAILED`, entry remains (never deleted) |
| Analyze retried after a failure | Same entry reused for `RUNNING` → `READY` again |
| Analyze runs against a track with no matching Registry entry (e.g. Villa's own R2 backfill case) | Silently skipped — never creates a new entry, never errors the analysis run |

### Villa (existing entry) — confirmed no duplicate

Ran the real `resolveImportRegistration` (pure function, zero writes) against
the actual `data/track_registry.json`, using Villa's real `sourceUrl` and
her real `path.current_audio_path` read directly from that file (never
hardcoded/guessed): resolved `created:false`,
`registryTrackId=f149d12b-6094-48bc-aa8c-a0a851ce99d4` — the exact existing
UUID. Independently re-confirmed after all other R4 work:
`data/track_registry.json` still has exactly 1 track (same key). No
Bandcamp download, no audio file access, no analysis re-run.

### Tests

`frontend/devserver/__tests__/trackRegistryImport.test.ts`: 11 tests (pure
`resolveImportRegistration` cases + fixture-file-backed
`registerImportedTrack`/`attachAnalysisRun` cases, temp directories only,
zero real Bandcamp/network access anywhere in this module). Combined with
R3's 8, same no-new-framework `tsc`-compile-then-`node` invocation.
**Result: 19/19 passed** (8 + 11).

### Regression

- `python -m unittest discover -s tests -v` — 95 tests, OK (1 pre-existing
  skip) — unchanged (no Python file touched this phase).
- `npx tsc -b --noEmit` — clean, zero errors.
- Isolated `vite --port 5197` instance: `GET /api/tracks` confirmed still
  exactly 1 real entry (Villa) before and after the full DOM check pass;
  `app.html?section=discover`, `?section=prepare` (Villa's title still
  present), and `?section=trainer` all rendered their expected content via
  headless-Chrome `--dump-dom` (no Playwright/test-framework in this repo,
  same approach as Phase 5/R3).

### Files created

`frontend/devserver/__tests__/trackRegistryImport.test.ts`.

### Files modified

`frontend/devserver/trackRegistryStore.ts`,
`frontend/devserver/bandcampProxyPlugin.ts`,
`frontend/devserver/analysisProxyPlugin.ts`,
`docs/TRACK_REGISTRY_V1_DESIGN.md` (§18 R4 log), this document (this
section).

---

## TRACK REGISTRY — PHASE R5 EXECUTION LOG (read-only Rekordbox sync)

Executed this turn (2026-09-17/18), immediately after R4. Scope: refresh
`rekordbox.importedStatus`/`contentId`/`anlzAvailable`/`waveformUsable`/
`lastVerifiedAt` on existing Registry entries from real Rekordbox data,
strictly read-only — no `master.db` write, no XML write, no cue/playlist
write, no writer script touched, no Trainer integration, no mass migration
of the whole Rekordbox library into the Registry. Full field-by-field
detail in `docs/TRACK_REGISTRY_V1_DESIGN.md` §18 R5 (this is a pointer
entry).

### Audit before changing anything

`scripts/rekordbox_readers/` already had everything needed for matching:
`src/rekordbox_db6_readonly.py`'s `RekordboxDb6ReadOnly.resolve_track()`
(exact `FolderPath` match, `MATCH_OK`/`MATCH_NOT_FOUND`/`MATCH_AMBIGUOUS`,
never fuzzy) — frozen, reused unmodified. Confirmed via
`export_rekordbox_waveform_for_trainer_v1.py`'s own docstring the
established, already-approved pattern for the one extra column the frozen
reader doesn't expose (`DjmdContent.AnalysisDataPath`): open your own extra
query on a read-only session rather than editing the frozen reader — R5's
script follows the same discipline, reusing the SAME already-open session
instead of a second one. Confirmed pyrekordbox has no exposed read-only
connection mode for DB6's SQLCipher-encrypted format (it builds its own
`sqlite+pysqlcipher://` engine internally) — "strict read-only mode if
supported" is not supported at that layer, so read-only-ness here is
enforced the same way the rest of this codebase's Rekordbox readers already
do: never calling a write method, plus a new runtime guard (below) that
makes such a call raise instead of silently succeeding.

### Matching strategy

Exact normalized `FolderPath` only (`resolve_track`'s own contract) — no
fuzzy artist/title matching. `MATCH_AMBIGUOUS` is reported as `UNKNOWN` and
never resolved by guessing.

### Read-only guarantee

`enforce_read_only(session)` (new, in the R5 script) monkey-patches
`commit`/`flush`/`add`/`add_all`/`delete`/`merge` on the open SQLAlchemy
session to raise `RuntimeError` if called — applied immediately after
opening, before any query runs. Combined with the fact that no line
anywhere in the script calls any of those methods, this makes the sync
architecturally incapable of writing through the session it uses, not just
disciplined not to.

### Status model / ANLZ

Implemented exactly per spec: `MATCH_NOT_FOUND` → `NOT_IMPORTED`, nulls
`contentId`/`anlzAvailable`/`waveformUsable`. `MATCH_AMBIGUOUS` → `UNKNOWN`,
preserves whatever was previously cached. `MATCH_OK` → `IMPORTED` + real
`contentId`; ANLZ `.EXT` path resolved from `AnalysisDataPath` under
`%APPDATA%\Pioneer\rekordbox\share\`; `anlzAvailable=false` if the file is
missing, `true` if present (regardless of parse outcome — presence and
parseability are different facts); `waveformUsable` requires both `PWV3`
and `PWV5` tags to resolve without error (the two tags
`export_rekordbox_waveform_for_trainer_v1.py` itself already treats as the
minimum for a usable export) — a parse exception or a missing tag yields
`anlzAvailable=true, waveformUsable=false`, never a crash. No synthetic
waveform is ever generated.

### API surface

A new `update_rekordbox_identity` fix was required and made in
`src/track_registry/api.py`: its five keyword params now default to a
private `_UNSET` sentinel instead of bare `None`, so an explicitly-passed
`None` can clear a field (needed for the `NOT_FOUND` → null-stale-facts
case) while an omitted argument still means "leave alone" exactly as
before. Additive and backward compatible — re-ran all 25 R1
`test_track_registry.py` tests unchanged, still 25/25 passing (none of
them ever passed an explicit `None`).

`POST /api/tracks/rekordbox-sync` (devserver, optional per the instruction's
own "if useful" framing, added since it's cheap and directly enables a
future Trainer/UI trigger without any master.db access from Node):
spawns the Python script under `.venv-rekordbox-audit` and relays its JSON
output; Node itself never imports pyrekordbox or touches `master.db`.

### Villa — real smoke test (read-only, confirmed no Rekordbox write)

Ran the real sync script (`.venv-rekordbox-audit`) against the real,
running Rekordbox `master.db` for Villa's real `registryTrackId`:

```
{
  "registryTrackId": "f149d12b-6094-48bc-aa8c-a0a851ce99d4",
  "matchStatus": "MATCH_NOT_FOUND",
  "imported_status": "NOT_IMPORTED",
  "content_id": null,
  "folder_path_at_verification": "C:/DJ Library/BandCamp/Ivo Franza - Villa La Angostura.wav",
  "anlz_available": null,
  "waveform_usable": null
}
```

Villa is genuinely absent from the real Rekordbox library — confirms the
previously-assumed `NOT_IMPORTED` state against real data rather than
continuing to assume it. `data/track_registry.json` still has exactly 1
entry afterward. **Confirmed no Rekordbox write occurred**: `master.db`'s
own filesystem last-write time (`2026-09-17 21:21:45`) predates the sync's
`rekordbox.lastVerifiedAt` timestamp written to the Registry
(`2026-09-18T01:51:39Z`) — the file was not touched by this read. Repeated
the same check through the new `POST /api/tracks/rekordbox-sync` devserver
route (isolated `vite --port 5196` instance) — identical result, confirming
the HTTP path exercises the exact same read-only script.

### Game 4 eligibility after sync

Verified via test (`EligibilityAfterSyncTests`, below) and by design:
`get_game4_eligible_tracks()` already requires `rekordbox.imported_status
== IMPORTED` (unchanged since R1) — Villa's own real sync result
(`NOT_IMPORTED`) correctly keeps her ineligible without any new code path;
no eligibility flag is ever persisted, exactly as R1 designed it to.

### Tests

`tests/test_rekordbox_sync.py`: 15 tests, covering all 12 requested
scenarios (exact match, no match + stale-fact nulling, cached-contentId
refresh, ambiguous match preserving prior facts, DB-unavailable
preservation, imported+ANLZ, imported without ANLZ, ANLZ-present-but-
unusable-waveform, analysis/groundTruth fields untouched by a Rekordbox
sync, Game 4 eligibility derivation, the read-only guard itself, and
single-track sync never touching a second entry) — using a hand-written
`FakeReader`/`FakeSession` (duck-typed, zero real pyrekordbox/master.db
dependency for the pure decision-logic tests) plus fixture-only temp
registries for the orchestration tests. This test file imports the sync
script, which imports `pyrekordbox` at module level (only present in
`.venv-rekordbox-audit`) — guarded with a `try/except ImportError` +
`unittest.skipUnless`, so `python -m unittest discover -s tests` under the
main `.venv` skips all 15 cleanly (visible as 15 additional skips) instead
of erroring, while `.venv-rekordbox-audit` runs and passes all 15 for real.

### Regression

- `.venv-rekordbox-audit`: `python -m unittest tests.test_rekordbox_sync -v`
  — 15/15 passed.
- `.venv` (main): `python -m unittest discover -s tests -v` — 110 tests, OK
  (16 skipped: the 1 pre-existing + these 15) — the prior 95 plus the 15
  new tests, nothing else changed.
- `npx tsc -b --noEmit` — clean, zero errors.
- Isolated `vite --port 5196` instance: `app.html?section=discover`,
  `?section=prepare` (Villa's title still present), and `?section=trainer`
  all rendered their expected content via headless-Chrome `--dump-dom`,
  same method as R3/R4.

### Files created

`scripts/rekordbox_readers/sync_track_registry_rekordbox_facts_v1.py`,
`tests/test_rekordbox_sync.py`.

### Files modified

`src/track_registry/api.py` (the `_UNSET` sentinel fix),
`frontend/devserver/trackRegistryProxyPlugin.ts` (new
`POST /api/tracks/rekordbox-sync` route), `data/track_registry.json`
(Villa's `rekordbox.*` fields refreshed with real, current facts),
`docs/TRACK_REGISTRY_V1_DESIGN.md` (§18 R5 log), this document (this
section).

---

## TRACK REGISTRY — PHASE R6 EXECUTION LOG (Mix Trainer integration)

Executed this turn (2026-09-18), immediately after R5. Scope: Mix Trainer
(specifically Game 4, the only game with a Rekordbox-gated pool) sources
its real track pool from the Track Registry instead of a hardcoded list,
with eligibility fully derived, never persisted — without touching Games
1-3's rules/scoring/timing/UI, without any Rekordbox write, and without a
mass migration of the whole Rekordbox library. Full field-by-field detail
in `docs/TRACK_REGISTRY_V1_DESIGN.md` §18 R6 (this is a pointer entry).

### Audit before changing anything

Confirmed exactly two disconnected hardcoded track sources existed:

- **Games 1-3**: `gameData.ts`'s `TRAINER_TRACKS` (`running_in_circles`,
  `escape_velocity`) — a flat list with **no eligibility gate at all**;
  both always show. Real per-track data comes from
  `loadQuadratureGrid`/`loadPssiBoundaries`/`loadBeatGrid`/
  `loadRealTrackWaveform`, each fetching a static
  `frontend/public/<kind>/<slug>.json` keyed by that same slug.
- **Game 4**: `fullMixPlanningData.ts`'s own `FULL_MIX_TRACK_CANDIDATES`
  (the same two slugs + a hardcoded copy of Villa's hash) filtered live by
  `checkEligibility()` = "does `loadRealTrackWaveform(id)` resolve" — itself
  gated by `realWaveformData.ts`'s hardcoded `REAL_DATA_TRACK_IDS` Set.

Neither source had ever touched the Track Registry (didn't exist when they
were built). Confirmed via direct inspection of
`export_rekordbox_waveform_for_trainer_v1.py`'s own `TRACKS_TO_EXPORT`
constant that `running_in_circles`/`escape_velocity`'s real Rekordbox
`FolderPath` is `C:/DJ_Ingestion/running_in_circles__dion_paola_aus_remix_.mp3`
/ `C:/DJ_Ingestion/escape_velocity__ezequiel_arias_remix___free_download_.mp3`
— both confirmed to still exist on disk (`Test-Path`, this turn) — and that
their real, already-decoded metadata (title/artist/bpm/key/duration) is
already sitting in `frontend/public/rekordbox-data/<slug>.json`'s own
`provenance`/`meta` blocks.

**Corrected the exact `waveformUsable` criterion before reusing it**, per
this phase's own explicit instruction: R5's `determine_anlz_status` only
checked `.EXT` tags PWV3+PWV5. Re-reading `realWaveformData.ts`'s
`fetchOnce` (the actual real frontend loader) shows it unconditionally
reads `waveform_rgb_detail` (PWV5), `waveform_blue_detail` (PWV3),
`overview_preview` (PWV4) — all three from `.EXT` — **and**
`waveform_3band_detail` (PWV7) + `overview_3band_preview` (PWV6) from
`.2EX`, with no fallback for a missing one. Fixed `determine_anlz_status`
to require all five; added 1 new test
(`test_anlz_ext_ok_but_2ex_missing_is_available_not_usable`) and updated 2
existing R5 tests to also create a `.2EX` fixture file — all 16
`test_rekordbox_sync.py` tests still pass under `.venv-rekordbox-audit`.
Also discovered `TrackRegistry.get_game4_eligible_tracks()` (R1) never
checked `waveform_usable` at all — added that check (R1's own test updated
accordingly, still 25/25 passing).

### Targeted backfill (not a mass migration)

New `scripts/product/backfill_trainer_tracks_track_registry_v1.py`
(`--dry-run` default / `--apply`, same convention as R2's script):
registers **exactly** `running_in_circles` and `escape_velocity` — the two
`TRACKS_TO_REGISTER` pairs copied verbatim from the export script's own
constant, nothing else. Reads only the already-real
`frontend/public/rekordbox-data/<slug>.json` for metadata (never re-reads
Rekordbox — that stays R5's job); `analysis.trackId` is set to the slug
itself (not a sha256 hash — these tracks predate the New Official Library
pipeline entirely) with `analysis.artifactDir=null` and `analysis.status=READY`
recorded as an already-true fact (real exports already exist and are
already used by the shipped app — zero analysis was run or re-run to
produce this). A `notes` field records this provenance distinction
explicitly (required one small, additive API method,
`TrackRegistry.set_notes()`, same rollback-safe pattern as every other
`update_*` method).

Dry-run first (matched real data exactly), then `--apply`:

```
Registry count before: 1
Registry count after:  3
```

| Track | registryTrackId | analysisTrackId | Rekordbox contentId | ANLZ | waveform usable | eligible |
|---|---|---|---|---|---|---|
| Running in Circles (Dion Paola AUS Remix) | `ca01d04b-d070-49f6-9b8f-403c6ad1ea27` | `running_in_circles` | `177411067` | true | true | **YES** |
| Escape Velocity (Ezequiel Arias Remix) | `1061204d-eff5-4b49-b326-55a01630524c` | `escape_velocity` | `829613779` | true | true | **YES** |
| Villa La Angostura | `f149d12b-6094-48bc-aa8c-a0a851ce99d4` | `754bff2c192b1136` | — | — | — | **NO** (`NOT_IMPORTED`) |

Rekordbox facts came from re-running the existing, unmodified R5 sync
script (`--all`, `.venv-rekordbox-audit`) — reused as-is, no duplicated
Rekordbox-reading logic anywhere in the new backfill script. Re-ran the
backfill `--apply` a second time against the real registry: both report
`ALREADY_REGISTERED` with the identical `registryTrackId`s, count still 3 —
confirmed idempotent for real, not just in tests.

### Backend

- **Modified** `frontend/devserver/trackRegistryStore.ts`: added
  `getTrainerEligibleTracks(doc)` — pure, mirrors
  `get_game4_eligible_tracks()`'s rule exactly (`IMPORTED` +
  `anlzAvailable` + `waveformUsable` + `analysis.status==READY`, plus a
  guard requiring `analysis.trackId` to be set, since that's what every
  real loader needs), returns only `{registryTrackId, analysisTrackId,
  artist, title, bpm, durationSeconds, rekordboxContentId}` — never the
  full entry.
- **Modified** `frontend/devserver/trackRegistryProxyPlugin.ts`: new
  `GET /api/tracks/trainer-eligible` route.

### Frontend

- **Modified** `frontend/src/mix-trainer/games/game4/fullMixPlanningData.ts`:
  removed `FULL_MIX_TRACK_CANDIDATES` and `checkEligibility` entirely
  (superseded); `loadEligibleTracks()` now fetches
  `/api/tracks/trainer-eligible` and maps each result's `analysisTrackId`
  (never `registryTrackId`) to `FullMixTrackDef.id` — every downstream real
  loader (`loadHalfQuadratureGrid`/`loadBeatGrid`/`loadRealTrackWaveform`/
  ground truth/memory cues) is unchanged and still keyed exactly the same
  way it always was. Empty/insufficient pool already rendered "Not enough
  eligible tracks (X/2 minimum)..." in `FullMixPlanningGame.tsx` before this
  turn — confirmed still true, no hardcoded/demo fallback exists anywhere
  in that path, no change needed there.
- **Not modified** (audited, confirmed not truly superseded, per this
  phase's own instruction not to remove otherwise): `gameData.ts`'s
  `TRAINER_TRACKS` (Games 1-3's own list, frozen, untouched) and
  `realWaveformData.ts`'s `REAL_DATA_TRACK_IDS` (still directly imported by
  three frozen game files + `dj-ui/mockData.ts` — removing or Registry-izing
  it would touch frozen Games 1-3 code, explicitly out of this phase's risk
  tolerance). Flagged as a known residual hardcoded dependency, not
  resolved this turn.

### Tests

- `frontend/devserver/__tests__/trackRegistryTrainerEligible.test.ts`: 10
  pure-function tests (eligible-returned, `NOT_IMPORTED`/no-ANLZ/
  `waveformUsable=false`/not-`READY` all excluded, `analysisTrackId` never
  equals `registryTrackId`, an arbitrarily-named future track still works
  with zero hardcoded name dependency, empty registry → empty list, missing
  `analysis.trackId` excluded, multiple-tracks filtering). Same `tsc`-then-
  `node` no-framework method as R3-R5. **10/10 passed**, combined with R3's
  8 + R4's 11 = **29/29** across all three Node test files.
- `tests/test_backfill_trainer_tracks.py`: 5 tests (both tracks registered
  correctly with real metadata, `registryTrackId` is a fresh UUID4 never the
  slug, dry-run writes nothing, **duplicate backfill is idempotent**,
  missing real data fails clearly via `FileNotFoundError` rather than
  inventing anything) — fixture directories only, zero real Rekordbox/audio
  access. **5/5 passed.**
- `tests/test_rekordbox_sync.py`: +1 test for the corrected ANLZ criterion,
  2 existing tests updated — **16/16 passed** under `.venv-rekordbox-audit`.
- `tests/test_track_registry.py`: 1 existing test updated for the new
  `waveform_usable` eligibility check — **25/25 still passing**.

### Real smoke

- `GET /api/tracks/trainer-eligible` (isolated `vite --port 5195`) returned
  exactly the two real, expected tracks with correct `analysisTrackId`s and
  real Rekordbox `contentId`s.
- Headless-Chrome `--dump-dom` on `app.html?section=trainer`: all four
  games' own text markers present in the DOM (this app mounts every game
  with `display:none` toggling rather than unmounting, per its established
  pattern, so all four render without a JS error even though only one is
  visible at a time) — confirms no crash from the `fullMixPlanningData.ts`
  changes. `?section=discover` and `?section=prepare` also confirmed
  rendering.
- **Not verified this turn**: an actual interactive click-through into
  Game 4's own track-selection dropdowns to visually confirm "Running in
  Circles"/"Escape Velocity" render as options and Villa does not — same
  disclosed limitation as R3-R5 (no browser-automation/CDP-click tool
  available this session, only static DOM snapshots). The exact data the
  dropdown would render was verified for real via the HTTP endpoint above.

### Regression

- `.venv-rekordbox-audit`: `test_rekordbox_sync.py` — 16/16 passed.
- `.venv` (main): `python -m unittest discover -s tests -v` — 116 tests, OK
  (17 skipped: 1 pre-existing + 16 `test_rekordbox_sync.py`, which needs
  `.venv-rekordbox-audit`) — the prior 110 plus 5 (`test_backfill_trainer_tracks.py`)
  + 1 (`test_rekordbox_sync.py`'s new 2EX test), nothing else changed.
- `npx tsc -b --noEmit` — clean, zero errors.
- Discover, Prepare, Mix Trainer all confirmed still rendering (above).

### Files created

`scripts/product/backfill_trainer_tracks_track_registry_v1.py`,
`tests/test_backfill_trainer_tracks.py`,
`frontend/devserver/__tests__/trackRegistryTrainerEligible.test.ts`.

### Files modified

`src/track_registry/api.py` (`waveform_usable` added to
`get_game4_eligible_tracks`; new `set_notes` method),
`scripts/rekordbox_readers/sync_track_registry_rekordbox_facts_v1.py`
(corrected `waveformUsable` tag criterion),
`frontend/devserver/trackRegistryStore.ts` (`getTrainerEligibleTracks`),
`frontend/devserver/trackRegistryProxyPlugin.ts` (new route),
`frontend/src/mix-trainer/games/game4/fullMixPlanningData.ts` (Registry-
sourced pool, hardcoded candidate list removed), `tests/test_track_registry.py`
and `tests/test_rekordbox_sync.py` (updated for the corrected criteria),
`data/track_registry.json` (2 new real entries + corrected Rekordbox facts
for all 3), `docs/TRACK_REGISTRY_V1_DESIGN.md` (§18 R6 log), this document
(this section).

---

## PHASE 5 EXECUTION LOG (frontend / Mix Trainer architecture cleanup)

Executed this turn (2026-09-17). Scope: pure reorganization of
`frontend/src/` — moves, renames, import-path fixes only. **No game logic,
scoring, timing math, Section/Loop/Matching logic, Memory Test, or Ground
Truth code was changed.** No CSS/layout was touched beyond updating a
relocated stylesheet's import path.

### Old tree

```
frontend/src/
  App.tsx, main.tsx, types.ts, vite-env.d.ts        (legacy index.html viewer)
  app/            AppShell, theme, mockTracks, types/track, SectionHeader, StatusPill
  library/        LibraryView
  discover/       DiscoverView + Bandcamp providers
  prepare/        PrepareView, SectionGroundTruthEditor, sectionGroundTruth, newLibraryScan
  settings/       SettingsView
  cdj-screen-poc/
    CDJScreen, CDJOverview, CDJWaveform, markers, mockData, waveformSource,
    realWaveformData, rekordboxVisualApproximation, poc.css   (shared DJ UI,
                                                                despite the dir name)
    CdjScreenPocPage, DeckColumn, main.tsx                     (true dev harness)
    trainer/
      MixTrainerApp, mix-trainer-main.tsx
      gameData, beatGridData, pivotMatchTypes, types.ts        (cross-game shared)
      halfQuadratureGridData.ts                                (also used by Prepare!)
      QuadratureCountGame + engine + highScoreStorage + main.tsx        (Game 1)
      PivotMatchGame + engine + highScoreStorage + pivot-match-main.tsx (Game 2)
      FreePivotEnergyGame + engine + free-pivot-main.tsx                (Game 3)
      FullMixPlanningGame + engine + types + data + memoryCueColors
        + full-mix-planning-main.tsx                                    (Game 4)
```

### New tree

```
frontend/src/
  App.tsx, main.tsx, types.ts, vite-env.d.ts   (unchanged — legacy index.html viewer)
  app/            (unchanged)
  library/        (unchanged)
  discover/       (unchanged)
  prepare/        (unchanged internally; 6 import paths updated)
  settings/       (unchanged)
  dj-ui/          CDJScreen, CDJOverview, CDJWaveform, markers, mockData,
                  waveformSource, rekordboxVisualApproximation, poc.css
  data/           realWaveformData, halfQuadratureGridData
  mix-trainer/
    MixTrainerApp.tsx, mix-trainer-main.tsx
    shared/       gameData, beatGridData, pivotMatchTypes, types
    games/
      game1/      QuadratureCountGame, quadratureCountEngine, highScoreStorage,
                  quadrature-count-main.tsx (renamed from generic main.tsx)
      game2/      PivotMatchGame, pivotMatchEngine, pivotMatchHighScoreStorage,
                  pivot-match-main.tsx
      game3/      FreePivotEnergyGame, freePivotEnergyEngine, free-pivot-main.tsx
      game4/      FullMixPlanningGame, fullMixPlanningEngine, fullMixPlanningTypes,
                  fullMixPlanningData, memoryCueColors, full-mix-planning-main.tsx
  dev/            CdjScreenPocPage, DeckColumn,
                  cdj-poc-main.tsx (renamed from generic main.tsx)
```

`cdj-screen-poc/` no longer exists — confirmed removed (was empty after every
file inside it was relocated).

### Shared-infrastructure decisions and their evidence

- **`dj-ui/`** (7 files + stylesheet): `CDJScreen`/`CDJOverview`/`CDJWaveform`/
  `markers`/`mockData`/`waveformSource`/`rekordboxVisualApproximation`. Moved
  here because all are imported by **every one of the 4 games AND** by
  `prepare/SectionGroundTruthEditor.tsx` — real, not hypothetical, cross-product
  reuse (Mix Trainer + Prepare).
- **`data/`** (2 files): `realWaveformData.ts` and `halfQuadratureGridData.ts`.
  Both are data *loaders* (fetch/parse JSON), and both are consumed across
  product surfaces: `realWaveformData` by `dj-ui/` components, 3 of 4 games,
  and the dev harness; `halfQuadratureGridData` by games 3/4 **and** by
  `prepare/sectionGroundTruth.ts` + `SectionGroundTruthEditor.tsx`. Kept
  separate from `dj-ui/` since these are data-fetching, not rendering.
- **`mix-trainer/shared/`** (4 files): `gameData`, `beatGridData`,
  `pivotMatchTypes`, `types`. Evidence of reuse is real but scoped to
  *within* the Trainer (multiple games, never Prepare/Discover) — kept
  inside `mix-trainer/` rather than promoted to a top-level shared location,
  per "don't abstract hypothetical future reuse."
- **`pivotMatchEngine.ts` (Game 2) and `freePivotEnergyEngine.ts` (Game 3)
  were deliberately NOT split or promoted to `shared/`,** even though each
  exports a couple of functions reused by later games (Game 3 and Game 4
  reuse 2 functions from Game 2's engine; Game 4 reuses 2 functions from
  Game 3's engine). Splitting a frozen engine file into "the part I own" vs
  "the part everyone borrows" is exactly the kind of engine surgery this
  turn was told not to do. Each file stays the visible property of its own
  game; cross-game importers simply point their relative import at
  `../game2/pivotMatchEngine` or `../game3/freePivotEnergyEngine`. This is
  flagged explicitly as a candidate for a future, carefully-scoped
  extraction — not attempted here.
- **`memoryCueColors.ts` stayed inside `game4/`** — confirmed single-consumer
  (Game 4 only), no evidence of reuse elsewhere, so it was not promoted.
- **`dev/`**: `CdjScreenPocPage.tsx` + `DeckColumn.tsx`, confirmed
  single-purpose (used only by `cdj-poc.html`, nothing else imports them).

### Naming

- `cdj-screen-poc/trainer/main.tsx` (Game 1's entry, generically named
  `main.tsx` like two *other* unrelated files in the old tree) renamed to
  `quadrature-count-main.tsx`, matching the descriptive naming already used
  by games 2-4's own entries (`pivot-match-main.tsx`, `free-pivot-main.tsx`,
  `full-mix-planning-main.tsx`).
- `cdj-screen-poc/main.tsx` (the dev harness entry) renamed to
  `cdj-poc-main.tsx` for the same reason — three files were all called
  `main.tsx` before this turn (root viewer, Game 1 entry, dev harness
  entry); now only the root legacy viewer's `main.tsx` keeps that name.
- No other renames. `App.tsx`/`main.tsx`/`types.ts` at `src/` root (the
  pre-AppShell legacy viewer, `index.html`'s entry) were left exactly as
  found — out of scope this turn, not touched.

### Import/path fixes (mechanical only, zero logic changes)

- 6 files in `dj-ui/`+`dev/` updated for the `realWaveformData` →
  `data/realWaveformData` move (`CDJOverview.tsx`, `CDJWaveform.tsx`,
  `mockData.ts`, `CdjScreenPocPage.tsx`, and the two `poc.css` import paths).
- All 4 games' main component + engine + data files updated: `dj-ui/`
  imports (`CDJScreen`/`mockData`/`markers`), `data/` imports
  (`realWaveformData`/`halfQuadratureGridData`), `mix-trainer/shared/`
  imports (`gameData`/`beatGridData`/`pivotMatchTypes`/`types`), and the 2
  cross-game engine imports (Game 3 → Game 2's `pivotMatchEngine`; Game 4 →
  Game 2's `pivotMatchEngine` and Game 3's `freePivotEnergyEngine`).
- `app/AppShell.tsx`: `MixTrainerApp` import path updated
  (`../cdj-screen-poc/trainer/MixTrainerApp` → `../mix-trainer/MixTrainerApp`);
  its own comment updated to match (no behavior change).
- `prepare/sectionGroundTruth.ts` and `prepare/SectionGroundTruthEditor.tsx`:
  6 import paths updated to `../dj-ui/*`, `../data/halfQuadratureGridData`,
  and `../mix-trainer/games/game3/freePivotEnergyEngine`.
- `src/app/theme.ts`: one comment reference updated (cosmetic only).
- All 8 HTML entrypoints' `<script src>` paths updated to match; `app.html`
  and `index.html` were untouched (neither referenced the moved tree).
- `frontend/devserver/`: confirmed zero references to any moved path — no
  change needed there this turn.
- `docs/SECTION_GROUND_TRUTH_V1.md` and `docs/PRODUCT_ARCHITECTURE_V1.md`
  (both operational spec docs, not dated historical records): 2 path
  references updated. `docs/ARCHITECTURE_CLEANUP_PLAN_V1.md`'s own Phase
  0-4 history was left untouched — it correctly describes what was true
  when it was written.

### Stale-path search (after migration)

`cdj-screen-poc`: **zero matches** anywhere in `frontend/`, `scripts/`,
`src/`, `tests/`, `CLAUDE.md`, `CODEX_CONTEXT.md`. One match remains, in
`docs/ARCHITECTURE_CLEANUP_PLAN_V1.md` itself (this document's own Phase
0-4 history sections, describing the tree as it existed before this
phase) — classified **HISTORICAL DOC**, left as-is. `full-mix-planning-poc`
(the HTML filename, which was intentionally *not* renamed): matches only
the entrypoint file itself and this log — classified **DEV ENTRYPOINT
INTENTIONAL**. No **ACTIVE BUG** matches found.

### Regression

- **TypeScript**: `npx tsc -b --noEmit` — clean, zero errors, first pass
  (no follow-up fixes needed after the import rewrite).
- **Vite startup**: launched an isolated `vite --port 5199` instance
  (never touching the user's own dev server on 5173-5177) — started
  cleanly in 465ms, no new errors beyond pre-existing config-style
  warnings unrelated to this move.
- **Runtime navigation**, driven via an isolated headless Chrome + raw CDP
  (no npm deps added — Node's built-in `--experimental-websocket`), profile
  and browser cleaned up afterward:
  - `app.html?section=library` / `?section=discover` / `?section=prepare` /
    `?section=trainer` — all 4 render their expected content, no uncaught
    errors.
  - `quadrature-count-poc.html` (Game 1), `pivot-match-poc.html` (Game 2),
    `free-pivot-poc.html` (Game 3), `full-mix-planning-poc.html` (Game 4) —
    all 4 render cleanly standalone.
  - Game 4 specifically: scripted click-through **menu → "Start" →
    "GAME 4 SETTINGS" (guidance screen, confirmed rendered) → "Start Game"
    → combined Pivot screen (confirmed rendered, showing real CDJ deck
    state and real track/tempo/key data)**. This exercises the full import
    chain end-to-end at runtime (FullMixPlanningGame → dj-ui/CDJScreen →
    dj-ui/mockData+markers → fullMixPlanningData → data/halfQuadratureGridData
    + data/realWaveformData → mix-trainer/shared/beatGridData). Per
    instructions, this was a smoke test, not a full session — Play, Close,
    PRE/POST Sections, Matching, Plan Complete, Memory Test, and Reveal
    were not individually clicked through, since the menu→guidance→pivot
    chain already proves every relocated module the later screens also
    depend on resolves correctly at runtime.

### Files moved

54 TS/TSX files + 1 CSS file = 55, zero deleted, zero content-rewritten
beyond the disclosed import-path lines.

### Files modified (content changes beyond a pure move/rename)

- ~30 files: import path updates only (listed above by group).
- 2 files: descriptive renames (`main.tsx` → `quadrature-count-main.tsx`,
  `main.tsx` → `cdj-poc-main.tsx`).
- 2 comments updated for accuracy (`AppShell.tsx`, `theme.ts`) — no code change.
- 8 HTML entrypoints: `<script src>` path only.
- 2 docs: 1 path reference each.
- `docs/ARCHITECTURE_CLEANUP_PLAN_V1.md` (this section).

No file had its game logic, scoring, timing math, Section/Loop/Matching
logic, Memory Test, or Ground Truth code changed. No CSS/layout content
was edited — only a relocated stylesheet's import path.

---

Method: four parallel read-only audits (frontend; scripts+src Python;
data/output/audio/experiments; Rekordbox+trainer engine) plus direct disk
measurement, cross-checked against `CLAUDE.md`, `CODEX_CONTEXT.md`, and
`docs/CLAUDE_CODE_MIGRATION_2026-09-15.md`. No file was moved, deleted,
renamed, or edited to produce this document.

---

## 1. CURRENT STATE

The repo grew as a single, deliberately-broad research workspace (per
`CLAUDE.md`: "one initial Git commit only") rather than a productized
layout. Three eras are mixed together in the same top-level directories:

- **A frozen analysis core** (`src/`, `main.py`) — small, stable, explicitly
  declared production/frozen.
- **A very large Python research surface** (`scripts/`, `output/`,
  `experiments/`, `audio/`, `.venv-*`) — ~260 scripts, 18GB of output, ~50GB
  of specialist virtualenvs, mostly tied to *closed* research branches
  (PAD, CLAP, AudioSep→YourMT3, Global Rating, harmonic numeric, etc.).
- **An emerging product** (`frontend/`, plus the "New Official Library"
  Python pipeline under `scripts/` + `data/new_library_analysis/`) — a
  real React app shell (`app.html` → `AppShell`) with Library/Discover/
  Prepare/Mix Trainer sections, backed by devserver plugins that proxy to
  Bandcamp and to a Python analysis pipeline, plus a 4-game CDJ trainer.

The three eras are not cleanly separated on disk today — e.g. Trainer
product code (Games 1-4, now including the just-closed Game 4) lives under
a directory literally named `src/cdj-screen-poc/`, and several files
originally written for the Trainer POC (`mockData.ts`, `markers.ts`,
`waveformSource.ts`, `halfQuadratureGridData.ts`) are now load-bearing
shared infrastructure also used by the product's Prepare view.

## 2. ACTIVE PRODUCT MAP

**Frontend** (`frontend/`):
- `app.html` → `src/app/AppShell.tsx` — the real product shell (Library /
  Discover / Prepare / Mix Trainer / Settings nav). This is the entrypoint
  to build around going forward.
- `src/discover/` (DiscoverView + Bandcamp providers) and `src/prepare/`
  (PrepareView + SectionGroundTruthEditor) — real, wired-in surfaces
  talking to live devserver proxy routes, not mocks.
- `src/library/LibraryView.tsx` — real UI scaffolding, intentionally still
  on mock data (`src/app/mockTracks.ts`) pending a real backend; in-progress
  product, not POC clutter.
- `src/settings/SettingsView.tsx` — early product surface, not audited in
  depth.
- Mix Trainer: `src/cdj-screen-poc/trainer/` — 4 games (Quadrature Count,
  Pivot Match, Free Pivot/Energy Continuity, Full Mix Planning) mounted via
  `MixTrainerApp.tsx`, embedded permanently (display:none) inside AppShell.
  Games 1-3 are frozen; Game 4 (`FullMixPlanningGame.tsx` 1699 lines +
  `fullMixPlanningEngine.ts` 1005 lines) is now functionally closed per
  this session's direction — no more features, no visual redesign until
  Claude Design work later.
- Shared CDJ rendering layer (`CDJScreen.tsx`, `CDJOverview.tsx`,
  `CDJWaveform.tsx`, `markers.ts`, `mockData.ts`, `waveformSource.ts`,
  `realWaveformData.ts`, `rekordboxVisualApproximation.ts`) — used by all 4
  games AND by `SectionGroundTruthEditor.tsx` in Prepare. This is real
  shared product infrastructure, not POC-only, despite its directory name.
- `devserver/bandcampProxyPlugin.ts` + `analysisProxyPlugin.ts` — **not
  read-only**: they write downloaded audio/import artifacts, a local
  config file, and analysis outputs under `data/new_library_analysis/`.
  `analysisProxyPlugin.ts` explicitly documents it never writes to
  `output/` or `master.db`.

**Python / backend**:
- `main.py` + `src/` (10 core modules) — frozen analysis pipeline (LF Clock
  V1, Anchor V2, features, loudness, frontend export, visualization).
- "New Official Library" pipeline (~8 scripts, e.g.
  `analyze_new_library_track_v1.py`, `prepare_memory_cue_library_frozen_v1.py`)
  — explicitly self-described as "PHA product feature, not a POC," feeding
  `data/new_library_analysis/`. This is the active, growing product-data
  pipeline, distinct from the much larger closed-research script pile.
- Rekordbox integration (`src/rekordbox_db6_readonly.py`,
  `src/rekordbox_pqtz.py`, `src/rekordbox_memorycue_colors.py`,
  `src/memory_cue_projection.py`) — frozen, read-only/projection-only core
  modules; the New Official Library scripts explicitly do NOT touch
  Rekordbox (Bandcamp imports have no Rekordbox entry).

**Not wired to product today**: `src/beatgrid_validation.py`,
`src/phrase_analysis.py`, `src/rhythmic_energy_v1.py`,
`src/track_energy_poc_v1.py`, `src/loudness.py` are real `src/` modules
with no `main.py` caller — only consumed by scripts/tests.

## 3. FROZEN COMPONENTS

Must never be modified without explicit request, per `CLAUDE.md` and this
session's own closures:

- `main.py`, all of `src/` (LF Clock V1, Anchor V2 — do not tune Beat-1),
  `frontend/` in general.
- Games 1-3 in the Trainer (`QuadratureCountGame.tsx`, `PivotMatchGame.tsx`,
  `FreePivotEnergyGame.tsx` + their engines) — untouched, oldest trainer
  files.
- Game 4 (`FullMixPlanningGame.tsx`, `fullMixPlanningEngine.ts`) —
  functionally closed as of this session ("Game 4 queda funcionalmente
  cerrado por ahora"): no new features, no visual redesign until Claude
  Design work later.
- `src/memory_cue_projection.py` — frozen H/V/R projection contract
  (first-run implicit, `000` = GREEN, Vocal-boundary protection); confirmed
  by audit to have zero I/O — pure function, never itself writes Rekordbox.
- `output/v1_element_map_contract/`, `output/unified_layer_map/`,
  `output/three_bit_timeline_v1/`, `output/memory_cue_projection_v1/` —
  frozen evidence contracts cited by name in the governing docs.
- `output/bass_quality_diagnostic_v1/` (all subfolders) — the just-closed
  investigation, explicitly preserved as-is per migration doc, including
  both blind-A/B WAV pairs (this is also the single largest `output/`
  directory at ~3.5GB).
- `data/new_library_analysis/754bff2c192b1136/section_ground_truth.json` —
  the one existing human-authored Section Ground Truth file. Irreplaceable;
  nothing regenerates it.
- All closed-topic conclusions in `CLAUDE.md`'s "Do not reopen" list (PAD,
  CLAP, AudioSep-Hive, AudioSep→YourMT3, transition-FX, Kick+Bass presence,
  harmonic numeric, Global Rating, low-end quality/bass-swap).

## 4. LEGACY COMPONENTS

"Legacy but required" (Old Library / historical compatibility), separate
from the current New Official Library product direction:

- `reference/rekordbox/` (ANLZ0000.DAT/.EXT/.2EX samples, newvalidation
  sets) — ground truth for beatgrid/ANLZ validation scripts.
- The live-write Rekordbox script cluster (`write_materialized_memory_cues_v1.py`,
  `run_mvp_live_write_rezident_v1.py`, `write_rekordbox_quadrature_timing_live_v1.py`,
  `correct_rekordbox_memorycue_colors_live_v1.py`,
  `run_mvp_final_rekordbox_projection_rezident_v1.py`,
  `run_rekordbox_db6_live_validation_v1.py`,
  `organize_written_tracks_playlists_v1.py`) — each hardcoded to a single
  known track ("Rezident" MVP validation), each with backup+SHA256-verify
  and a `get_rekordbox_pid()` open-app guard both before start and
  immediately before commit. Deliberate one-shot scripts, not a general
  writer. This is the Old-Library-compatible write path; the New Official
  Library pipeline deliberately avoids it.
- `v1_poc_input/` (one track's Rekordbox XML + WAV) — likely still the
  fixture for the MVP dry-run/live-write scripts above; flagged MANUAL
  REVIEW in the draft audit, treat as legacy-required pending confirmation.
- `output/rekordbox_reference/` and the ~10 named Rekordbox validation
  study directories (`rekordbox_db6_schema_audit_v1/`,
  `rekordbox_color_groundtruth_v1/`, etc.) — the "we tested this before
  touching Rekordbox" evidence trail behind the live-write guard scripts.
- `requirements-beatthis.txt`, `requirements-madmom-infer.txt` — pins for
  closed/archived timing-benchmark work, kept for reproducibility of that
  history, not part of the frozen root install.

## 5. GENERATED/CACHE

Regenerable, safe to treat as disposable in principle (not scheduled for
deletion this turn):

- `data/new_library_analysis/<trackId>/*.json` EXCEPT `section_ground_truth.json`
  and arguably `status.json` (pure run bookkeeping) — `beat_clock.json`,
  `harmonic_evidence.json`, `memory_cue_projection.json`, `quadratures.json`,
  `rhythm_evidence.json`, `three_bit_timeline.json`, `v1_clock.json`,
  `v2_result.json`, `vocal_evidence.json`, `vocal_native.json`,
  `summary.json` — standard per-track pipeline outputs, regenerable by
  re-running `analyze_new_library_track_v1.py` against the audio + the
  (irreplaceable) ground truth.
- `scripts/__pycache__/`, `src/__pycache__/` — stale bytecode, zero risk.
- QA/screenshot dumps under `output/`: `adtof_qa/`, `percussive_activity_qa/`,
  `human_harmony_qa/`, `human_harmony_v2_qa/`, `unified_layer_discrepancies_qa/`,
  `unified_layer_map_qa/` — ~1.2GB combined, Playwright screenshot captures,
  regenerable from their `build_*_ui.py`/`validate_*_ui.py` scripts.
- Loose `yourmt3_event_features_poc_v1_*.log`/`.err` files sitting directly
  in `output/` — crash/run log debris from one closed POC run.
- `audio/` — 8.9GB, entirely `.gitignore`d, full-track source-audio corpora
  for research validation rounds; acquired/regenerable-from-source, not
  authored content.
- `jointist_weights.incomplete_corrupt.zip` under `experiments/jointist_poc/`
  — literal corrupt duplicate of `jointist_weights.zip`, unambiguous junk.

## 6. DEAD/SUPERSEDED CANDIDATES

Carrying forward `docs/cleanup_audit_v1_DRAFT.md` bucket 3 (SAFE TO DELETE
candidates — see that document for the full itemized list) plus new
findings from this pass:

- Six top-level `debug_*.py` scripts + `synthetic_audit.py` — ad hoc
  scratch, no matching output.
- `output/energy/` — effectively empty (0 files, one empty subfolder).
- Seven near-single-file stub dirs in `output/` (`openl3_bass_diagnostic/`,
  `openl3_functional_inventory/`, `openl3_separability_poc/`,
  `pad_functional_data_research/`, `rekordbox_db6_schema_audit_v1/`,
  `energy_tonal_dimension_audit_v1/`, `transition_directionality_poc/`).
- `scripts/compare_waveform_images.py`, `scripts/serve_vocal_exp1_annotation.py`
  — one-off scratch with no surviving reproducible value.
- **New this pass**: `frontend/index.html` → `src/App.tsx`/`src/main.tsx` —
  the oldest frontend entrypoint (Aug 31, predates AppShell by 2+ weeks), a
  self-contained WaveSurfer-based analyzer viewer sharing no code with
  AppShell's component tree. Strong candidate for "superseded by
  app.html's Library/Discover/Prepare flow," but recommend confirming with
  the user before any removal (may still be used for raw analyzer-output
  QA).
- **New this pass**: `frontend/mix-trainer.html` — its `<meta description>`
  is stale ("unified entry (Quadrature Count + Pivot Match)") relative to
  the now-4-game `MixTrainerApp.tsx`; redundant with `app.html`'s own Mix
  Trainer nav item. Low-risk: update description or fold the page.
- **New this pass**: Roughly 18 scripts forming the closed "Global Rating"
  cluster and a separate ~10-script PAD cluster (both already itemized in
  the draft audit's bucket 2) are effectively dead weight relative to
  current product direction, though they retain historical/methodological
  value and are not proposed for deletion — only for archival grouping.

Nothing here has zero remaining references by accident — every `*-poc.html`
Trainer entrypoint is a live, wired, working isolation harness by design,
not dead code.

## 7. DISK USAGE

| Path | Size | Purpose | Regenerable | Safe to delete now | Notes |
|---|---:|---|:---:|:---:|---|
| `output/` | 18G | Research outputs, 126 top-level dirs | Mostly | No | See `cleanup_audit_v1_DRAFT.md` for full per-dir bucketing |
| `audio/` | 8.9G | Source audio corpora for research | Yes (acquired) | No (unreviewed) | Fully gitignored already |
| `experiments/` | ~8.0G (jointist_poc 6.1G + slakh 843M + yourmt3_poc 541M + third_party 445M + adtof_runtime 7.4M + deam ~0) | Vendored/downloaded staging for closed or evaluated branches | Yes (re-downloadable) | Mostly, except `melodic-segnet` (verify) | `jointist_weights.incomplete_corrupt.zip` is unambiguous junk |
| `demix/` | 144M | One track's separated stems (`deadly_valentine`) | Unclear | No | MANUAL REVIEW — possibly still-referenced scratch |
| `frontend/node_modules` | 293M | JS dependencies | Yes (`npm install`) | Yes (already gitignored) | Standard |
| `v1_poc_input/` | 61M | One Rekordbox XML + WAV fixture | No (specific track) | No | Likely live MVP dry-run fixture, confirm |
| `reference/` | 71M | Rekordbox ANLZ ground truth + vendored PretrainedSED | No | No | `PretrainedSED` provenance unclear, flag for review |
| `spec/` | 27M | Includes `deadly_valentine.npy` (unclear provenance) | Unclear | No | Cross-reference with `demix/stems_input/deadly_valentine` |
| `scripts/` | 3.0M | ~260 Python scripts | N/A (source) | No | See draft audit bucketing |
| `data/` | 1.7M | New Official Library analysis cache + 1 ground-truth file | Partial | No | Tiny but contains the one irreplaceable GT file |
| `docs/` | 372K | Documentation | N/A | No | — |
| `third_party/` | 1.3M | Vendored dj-tagger, trackstage | No (vendored) | No | `trackstage` purpose unclear, check README |
| `src/` | 164K | Frozen core Python modules | N/A (source) | No | — |
| `tests/` | 68K | Unittest suite (8 files) | N/A (source) | No | No coverage for beat_clock/beat_anchor/Rekordbox modules |
| **`.venv-*` (22 dirs)** | **~48.4G total** | Specialist Python runtimes | Yes (`pip install` from a matching requirements file, where one exists) | No (unreviewed) | See breakdown below |

**`.venv-*` breakdown** (22 environments, ~48.4GB total):

| Venv | Size | Requirements file? |
|---|---:|:---:|
| `.venv-audiosep-hive` | 5.31G | No |
| `.venv-clap-poc` | 5.16G | No |
| `.venv-clap` | 4.95G | No |
| `.venv-yourmt3-poc` | 4.99G | No |
| `.venv-mert-peak` | 5.01G | No |
| `.venv-mert` | 4.83G | No |
| `.venv-allinone-infer` | 4.9G | No |
| `.venv-vocal-separation` | 4.9G | No |
| `.venv-svad-keums` | 1.91G | No |
| `.venv-vm-vocal` | 1.91G | No |
| `.venv-openl3` | 1.0G | No |
| `.venv-djtagger-wsl` | 0.7G | No |
| `.venv-beatthis` | 0.73G | Yes (`requirements-beatthis.txt`) |
| `.venv-basic-pitch` | 0.58G | No |
| `.venv` | 0.45G | Yes (`requirements.txt`) |
| `.venv-drumsep` | 0.38G | No |
| `.venv-jointist-poc` | 0.27G | No |
| `.venv-beatnet` | 0.21G | No |
| `.venv-madmom-chords` | 0.19G | No |
| `.venv-madmom-infer` | 0.19G | Yes (`requirements-madmom-infer.txt`) |
| `.venv-rekordbox-audit` | 0.10G | No |

19 of 22 venvs have **no** matching `requirements-*.txt` — their dependency
graphs are reconstructable only from the live venv, not from source control.
The 8 largest venvs (5.31G down to 4.83G) are all tied to explicitly
**closed** research branches (AudioSep-Hive, CLAP, YourMT3, MERT, All-In-One,
vocal-separation candidates) — together ~36GB, the single biggest disk
opportunity in the repo, but not touched this turn per instruction.

Biggest disk users overall: `output/` (18G) > `.venv-*` combined (~48.4G,
larger than output/ when summed) > `audio/` (8.9G) > `experiments/` (~8.0G,
mostly `jointist_poc` at 6.1G) > `frontend/node_modules` (293M).

## 8. ARCHITECTURAL DEBT

1. **No central Track Registry** — track identity/state is scattered across
   New Official Library sidecars (`data/new_library_analysis/<id>/`),
   Rekordbox master.db, trainer-specific mock/track data
   (`gameData.ts`, `mockData.ts`), and legacy `output/` artifacts, with no
   single place answering "what tracks exist, what state are they in."
2. **"POC" naming no longer matches reality** — `frontend/src/cdj-screen-poc/`
   hosts load-bearing product code (all 4 Trainer games, the shared CDJ
   rendering layer reused by Prepare) under a path literally named "-poc".
3. **No build-target separation** — `vite.config.ts` has no
   `build.rollupOptions.input` allowlist; all 8 root HTML files (1 real
   product shell, 1 legacy viewer, 6 POC/dev-harness pages) are equally
   valid Vite build inputs with no config-level product/POC distinction.
4. **Shared-vs-frozen ambiguity inside the Trainer directory** — some files
   under `trainer/` (owned nominally by the Trainer) are actually
   cross-product shared infrastructure (`mockData.ts`, `markers.ts`,
   `waveformSource.ts`, `halfQuadratureGridData.ts`, the CDJScreen family),
   consumed by Prepare too. A blanket "don't touch Trainer" cleanup rule
   would incorrectly freeze files Prepare also depends on.
5. **Duplicated Rekordbox backup/safety logic** — every live-write script
   reimplements its own inline `backup()` + SHA256-verify + open-app-guard
   rather than sharing one `src/` module. No CLI-level `--dry-run` flag or
   interactive confirmation exists anywhere; safety today is entirely
   structural/per-script discipline, not tooling.
6. **19/22 venvs undocumented** — no `requirements-*.txt` for the large
   majority of specialist environments; reproducibility would be lost if
   any were deleted without first `pip freeze`-ing them.
7. **Naming collisions inviting mistakes**: `mockData.ts` (trainer, genuinely
   load-bearing shared infra) vs. `mockTracks.ts` (app, explicit
   not-yet-wired placeholder) — similar names, very different risk profiles.
   `highScoreStorage.ts` (Game 1, unqualified name) vs.
   `pivotMatchHighScoreStorage.ts` (Game 2, qualified name) — inconsistent
   convention.
8. **gitignore/tracking mismatch** — `output/` (18G) and `experiments/`
   (~8G) are NOT gitignored despite being far too large for the repo's
   "one initial commit" convention; only `audio/` and a handful of venvs
   are actually ignored by name.
9. **`data/new_library_analysis/` has only one track processed so far**
   (`754bff2c192b1136`) — the active product pipeline's real-world coverage
   is still minimal; its one `section_ground_truth.json` is the single most
   protectable artifact in the whole repo today.

## 9. PROPOSED TARGET TREE

Conceptual shape only — not to be executed this turn. Chosen to minimize
churn (rename/regroup less-frozen areas first, leave `main.py`/`src/`/
`frontend/` internals alone longer):

```
progressive-house-analyzer/
  main.py                      # unchanged, frozen
  src/                         # unchanged, frozen core analysis
  tests/                       # unchanged

  frontend/
    app.html                   # the one product entrypoint (build target)
    src/
      app/                     # AppShell, shell-level state
      library/  discover/  prepare/  settings/   # product views, unchanged internals
      mix-trainer/              # renamed from cdj-screen-poc/trainer — Games 1-4
        shared/                 # CDJScreen family, markers, mockData, waveformSource,
                                 # halfQuadratureGridData, gameData, beatGridData,
                                 # pivotMatchTypes, memoryCueColors — the cross-game
                                 # + cross-product shared layer, moved verbatim
        game1-quadrature-count/
        game2-pivot-match/
        game3-free-pivot/
        game4-full-mix-planning/
      cdj-poc/                  # true dev-only harnesses only: CdjScreenPocPage,
                                 # DeckColumn, cdj-poc.html — isolated visual harness
    devserver/                  # unchanged
    poc/                        # legacy index.html/App.tsx moved here if user confirms
                                 # it's superseded; per-game *-poc.html entries too

  scripts/
    product/                    # New Official Library pipeline (~8 scripts)
    rekordbox/
      readers/                  # read-only DB6/ANLZ/PQTZ tooling
      writers/                  # the hardcoded live-write cluster, kept together
                                 # with a shared backup/guard helper extracted from them
    research_archive/           # closed-topic clusters (PAD, CLAP, AudioSep, Global
                                 # Rating, harmonic, timing-validation, etc.) grouped
                                 # per docs/cleanup_audit_v1_DRAFT.md bucket 2
    tooling/                    # exporters, migrations, QA harnesses

  data/
    new_library_analysis/       # unchanged location; ground-truth files clearly marked

  output/                       # unchanged location; internal grouping per draft audit
                                 # (KEEP / ARCHIVE / SAFE-TO-DELETE) applied only on
                                 # explicit future approval

  legacy/                       # NEW — houses v1_poc_input/, the Rekordbox live-write
                                 # fixture data, and any Old-Library-only assets,
                                 # clearly separated from New Official Library data

  experiments/                  # unchanged location; corrupt zip removed only on
                                 # explicit approval

  docs/                         # unchanged, this document lives here
```

Key principle: **rename/regroup, don't rewrite**. Every move above is a
directory relocation of existing files, not a rewrite of their contents —
and even these moves are proposals, not actions, for a future approved
migration phase.

## 10. TRACK REGISTRY PROPOSAL

Not implemented — proposal only. A future central registry (e.g.
`data/track_registry.json` or a small SQLite file, deliberately NOT part of
`master.db`) with one row per track, minimum fields:

- `trackId` — stable identifier (the existing hash-style ID already used
  under `data/new_library_analysis/<trackId>/` is a natural starting point).
- `source` — `bandcamp` | `rekordbox-old-library` | `manual` | other origin.
- `audioPath` — resolved local path to the source audio.
- `rekordboxIdentity` — `{ contentId, folderPath }` or `null` if not yet
  imported into Rekordbox (New Official Library tracks may have none).
- `workflowStatus` — e.g. `discovered` → `imported` → `analyzed` →
  `ground-truth-pending` → `ground-truth-complete` → `rekordbox-written`.
- `analysisStatus` — pointer to `data/new_library_analysis/<trackId>/status.json`,
  not a duplicate of its contents.
- `sectionGroundTruthStatus` — `none` | `draft` | `complete`, with a pointer
  (not a copy) to the actual `section_ground_truth.json`.
- `rekordboxImportedStatus` — boolean/timestamp; ties to whether a
  live-write script has touched this track.
- `timestamps` — `discoveredAt`, `analyzedAt`, `groundTruthAt`,
  `rekordboxWrittenAt`; `drift` — flag if source audio file has changed
  since last analysis (hash mismatch).
- `metadata` — title/artist/duration only; explicitly NOT a place for large
  analysis blobs (those stay in `data/new_library_analysis/<trackId>/*.json`,
  referenced by path/pointer only).

This registry would become the one place to answer "what state is this
track in," replacing today's implicit answer of "check 4 different
directories and infer." It should be additive — it does not require
changing how `data/new_library_analysis/` or Rekordbox itself store data,
only indexing them.

## 11. MIGRATION PHASES

Numbered, sequential, each phase gated on explicit user approval before
starting the next — none of these are executed by this turn:

1. **Approve/refine this document.** Resolve the MANUAL REVIEW items
   flagged in `docs/cleanup_audit_v1_DRAFT.md` section 4 and in this
   document's sections 4/6/7 (e.g., is `frontend/index.html` truly
   superseded? is `v1_poc_input/` still a live fixture? is
   `experiments/third_party/melodic-segnet` a live dependency?).
2. **Low-risk hygiene, zero functional impact**: delete `__pycache__/`
   dirs, the corrupt `jointist_weights.incomplete_corrupt.zip`, the six
   loose `yourmt3_event_features_poc_v1_*.log/.err` files, and the seven
   near-empty `output/` stub dirs — each individually approved.
3. **Gitignore hygiene**: add the missing ~19 `.venv-*` entries and decide
   whether `output/`/`experiments/` should become gitignored going forward
   (reconciling the "one initial commit" convention with their real size).
4. **Venv documentation pass**: `pip freeze` each of the 19 undocumented
   venvs into a matching `requirements-*.txt` before any venv is ever
   deleted, to preserve reproducibility.
5. **Scripts regrouping**: physically move (not rewrite) `scripts/*.py`
   into the `product/` / `rekordbox/{readers,writers}/` /
   `research_archive/` / `tooling/` subfolders proposed in section 9,
   updating only the import paths that break (research scripts are mostly
   self-contained one-shots; the New Official Library pipeline's internal
   cross-imports — e.g. `analyze_new_library_track_v1.py` importing from
   `run_bass_quality_diagnostic_v1.py` — must be traced first so nothing
   load-bearing is silently archived).
6. **Frontend Trainer regrouping**: move `src/cdj-screen-poc/trainer/` to
   `src/mix-trainer/` with the shared/per-game split from section 9,
   verified file-for-file against the "Frozen Games 1-3 / closed Game 4"
   contract — contents unchanged, only paths and their imports change.
   Requires updating `AppShell.tsx`'s import and each `*-poc.html`
   entrypoint's script path.
7. **Vite build-target declaration**: add an explicit
   `build.rollupOptions.input` in `vite.config.ts` naming `app.html` as the
   product build target, with POC/dev-harness pages either excluded from
   prod builds or explicitly listed as secondary dev-only inputs.
8. **Track Registry implementation** (separate future effort, not scoped
   here): build the registry described in section 10 as an additive index,
   backfilled from the one existing `data/new_library_analysis/` track.
9. **Output/experiments archival**: only after step 1's manual-review
   items are resolved, physically regroup `output/` into KEEP/ARCHIVE
   subfolders per the draft audit's bucketing (moves only, no deletions in
   this phase) and remove the ~1.2GB of regenerable QA screenshot dumps
   with explicit per-directory approval.
10. **Large-venv decision**: separately decide the fate of the ~36GB of
    venvs tied to closed research branches (AudioSep-Hive, CLAP, YourMT3,
    MERT, All-In-One, vocal-separation candidates) — archive to cold
    storage vs. delete-with-requirements-file-preserved vs. keep — only
    after step 4's documentation pass is complete.

## 12. RISK/ROLLBACK PLAN

- **No phase above is authorized to run automatically.** Each phase begins
  only when the user explicitly approves that specific phase (or an
  explicit subset of it).
- **Nothing frozen moves without a verbatim-content guarantee.** Any move
  of a frozen file (Games 1-4, `src/*.py`, `memory_cue_projection.py`, the
  frozen `output/` contracts) must be a pure filesystem move with a
  post-move diff showing zero content change, plus a `tsc --noEmit` /
  `python -m unittest discover` pass before and after, at the point such
  moves are actually approved.
- **Rekordbox safety is never touched by this plan.** No phase writes to
  `master.db`. The live-write script cluster is only ever *relocated*
  (phase 5), never merged/rewritten/executed as part of cleanup — its
  backup+guard behavior stays script-local until a human separately
  decides to extract a shared helper.
- **Git as rollback net**: before any phase that moves/deletes files,
  confirm a clean `git status` and commit (or note that the repo's
  single-commit convention means an explicit pre-phase backup — e.g. a zip
  or a new commit — should be taken first, since there is no prior commit
  history to fall back to for most of these paths, as most are currently
  untracked per the git status shown in this session).
- **Disk-heavy deletions are last and separately gated.** The two biggest
  opportunities (`.venv-*` closed-branch environments at ~36GB, and
  `output/`'s QA screenshot dumps at ~1.2GB) are deliberately scheduled
  last (phases 9-10) and require their own explicit go-ahead, since they
  are the least reversible without re-running research pipelines or
  re-installing specialist environments.
- **If a phase reveals a hidden dependency** (e.g., a "diagnostic" script
  turns out to be imported by the active New Official Library pipeline, as
  flagged in the Python audit), that phase pauses and the item is
  reclassified from ARCHIVE/DELETE to KEEP rather than proceeding.
