# Rekordbox sync flow (mandatory)

Principle: **Rekordbox decides where the beats are; the user decides where the bar starts when in doubt; the app never overwrites a user correction.**

1. Import the track into Rekordbox and let it ANALYZE (creates the PQTZ grid). No PQTZ = blocker (`NOT_IN_REKORDBOX` / `NO_GRID`).
2. Run the PHA analyzer (old library summary, or `data/new_library_analysis/<id>/memory_cue_projection.json`). Colour is always derived from `state_bits` (`PRODUCT_STATE_COLOR_BY_BITS`); source labels are ignored.
3. `review_flags.py` (pure) raises doubts in plain Spanish. **blocker** (never written): NOT_IN_REKORDBOX, NO_GRID, NO_CUES, SNAP_FAILED, STATE_BITS_INVALID. **review** (needs the user): PHASE_DISAGREEMENT, SHIFT_AMBIGUOUS (±2 beats / tie), EMPTY_INTRO, LARGE_OFFSET (>50 ms), FEW_CUES (≤2), OVER_LIMIT (>10).
4. Prepare → "Para revisar": the user approves or corrects (bar phase 0..3, shift all cues by bars/beats, move/delete one cue). Decisions persist in `data/review_decisions/<content_id>.json` (`pha_<track_id>` until the track is in Rekordbox, then copied). A re-analysis or a new grid only marks the decision STALE (kept, shown, not writable until re-approved).
5. Preview is mandatory: a write needs a recent preview of the *same* state (fingerprint + decision + resulting cues).
6. Write policy (`rekordbox_sync.py`): review-flagged tracks need an approved/corrected, non-stale decision; blockers never; clean tracks need the user's approval too ("aprobar todos los que no tienen dudas"). Rekordbox must be closed.
6b. **Phrase rule** (automatic, only without a manual decision): the anchor is the bar where the first audible sound falls (must be a `beat_in_bar == 1`); one constant shift (never > 3 pulses) puts ALL cues on bars congruent to the anchor mod 8. Unique shift = `ALIGNED` (high confidence, shown as «Alineado a la frase»); otherwise `PHRASE_UNCERTAIN` / `PHRASE_NO_ANCHOR` and nothing is moved. Reference cues: `tests/golden_cues_v1.json`.
7. Sync applies the decision BEFORE the snap, then snaps each cue to the nearest bar start (`beat_in_bar == 1 + phase`) of the PQTZ grid; guards: empty grid, cue ≥ half a beat away, two cues on one beat. Only "PHA xxx" cues are replaced; manual and hot cues are kept; max 10.
8. Batch = one all-or-nothing transaction: guards → verified backup (hash) → write → pre-commit readback → commit → fresh-session readback (delta 0 vs PQTZ, `beat_in_bar` = decided phase) → `PRAGMA integrity_check` → hash after closing the DB → rest of the DB (DjmdCue/ContentCue of every other content) unchanged by count+hash.
9. Only `rekordbox_sync.py` writes PHA cues; the legacy writers abort unless `PHA_ALLOW_LEGACY_WRITER=1` (`tests/test_rekordbox_pqtz_sync.py` enforces it).
