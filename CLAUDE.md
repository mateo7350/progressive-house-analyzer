# Claude Code handoff — Progressive House Analyzer

Read `CODEX_CONTEXT.md` first, then `docs/CLAUDE_CODE_MIGRATION_2026-09-15.md`.
The latter is the current handoff; this file is the short operating contract.

## Safe starting position

- Repository: `C:\progressive-house-analyzer` (Windows; broad). Git history
  is real and active: 41+ commits on branch `design-v1`, ending in a
  2026-09-27 checkpoint commit taken before a general cleanup and
  modernization. `data/`, `output/`, and the `.venv*` environments are
  deliberately outside Git (`data/` is backed up separately). Preserve all
  unrelated changes and do not commit, reset, clean, or delete
  environments/outputs automatically.
- `frontend/` (React app + `frontend/devserver/` backend plugins) is the most
  actively developed part of the product, not frozen: product changes there
  are expected when the user asks for them. `src/` remains stable/frozen
  unless the user explicitly asks for a change. The original command-line
  analyzer (`main.py`, `src/features.py`, `src/visualization.py`,
  `src/frontend_export.py`) was removed on 2026-09-27; nothing in the app
  used it (it is still in Git history). Research work belongs in `scripts/`
  and `output/`.
- Never write Rekordbox `master.db` or alter Rekordbox data without explicit,
  separate approval. Prefer the read-only helpers and projection/dry-run
  artifacts.
- Do not install models, download data, or acquire large dependencies without
  explicit authorization. Do not treat an available `.venv` as validated.

## Product boundary

PHA describes a timed map; the DJ interprets it. Do not create automatic mix
recommendations, compatibility percentages, automatic mixing, or hidden final
scores. Keep source evidence, events, functional role, texture, local energy,
and global energy separate. A source stem or GM program is not musical-role
ground truth.

## Current work

None pending. The bass-swap low-end quality investigation (see below) closed
on 2026-09-15 with no productized outcome. No new investigation is open;
do not self-assign one.

## Do not reopen

- Global Rating is manual ★1–★5; automatic exact-star prediction is closed.
- Do not retune/reopen PAD, harmonic numeric/PAD/Chords/Lead role detection,
  CLAP semantic prompts, AudioSep-Hive PAD, AudioSep→YourMT3, transition-FX
  master presence, or the Kick+Bass presence composite.
- Do not invent ON/OFF thresholds, feature fusion, functional roles, or layer
  combinations without a frozen protocol and independent validation.
- **LOW_END_QUALITY_RESEARCH: CLOSED (2026-09-15).** Bass-swap low-end
  quality/strength discovery and correction is closed. Discovery found no
  single generalizable mechanism behind "weak/broken" low-end (level/loudness
  and large drop-events did not separate WEAK vs GOOD; temporal
  instability of the 30–150 Hz band, present in both Kick and Bass stems,
  was the only descriptive separator). Two independent conservative
  correction families were blind-A/B tested on the WEAK pair: full
  low-band (30–150 Hz) dynamics helped `closure` but showed no meaningful
  difference on `coaster`; a Mid/Side low-end stereo-stabilization test on
  `coaster` (dynamics/loudness held constant, stereo metrics improved
  sharply) also showed no meaningful difference. `AUTOMATIC_BASS_CORRECTION:
  CLOSED`; `LOW_END_QUALITY_DETECTION: NOT PRODUCTIZED`; `BASS_SWAP_WEAKNESS:
  MANUAL REVIEW` — the DJ's own listening is the source of truth, not any
  metric here. Do not reopen with new correction families, per-track
  adaptive mastering, tuning of the tested parameters, a classifier, a
  threshold, or batch auto-fix. All diagnostic/correction outputs are
  preserved under `output/bass_quality_diagnostic_v1/` (including
  `correction_test_v1/` and `coaster_stereo_test_v1/`); see
  `docs/CLAUDE_CODE_MIGRATION_2026-09-15.md` for the full record.

## Key facts

- Timing axis: LF Clock V1 plus Anchor V2 global phase correction; V1 fallback
  is intentional. Do not tune Beat-1.
- V1 evidence stays continuous: Vocal, Melody, broad Rhythm/Low-end, and
  Harmonic-background evidence. Only Vocal is relatively strong semantic
  evidence; none of this proves a musical role.
- H/V/R Memory Cue work is projection-only. First run is implicit; a later
  `000` is GREEN (total drop); Vocal-bit boundaries are protected. The current
  10-cue overflow in `M.O.S. & Michael Simon — Without You` is intentionally
  unresolved, with no Rekordbox write.

## First commands / verification

Use the repository's intended Python environment only after checking its
interpreter works in the current shell. Run targeted tests before broad ones,
especially:

```powershell
python -m unittest tests.test_memory_cue_projection_vocal_protection -v
python -m unittest discover -s tests -v
```

If an environment cannot execute, report that fact rather than repairing or
reinstalling it without approval. See the migration document for exact scripts,
outputs, current test status, and handoff chronology.
