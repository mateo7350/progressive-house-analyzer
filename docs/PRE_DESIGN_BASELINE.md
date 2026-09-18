# Pre-design functional baseline

**This is the rollback point before the UX/UI redesign.**

- Date: 2026-09-18
- Branch: `pre-design-functional-baseline` (branched from `master` @ `9693ec8`)
- Commit: the tip of `pre-design-functional-baseline` ("Pre-design functional baseline").
  A commit cannot contain its own SHA; resolve it with
  `git rev-parse pre-design-functional-baseline`.

## Functional modules validated (working state)

Library · Discover · Prepare · Mix Trainer Games 1–4 · Settings

## Latest fixes included

- **Waveform lifecycle fix** — `frontend/src/dj-ui/CDJWaveform.tsx`.
- **Upper 3Band mirror / color-composition fix** — same file; the detail
  3-band view is a CDJ-3000-style mirrored envelope per band with the
  cumulative colour composition.

## Verification at checkpoint time

- `tsc -b` (frontend): clean.
- Frontend devserver tests (node + assert, 6 files, 54 cases): all pass.
- Python `unittest discover -s tests` with the repo `.venv` interpreter:
  117 tests, OK (18 skipped). The system Python lacks `librosa`/`soundfile`
  and reports 5 import errors; that is an environment matter, not a code one.

## What is (and is not) in this commit

Included: `main.py`, `src/`, `tests/`, `docs/`, `frontend/` source/config/html,
`scripts/product|rekordbox_readers|rekordbox_writers|frozen_evidence|research_archive`,
requirements files, `CLAUDE.md`, `CODEX_CONTEXT.md`, `frontend/.env.local.example`.

Deliberately NOT committed (remain untracked/ignored on disk, untouched):
venvs, `audio/`, `output/`, `experiments/`, `research/`, `reference/`, `demix/`,
`v1_poc_input/`, `data/` (generated analysis + registry state),
`spec/` (27 MB `.npy`), `third_party/` (embedded git clones),
`frontend/public/` (75 MB test audio + generated JSON), `frontend/design-export/`,
`frontend/node_modules`, `frontend/.env.local`, model weights.
Local runtime state (`data/track_registry.json`, `frontend/public/*`) must be
kept from disk; it is not restorable from this commit.

## Known intentionally deferred items

- 10-cue Memory Cue overflow in `M.O.S. & Michael Simon — Without You`
  (projection-only, no Rekordbox write).
- Bass-swap low-end quality: closed, manual review (see `CLAUDE.md`).
- Global Rating stays manual ★1–★5.
- No Rekordbox `master.db` writes.
- Visual/UX redesign itself (this baseline precedes it).
