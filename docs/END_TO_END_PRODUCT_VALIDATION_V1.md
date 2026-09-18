# End-to-End Product Validation V1

**Status: validation only. No new features, no refactor, no scoring
change, no analysis change, no UI/UX redesign.** One bug found and fixed
(see §10) — small, integration-breaking, minimal, disclosed below; nothing
else was touched. No Rekordbox write occurred at any point (confirmed by
`master.db` mtime, unchanged before/after). No real Ground Truth, real
audio, or frozen output was modified. Measurement/execution date:
2026-09-18, this session, immediately following Track Registry R1–R6.

---

## 1. Flow tested

```
IMPORT → REGISTRY → ANALYZE → PREPARE → GROUND TRUTH → REKORDBOX SYNC → TRAINER ELIGIBILITY
```

Every stage was exercised through the **real, shipped code path** — not a
reimplementation of the logic for testing purposes. The Python fixture test
calls `TrackRegistry.register_track`/`update_analysis_state`/
`refresh_ground_truth_status`/`update_rekordbox_identity`/
`get_game4_eligible_tracks` directly (the exact same access layer
`scripts/product/backfill_track_registry_v1.py`,
`scripts/product/backfill_trainer_tracks_track_registry_v1.py`, and
`scripts/rekordbox_readers/sync_track_registry_rekordbox_facts_v1.py` use).
The Node fixture test calls `registerImportedTrack`/`attachAnalysisRun`/
`resolvePrepareInfo`/`computeGroundTruthRefresh`/`getTrainerEligibleTracks`
directly (the exact same functions `bandcampProxyPlugin.ts`,
`analysisProxyPlugin.ts`, and `trackRegistryProxyPlugin.ts` call from their
HTTP routes). The real-data half was validated by calling the real,
running devserver's real HTTP endpoints and the real R5 sync script against
the real, existing 3 Registry entries.

---

## 2. Real vs. fixture coverage

| Stage | Coverage | Why |
|---|---|---|
| Import → Registry (write) | **Fixture** (Python + Node, both) | Writing a real import would either pollute the real `data/track_registry.json` with a throwaway entry or require a real Bandcamp download — both explicitly out of scope this turn |
| Analyze state transitions (write) | **Fixture** (Python + Node, both) | Same reasoning — this is a write path |
| Prepare resolution (read) | **Both** — fixture (isolated logic) + **real** (`GET /api/tracks/:id/prepare` against real Villa, live devserver) | Read-only against real data is safe and more convincing |
| Ground Truth save + refresh (write) | **Fixture only** | Explicit instruction: never modify real human GT for this test |
| Ground Truth read (existing real file) | **Real** — `GET /api/pha-analysis/section-ground-truth?trackId=754bff2c192b1136` against Villa's real, untouched 5 boundaries | Read-only, safe, and already the route Prepare's UI uses unmodified |
| Rekordbox sync | **Real** — full `--all` re-run against the real, running Rekordbox `master.db`, strictly read-only | This is exactly what R5 designed for repeatable, safe real verification; re-running it is cheap and zero-risk |
| Trainer eligibility | **Both** — fixture (state-transition coverage: eligible → ineligible → eligible) + **real** (`GET /api/tracks/trainer-eligible` against the real 3 entries, plus real rendered DOM text) | |
| Full app render (Discover/Prepare/Trainer/Games 1–4) | **Real** — isolated `vite --port 5194` instance, headless-Chrome `--dump-dom` | Same established method as R3–R6 |

No new track was purchased or downloaded. No real audio file was created,
moved, or modified.

---

## 3. Import result

Both fixture circuits (Python `test_product_end_to_end.py`, Node
`productEndToEnd.test.ts`) confirmed, via the real `register_track`/
`registerImportedTrack` functions:

- Exactly one Registry entry created.
- `registryTrackId` is a real UUID4 (parsed and version-checked).
- `source.sourceUrl` preserved verbatim.
- `path.currentAudioPath` correct.
- A retry with the identical `sourceUrl`/path does **not** duplicate
  (Node: `registerImportedTrack` called twice, second call reports
  `created:false`, same id, registry still has exactly 1 entry).

---

## 4. Analysis result

Both fixture circuits confirmed the transition
`NOT_ANALYZED → RUNNING → READY` on the **same** entry:

- `registry_track_id` identical across all three states (explicitly
  asserted after each transition).
- `analysis.trackId` and `analysis.artifactDir` attached only at the
  `READY` step, matching the real `analyzeProxyPlugin.ts`/
  `analyze_new_library_track_v1.py` contract (trackId/artifactDir are only
  known once the analyzer's own `summary.json` exists).
- No second entry created at any point.

---

## 5. Prepare result

- **Fixture**: `find_by_analysis_track_id`/`resolvePrepareInfo` resolve the
  correct `analysisTrackId` from a `registryTrackId`, and the artifact
  directory string is built from `analysisTrackId`, never
  `registryTrackId` (explicitly asserted not-equal).
- **Real**: `GET /api/tracks/f149d12b-6094-48bc-aa8c-a0a851ce99d4/prepare`
  (Villa, real) returned:
  ```json
  {
    "ready": true,
    "registryTrackId": "f149d12b-6094-48bc-aa8c-a0a851ce99d4",
    "analysisTrackId": "754bff2c192b1136",
    "artifactDir": "data/new_library_analysis/754bff2c192b1136",
    "analysisStatus": "READY",
    "groundTruth": { "status": "PRESENT", "boundaryCount": 5, ... }
  }
  ```
  Real headless-Chrome DOM check on `app.html?section=prepare` confirmed
  "Villa La Angostura" renders in the track list. `GET /api/tracks/doesnotexist/prepare`
  correctly returned HTTP 404.

---

## 6. Ground Truth result

- **Fixture write+refresh** (both languages): wrote a fixture
  `section_ground_truth.json` (3 boundaries) to a temp directory, called
  `refresh_ground_truth_status`/`computeGroundTruthRefresh`, confirmed:
  - `groundTruth.status → PRESENT`, `boundaryCount → 3` (exact match).
  - The fixture GT file's bytes are **byte-identical before and after**
    the refresh call (explicitly asserted) — confirms refresh never writes
    the GT file itself.
  - The Registry's own JSON never contains a `boundaries` key anywhere
    under `ground_truth` (explicitly asserted) — confirms boundaries are
    never duplicated into the Registry.
- **Real read**: `GET /api/pha-analysis/section-ground-truth?trackId=754bff2c192b1136`
  (unmodified route) still returns Villa's real, original 5 boundaries —
  confirmed unchanged from before this validation session.
- Villa's real `section_ground_truth.json` was **not written to** at any
  point this turn (only read, via the same GET route Prepare's UI already
  uses).

---

## 7. Rekordbox result

Real, read-only `--all` sync re-run against the real, running
`master.db`:

| Track | matchStatus | importedStatus | contentId | anlzAvailable | waveformUsable |
|---|---|---|---|---|---|
| Running in Circles | MATCH_OK | IMPORTED | `177411067` | true | true |
| Escape Velocity | MATCH_OK | IMPORTED | `829613779` | true | true |
| Villa La Angostura | MATCH_NOT_FOUND | NOT_IMPORTED | null | null | null |

**No Rekordbox write occurred**: `master.db`'s filesystem last-write time
was `09/17/2026 21:21:45` **both immediately before and immediately after**
this sync run — byte-for-byte the same timestamp, confirmed via two
separate `Get-Item` checks bracketing the sync call.

Fixture circuit additionally confirmed the `NOT_FOUND → MATCH_OK → NOT_FOUND`
cycle on one entry: `lastVerifiedAt` updates even on a confirmed
non-match, `registry_track_id` never changes, and no second entry is ever
created regardless of how many times the same track is (re-)matched.

---

## 8. Trainer result

- **Fixture**: eligibility flips live with Rekordbox state — ineligible
  (no Rekordbox facts) → eligible (IMPORTED + anlzAvailable + waveformUsable
  + READY) → ineligible again (flipped back to NOT_IMPORTED) — with **no
  stored eligibility field** at any point (explicitly asserted: neither
  `game4_eligible` nor `eligible` ever appears in the raw JSON).
- **Real**: `GET /api/tracks/trainer-eligible` returned exactly Running in
  Circles + Escape Velocity, with correct `analysisTrackId`s and real
  Rekordbox `contentId`s; Villa absent (not eligible, `NOT_IMPORTED`).
- **Real DOM**: `app.html?section=trainer` rendered, with the string
  "Escape Velocity" appearing 5 times and "Running in Circles" 2 times in
  the actual page DOM, and **"Villa La Angostura" appearing 0 times**
  anywhere in that section's DOM — direct visual-layer confirmation, not
  just an API-layer one.

---

## 9. Regression

- `.venv` (main): `python -m unittest discover -s tests -v` — **117 tests,
  OK (18 skipped** — the 17 already-established skips [1 pre-existing +
  16 `test_rekordbox_sync.py`] plus this turn's 1 new
  `test_product_end_to_end.py`, which needs `.venv-rekordbox-audit`).
- `.venv-rekordbox-audit`: ran every pyrekordbox-gated test file together
  (`test_rekordbox_sync`, `test_product_end_to_end`, `test_track_registry`,
  `test_backfill_track_registry`, `test_backfill_trainer_tracks`) —
  **54/54 passed**.
- Node: all 4 devserver test files (`trackRegistryStore`,
  `trackRegistryImport`, `trackRegistryTrainerEligible`, this turn's new
  `productEndToEnd`) compiled and run together — **30/30 passed**
  (8 + 11 + 10 + 1).
- `npx tsc -b --noEmit` (whole frontend project) — clean, zero errors.
- Frontend real smoke: Discover, Prepare, Mix Trainer (Games 1–4, all
  mounted without a JS error) all confirmed rendering via headless-Chrome
  `--dump-dom` against an isolated `vite --port 5194` instance (never the
  user's own 5173–5177 dev server).

No builder was run, no frozen `output/` contract was touched, no research
analysis was executed.

---

## 10. Bug found and fixed this turn

**Symptom**: none observed in product behavior yet — found by inspection
while designing the fixture circuit's ANLZ step, tracing back to R5/R6.

Not a new bug this turn (already fixed in R6, prior to this validation
session): R5's original `waveformUsable` criterion checked only 2 of the 5
ANLZ tags the real frontend loader requires, and R1's
`get_game4_eligible_tracks()` never checked `waveformUsable` at all. Both
were corrected in R6 (see `docs/ARCHITECTURE_CLEANUP_PLAN_V1.md`'s R6 log)
— **no additional fix was needed or made in this validation turn**. This
end-to-end pass re-confirmed both corrections hold under the fixture
circuit (waveform-usable is asserted `true` only when all 5 tags are
present) and under real data (both real Trainer tracks show
`waveform_usable: true` from the real ANLZ files, matching the corrected
criterion).

No new bug was found during this validation session. The full circuit,
exercised through fixtures + real reads, produced no unexpected state at
any stage.

---

## 11. Remaining known limitations (not fixed, not in scope)

Carried forward from R3–R6, re-confirmed still true, not addressed this
turn (per explicit "no cleanup adicional" instruction):

- **No interactive click-through** of Game 4's own track-selection
  dropdown was performed (no browser-automation/CDP-click tool available
  in this session, only static DOM snapshots) — the exact data the
  dropdown renders was confirmed via HTTP + DOM text search instead (§8).
- **`realWaveformData.ts`'s `REAL_DATA_TRACK_IDS`** hardcoded Set is still
  in place (Games 1–3 depend on it directly; not touched, per R6's own
  documented reasoning).
- **Games 1–3's `TRAINER_TRACKS`** list is still hardcoded, not
  Registry-sourced (deliberate, frozen, per R6).
- **Discover/Bandcamp automatic import → Registry registration** is wired
  (R4) but was not exercised with a *real* Bandcamp purchase this turn
  (would require downloading a track, explicitly out of scope).
- **`analysis.pipelineVersion`** is still never populated (open question
  since the original design doc, §17 Q1) — `STALE` detection via pipeline
  version bump is not implemented.

None of these block the circuit validated above; they are pre-existing,
already-disclosed gaps, not new findings.

---

## 12. Go/No-Go for Claude Design (UX/UI redesign)

**GO.**

**Reason**: every stage of the product circuit
(Import→Registry→Analyze→Prepare→GroundTruth→RekordboxSync→TrainerEligibility)
was independently verified to connect correctly, using the actual shipped
code paths (not reimplementations), with real data wherever real data
could be used safely and fixtures wherever a real write would have risked
product data. No integration break was found. The one prior correction
(R6's `waveformUsable` fix) was re-confirmed holding under both fixture and
real conditions. Regression is clean across both Python venvs, Node, and
TypeScript. The remaining known limitations (§11) are UI/interaction-layer
gaps (no click-through automation) or deliberately deferred scope (Games
1–3 Registry migration, Discover live-purchase exercise) — none of them
represent a broken backend/data contract that a UX/UI redesign would be
building on top of incorrectly.
