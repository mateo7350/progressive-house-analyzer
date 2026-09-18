# Track Registry V1 — Design Document

Status: **design only. Nothing in this document is implemented.** No file was
moved, no code was changed, no Rekordbox access occurred, no analysis was
regenerated, `section_ground_truth.json` was not touched. This builds on the
preliminary proposal in `docs/ARCHITECTURE_CLEANUP_PLAN_V1.md` §10 — it does
not replace it, it replaces the sketch with a full design.

**Revision note (R1 approval, ID scheme): `registryTrackId` uses `str(uuid.uuid4())`
(Python stdlib `uuid`), not ULID.** No ULID dependency exists anywhere in the
repo today (checked `requirements*.txt` and all `docs/venv-manifests/*.txt` —
zero hits), so ULID would have been a new dependency, not a zero-dependency
choice, for a property (creation-time sortability) this design doesn't
otherwise need — `timestamps.registeredAt` already covers "when was this
added" for any future sorted listing. Every mention of "ULID" below is
historical (the reasoning that led to a Registry-generated ID at all, §4,
still holds) — the concrete implementation uses `uuid.uuid4()`. §17 Q0 is
resolved by this note.

**Revision note (this update, corrects §4 and its downstream sections):**
the original version of this document proposed reusing the existing Python
`track_id` (`sha256(sourceUrl or resolved path)[:16]`) verbatim as
`registryTrackId`. That was wrong against this design's own stated
requirement that canonical identity survive file rename, file move, metadata
changes, and Rekordbox import: that hash is only rename/move-stable when a
`sourceUrl` happens to be supplied on every future invocation, and is
path-derived (hence rename/move-**unstable**) whenever it isn't — and even
when stable, it conflates *identity* with *origin* (a URL), which is a
different concept with a different lifecycle. §4, §6, §12.1, and §13 are
corrected below: `registryTrackId` is now a Registry-generated, content- and
origin-independent ID; the existing sha256 hash is retained, unchanged, as
`analysis.trackId` — an alias pointing at the existing, un-renamed
`data/new_library_analysis/<hash>/` directory. No other section of this
document changes.

This document is grounded in a read-only code audit performed this turn
(Explore subagent, full report retained in session context) across:
`scripts/product/analyze_new_library_track_v1.py`,
`data/new_library_analysis/754bff2c192b1136/`,
`frontend/devserver/{analysisProxyPlugin,bandcampProxyPlugin}.ts`,
`frontend/src/prepare/{newLibraryScan,SectionGroundTruthEditor}.tsx`,
`frontend/src/discover/bandcampDiscoveryProvider.ts`,
`frontend/src/mix-trainer/{shared/gameData,data/realWaveformData,data/halfQuadratureGridData,games/game4/fullMixPlanningData}.ts`,
`src/rekordbox_db6_readonly.py`, `scripts/rekordbox_writers/*`,
`v1_poc_input/*.xml`. File:line citations below come from that audit.

---

## 1. Problem Statement

Track identity is currently invented independently, in at least four
disconnected namespaces, by every surface that touches a track:

1. **Python New Library `track_id`** — `sha256(sourceUrl or audio_path)[:16]`,
   computed in `track_id_for()` (`scripts/product/analyze_new_library_track_v1.py:94-100`).
   This names every artifact directory under `data/new_library_analysis/<id>/`.
2. **Frontend Prepare `identity.id`** — the raw `audioPath` string
   (`frontend/src/prepare/newLibraryScan.ts:60`, comment: *"filesystem path is
   stable and unique — no registry yet"*). This is a different value than (1)
   whenever a `sourceUrl` was used to compute (1), which is the normal case.
3. **Mix Trainer ad hoc slugs** — hand-typed strings like
   `'running_in_circles'`, `'escape_velocity'`, used as keys into static
   `frontend/public/{beatgrid,quadrature-grid,pssi-boundaries,rekordbox-data,half-quadrature-grid}/<id>.json`
   files, with zero relationship to (1) or (4).
4. **Rekordbox `DjmdContent.ID`** (`ContentID`) — resolved only by exact
   `FolderPath` string match (`src/rekordbox_db6_readonly.py:41-54`), with no
   code path anywhere converting a New Library `track_id` into a `ContentID`
   or vice versa.

**Confirmed concrete bug from the audit**: Prepare's own ground-truth lookup
(`SectionGroundTruthEditor.tsx:57`, `?trackId=<audioPath>`) uses namespace
(2), but the file it needs to find (`section_ground_truth.json`) lives under
namespace (1)'s hash directory. Driving the real UI today would 404. The one
`section_ground_truth.json` that exists was written directly against the
hash-named directory (its `annotator` field literally reads
`"test-authoring-for-game4-verification"`), not produced by the real flow.

The Track Registry exists to give every surface **one place to resolve "what
track is this"** and **one place to ask "what state is it in"**, without
becoming a fifth competing identity space, without duplicating any of the
large artifacts it indexes, and without requiring Rekordbox or the Python
analyzer to change how they already name things.

---

## 2. Current Identity Audit — summary

| Surface | Identifier | Computed from | Stable across rename/move | Depends on | Mutable |
|---|---|---|---|---|---|
| Python analyzer `track_id_for()` (`analyze_new_library_track_v1.py:94-100`) | `track_id` = sha256(basis)[:16] | `sourceUrl` if present, else resolved absolute `audio_path` | YES if `sourceUrl` given · **NO** if path-only (renaming the file with no URL silently starts a new, empty output tree) | URL preferred, else path. Never audio bytes. | No (deterministic re-derivation, not stored as mutable state) |
| `data/new_library_analysis/<id>/summary.json` | `track_id` field + dir name | same as above | same | same | Effectively append-only per stage cache |
| `analysisProxyPlugin.ts` GET/POST ground-truth & memory-cue routes (`:129-213`) | client-supplied `trackId` query/body param, trusted verbatim as a directory name | whatever the caller sends | N/A — server never validates it | caller's choice | N/A |
| `bandcampProxyPlugin.ts` import (`:589-679`) | none computed — `audioPath` (destination file) + sidecar `.pha.json`'s `sourceUrl` | file path + sidecar JSON | NO (path is the join key) | path, URL | audioPath changes if file moves |
| Prepare `identity.id` (`newLibraryScan.ts:60`) | raw `audioPath` string | filesystem scan | **NO** | path | Yes, any move breaks it |
| Discover (Bandcamp) | `releaseUrl`/`sourceUrl` (persistent) + Bandcamp's own numeric `trackId` (embed-only, `bandcampDiscoveryProvider.ts:267`) | Bandcamp page URL / Bandcamp API | URL: YES | URL | No |
| Mix Trainer (`gameData.ts:69-70`, `fullMixPlanningData.ts:39-48`) | hand-typed slugs (`running_in_circles`, `escape_velocity`) + one copy-pasted sha256 hash | hand-authored TS literal | YES (never regenerated) but arbitrary, not derived | nothing programmatic | Manual edit only |
| Rekordbox `master.db` | `DjmdContent.ID` (`ContentID`) | Rekordbox internal; resolved via exact `FolderPath` match | `ContentID` itself: YES · the FolderPath *lookup*: NO (breaks on rename/move) | path (for resolution) | Rekordbox-owned, read-only from here |
| `v1_poc_input/*.xml` (legacy) | Rekordbox XML `TrackID` + `Location` (file://) | Rekordbox's own XML exporter | `TrackID`: YES · `Location`: NO | path (Location) | External tool, read-only |

### `754bff2c192b1136` — exact determination

- **How generated**: `hashlib.sha256(source_url.strip()).hexdigest()[:16]` —
  confirmed via `summary.json`'s own `source_url` field
  (`https://barmelodia.bandcamp.com/track/villa-la-angostura-3`), which is
  non-empty, so the URL branch was taken, **not** the path branch.
- **Depends on path?** No, for this specific track (URL branch taken). Would
  depend on path only if `sourceUrl` were ever empty for a given run.
- **Depends on audio bytes?** No — never has, for any track. Content is never
  hashed anywhere in the current pipeline.
- **Changes if the file is renamed/moved?** No, as long as future re-runs are
  invoked with the same `sourceUrl`. It *would* change if the same file were
  ever re-run with no `sourceUrl` supplied.
- **Apt as permanent primary key?** Conditionally yes — see §4.

---

## 3. Design Principles

- The Registry is an **index / control plane**, not a database of record for
  anything it points to. It never stores waveform, stems, H/V/R timelines,
  boundaries, or a Rekordbox mirror — those stay exactly where they are today.
- **Reuse the existing `track_id` convention as the primary key**, rather than
  inventing a fifth identity space. The sha256-of-(URL-or-path) scheme is
  already the namespace every Python artifact and the one real
  `section_ground_truth.json` use. Inventing a new ID would require migrating
  those, which is out of scope and against `CLAUDE.md`'s "do not touch frozen
  outputs" boundary.
- **Prefer deriving over storing** wherever a fact can be computed on read from
  an artifact that already exists, to avoid a second copy that can drift.
  Cache only what's expensive or slow to recompute (e.g. a Rekordbox lookup),
  and always timestamp cached facts so staleness is visible, never assumed.
- **Simple, explicit, inspectable, recoverable** over generic/distributed. This
  is a single-user local tool with hundreds to low-thousands of tracks, not a
  multi-tenant service.
- **Narrow write ownership.** Each surface may only write the fields it's
  authoritative for (§9); nothing gets a generic "set any field" API.
- No phase of this design authorizes touching Rekordbox, `master.db`,
  `section_ground_truth.json`, or any analysis artifact. The Registry only
  ever reads them to populate cached/derived fields, and only writes its own
  file.

---

## 4. Canonical Track Identity

### 4.0 Six different concepts, six different lifecycles

Before choosing a primary key, separate what was being conflated in the
original draft:

| Concept | Question it answers | What answers it today | Lifecycle |
|---|---|---|---|
| **Identity** | Which logical Registry record is this? | Nothing, today — this is what `registryTrackId` must provide | Must never change, ever, for the life of the entry |
| **Content signature** | Are these the same audio bytes? | Nothing today (no hashing exists) | Changes only if the audio itself changes |
| **Location** | Where is the audio right now? | `audioPath` (Prepare), `FolderPath` (Rekordbox) | Changes on every rename/move |
| **Origin** | Where/how did we acquire it? | `sourceUrl` (Bandcamp) | Fixed at acquisition, but is a fact *about* the track, not the track itself |
| **Analysis identity** | Which existing artifact directory belongs to it? | The Python `track_id` hash | Fixed once analysis has run, but computed from origin-or-location (see above) |
| **Rekordbox identity** | Which external Rekordbox record belongs to it? | `DjmdContent.ID` | Owned entirely by Rekordbox, external |

A single hash cannot serve as both **identity** (needs to never change) and
**analysis identity** (is, by construction, derived from **origin** or
**location** — two things that are each allowed to change or simply not
exist). That was the contradiction. The fix is to stop asking one field to
do both jobs.

### 4.1 `registryTrackId` — corrected decision

**Decision: `registryTrackId` is a new, Registry-generated, immutable
identifier — `str(uuid.uuid4())`, Python stdlib, no new dependency, no
coordination required, no collision risk at this scale — assigned exactly
once, at `registerTrack()`, and never recomputed from anything.** (An
earlier revision of this section recommended ULID for creation-time
sortability; superseded at R1 approval — no ULID dependency exists anywhere
in this repo, and `timestamps.registeredAt` already covers "when was this
added," so plain UUID4 gives the same identity guarantee with zero new
dependency. See the revision note at the top of this document.) It does not depend
on `sourceUrl`, `audioPath`, audio bytes, or any Rekordbox fact — which is
precisely why it can satisfy the stated requirement (survives rename, move,
metadata changes, and Rekordbox import) trivially: it never looks at any of
those inputs in the first place.

The existing Python `track_id` (`sha256(sourceUrl or resolved path)[:16]`) is
**kept, unchanged, un-renamed, as-is** — but demoted from "the identity" to
what it actually is: an **analysis-directory lookup key**, stored as
`analysis.trackId` (§6). `data/new_library_analysis/754bff2c192b1136/` is
never renamed; the Registry entry simply carries a pointer to it.

#### A vs. B vs. C, for this app specifically

| | A. Reuse existing `track_id` as `registryTrackId` (original draft) | B. New Registry-generated ID (`uuid.uuid4()`), existing `track_id` kept as an alias (**recommended**) | C. Content-hash identity |
|---|---|---|---|
| Survives rename/move | Only if `sourceUrl` was supplied *and* continues to be supplied on every future recomputation — **not guaranteed**, and silently fails for manually-added files (no URL) | **Yes, always** — never recomputed from path or URL | Yes, if bytes are truly identical (breaks on re-encode/container change) |
| Survives metadata changes | Yes (basis is URL/path, not metadata) | Yes | Yes (unless hashing includes tags) |
| Survives Rekordbox import | Yes (unrelated) | Yes | Yes (unrelated) |
| Conflates identity with another concept? | Yes — identity is entangled with *origin* (URL) or *location* (path), §4.0 | No — identity is its own thing; origin/location/content are separate fields | Yes — identity becomes *content*, which has its own independent lifecycle (a remaster/re-encode is "the same track" musically but a different hash) |
| Extra mapping needed | None (this was the appeal) | One alias field (`analysis.trackId`) pointing at the existing directory — cheap, one field | Would need the same kind of alias, plus expensive full-file hashing on every registration |
| Cost to compute | Free (already computed by the analyzer) | Free (`uuid.uuid4()` is trivial, no I/O, stdlib) | Expensive — must read every audio file fully; impractical to do at import time for hundreds/thousands of tracks per this app's own stated non-goals (§16) |
| Fitness as a *duplicate detector* | N/A (not its job) | N/A (not its job — deliberately) | Good, but that's a different responsibility than identity (§4.2/§5) |

**Why B and not A**: A was the original, incorrect proposal — it optimized
for "zero extra mapping field" at the cost of failing the one requirement
that was stated as a design goal (rename/move/metadata/Rekordbox-import
stability). The cost of fixing it is exactly one alias field, which the
Registry needs to carry anyway to point at the existing artifact directory.

**Why B and not C**: content hashing is the *correct* tool for the
duplicate-detection problem (§4.2/§5), not for the identity problem. Using it
for identity would mean two mixes/masters of the same track become two
different "tracks," and a container/format change (e.g. WAV → FLAC of the
exact same purchase) silently orphans the entry — the opposite of what
"canonical identity" is supposed to guarantee. It is also the most expensive
option to compute, for no identity benefit. C's real value (detecting
identical bytes at a different path) is retained as a **future, optional
field** (`audioSignature`, §4.2), never as the primary key.

### 4.2 Detecting duplicates / same-track-different-path — NOT via hashing in V1

Per instruction, audio-byte hashing is **not implemented** in this design,
and — per §4.1 — it is not, and will never be, the primary key even once it
exists. The schema (§6) reserves a field, `content.audioSignature`, typed
`string | null`, **unset in V1**, so a future revision can add real content
hashing purely additively (fill in an existing field on existing entries)
without another identity migration. The Registry still needs a story for the
cases below today, using only cheap signals:

| Case | V1 signal (no audio hash) | Confidence |
|---|---|---|
| Same track re-imported with the same `sourceUrl` | Identical `registryTrackId` (same hash input) — the existing `registerTrack` operation (§13) treats this as "already registered," not a new entry. | High |
| Same track imported once via URL and once as a bare local file (no URL) | Two different `registryTrackId`s — **not detected automatically in V1**. Both entries persist; a human notices via `title`/`artist` similarity in `listTracks()`. | None (flagged as a non-goal, §16) |
| File replaced in place (same path, different audio) | Detectable only weakly: `currentAudioPath` unchanged, but file size/mtime differ from the last-verified snapshot (§11's `fileSignature`). Flagged as `POSSIBLY_REPLACED`, never auto-corrected. | Weak, advisory only |
| File moved to a new path, same bytes | Not detected in V1 without a content hash. The old `registryTrackId` (if path-based) breaks; the file shows as `MISSING` at its old `currentAudioPath`. A human must re-point it (§15, case J). | None — explicit known gap |

A future V2 could add a cheap content signature (e.g. first-N-KB hash + file
size, or a full SHA-256 of the audio bytes) specifically to close the last two
rows. This document deliberately does not design that now, per instruction.

---

## 5. Storage Decision

| Criterion | A. Single JSON | B. SQLite | C. Per-track sidecar index | D. Notes |
|---|---|---|---|---|
| Simplicity | High — one file, native to both Python (`json`) and Node (`JSON.parse`) | Medium — needs `sqlite3` (stdlib, fine in Python) and a Node driver (`better-sqlite3`, native binary — extra build/runtime dependency for a Vite dev plugin) | Medium — no single view of "all tracks," every list operation means a directory walk | — |
| Human inspectability | High — one readable file, diffable in git if ever tracked | Low — needs a DB browser tool to inspect | High per-file, but no aggregate view without tooling | — |
| Atomic updates | Achievable via write-temp-then-rename | Native (ACID) but adds transaction-handling code in two languages | Per-file atomic writes are easy; cross-file atomicity (e.g. registry-wide invariants) is not | — |
| Concurrent writes | Weak — last-writer-wins unless an optimistic check is added (§19) | Strong (native locking) | Weak, same as A, but blast radius is one track at a time | Given this is a single local user, this project's own conventions (no CLI `--dry-run`/interactive-confirm anywhere yet) suggest low actual concurrency risk today |
| Queryability | Full-scan filter in application code; fine at hundreds–low-thousands of rows | Real SQL filtering/indexing; only matters at much larger scale | Would need a full directory walk to answer any cross-track query | — |
| Migration/schema evolution | Trivial — add a `schemaVersion` field, write a small migration function | Needs real migrations (even if via a lightweight tool) | Same problem multiplied across every per-track file | — |
| Backup | Copy one file | Copy one file (DB file) or `.dump` | Copy a directory | — |
| Frontend access | Only via devserver plugin (never direct FS/DB access from React) — same either way | Same | Same | Not a differentiator |
| Python access | `json.load`/`json.dump`, zero new dependency | `sqlite3` stdlib, no new dependency | `json` per file, zero new dependency | — |
| Risk of corruption | Low with atomic temp+rename write | Very low (WAL mode) but a corrupted DB file is harder to hand-repair than JSON | Low per-file; a partial multi-file operation could leave siblings inconsistent | — |
| Scale expected | Designed range (hundreds–low thousands of rows) is comfortably within "load whole file, filter in memory" territory | Would clearly win past tens of thousands of rows, which this app is not expected to reach | Poor fit once cross-track queries (e.g. "all Game 4 eligible tracks") are needed regularly | — |

**Recommendation: Option A — single JSON file**,
`data/track_registry.json`, one object keyed by `registryTrackId`.

**Why**: at the stated scale (currently 1 real track, "hundreds to low
thousands" eventually) a full-file load-filter-in-memory pattern costs
nothing in practice, while a single JSON file is the only option that is (a)
trivially readable/diffable by a human, (b) equally zero-dependency from both
the Python analyzer and the Node devserver plugin — SQLite would need a native
Node driver purely to serve a dev-only Vite middleware, which is a real
dependency cost for no benefit at this scale — and (c) rebuildable from source
artifacts if it's ever lost (§15/§19), which matters more here than raw
concurrent-write throughput. SQLite becomes the right call only if/when the
registry needs real ad hoc SQL querying or the row count grows by orders of
magnitude; that reassessment is named explicitly as a future trigger, not
designed now.

---

## 6. Schema V1

`data/track_registry.json` — `{ schemaVersion: 1, tracks: { [registryTrackId]: TrackRegistryEntry } }`.

| Field | Type | Required | Source of truth | Mutable | Derived/Cached/Persisted | Description |
|---|---|---|---|---|---|---|
| `registryTrackId` | string (UUID4, `str(uuid.uuid4())`) | Yes | Generated once, by the Registry itself, at `registerTrack()` (§4.1) | **No, ever** | Persisted | Primary key. Independent of path, URL, audio content, and Rekordbox — this is what makes it stable across rename/move/metadata-change/Rekordbox-import |
| `schemaVersion` (entry-level, for forward migrations) | number | Yes | This design | No | Persisted | Bumped if an individual entry's shape changes |
| `analysis.trackId` | string (16-hex) \| null | No | The existing Python `track_id_for()` hash (§4.1, corrected) — **unchanged algorithm, unchanged value** | Effectively no (would only change if the analyzer were ever re-run with a different `sourceUrl` basis than before, which is itself the pre-existing fragility named in §4.1, not something the Registry introduces) | Cached (copied from `summary.json.track_id` once analysis has run) | **Alias, not identity.** Resolves `analysis.artifactDir` and `groundTruth.path`. Matches `section_ground_truth.json.trackId` and the `data/new_library_analysis/<id>/` directory name verbatim — those are never renamed |
| `source.sourcePlatform` | enum: `bandcamp` \| `manual` \| `rekordbox_existing` \| `other` | Yes | Set at registration | No (origin is immutable) | Persisted | Where the track first entered the system |
| `source.ingestMethod` | enum: `bandcamp_import` \| `manual_add` \| `legacy_scan` \| `rekordbox_scan` \| `other` | Yes | Set at registration | No | Persisted | *How* it entered — separate from *where*, since e.g. a Rekordbox-existing track could be ingested via `legacy_scan` or `rekordbox_scan` |
| `source.sourceUrl` | string \| null | No | Bandcamp import sidecar / Python `summary.json.source_url` | No | Persisted (copied, not derived — original stays in `summary.json`) | **Origin fact, never identity** (§4.0). Still the input `analysis.trackId` was hashed from, and a useful dedup hint (§4.2/§5) |
| `source.originalAudioPath` | string \| null | No | Import-time path | No | Persisted | Path at the moment of first registration, for provenance only |
| `content.audioSignature` | string \| null | No | Reserved — **not populated in V1** | Yes (once a future revision implements it) | Cached | Placeholder for a future real content hash (§4.2/§5). Never the primary key even once populated |
| `path.currentAudioPath` | string | Yes | Last verified scan | Yes | Persisted (cached), refreshed by verification | The path consumers should use *today*. **Location, never identity** (§4.0) |
| `path.status` | enum: `OK` \| `MISSING` \| `UNVERIFIED` \| `POSSIBLY_REPLACED` | Yes | Verification routine (§15) | Yes | Derived + cached | Result of the last path check |
| `path.lastVerifiedAt` | ISO timestamp \| null | Yes | Verification routine | Yes | Cached | When `path.status` was last computed |
| `path.fileSignature` | `{ sizeBytes: number, mtimeMs: number } \| null` | No | Filesystem stat at last verification | Yes | Cached | Weak in-place-replacement signal (§4.2) — not a content hash, not `content.audioSignature` |
| `metadata.title` | string \| null | No | Best available: Bandcamp sidecar > Rekordbox > analyzer path-derived guess (§12) | Yes | Persisted (cached) | Descriptive only, never analysis output |
| `metadata.artist` | string \| null | No | same precedence as title | Yes | Persisted (cached) | — |
| `metadata.durationSeconds` | number \| null | No | Analysis `summary.json` (authoritative once present) else Bandcamp sidecar | Yes | Cached | — |
| `metadata.bpm` | number \| null | No | Analysis output (`beat_clock.json`/`summary.json`) — authoritative once analyzed | Yes | Cached | Never hand-typed once analysis exists (closes the `fullMixPlanningData.ts` hand-typed-BPM gap, §12) |
| `metadata.key` | string \| null | No | Analysis output, if/when a key-detection lane exists | Yes | Cached | Optional; not currently produced by any lane per `CODEX_CONTEXT.md` |
| `analysis.status` | enum: `NOT_ANALYZED` \| `RUNNING` \| `READY` \| `FAILED` \| `STALE` | Yes | Analysis pipeline run result + staleness check | Yes | Derived + cached | See §8 |
| `analysis.pipelineVersion` | string \| null | No | A version tag the Python pipeline should start emitting (not currently emitted — flagged as an open question, §17) | Yes | Cached | Used to detect `STALE` on pipeline upgrades |
| `analysis.artifactDir` | string | Yes once analyzed | `data/new_library_analysis/<analysis.trackId>/` — deterministic from `analysis.trackId`, **not** from `registryTrackId` | No | Derived (computable from `analysis.trackId`, stored for a zero-computation read path) | Pointer only, never a copy of contents |
| `analysis.analyzedAt` | ISO timestamp \| null | No | `summary.json`'s own run timestamp | No | Cached | — |
| `groundTruth.status` | enum: `NONE` \| `PRESENT` | Yes | Existence check on `section_ground_truth.json` | Yes | Derived + cached | See §7 for why not `PARTIAL`/`COMPLETE` |
| `groundTruth.path` | string \| null | No | `data/new_library_analysis/<analysis.trackId>/section_ground_truth.json` — deterministic from `analysis.trackId` | No | Derived | Pointer only |
| `groundTruth.boundaryCount` | number \| null | No | Read from the GT file at refresh time (count only, not the boundaries themselves) | Yes | Cached | A cheap "how much is there," never a judgment of correctness |
| `groundTruth.lastVerifiedAt` | ISO timestamp \| null | No | Refresh routine | Yes | Cached | — |
| `rekordbox.importedStatus` | enum: `NOT_IMPORTED` \| `IMPORTED` \| `UNKNOWN` | Yes | `master.db` lookup by `FolderPath` (§5 of the identity audit) | Yes | Derived + cached | `UNKNOWN` = never checked yet, distinct from a confirmed `NOT_IMPORTED` |
| `rekordbox.contentId` | string \| null | No | `DjmdContent.ID` | No once set (Rekordbox-owned) | Cached | **External identity, never Registry identity** (§4.0) — a fact the Registry indexes, not something the Registry is anchored to. Never written back to Rekordbox from here |
| `rekordbox.folderPathAtVerification` | string \| null | No | `master.db` `FolderPath` at last check | Yes | Cached | For drift detection (§15, case E) |
| `rekordbox.anlzAvailable` | boolean \| null | No | Rekordbox ANLZ file presence check | Yes | Derived + cached | Required for Game 4 eligibility |
| `rekordbox.waveformUsable` | boolean \| null | No | Same check family as `anlzAvailable` | Yes | Derived + cached | — |
| `rekordbox.lastVerifiedAt` | ISO timestamp \| null | No | Rekordbox sync routine | Yes | Cached | Registry never stays silently confident this is fresh |
| `timestamps.registeredAt` | ISO timestamp | Yes | Set once, at creation | No | Persisted | — |
| `timestamps.updatedAt` | ISO timestamp | Yes | Set on every write | Yes | Persisted | Also used as the optimistic-concurrency check (§19) |
| `notes` | string \| null | No | Freeform, human-entered | Yes | Persisted | Escape hatch for anything not modeled |

Deliberately **not** included: waveform data, stems, H/V/R timeline content,
GT boundaries themselves, a full Rekordbox row mirror, a duplicate of
`summary.json`. All of those stay exactly where they are; the Registry only
stores pointers plus small cached facts cheap enough to justify caching.

---

## 7. Source-of-Truth Matrix

| Concept | Source of truth | Registry stores? | Registry derives (on refresh)? | External/artifact path |
|---|---|---|---|---|
| Audio file bytes | The file on disk | No | No | `path.currentAudioPath` |
| Analysis artifacts (beat_clock, harmonic/rhythm/vocal evidence, three_bit_timeline, memory_cue_projection, v1_clock) | `data/new_library_analysis/<id>/*.json` | No | No (only status/timestamp) | `analysis.artifactDir` |
| Section Ground Truth boundaries | `section_ground_truth.json` | No | Count only, on refresh | `groundTruth.path` |
| Rekordbox identity (ContentID, FolderPath, ANLZ) | `master.db` | No (only a cached snapshot) | Yes, via an explicit sync operation | N/A (external DB) |
| Waveform availability | Rekordbox ANLZ files | No | Yes, boolean cache | N/A |
| H/V/R Memory Cue projection | `memory_cue_projection.json` | No | No | `analysis.artifactDir/memory_cue_projection.json` |
| Descriptive metadata (title/artist/duration/bpm) | Whichever upstream source is authoritative per §12 precedence | Yes, cached copy | Partially (precedence resolution) | N/A — small enough to cache directly |
| Trainer eligibility (Game 4) | Combination of `rekordbox.importedStatus` + `rekordbox.anlzAvailable` + `analysis.status` | No | Yes, always computed at query time | N/A |
| Workflow state per dimension | The four independent status enums themselves | Yes | N/A (these ARE the persisted facts) | N/A |

---

## 8. State Model

### 8.1 `analysis.status`

- `NOT_ANALYZED` — no run has ever completed for this `registryTrackId`.
- `RUNNING` — a run is in flight (set when the analyzer is invoked, cleared on
  completion/failure). Mirrors the existing `status.json` the Python pipeline
  already writes per-track.
- `READY` — latest known run completed successfully and its artifacts are
  present.
- `FAILED` — latest known run errored. Distinct from `NOT_ANALYZED` so a
  retry UI can say "failed, retry" instead of "never tried."
- `STALE` — was `READY`, but one of:
  - `path.fileSignature` at the audio file no longer matches what it was at
    `analysis.analyzedAt` (audio changed in place);
  - `analysis.pipelineVersion` stored on the entry is older than the
    pipeline's current version tag (§17 — requires the pipeline to start
    emitting one, currently does not);
  - `analysis.artifactDir` no longer resolves (artifact directory or
    `summary.json` missing) — this is the "someone deleted `output`/`data`
    contents out from under the Registry" case.

`STALE` is a status, not an automatic re-trigger — the Registry never
re-invokes the analyzer on its own (§16, non-goal).

### 8.2 `groundTruth.status` — resolving Q "does PARTIAL/COMPLETE make sense?"

**No — not as a correctness judgment**, and this document does not adopt them
in that sense. Per `docs/SECTION_GROUND_TRUTH_V1.md` §9, partial coverage
(`UNANNOTATED_LEAD_IN`/`UNANNOTATED_TAIL`) is **explicitly, permanently
valid** — a track is never "incomplete" in a way that blocks saving, and
there is no rule anywhere for what fraction of a track must be annotated to
count as "done." Inventing a `COMPLETE` threshold here would be exactly the
kind of un-frozen, ungrounded threshold `CLAUDE.md`'s guardrails warn against
manufacturing.

**Decision: two states only.**
- `NONE` — no `section_ground_truth.json` exists for this track.
- `PRESENT` — the file exists and has at least one boundary (i.e. at least
  one derivable section).

`groundTruth.boundaryCount` is stored alongside as a cheap, honest signal
("how much is there") without pretending to judge musical completeness. If a
human wants to mark a track's ground truth as intentionally finished, that is
a future `reviewed: boolean`-style field driven by explicit human action, not
a derived state — flagged as an open question (§17), not designed here.

### 8.3 Four independent workflow dimensions, not one enum

Per instruction, this avoids a single `workflowStatus` enum that would
conflate unrelated axes:

- `analysis.status` (§8.1)
- `groundTruth.status` (§8.2)
- `rekordbox.importedStatus` (`NOT_IMPORTED` \| `IMPORTED` \| `UNKNOWN`)
- an implicit **ingest** state, which does not need its own enum field beyond
  `path.status` — "has this track even been registered with a resolvable
  audio file" is fully captured by entry-existence + `path.status`.

A combined, human-readable summary (e.g. "Analyzed · GT present · Not in
Rekordbox") is useful for UI, but is **computed at read time by the access
layer (§13), never persisted** — persisting it would recreate exactly the
single-enum drift problem this section avoids.

---

## 9. Ownership / Writers

| Component | May create entry | May write |
|---|---|---|
| Discover / Bandcamp import (devserver `bandcampProxyPlugin.ts`, or its future Registry-aware successor) | Yes (on first successful import) | `source.*`, `path.originalAudioPath`, `path.currentAudioPath` (initial), `metadata.title`/`artist` (from sidecar) |
| Analyze (Python `analyze_new_library_track_v1.py`, or a thin wrapper around it) | Yes, if not already registered (manual-file case) | `analysis.*`, `metadata.durationSeconds`/`bpm` (once known), `path.fileSignature` (snapshot at analysis time) |
| Prepare (Section Ground Truth editor / its devserver route) | No | `groundTruth.*` (via a refresh call after a GT save — never writes GT content itself, only re-reads and re-caches its own status) |
| Rekordbox sync (a new, explicit, read-only job — not any existing live-write script) | No | `rekordbox.*` only |
| Path verification / rescan job | No | `path.status`, `path.lastVerifiedAt`, `path.fileSignature` |
| Mix Trainer (Games 1-4, including Game 4's eligibility check) | No | **Read-only.** No trainer surface may write any Registry field, ever. |
| Manual admin (a future small tool, not designed here) | Yes | `notes`, and conflict-resolution overrides only |

No surface may write a field outside its listed set. This is enforced at the
access-layer API level (§13), not by convention — the API simply does not
expose a generic setter.

---

## 10. Consumer Queries

Representative reads, not implementation:

- Prepare: "given this `audioPath`, what's the `registryTrackId` and GT
  status?" — closes the identity-mismatch bug found in §1/§2.
- Discover: "has this `sourceUrl` already been imported?" (dedup check before
  a re-import).
- Mix Trainer / Game 4: "list tracks eligible for Game 4" (§8.3-style derived
  query, never a stored flag).
- A future Library view: "list all tracks with their four status dimensions,"
  filterable by any of them.
- Rekordbox tooling: "which registered tracks have `rekordbox.importedStatus
  = NOT_IMPORTED`" (candidates for a future import pass).

---

## 11. Drift / Recovery

| Case | Behavior |
|---|---|
| A. Registry entry exists, audio missing | `path.status = MISSING` on next verification; entry stays, nothing auto-deleted. Surfaced as a warning in any listing. |
| B. Audio exists, Registry missing | Not auto-registered silently. A `rescan` operation (§13) lists it as a candidate for `registerTrack`; requires the normal ingest metadata (source/ingestMethod) to be supplied, since the Registry cannot guess origin. |
| C. Analysis folder exists (`data/new_library_analysis/<id>/`), Registry entry missing | The `rescan` operation also scans this directory and offers to backfill an entry from `summary.json` — this is exactly the migration path for `754bff2c192b1136` (§12). |
| D. Registry says `READY` but artifact (`summary.json`) missing | Verification flips `analysis.status → STALE` (treated as the artifact-missing sub-case of §8.1), never silently trusted. |
| E. Rekordbox ID disappeared (FolderPath no longer resolves) | `rekordbox.importedStatus → UNKNOWN` (not `NOT_IMPORTED` — the Registry cannot distinguish "never imported" from "was imported, now the DB row/path changed" without re-confirming) plus a warning; a human re-runs the Rekordbox sync to reconfirm. |
| F. ANLZ disappeared | `rekordbox.anlzAvailable → false`, `lastVerifiedAt` updated. Game 4 eligibility query reflects this immediately (derived, not cached separately). |
| G. `section_ground_truth.json` exists but Registry says `NONE` | Can only happen if the GT refresh step was skipped after a save. A `refreshGroundTruthStatus` call (triggered by Prepare after every GT save, and available as a manual rescan) fixes this — auto-heal, not a manual-intervention case, since it's a pure re-read with no ambiguity. |
| H. Duplicate audio import (same track, different `sourceUrl`/path) | **Not auto-detected** (§4.2). Two entries persist. Surfaced only via a human noticing similar `title`/`artist` in a listing. Flagged as a known V1 gap, not silently hidden. |
| I. Same filename, different audio (file replaced in place) | `path.fileSignature` mismatch at next verification → `path.status = POSSIBLY_REPLACED`. Advisory only; nothing auto-corrects, since the Registry has no content hash to confirm either way. |
| J. Audio moved to a new path | If the old `currentAudioPath` no longer resolves, `path.status = MISSING`. There is no automatic re-linking (would require a content hash, §4.2, or an `sourceUrl` re-derivation, §4.1's own limitation). A human uses a `relinkAudioPath` operation (§13) to point the existing entry at the new path — this preserves the entry's `registryTrackId` and history, rather than creating a duplicate. |

**General rule**: the Registry never deletes or silently "fixes" an entry
based on a drift signal. Every drift case degrades a status field to a more
honest, less-confident value (`UNKNOWN`, `MISSING`, `STALE`,
`POSSIBLY_REPLACED`) and leaves resolution to an explicit human or job action.

---

## 12. Migration Plan

### 12.1 `754bff2c192b1136` (Ivo Franza — Villa La Angostura)

No artifact is modified. A one-time backfill operation (part of the `rescan`
family, §11 case C) reads only:

- `data/new_library_analysis/754bff2c192b1136/summary.json` → `track_id`,
  `audio_path`, `source_url`, `output_dir`
- `data/new_library_analysis/754bff2c192b1136/section_ground_truth.json`
  (existence + boundary count only, never its `boundaries` array content)
- Nothing from Rekordbox (this track has never been imported — audit §7/§9
  confirmed zero Rekordbox references)

and produces exactly this entry (corrected: `registryTrackId` is now a freshly
generated UUID4, not the existing hash — the existing hash becomes
`analysis.trackId`, and the directory it names is never renamed):

```
registryTrackId: "<new UUID4, generated at backfill time — e.g. 3fae8c2e-...>"
analysis.trackId: "754bff2c192b1136"          // unchanged, verbatim, from summary.json.track_id
source.sourcePlatform: "bandcamp"
source.ingestMethod: "bandcamp_import"        // inferred from sourceUrl domain
source.sourceUrl: "https://barmelodia.bandcamp.com/track/villa-la-angostura-3"
source.originalAudioPath: "C:\DJ Library\BandCamp\Ivo Franza - Villa La Angostura.wav"
content.audioSignature: null                  // reserved, unpopulated (§4.2)
path.currentAudioPath: <same, re-verified to exist at backfill time>
path.status: "OK" | "MISSING"                 // whichever the verification finds — not assumed
metadata.title: "Villa La Angostura"          // parsed from audio_path filename, low-confidence
metadata.artist: "Ivo Franza"                  // same
analysis.status: "READY"
analysis.artifactDir: "data/new_library_analysis/754bff2c192b1136"   // unchanged path, sourced from analysis.trackId
analysis.analyzedAt: <from summary.json's own run timestamp>
groundTruth.status: "PRESENT"
groundTruth.path: ".../754bff2c192b1136/section_ground_truth.json"    // unchanged path
groundTruth.boundaryCount: <counted, not copied>
rekordbox.importedStatus: "NOT_IMPORTED"       // confirmed by audit, no Rekordbox trace exists
timestamps.registeredAt: <backfill run time>
```

The backfill assigns a brand-new `registryTrackId` because none existed
before this Registry did — there is nothing to "preserve" at the identity
level for a track that was never indexed. What *is* preserved, verbatim and
un-renamed, is everything the existing artifacts depend on:
`data/new_library_analysis/754bff2c192b1136/` keeps its exact name, and
`analysis.trackId` is the literal string that resolves it.

This is the only track migrated in V1 — no bulk Old Library / legacy import is
in scope (explicitly excluded, §16).

### 12.2 Future incorporation paths (designed, not built)

- **Existing Rekordbox tracks**: a Rekordbox-sync rescan (read-only,
  `FolderPath`-keyed) can propose new entries for tracks in `master.db` that
  have no matching Registry entry — origin `rekordbox_existing` /
  `rekordbox_scan`.
- **Legacy tracks** (`v1_poc_input/`, `reference/rekordbox/` fixtures): not
  auto-registered; these are fixture/validation data, not catalog tracks, and
  registering them would misrepresent the Registry's purpose.
- **New Bandcamp imports**: `registerTrack` is called by the import flow at
  the moment a file lands (§9), so no backfill is ever needed for tracks
  ingested after the Registry exists.

---

## 13. API / Access Layer

Conceptual operations only — no implementation.

**Read**
- `getTrack(registryTrackId)` → full entry or `null`.
- `findByAudioPath(path)` → entry or `null` — the operation that fixes the
  Prepare `identity.id` mismatch (§1): Prepare resolves a path to a
  `registryTrackId` instead of treating the path itself as the ID.
- `findBySourceUrl(url)` → entry or `null` — Discover's dedup check before
  import.
- `findByAnalysisTrackId(legacyHash)` → entry or `null` — resolves the
  existing sha256-style `track_id` (e.g. `754bff2c192b1136`) back to its
  `registryTrackId`, for any code path that still only has the legacy hash
  (e.g. a static trainer export file named `<hash>.json`).
- `listTracks(filters)` → array, filters by any of the four status
  dimensions (§8.3), `sourcePlatform`, or free-text title/artist match.
- `getGame4EligibleTracks()` → derived list (§8.3), never a stored flag.

**Write (each scoped to its owning surface, §9)**
- `registerTrack({source, path, metadata?})` — **generates a new
  `registryTrackId` (`uuid.uuid4()`)** and creates the entry (§4.1); the caller never
  supplies the ID. Checks `findBySourceUrl`/`findByAudioPath` first as a
  dedup hint (§4.2) and returns the existing entry instead of creating a
  duplicate when a clear match is found, but never silently merges an
  ambiguous case.
- `updateAnalysisState({registryTrackId, status, analyzedAt?, pipelineVersion?, trackId?})` —
  `trackId` here is `analysis.trackId` (§6), written back the first time a
  run's `summary.json.track_id` is read, closing the loop the original draft
  left open (the frontend never used to read this value back at all).
- `refreshGroundTruthStatus(registryTrackId)` — re-reads GT file presence +
  boundary count only.
- `updateRekordboxIdentity({registryTrackId, contentId?, anlzAvailable?, ...})`
- `relinkAudioPath({registryTrackId, newPath})` — the explicit human-driven
  fix for drift case J (§11).
- `rescan()` — the backfill/reconciliation operation covering drift cases
  B/C/G and the migration in §12.

**Deliberately excluded**
- No `deleteTrack` — a track that disappears is `path.status = MISSING`, not
  removed; deletion is a manual, out-of-band operation if ever needed, not an
  API surface, to avoid an accidental silent loss of the one place indexing
  irreplaceable pointers.
- No generic `setField`/`patchTrack` — every write is a named operation tied
  to one owner (§9), by design, so no surface can accidentally write another
  surface's fields.
- No `deleteRegistry`/bulk-wipe operation.

---

## 14. Frontend Boundary

**React never reads or writes `data/track_registry.json` directly** — the
same boundary already used by `analysisProxyPlugin.ts` /
`bandcampProxyPlugin.ts`. The access layer described in §13 is implemented
once as a small Node module inside `frontend/devserver/`, exposed via a new
`registryProxyPlugin.ts` (naming to match the existing plugin convention),
which is the *only* Node-side code that opens `track_registry.json`.

Python code (`analyze_new_library_track_v1.py` and any future Rekordbox-sync
script) reads/writes the same JSON file directly via `json.load`/`json.dump`
plus the atomic-write helper (§19) — there is intentionally **one file
format** shared by both runtimes rather than a Python-side and a Node-side
copy, since JSON needs no driver in either language. This is why Option A
(§5) was chosen over SQLite: a shared native format is a real, not
cosmetic, simplification across the two-runtime boundary this app already has.

No new devserver endpoint is designed in fine-grained detail here (no route
table, no request/response shapes) — that is implementation, explicitly out
of scope this turn.

---

## 15. Backup / Recovery

- **Atomic writes**: every write is write-to-temp-file, then rename over the
  real path (atomic on both NTFS and POSIX) — never an in-place partial write.
- **Rolling backup**: keep the previous version as `track_registry.json.bak`
  before each overwrite (one generation, not a full history — mirrors the
  `.bak`-before-overwrite convention already proposed for
  `section_ground_truth.json` in `docs/SECTION_GROUND_TRUTH_V1.md` §5).
- **Recovery from corruption**: if the JSON fails to parse, the access layer
  falls back to `.bak`; if that also fails, the Registry is **fully
  rebuildable** by re-running `rescan()` (§11 case C, §13) against
  `data/new_library_analysis/*/summary.json` and
  `*/section_ground_truth.json` — this is the actual recovery story, not a
  complex backup scheme, because every persisted Registry field (except
  hand-entered `notes` and any manually-resolved drift overrides) is
  reconstructable from artifacts that already exist independently. This is
  the direct payoff of §3's "index, not a database of record" principle.
- No multi-version history, no transaction log — deliberately, per §3.

---

## 16. Non-Goals V1

- Cloud sync of the Registry file.
- Multi-user concurrent-write support (single local user, single machine).
- Full Rekordbox mirroring (only the small cached fields in §6).
- An audio-content deduplication service (content hashing is explicitly
  deferred, §4.2).
- Automated metadata enrichment (no external metadata lookup service; `title`/
  `artist` come only from what already exists in Bandcamp sidecars/Rekordbox/
  filename parsing, §12).
- Full Old/legacy Rekordbox library migration into the Registry (only the one
  real New Library track is migrated this phase, §12.1).
- Any automatic judgment of Section Ground Truth "completeness" (§8.2).
- Any auto re-triggering of analysis, Rekordbox writes, or GT regeneration
  based on Registry state — the Registry only ever reports state, never
  drives action.
- Changing `track_id_for()`'s hashing logic (frozen Python, out of scope).
- A generic admin UI (a minimal future tool is mentioned in §9 but not
  designed).

---

## 17. Open Questions

0. ~~ULID vs. UUIDv4 vs. another scheme for `registryTrackId`~~ — **RESOLVED
   at R1 approval: `uuid.uuid4()`** (stdlib, no dependency; sortability was
   the only ULID advantage and `timestamps.registeredAt` already covers it).
   See the revision note at the top of this document.
1. **`analysis.pipelineVersion`**: the Python pipeline does not currently
   emit any version tag in `summary.json`. Detecting `STALE` due to a pipeline
   upgrade (§8.1) requires adding one — a small, additive change to
   `analyze_new_library_track_v1.py`, but still a change to a currently-frozen
   product script, so it needs separate explicit approval before
   implementation.
2. **GT "reviewed" flag**: should a human be able to explicitly mark a track's
   Section Ground Truth as "I consider this done," distinct from the
   presence-only `PRESENT` state (§8.2)? Not designed here; flagged as a
   plausible V1.1 addition if Prepare's workflow needs it.
3. **`ingestMethod` inference for the Villa La Angostura backfill**: §12.1
   infers `bandcamp_import` from the `sourceUrl` domain. Is that inference
   rule (URL host present → `bandcamp_import`) good enough in general, or
   should backfill always ask a human to confirm ingest method?
4. **Optimistic concurrency granularity** (§19): is per-file `updatedAt`
   comparison sufficient, or does the two-writer-runtime situation (Python +
   Node) warrant a lightweight file lock even for this low-traffic case?
5. **Where exactly `registryProxyPlugin.ts` should live** relative to the
   existing `analysisProxyPlugin.ts`/`bandcampProxyPlugin.ts` — same file,
   new file, or folded into one of them — is an implementation decision, not
   resolved here.
6. **Duplicate detection (§4.2, §11 case H)** is explicitly unresolved beyond
   "a human notices." Worth a lightweight heuristic (fuzzy title/artist match
   surfaced as a suggestion) before full content hashing lands? Not designed
   here.

---

## 18. Implementation Phases

This is `docs/ARCHITECTURE_CLEANUP_PLAN_V1.md`'s phase 8, expanded into its
own sub-plan — still gated on separate, explicit approval per phase, same
discipline as the parent plan's §12 Risk/Rollback rules. Phases below R1 are
not authorized by this document alone.

1. **R1 — Schema + access layer skeleton. EXECUTED (this turn).** Implemented
   `src/track_registry/` (`schema.py`, `storage.py`, `api.py`, `errors.py`,
   `__init__.py`): dataclass schema matching §6 (post-UUID4 revision),
   atomic write-temp-then-`os.replace` persistence with a `.bak` copy of the
   previous version before every overwrite, loud validation on load (no
   silent repair — `RegistryValidationError`/`RegistryCorruptionError`), and
   the `TrackRegistry` access layer (`load`, `save`, `get_track`,
   `list_tracks`, `register_track`, `update_analysis_state`,
   `refresh_ground_truth_status`, `update_rekordbox_identity`,
   `find_by_analysis_track_id`, `get_game4_eligible_tracks`). 25 new tests
   in `tests/test_track_registry.py`, all against temporary registry files.
   No Node-side module yet (deferred to R3/R4, when a devserver route
   actually needs it — building it now against zero real callers would be
   speculative, which R1's own scope explicitly excludes). `registerTrack`
   generates `str(uuid.uuid4())` and retries on the practically-impossible
   case of a collision, never reusing an id; no dedup-by-source-URL is
   implemented (explicitly out of scope, §4.2/§16). `updateRekordboxIdentity`
   only ever writes this registry's own cached fields — it imports nothing
   Rekordbox-related and never opens `master.db`.
   `refresh_ground_truth_status` only ever reads `section_ground_truth.json`
   (to count `boundaries`), never writes it. `data/track_registry.json` was
   created as the empty schema (`{"schemaVersion": 1, "tracks": {}}`), written
   by the access layer itself (not hand-authored) so its on-disk shape is
   exactly what `TrackRegistry.save()` produces — no scan of
   `frontend/src`, `frontend/devserver`, or `scripts/` found any existing
   reference to `data/track_registry.json`, so creating the empty file could
   not interfere with anything.
2. **R2 — Migrate the one real track. EXECUTED (this turn).** Implemented
   `scripts/product/backfill_track_registry_v1.py`: an explicit, idempotent
   backfill for exactly `754bff2c192b1136` (Ivo Franza — Villa La
   Angostura), reading only `summary.json` and `section_ground_truth.json`
   (existence + boundary count, never boundary content) under that track's
   existing, un-renamed `data/new_library_analysis/754bff2c192b1136/`
   directory, plus one filesystem existence check on the audio file itself
   (never opened/read/hashed, no content hashing). `--dry-run` (default) and
   `--apply` modes, matching this codebase's `--force`-flag convention
   elsewhere in `scripts/product/`. Idempotency via
   `find_by_analysis_track_id`: a second run (both `--dry-run` and
   `--apply`, verified) makes zero writes and reports `ALREADY_REGISTERED`
   with the identical `registryTrackId`; a conflicting `sourceUrl` found
   under the same `analysis.trackId` raises `BackfillConflictError` rather
   than silently accepting a mismatch. 7 new tests in
   `tests/test_backfill_track_registry.py`, all against temporary fixture
   directories with a fake audio file — the real
   `data/new_library_analysis/754bff2c192b1136/` artifacts and
   `section_ground_truth.json` were read once each (by the actual `--apply`
   run against production paths), never modified. Result: exactly one real
   Registry entry, `registryTrackId=f149d12b-6094-48bc-aa8c-a0a851ce99d4`,
   `analysis.trackId=754bff2c192b1136` (unchanged alias, matches the
   existing artifact directory and `section_ground_truth.json.trackId`
   verbatim), `metadata.artist="Ivo Franza"`/`title="Villa La Angostura"`
   (parsed from the audio filename, low-confidence per §12 — no such field
   exists in `summary.json`), `metadata.bpm=123.00087500000163` (real, from
   `summary.json.beat_anchor.bpm`), `duration_seconds`/`key` left `null`
   (not emitted by the analyzer, never invented), `analysis.status=READY`,
   `ground_truth.status=PRESENT`/`boundary_count=5`,
   `rekordbox.imported_status=NOT_IMPORTED`/`content_id=null` (no
   `master.db` access performed). No Bandcamp/Prepare/Discover/Trainer
   integration — `data/track_registry.json` is read only by this one
   migration script and by tests.
3. **R3 — Wire Prepare's identity resolution. EXECUTED (this turn).**
   Fixed the confirmed GT-lookup mismatch (§1) without replacing
   `identity.id` wholesale (kept as a UI-local list key, now documented as
   such) — instead added `TrackIdentity.registryTrackId?: string`
   (`app/types/track.ts`, additive) and joined it onto scanned tracks by
   audio path (`newLibraryScan.ts`'s `scanNewOfficialLibrary()` now also
   fetches `GET /api/tracks` in parallel with the existing filesystem scan
   and attaches `registryTrackId` where a Registry entry's
   `path.current_audio_path` matches — additive, the scan itself is
   unchanged). Built the minimal Node-side devserver half of the access
   layer (`frontend/devserver/trackRegistryStore.ts`, pure functions +
   fs I/O; `frontend/devserver/trackRegistryProxyPlugin.ts`, wired into
   `vite.config.ts`) exposing exactly `GET /api/tracks`,
   `GET /api/tracks/:registryTrackId/prepare`, and
   `POST /api/tracks/:registryTrackId/ground-truth-sync` — registration
   stays Python-only (`registerTrack` is not exposed here). `SectionGroundTruthEditor.tsx`
   now resolves `registryTrackId → analysisTrackId` via the `/prepare`
   endpoint *before* calling `loadHalfQuadratureGrid`/the existing
   `/api/pha-analysis/section-ground-truth` route (both unchanged), instead
   of passing the raw audio path; a track with no `registryTrackId` yet, or
   one registered but not yet analyzed, gets a clear message instead of a
   silent wrong-path 404. After a successful GT save, it calls
   `ground-truth-sync` to refresh the Registry's cached
   `groundTruth.status`/`boundaryCount`; a sync failure is reported as a
   distinct, non-fatal warning and never reverts or retries the already-saved
   GT file. Verified end-to-end against the real Villa entry (dev server,
   real HTTP calls) — see the R3 execution log in
   `docs/ARCHITECTURE_CLEANUP_PLAN_V1.md` for full detail.
4. **R4 — Wire Bandcamp import registration. EXECUTED (this turn).**
   `bandcampProxyPlugin.ts`'s `/api/bandcamp-proxy/import` route now calls
   `registerImportedTrack` (new, in `trackRegistryStore.ts`) once per file,
   immediately after that file's audio + `.pha.json` sidecar are both
   already written to disk — never before, so a failed upload/extract/write
   never produces a Registry entry. Idempotency is by `source.sourceUrl`
   (an ingest-time dedup key only, never identity, per §4.2): a repeat
   import of the same `sourceUrl` reuses the existing `registryTrackId`
   (same path → pure no-op; old path gone → safe repoint to the new path,
   same id); a repeat import with the same `sourceUrl` but a DIFFERENT,
   still-present audio path throws `ImportRegistrationConflictError`
   (surfaced per-file in the import response, never silently resolved).
   `analysisProxyPlugin.ts`'s `/run` and `/status` routes now call the new
   `attachAnalysisRun` to set `analysis.status = RUNNING` at start and
   `READY`/`FAILED` (+ `analysis.trackId`/`artifactDir`/`analyzedAt`) on
   completion, resolved by `audioPath` (the only identity those routes
   already have) — never creating a new entry, only ever updating whichever
   entry `registerImportedTrack` already created for that path; a track
   analyzed with no matching Registry entry (e.g. R2's one-time backfill
   target) is skipped silently, not an error. Full R4 execution log in
   `docs/ARCHITECTURE_CLEANUP_PLAN_V1.md`.
5. **R5 — Rekordbox read-only sync job. EXECUTED (this turn).** New
   `scripts/rekordbox_readers/sync_track_registry_rekordbox_facts_v1.py`
   (run under `.venv-rekordbox-audit`, the only venv with `pyrekordbox`),
   on demand only (`--track-id <id>` or `--all`), never automatically.
   Reuses the frozen `src.rekordbox_db6_readonly.RekordboxDb6ReadOnly`
   unmodified for exact-`FolderPath` matching (no fuzzy artist/title
   matching); reads `DjmdContent.AnalysisDataPath` via the same already-open
   session for ANLZ resolution (mirroring the established
   `export_rekordbox_waveform_for_trainer_v1.py` precedent of opening an
   extra query rather than editing the frozen reader). Strictly read-only:
   only `.query()` calls exist anywhere in the script, plus a runtime
   `enforce_read_only()` guard that makes `commit`/`flush`/`add`/`add_all`/
   `delete`/`merge` raise on the open session if anything ever tried them —
   pyrekordbox exposes no read-only connection mode for the encrypted DB6
   format, so this is a deliberate architectural belt-and-suspenders layer
   on top of "we simply never call those," not a replacement for it.
   `MATCH_NOT_FOUND` → `NOT_IMPORTED`, nulls a stale cached `contentId`/
   `anlzAvailable`/`waveformUsable` (no reason to keep asserting an
   unconfirmed fact); `MATCH_AMBIGUOUS` → `UNKNOWN`, never nulls existing
   cached facts (ambiguity isn't a confirmed negative); `MATCH_OK` →
   `IMPORTED` + real `contentId` + `anlzAvailable`/`waveformUsable` computed
   from the real `.EXT` file (`waveformUsable` requires both `PWV3` and
   `PWV5` tags to resolve, the two tags the existing waveform-export script
   itself treats as required). `master.db` unavailable → the entry's
   existing facts (including `lastVerifiedAt`) are left completely
   untouched and the failure is reported, never silently absorbed. Required
   one small, additive, backward-compatible fix to R1's
   `update_rekordbox_identity` (a `_UNSET` sentinel replacing bare `None`
   defaults, so an explicit `None` can now clear a field instead of always
   meaning "don't touch" — no existing R1 caller ever passed an explicit
   `None`, so all 25 R1 tests still pass unchanged). A minimal
   `POST /api/tracks/rekordbox-sync` devserver route (R5, optional per its
   own "if useful" framing) spawns this Python script and relays its JSON
   output — Node never imports pyrekordbox or opens `master.db` itself.
   Full R5 execution log, including the real read-only smoke test against
   Villa, in `docs/ARCHITECTURE_CLEANUP_PLAN_V1.md`.
6. **R6 — Game 4 / Trainer eligibility query. EXECUTED (this turn).**
   Replaced the hand-maintained `FULL_MIX_TRACK_CANDIDATES` list and its
   `checkEligibility`/`loadEligibleTracks` live-probe (`fullMixPlanningData.ts`)
   with a live, derived pool from the Registry
   (`GET /api/tracks/trainer-eligible`, backed by a new
   `getTrainerEligibleTracks()` in `trackRegistryStore.ts` mirroring
   `TrackRegistry.get_game4_eligible_tracks()` exactly). `REAL_DATA_TRACK_IDS`
   (`realWaveformData.ts:61`) was deliberately **not** removed — audited and
   confirmed it is directly imported by Games 1–3 (`QuadratureCountGame.tsx`,
   `PivotMatchGame.tsx`, `FreePivotEnergyGame.tsx`) and `dj-ui/mockData.ts`,
   all frozen; it is not truly superseded, so per this phase's own "remove
   only if truly superseded" instruction it stays, flagged as a known
   residual hardcoded dependency for a future phase. Also corrected a real
   inaccuracy in R5's own `waveformUsable` criterion (it only checked
   PWV3+PWV5; the real frontend loader
   (`realWaveformData.ts`'s `fetchOnce`) unconditionally needs PWV3+PWV4+PWV5
   from `.EXT` **and** PWV6+PWV7 from `.2EX`) and added the missing
   `waveform_usable` check to `get_game4_eligible_tracks()` itself (R1 never
   checked it). Games 1–3 were not touched at all (still read `gameData.ts`'s
   `TRAINER_TRACKS`, unchanged) — deliberately, per this phase's own
   risk-aversion allowance for already-frozen games. Full R6 execution log,
   including the targeted (non-mass) backfill of `running_in_circles`/
   `escape_velocity` and the real eligibility result, in
   `docs/ARCHITECTURE_CLEANUP_PLAN_V1.md`.

Each phase should independently satisfy: no frozen artifact modified, no
Rekordbox write, `section_ground_truth.json` untouched, and a before/after
regression check appropriate to whatever it touches.

---

## 19. Concurrency note (supports §5/§9/§15)

Since two runtimes (Python analyzer, Node devserver) can both write, each
write operation reads the current `timestamps.updatedAt` for the specific
entry it's about to modify, and refuses (returning a conflict, not silently
overwriting) if the on-disk value has advanced since it was read — a simple
optimistic check, not a lock file, appropriate for this app's realistic
concurrency (a human triggering one action at a time). This is deliberately
lighter than a lock (§17 Q4 leaves room to revisit if it proves insufficient).
