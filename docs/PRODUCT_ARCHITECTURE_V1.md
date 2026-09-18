# Product Architecture V1

Status: **design document only.** Nothing described here has been
implemented, moved, or refactored. No files were touched to produce this
document beyond reading the existing repo for grounding.

Scope: this defines the conceptual architecture for the product's next
stage — a personal DJ workflow app with five sections (Library, Discover,
Prepare, Mix Trainer, Settings) — while the current legacy-library batch
(Codex: analysis, H/V/R, Memory Cues, colors, Rekordbox write) keeps
running untouched. See `docs/cleanup_audit_v1_DRAFT.md` and the repo audit
from this same conversation for the file-level classification this doc
builds on.

---

## 1. Product modules

| Module | Responsibility | Depends on |
|---|---|---|
| **Library** | The single registry of every track PHA knows about (old + new), its metadata, and its status. Source of truth for "what tracks exist and what state are they in." | Filesystem, PHA storage (§6) |
| **Discover** | Find new music from external sources (Bandcamp first), preview it, pre-classify it, download it into the New Official Library. | A `DiscoveryProvider` boundary (§10), Library (writes new entries) |
| **Prepare** | Run analysis (beat grid, quadratures, H/V/R, Memory Cues) on a Library track, preview the result, and — only on explicit approval — sync it to Rekordbox. | Library (reads/updates tracks), Rekordbox boundary (§9) |
| **Mix Trainer** | The three existing games. Reads already-analyzed tracks from Library; never writes analysis or touches Rekordbox. | Library (read-only) |
| **Settings** | Paths and preferences every other module reads. | Nothing (leaf module) |

Discover, Prepare, and Mix Trainer never talk to each other directly — they
only talk to Library. This is deliberate: it's what keeps Prepare and Mix
Trainer usable for Old Library tracks that never went through Discover, and
keeps Discover swappable (§10) without the rest of the app knowing.

---

## 2. Track data model

One conceptual `Track` entity, with four field groups. Names are proposals,
not final.

### Identity
```
track_id            internal stable id (not the filename - survives renames/moves)
title
artist
release             album/EP/single name, optional
source              "old_library" | "bandcamp" | "manual_import" | ...
source_url           nullable - Bandcamp release/track URL, etc.
library              "old" | "new_official"   <- which physical library it lives in
audio_path           resolved path (library root + relative path, never a bare absolute string)
```

### DJ metadata
```
rating                1-5, manual (CLAUDE.md's existing Global Rating ★1-5 contract - unchanged)
rekordbox_color
comment               optional
bpm                   see "two BPMs" note in §4
key
duration_seconds
```

### Analysis status
Not a single flag — a status per artifact, because Prepare needs to
distinguish "computed" from "approved" from "written" (see §3). Each entry
carries at least `{status, computed_at}`, some carry more:

```
beat_grid              { status, computed_at, method: "lf_clock_v1" | "anchor_v2" }
quadrature_grid        { status, computed_at }
hvr_timeline           { status, computed_at }            # three_bit_timeline_v1
memory_cue_projection  { status: none|proposed|approved|written, proposed_at, approved_at, written_at }
waveform                { status }                          # ANLZ PWV3/4/5/6/7, Rekordbox-side
pssi                    { status }                          # Rekordbox phrase structure, reference only
half_quadrature_energy  { status, computed_at }             # Mix Trainer's own, Game 3
rekordbox_color         { status: none|proposed|written, written_at }
```

`status` values are consistently `missing | computed | stale | error`
except where a field needs the finer proposed/approved/written distinction
noted above.

### Workflow status
One coarse field that drives which section/tab a track shows up in.
Close to what was proposed, with two additions (`imported`, `error`):

```
discovered → classified → downloaded            (Discover-originated tracks)
                              ↘
                          imported                (Old Library tracks enter here directly)
                              ↓
                          analyzing → analyzed
                              ↓
                          cues_ready (proposed, unapproved)
                              ↓
                          cues_approved
                              ↓
                          rekordbox_synced

                          error (from any state - needs attention, never silently retried)
```

`discovered`/`classified`/`downloaded` only apply to tracks whose `source`
went through Discover. Old Library / manually-imported tracks skip straight
to `imported`. Both paths converge at `analyzing`.

---

## 3. Track lifecycle

```
DISCOVER                         PREPARE
  search                           analysis needed?
    ↓                                ↓
  results                         beat grid + quadratures + waveform
    ↓                                ↓
  prelisten                       H/V/R (hvr_timeline)
    ↓                                ↓
  classify (rating/color/comment) Memory Cue projection (PROPOSED)
    ↓                                ↓
  download → NEW OFFICIAL LIB     preview (in the CDJ screens, same
    ↓                              renderer the trainer already uses)
  add to Library ───────────────────→ ↓
                                   approval (explicit user action)
                                     ↓
                                   Rekordbox sync (WRITTEN)
```

Three states are kept deliberately distinct and none of them implies the
next:

- **analyzed** — beat grid/quadratures/H/V/R exist. Nothing in Rekordbox
  changed.
- **cues_ready / cues_approved** — Memory Cue projection computed
  (`cues_ready`) and then explicitly reviewed and accepted by the user
  (`cues_approved`). Still nothing in Rekordbox changed.
- **rekordbox_synced** — the approved cues (and/or color) were actually
  written. This is the only state that touches Rekordbox.

`analyzed` never auto-advances to `rekordbox_synced`. Every arrow into
`cues_approved` and every arrow into `rekordbox_synced` requires an
explicit user action in the UI — this is the direct extension of the
existing "never write master.db without explicit separate approval" rule
to the whole pipeline, not a new rule.

---

## 4. Data ownership / source of truth

The rule that resolves every case below: **PHA owns a field up until the
point it's written to Rekordbox. After that write, Rekordbox owns that
field; PHA keeps a mirrored, timestamped copy for display and drift
detection, and never silently overwrites Rekordbox again for that field.**

| Data | Owner | Notes |
|---|---|---|
| Audio file (bytes) | Filesystem | PHA stores a path reference (+ optionally a content hash for dedup/integrity), never a copy. |
| BPM / Key computed by PHA's own pipeline (LF Clock/Anchor V2) | **PHA** | Needed because PHA's own quadrature/beat-grid math depends on PHA's own detection, not Rekordbox's. Kept as `pha_computed.bpm/key`. |
| BPM / Key as Rekordbox sees them | **Rekordbox (mirrored)** | Kept as `rekordbox_observed.bpm/key`, read back read-only for display/cross-check. Two fields on purpose — conflating them has historically been a source of confusion in this project (see CLAUDE.md's PQTZ/beat grid caveats). |
| Rating / Color / Comment, before any Rekordbox write | **PHA** | This is literally the Discover classification step — it can exist before a Rekordbox entry does. |
| Rating / Color / Comment, after sync | **Rekordbox**, PHA mirrors | A DJ may tweak color in Rekordbox itself later; PHA re-imports (read-only) to detect drift, never pushes a stale proposal back over a live edit without the user asking to re-sync. |
| Analysis outputs (beat grid, quadrature grid, H/V/R, half-quadrature energy) | **PHA** | Rekordbox has no equivalent concept. |
| Memory Cue **proposals** (pre-write) | **PHA** | Freely regeneratable/editable until approved. |
| Memory Cues **written** | **Rekordbox** (functional), PHA keeps a write record | PHA records what/when it wrote, for audit and drift detection — it does not keep re-deriving and silently overwriting. |
| Waveform (PWV3-7) / PSSI | **Rekordbox** | PHA only ever reads these (already the case today — `Never writes to master.db or any ANLZ file` is in every export script's own docstring). |

---

## 5. Old vs New Library strategy

Two independent libraries, never merged, each tagged on the `Track.library`
field:

- **Old Library** — where it lives today (currently `C:/DJ_Ingestion/` per
  the existing trainer export scripts' hardcoded paths). Read/use only from
  the new app's perspective. Codex's current batch (H/V/R, Memory Cues,
  colors, Rekordbox write) operates entirely here and is out of scope for
  any of this until confirmed done.
- **New Official Library** — a new, clean folder, empty at first, path
  fully configurable (§8), populated going forward only through Discover
  downloads (and optionally a manual "import into New Library" action for
  hand-picked files).

The architecture must not assume Old Library ever disappears: Prepare and
Mix Trainer both key off `Track.library` + `workflow_status`, not off which
literal folder a file sits in. Migrating a track from Old to New later is
just: copy the audio file into the New Library folder, update
`audio_path`/`library`, re-run analysis if desired. Nothing else in the
model has to change to support that, so "retire Old Library" can happen
gradually, track by track, or never, without breaking anything.

---

## 6. Storage strategy

Hybrid, matching a pattern the project already uses successfully for the
trainer (`frontend/public/{quadrature-grid,beatgrid,...}/{track_id}.json`):

- **SQLite** for the Track registry itself: identity, DJ metadata,
  workflow_status, and the analysis-status *pointers* (status + timestamp +
  a path to the actual artifact file). SQLite because at "hundreds to
  thousands of tracks" this needs real queries (`WHERE workflow_status =
  'cues_ready'`, joins between library/status/rating) and needs to never
  silently lose the record of "what we already wrote to Rekordbox" — a
  single `.db` file with real transactions is the right tool, and it's a
  single local file, appropriate for a personal app.
- **Per-track JSON/binary manifests on disk** for the actual analysis
  payloads (beat arrays, quadrature grids, waveform-derived data,
  half-quadrature energy) — large, array-shaped, and already working well
  as flat files today. SQLite stores a path to these, not the arrays
  themselves.

This avoids a risky wholesale migration of the existing per-track JSON
outputs into a database format; it adds one registry layer on top of what
already exists.

---

## 7. Module dependencies

```
                    ┌───────────┐
                    │ SETTINGS  │  (paths, prefs - leaf, read by everyone)
                    └─────┬─────┘
                          │
        ┌─────────────────┼──────────────────┐
        │                 │                  │
  ┌───────────┐     ┌───────────┐      ┌──────────────┐
  │ DISCOVER  │────▶│  LIBRARY  │◀─────│   PREPARE    │
  └───────────┘ new  └─────┬─────┘ read/  └──────┬───────┘
      entries              │        update        │ writes analysis
                            │ read-only            │ artifacts, proposes
                            ▼                       │ + (on approval) syncs
                    ┌───────────────┐               ▼
                    │  MIX TRAINER  │        ┌───────────────┐
                    └───────────────┘        │   REKORDBOX   │
                                              │   (boundary)  │
                                              └───────────────┘
```

Discover → Library is one-directional (adds tracks). Prepare ↔ Library is
read/update (reads a track, writes analysis status back). Mix Trainer →
Library is read-only. Only Prepare ever crosses the Rekordbox boundary.

---

## 8. Configuration / paths

Every path below is a Settings value; none is hardcoded. This directly
replaces today's pattern where `export_*_for_trainer_v1.py` scripts hardcode
`%APPDATA%\Pioneer\rekordbox\master.db`, the ANLZ `share` root, and even a
literal two-track dict pointing at `C:/DJ_Ingestion/...` — that was
acceptable for a trainer POC with two fixture tracks, not for a product.

```
newOfficialLibraryPath     root folder for New Official Library audio
oldLibraryPath              existing Old Library location (read-only, transitional)
rekordboxDbPath              master.db location (auto-detected default, overridable)
rekordboxShareRootPath       ANLZ share root (auto-detected default, overridable)
phaDataPath                  where PHA's own SQLite DB + per-track manifests live
cachePath                    scratch/temp, safe to wipe, regenerable
discovery.<provider>.*       namespaced settings per future provider (empty today)
```

`phaDataPath` is PHA's own storage, separate from either music library
folder — it should not live inside the folder a DJ points Rekordbox at.

---

## 9. Rekordbox boundary

- **Read** (DB6, ANLZ, PQTZ): unrestricted, already the pattern across
  every existing export script (`src/rekordbox_db6_readonly.py`,
  `src/rekordbox_pqtz.py`, the six `export_*_for_trainer_v1.py` scripts).
  No change to this.
- **Write** (colors, Memory Cues, anything touching `master.db` or an ANLZ
  file): requires an explicit user action per track (the `cues_approved →
  rekordbox_synced` transition in §3), and should be the *only* code path
  allowed to write — today write logic is spread across several scripts
  (`correct_rekordbox_memorycue_colors_live_v1.py`,
  `write_rekordbox_quadrature_timing_live_v1.py`,
  `run_mvp_live_write_rezident_v1.py`). Consolidating that into one Rekordbox
  Sync module is a good target for after Codex's batch finishes — not
  something to touch now, just the shape this boundary should eventually
  take.

This is the same "never write without explicit separate approval" rule
CLAUDE.md already states, made structural: there is exactly one place in
the architecture where a Rekordbox write can originate.

---

## 10. Future discovery provider boundary

Discover's UI never talks to Bandcamp directly — it talks to an interface
that Bandcamp (and later, maybe others) implements:

```
DiscoveryProvider
  search(query, filters)            -> DiscoveryResult[]
  getPreviewStreamUrl(result)       -> url          (for the PRELISTEN step)
  download(result, priceChoice)     -> downloaded file, saved under
                                        newOfficialLibraryPath
```

`filters` is where "Progressive / Deep, Simon Vuarambon-adjacent,
prioritize name-your-price" lives conceptually — provider-specific filter
shape, not part of the interface itself.

Everything upstream (Discover's UI, the classify-before-download step, the
"downloaded files land in New Official Library" rule) is written against
this interface, not against Bandcamp specifically. Bandcamp becomes the
first implementation. No Bandcamp-specific technical investigation happened
for this document, per this turn's scope.

---

## 11. What exists today vs. what is new

| Piece | Status |
|---|---|
| `src/beat_clock.py`, `src/beat_anchor.py` | Exists, frozen — reused as-is by Prepare's analysis step. |
| `src/memory_cue_projection.py`, `output/three_bit_timeline_v1/`, `output/memory_cue_projection_v1/` | Exists, frozen (and currently Codex-active) — reused as-is by Prepare. |
| `src/rekordbox_db6_readonly.py`, `src/rekordbox_pqtz.py` | Exists, frozen — this *is* the read side of the Rekordbox boundary (§9) already. |
| `src/rekordbox_memorycue_colors.py` + the `*_live_v1.py` write scripts | Exists — the write side of the Rekordbox boundary (§9), currently scattered, consolidation target for later. |
| Mix Trainer (`frontend/src/mix-trainer/`), its 6 `export_*_for_trainer_v1.py` scripts | Exists, frozen per your earlier instructions — becomes Mix Trainer module as-is, just needs to read from Library's track registry instead of a hardcoded 2-track dict once that registry exists. |
| `frontend/src/App.tsx` (root) | Exists — the closest thing to a Prepare UI today (reads `main.py`'s analysis output); candidate to evolve into Prepare's preview screen. |
| **Track registry (SQLite + status model)** | **New** — does not exist yet in any form. Every pipeline stage today writes its own JSON keyed by track_id into its own `output/` subfolder; nothing unifies them into one Track entity. |
| **Library section (UI)** | **New**. |
| **Discover section + DiscoveryProvider** | **New** — no Bandcamp integration exists today. |
| **Settings section + centralized config** | **New** — today's paths are hardcoded per-script (`%APPDATA%\...`, `C:/DJ_Ingestion/...`). |
| **New Official Library folder** | **New** — does not exist yet; not to be created this turn. |

---

## 12. Migration plan after Codex finishes

Strictly sequenced — each step assumes the previous one is done and
confirmed, and none of this executes until you say Codex is done AND you
separately approve execution:

1. **Physical cleanup** (already audited, paused): move the
   `research_archive/` candidates, resolve the remaining MANUAL REVIEW
   items from the repo audit. Zero interaction with Codex's paths, so it's
   the first thing to actually execute.
2. **Build the Track registry (SQLite) + backfill it read-only** from what
   already exists on disk: scan Old Library, and read the *already-computed*
   H/V/R, Memory Cue projection, and color status Codex produced — import
   them as history (`workflow_status` set to whatever the evidence shows,
   e.g. `rekordbox_synced` for tracks Codex already wrote), never
   recomputed, never re-written.
3. **Wire Library + Settings UIs** against that registry — this is the
   first point the new app becomes usable end-to-end for the Old Library,
   with zero new analysis logic.
4. **Introduce New Official Library path/config** and point Discover's
   download step at it. Old Library keeps working untouched throughout.
5. **Build Discover** with the `DiscoveryProvider` interface, Bandcamp as
   the first (and only, initially) implementation.
6. **Consolidate the Rekordbox write boundary** (§9) into one module, only
   once nothing else depends on the old scattered scripts.
7. **Retire Old Library** — optional, gradual, track-by-track, never
   required by anything above.

Steps 1 and 2 are the only ones that can start immediately once Codex
confirms; everything from step 3 onward is new product implementation, not
covered by this turn's "no implementar" scope.
