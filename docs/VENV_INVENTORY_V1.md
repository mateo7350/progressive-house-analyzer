# Virtual Environment Inventory V1

**Status: Phase 2 audit complete. Phase 3 executed 2026-09-17 — the 13
venvs marked `DELETED AFTER MANIFEST CAPTURE` below were deleted after
this document and their individual manifests were already written; the
manifests themselves were retained.** All other venvs (KEEP set + the 4
explicitly deferred: `.venv-clap-poc`, `.venv-mert-peak`, `.venv-allinone`,
`.venv-beatnet`) were not touched. This is Phase 2/3 of
`docs/ARCHITECTURE_CLEANUP_PLAN_V1.md`; see that document's Phase 3 log for
the full deletion record (sizes at delete time, regression validation).
Full per-venv detail (exact `pip freeze` / package list at capture time,
all references found, reasoning) lives in
`docs/venv-manifests/<venv-name>.txt`, one file per environment — these
files were NOT deleted and remain the historical record for the 13 removed
environments.

Method: for each of the 22 `.venv*` directories, captured `python --version`
and `pip freeze` directly from that venv's own interpreter (or, for the one
WSL/Linux venv where that's not executable from Windows, enumerated
`*.dist-info` directories instead). Cross-referenced every venv name against
`scripts/`, `src/`, `docs/`, `frontend/devserver/`, `.bat`/`.ps1`/`.cmd`
files, and `CODEX_CONTEXT.md` for hardcoded path references and worker-script
patterns (the pattern used by the New Official Library pipeline and the
bass-quality diagnostic to call a specialist venv out-of-process).

---

## Summary table

| Venv | Size | Python | Packages | Requirements file | Class | Purpose (short) |
|---|---:|---|---:|:---:|:---:|---|
| `.venv` | 0.45 GB | 3.13.5 | 35 | ✅ `requirements.txt` | **A** | Main frozen production runtime (`main.py`/`src/`) |
| `.venv-svad-keums` | 1.91 GB | 3.12.10 | 51 | — | **A** | Vocal specialist (keums/SVAD), hardcoded by the live New Official Library pipeline |
| `.venv-rekordbox-audit` | 0.10 GB | 3.11.8 | 12 | — | **B** | Sole `pyrekordbox` runtime — every Rekordbox reader AND every live-writer |
| `.venv-beatthis` | 0.73 GB | 3.12.10 | 20 | ✅ `requirements-beatthis.txt` | **B** | BeatThis activations — closed bass-quality diagnostic + timing-validation trail |
| `.venv-vocal-separation` | 4.9 GB | 3.12.10 | 60 | — | **B** | audio-separator worker for the preserved bass-quality diagnostic |
| `.venv-allinone-infer` | ~~4.9 GB~~ **DELETED AFTER MANIFEST CAPTURE** | 3.11.8 | 66 | — | **D** | All-In-One structure inference — blocked (native-Windows NATTEN) |
| `.venv-audiosep-hive` | ~~5.31 GB~~ **DELETED AFTER MANIFEST CAPTURE** | 3.11.8 | 118 | — | **D** | AudioSep-Hive PAD — closed |
| `.venv-basic-pitch` | ~~0.58 GB~~ **DELETED AFTER MANIFEST CAPTURE** | 3.11.8 | 54 | — | **D** | Basic Pitch harmonic candidate — evaluated, not adopted |
| `.venv-clap` | ~~4.95 GB~~ **DELETED AFTER MANIFEST CAPTURE** | 3.12.10 | 82 | — | **D** | CLAP zero-shot semantic — closed |
| `.venv-djtagger-wsl` | ~~0.72 GB~~ **DELETED AFTER MANIFEST CAPTURE** | 3.11 (WSL) | 17 | — | **D** | DJ Tagger benchmark — closed (Global Rating) |
| `.venv-drumsep` | ~~0.38 GB~~ **DELETED AFTER MANIFEST CAPTURE** | 3.12.10 | 27 | — | **D** | DrumSep probe — closed bake-off |
| `.venv-jointist-poc` | ~~0.27 GB~~ **DELETED AFTER MANIFEST CAPTURE** | 3.11.8 | 88 | (vendored fallback) | **D** | Jointist candidate — evaluated, not adopted |
| `.venv-madmom-chords` | ~~0.19 GB~~ **DELETED AFTER MANIFEST CAPTURE** | 3.13.5 | 3 | — | **D** | madmom chord probe — closed harmonic research |
| `.venv-madmom-infer` | ~~0.19 GB~~ **DELETED AFTER MANIFEST CAPTURE** | 3.13.5 | 3 | ✅ `requirements-madmom-infer.txt` | **D** | madmom beat/downbeat — timing-validation trail |
| `.venv-mert` | ~~4.83 GB~~ **DELETED AFTER MANIFEST CAPTURE** | 3.12.10 | 51 | — | **D** | MERT embeddings — closed (Global Rating) |
| `.venv-openl3` | ~~1.0 GB~~ **DELETED AFTER MANIFEST CAPTURE** | 3.11.8 | 40 | — | **D** | OpenL3 embeddings — research-only/blocked |
| `.venv-vm-vocal` | ~~1.91 GB~~ **DELETED AFTER MANIFEST CAPTURE** | 3.11.8 | 56 | — | **D** | Earlier vocal-model exploration, superseded by svad-keums |
| `.venv-yourmt3-poc` | ~~4.99 GB~~ **DELETED AFTER MANIFEST CAPTURE** | 3.11.8 | 60 | (vendored fallback) | **D** | YourMT3+ candidate — closed (0/3 improved) |
| `.venv-clap-poc` | 5.16 GB (present, deferred) | 3.11.8 | 81 | — | **D+E** | Duplicate of `.venv-clap` (older torch/CUDA pin) |
| `.venv-mert-peak` | 5.01 GB (present, deferred) | 3.11.8 | 45 | — | **D+E** | Duplicate of `.venv-mert` (different torch/CUDA pin, Peak POC) |
| `.venv-allinone` | 0.011 GB (present, deferred) | 3.12.10 | 0 | — | **F** | Empty — abandoned predecessor of `.venv-allinone-infer` |
| `.venv-beatnet` | 0.211 GB (present, deferred) | 3.9.13 | 3 | — | **F** | Incomplete — BeatNet package itself never installed |

**Original total: 22 environments, ≈48.7 GB. After Phase 3 (2026-09-17):
9 environments remain, ≈18.49 GB — ≈30.21 GB reclaimed.** Deleted entries
above retain their captured metadata for historical reference; their
manifests at `docs/venv-manifests/<name>.txt` were not deleted.

Classification key: **A** Productive required · **B** Frozen required ·
**C** Legacy required (none found in this pass) · **D** Research closed ·
**E** Duplicate/redundant · **F** Unknown/insufficient evidence.

---

## Key findings

1. **Two venvs are genuinely load-bearing for the live product**, not just
   research: `.venv-svad-keums` (hardcoded in
   `scripts/analyze_new_library_track_v1.py` as the Vocal-evidence
   specialist; the pipeline raises `StageFailed` if it's missing) and the
   main `.venv` itself. Neither may be touched without breaking the active
   New Official Library pipeline.
2. **`.venv-rekordbox-audit` is small (0.10 GB) but structurally critical**:
   it is the *only* environment with `pyrekordbox` installed anywhere in
   the repo. Every Rekordbox script — from the purely read-only auditors to
   the guarded live-write cluster (`write_materialized_memory_cues_v1.py`,
   `run_mvp_live_write_rezident_v1.py`, etc.) — runs under this one venv.
   Size is not a proxy for importance here.
3. **`.venv-beatthis` and `.venv-vocal-separation` are required to
   reproduce a closed-but-preserved investigation**, not disposable
   research debris: both are the out-of-process workers behind
   `output/bass_quality_diagnostic_v1/`, which `CLAUDE.md` explicitly says
   must be preserved as-is. Deleting these venvs wouldn't touch the
   preserved output, but would make that investigation unreproducible.
4. **Confirms the "V1 fallback is intentional" contract literally**:
   `src/beat_anchor.py`'s in-process `_beat_this_probabilities()` imports
   `beat_this` directly, but the main `.venv` does not have `beat-this`
   installed (confirmed via its `pip freeze`) — so under normal production
   execution, Anchor V2's BeatThis refinement leg always raises
   `ModuleNotFoundError` and falls back to the V1 lattice, exactly as
   `CLAUDE.md` describes. `.venv-beatthis` is only exercised by explicit
   research/diagnostic scripts that call it out-of-process.
5. **Two clear duplicate pairs**: `.venv-clap` / `.venv-clap-poc` (same
   closed CLAP branch, different torch/CUDA pin) and `.venv-mert` /
   `.venv-mert-peak` (same closed MERT/Global-Rating branch, different
   pin). Both pairs are already closed research, so the "duplicate" framing
   only affects how much of the ~10GB combined could eventually be
   trimmed to one env each.
6. **Two venvs show no real payload**: `.venv-allinone` (0 packages besides
   pip — an abandoned predecessor of `.venv-allinone-infer`) and
   `.venv-beatnet` (only Cython/numpy/scipy build deps; BeatNet itself was
   never installed). Both are effectively inert.
7. **Only 3 of 22 have a root-level requirements file** (`.venv`,
   `.venv-beatthis`, `.venv-madmom-infer`). Two more (`.venv-jointist-poc`,
   `.venv-yourmt3-poc`) have a *vendored upstream* `requirements.txt` under
   `experiments/` that could serve as a fallback reconstruction path. The
   other 17 have no requirements file anywhere — their exact dependency
   graph now exists only in each venv's own `pip freeze`, which this audit
   has captured into `docs/venv-manifests/`.

---

## Special-attention environments (per task instructions)

- **`.venv-svad-keums`** — see finding 1 above. **A. PRODUCTIVE REQUIRED.**
- **Singing Voice Detection / Vocal**: `.venv-svad-keums` (productive) and
  `.venv-vm-vocal` (an earlier, superseded exploration of the same problem
  space — **D**, not a live duplicate of svad-keums since it predates the
  adoption decision and was never wired into the pipeline).
- **DrumSep**: `.venv-drumsep` — **D**, closed bake-off only.
- **Demucs**: no dedicated `.venv-demucs`; `demucs-infer` appears bundled
  inside `.venv-allinone-infer` (**D**, blocked candidate) and
  `audio-separator` (which itself wraps multiple separation backends)
  inside `.venv-vocal-separation` (**B**, frozen-required worker).
- **PSSI**: no dedicated venv — `scripts/study_pssi.py`,
  `scripts/_investigate_pssi_v1.py` run under the main `.venv` (guardrail:
  "Do not use PQTZ/PSSI/ANLZ as production inputs" — evidence-gathering
  only, no specialist runtime needed).
- **Low-end / bass-swap research**: `.venv-beatthis` +
  `.venv-vocal-separation` — both **B. FROZEN REQUIRED** (see finding 3).
- **Energy experiments** (`rhythmic_energy_v1.py`,
  `track_energy_poc_v1.py`): run under the main `.venv` (`librosa`/`numpy`
  cover this), no dedicated specialist venv.

---

## Reproducibility

Every environment now has a manifest at
`docs/venv-manifests/<venv-name>.txt` containing: exact path, size, Python
version, full `pip freeze` (or `.dist-info` package list for the one venv
that can't run `pip freeze` from this host), the requirements/lockfile
situation, every reference found in the repo, approximate last-modified
date, known purpose, and classification. No environment was modified to
produce these — the manifest is a snapshot, not a new lockfile. **No
productive `requirements-*.txt` was created this turn** — the manifests
are inventory records, not yet promoted to install-time contracts, per
the instruction not to assume reconstructability without a human sign-off.

---

## Candidates for future action (not executed this turn)

### KEEP (do not touch without separate, explicit approval)
`.venv`, `.venv-svad-keums`, `.venv-rekordbox-audit`, `.venv-beatthis`,
`.venv-vocal-separation` — 8.09 GB combined. Covers classes A and B.

### ARCHIVE FIRST (capture `pip freeze` — already done in this pass — before
ever considering removal; still class D, but with no dedicated requirements
file previously, so the manifest is now the only reconstruction record)
`.venv-allinone-infer`, `.venv-audiosep-hive`, `.venv-basic-pitch`,
`.venv-clap`, `.venv-djtagger-wsl`, `.venv-drumsep`, `.venv-jointist-poc`,
`.venv-madmom-chords`, `.venv-mert`, `.venv-openl3`, `.venv-vm-vocal`,
`.venv-yourmt3-poc` — ≈28.3 GB combined (conservative recovery estimate;
see below).

### SAFE TO DELETE LATER (once the corresponding manifest/requirements is
confirmed sufficient by a human, and only after this turn's "do not delete"
instruction is separately lifted)
- `.venv-clap-poc` (dup of `.venv-clap`) — 5.16 GB
- `.venv-mert-peak` (dup of `.venv-mert`) — 5.01 GB
- `.venv-vm-vocal` (superseded by `.venv-svad-keums`, already listed above
  under ARCHIVE FIRST since it's also class D — mentioning again here as
  the lowest-regret member of that list) — 1.91 GB
- `.venv-allinone` (empty, 0 real packages) — 0.014 GB
- `.venv-beatnet` (incomplete, BeatNet never installed) — 0.21 GB
- `.venv-madmom-infer` has its own requirements file already — lowest-risk
  member of the ARCHIVE-FIRST list if disk pressure forces a choice.

### Potential space recovery
- **Conservative** (only the 12 unambiguous, non-duplicate, non-empty
  RESEARCH CLOSED envs, each independently justified by a written closed
  conclusion in `CLAUDE.md`/`CODEX_CONTEXT.md`): **≈28.3 GB**
  (`.venv-allinone-infer` 4.9 + `.venv-audiosep-hive` 5.31 +
  `.venv-basic-pitch` 0.58 + `.venv-clap` 4.95 + `.venv-djtagger-wsl` 0.72 +
  `.venv-drumsep` 0.38 + `.venv-jointist-poc` 0.27 +
  `.venv-madmom-chords` 0.19 + `.venv-madmom-infer` 0.19 + `.venv-mert`
  4.83 + `.venv-openl3` 1.0 + `.venv-yourmt3-poc` 4.99).
- **Aggressive** (conservative list + both duplicate pairs +
  the two empty/incomplete envs): **≈40.6 GB**
  (conservative 28.3 + `.venv-clap-poc` 5.16 + `.venv-mert-peak` 5.01 +
  `.venv-vm-vocal` 1.91 + `.venv-allinone` 0.014 + `.venv-beatnet` 0.21).
- **Minimum required footprint that must remain**: **≈8.09 GB**
  (`.venv` 0.45 + `.venv-svad-keums` 1.91 + `.venv-rekordbox-audit` 0.10 +
  `.venv-beatthis` 0.73 + `.venv-vocal-separation` 4.9).

None of this is executed or scheduled this turn — these are sizing
estimates for a future, separately-approved deletion phase.

---

## Dependency consolidation (proposal only, conservative)

No cross-framework merging is proposed (torch-based envs are never
proposed to merge with tensorflow-based envs, and differing CUDA/torch
pins are not assumed compatible with each other). Candidates, in order of
confidence:

1. **`.venv-madmom-chords` + `.venv-madmom-infer`** — highest-confidence
   candidate. Both are minimal (3 packages: madmom-infer + numpy + scipy),
   both closed, both serve the same harmonic/timing research family. The
   only difference is the `madmom-infer` source (a specific git commit vs.
   pypi `0.2.0`). Before consolidating, a human should confirm both refs
   produce identical results on the same input — if so, one env (probably
   `.venv-madmom-infer`, since it already has a requirements file) could
   cover both future needs.
2. **`.venv-clap` + `.venv-clap-poc`** — same purpose, same closed branch,
   differ only in torch/CUDA pin (2.11.0+cu128 vs 2.5.1+cu121). Since CLAP
   is closed, consolidation only matters if the repo wants to keep *one*
   reproducible CLAP environment for the historical record rather than
   two — recommend keeping the newer (`.venv-clap`) and archiving the
   older's manifest only, not its 5GB payload, once approved.
3. **`.venv-mert` + `.venv-mert-peak`** — same pattern as above (same MERT
   family, same closed Global Rating branch, different torch/CUDA pin).
   Same recommendation: keep one, archive the manifest of the other.
4. **`.venv-vm-vocal` into `.venv-svad-keums`'s lineage** — NOT a true
   consolidation candidate despite the shared tensorflow/keras problem
   space, because `.venv-vm-vocal`'s historical results were produced
   under its own specific package pins; retroactively merging would not
   reproduce prior runs. Only relevant for *future* work, if any, which
   should simply reuse `.venv-svad-keums` since it's already the adopted,
   productive choice.

No other consolidation is proposed — the remaining envs (AudioSep-Hive,
Basic Pitch, DJ Tagger/WSL, DrumSep, Jointist, OpenL3, All-In-One,
YourMT3+, BeatThis, BeatNet, vocal-separation, rekordbox-audit) each have
a genuinely distinct framework/purpose combination with no natural overlap
partner.

## Deleted 2026-09-27 (cleanup batch 4)

Removed `.venv-allinone` (empty), `.venv-beatnet` (incomplete, BeatNet never
installed), `.venv-clap-poc` and `.venv-mert-peak` (closed-research
duplicates), ≈10.4 GB in total. Before deletion no active script, test,
devserver plugin, launcher, or `research_archive/` script referenced them
by path. Their package lists stay in `docs/venv-manifests/` if they ever
need to be recreated. Remaining environments: `.venv`,
`.venv-rekordbox-audit`, `.venv-svad-keums` (app runtime; exact pins in
`requirements-lock-venv*.txt`), `.venv-beatthis`, `.venv-vocal-separation`
(bass-quality investigation reproducibility).
