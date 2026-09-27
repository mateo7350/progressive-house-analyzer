# Path defaults audit V1 (2026-09-27)

## The pattern

A default argument such as `directory: Path = DECISIONS_DIR` is evaluated once, when Python imports the module.
Pointing the module constant at a temp folder afterwards changes nothing, so a test (or any caller) that forgets
to pass the path silently reads or writes the user's real files. This happened in practice: a test overwrote
`data/vocal_answers/labels_export.csv`, and another left fake reports in `output/delete_track_v1/` on every run.

## Fixed: resolved at call time

Every parameter below now defaults to `None`, and the function looks up the module constant when it runs. App
behavior is unchanged: the constants still point at the real `data/`, `output/` and Rekordbox `master.db`.

| Module (`scripts/rekordbox_writers/`) | Constant(s) | Helper | Commit |
|---|---|---|---|
| `vocal_questions.py` | `ANSWERS_DIR` | `answers_dir()` | `33a1a0b` |
| `review_decisions.py` | `DECISIONS_DIR` | `decisions_dir()` | `758d579` |
| `forgotten_tracks.py` | `FORGOTTEN_PATH` | `forgotten_path()` | `758d579` |
| `track_libraries.py` | `STORE_PATH` | `store_path()` | `758d579` |
| `delete_track_v1.py` | `DB`, `OUT_DIR`, `DELETE_LOG`, `DEFAULT_REGISTRY_PATH` (+ the three above) | `_or_current()` | `33a1a0b`, `758d579` |
| `rekordbox_sync.py` | `DB` (master.db) in `run_dry_run()` / `run_write()` | `db_path_or_default()` | this change |

Regression tests that call these functions without any path and assert that the real files are untouched:
`tests/test_vocal_audio_endpoint.py`, `tests/test_delete_track_v1.py` and `tests/test_rekordbox_sync_default_db.py`.
The last one guards every open, hash and backup copy of the database and refuses any path outside its temp folder
before doing anything, so it is safe to run even if the bug returns. It was run against the pre-fix code in an
isolated copy of the repo (with `APPDATA` redirected to an empty fake folder) and failed there as expected.

## Reviewed and accepted as low risk (read-only, left as they are)

These still bind their default paths at import time. They only read files: no writes in them or in the helpers
they call (`_cue`, `_first_beat_ms`, `_read_json`). Revisit if any of them ever starts writing.

| Function | Default(s) | Reads |
|---|---|---|
| `rekordbox_sync.plans_from_old_library` | `OLD_LIBRARY` | `output/.../summary.json` |
| `rekordbox_sync.plans_from_old_library_all` | `OLD_LIBRARY` | `output/.../summary.json` |
| `rekordbox_sync.plans_from_dev_projection` | `DEV_PROJECTION`, `DEV_WRITE_PLAN` | frozen projection outputs |
| `rekordbox_sync.plans_from_new_library` | `NEW_LIBRARY` | `data/new_library_analysis/` |
| `vocal_questions.old_contexts` | `LIBRARY` | old-library vocal outputs |
| `vocal_questions.new_contexts` | `NEW_LIBRARY` | `data/new_library_analysis/` |

Scope of the scan: `scripts/product`, `scripts/rekordbox_readers`, `scripts/rekordbox_writers` and `src/`.
`scripts/frozen_evidence/` and `scripts/research_archive/` were deliberately not scanned.
