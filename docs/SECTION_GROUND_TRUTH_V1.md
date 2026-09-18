# Section Ground Truth V1 — Data Model, Annotation Tool, and Storage

Status: **design document only.** Nothing described here has been
implemented. Games 1–3, `MixTrainerApp.tsx`, every shared CDJ screen
component, and `docs/GAME4_FULL_MIX_PLANNING_SPEC_V1.md` were only read
for grounding — none were modified.

Scope: this designs the system for manually annotating, per track, the
structural sections that Game 4 will later use as `SectionGroundTruth`
(defined conceptually in `docs/GAME4_FULL_MIX_PLANNING_SPEC_V1.md` §3/§11,
never as automatic truth — see that document's §12 on PSSI). This document
does not implement Game 4 itself, does not touch Games 1–3, and does not
touch any visual frontend code — it only specifies the ground-truth data
model, the (separately built, later) annotation tool, validation rules,
and storage.

Frozen inputs this design must respect (from the prior session's approved
decisions):
- Minimum boundary unit = 0.5Q = 4 bars = 16 beats.
- Every section starts on a valid 0.5Q boundary.
- Valid section durations: `{0.5, 1, 2, 3, 4, ...}` quadratures — **not**
  `1.5`, `2.5`, etc., for now.

---

## 1. Data model

### 1.1 Store boundaries, derive sections — not the reverse

The source request's example schema stores `startHalfQuadratureIndex`,
`durationQuadratures`, and `endHalfQuadratureIndex` all on each section.
That's redundant (duration is always `end - start`) and, worse, editable
in a way that lets the three fields drift out of sync with each other.
Combined with the request's own annotation-flow preference ("no quiero
escribir manualmente cada duración si puede derivarse"), the model below
stores only **boundaries** — the source of truth an annotator actually
edits — and treats **sections as a derived, regenerable view**, never
hand-edited directly.

```
// On disk: snake_case JSON, matching every other export under
// data/new_library_analysis/ and frontend/public/*-grid/ (e.g.
// half-quadrature-grid's beats_per_step/time_seconds convention).
// In memory (TS loader): camelCase, matching halfQuadratureGridData.ts's
// existing translation pattern.

SectionGroundTruth {
  trackId: string              // same stable id as
                                // scripts/product/analyze_new_library_track_v1.py's
                                // track_id_for() - sha256(sourceUrl)[:16]
  version: number               // schema version, bump on breaking changes
  gridSnapshot: {
    beatsPerStep: number        // from HalfQuadratureGrid.beatsPerStep (16) -
                                 // stored so a stale/mismatched grid is
                                 // detectable, not silently trusted
    positionCount: number       // HalfQuadratureGrid.positions.length at
                                 // annotation time
  }
  boundaries: GroundTruthBoundary[]   // strictly increasing, see §4
  annotatedAt: string           // ISO timestamp, updated on every save
  annotator?: string            // freeform, optional ("who annotated this")
  notes?: string                // freeform, optional, whole-track notes
}

GroundTruthBoundary {
  id: string                    // stable across edits (e.g. a short uuid),
                                 // so moving a boundary is an update, not a
                                 // delete+recreate that loses identity
  halfQuadratureIndex: number   // index into that track's
                                 // HalfQuadratureGrid.positions[] (§3) -
                                 // NOT a raw quadrature/time value
  label?: string                 // optional musical label ("breakdown starts")
  notes?: string                 // optional, per-boundary
}
```

**Derived (computed on load, never stored):**

```
DerivedSection {
  id: string                    // deterministic, e.g. `${boundaries[i].id}`
  startHalfQuadratureIndex: number   // boundaries[i].halfQuadratureIndex
  endHalfQuadratureIndex: number     // boundaries[i+1].halfQuadratureIndex
  durationQuadratures: number        // (end - start) / 2
  label?: string                     // boundaries[i].label, if any
}
```

`DerivedSection[]` is what Game 4 actually consumes (§7) — it is computed
by a small pure function (`deriveSections(boundaries)`), the same
"derive, don't hand-author" principle the request itself asked for. This
function can be computed either in the annotation tool (for live preview)
or by Game 4 at load time — it is cheap, pure, and safe to run in both
places rather than caching it in the file (avoids a second source of
truth that could drift from `boundaries`).

### 1.2 What replaces "the essential data"
Per the request, the essential data is *where a section starts* and *how
long it lasts*. In this model that is exactly `boundaries[i]` (where it
starts) and the derived gap to `boundaries[i+1]` (how long it lasts) — the
same information, with duration made structurally impossible to
contradict its own boundaries.

---

## 2. Annotation flow

Conceptually: a single-track view (waveform/CDJ overview, one deck — the
same single-deck usage pattern Game 1 already has, not the two-deck
layout Games 2–4 use, since ground truth is authored per track in
isolation) with the half-quadrature grid drawn as guide markers. The user
scrubs the track and, at each point they perceive a structural change,
clicks **NEW SECTION**. That click:

1. Takes the current playhead/click position (raw time).
2. Snaps it to the nearest half-quadrature grid position, reusing
   `findNearestHalfQuadraturePosition` (Game 3's function, imported
   directly — same reuse this session's Game 4 spec already establishes)
   against that track's `HalfQuadratureGrid`.
3. Appends a new `GroundTruthBoundary` at that grid position's index
   (rejecting the click if a boundary already exists at that exact index
   — see §4).

The tool never asks for a duration directly. Given boundaries at indices
`2, 6, 8` (i.e. `Q1, Q3, Q4` in the request's own example, since index 2
steps of 0.5Q = 1Q... see the worked example in §3), the derived sections
are `(2→6) = 2Q` and `(6→8) = 1Q`, computed automatically and shown live
as each boundary is added — exactly the request's own worked example.

Boundaries render as markers on the CDJ overview (dashed, labeled — this
reuses the exact "extend `drawMarker` to render `label` text" item already
flagged as new logic in the Game 4 spec, since this tool needs visible
`SECTION N` / boundary labels too). No new marker visual language beyond
what Game 4 already needs is introduced here.

---

## 3. Half-quadrature grid reuse

This tool introduces **zero new grid/export logic**. It reuses, unchanged:

- `frontend/src/data/halfQuadratureGridData.ts`'s
  `loadHalfQuadratureGrid(trackId)` and `HalfQuadratureGrid`/
  `HalfQuadraturePosition` types, fetching the exact same
  `frontend/public/half-quadrature-grid/<track_id>.json` Game 3 already
  reads.
- `findNearestHalfQuadraturePosition` (Game 3's snap function) for turning
  a raw click into a valid grid index.

`HalfQuadraturePosition[]` is already indexed in steps of `beatsPerStep`
(16 beats = 0.5Q) — so `halfQuadratureIndex` in this document is literally
the array index into `HalfQuadratureGrid.positions`, and one full
quadrature is exactly 2 array steps. Worked example matching the
request's `Q1 / Q1.5 / Q2 / Q2.5 / Q3...` labeling:

| Label | `halfQuadratureIndex` |
|---|---|
| Q1 | 0 |
| Q1.5 | 1 |
| Q2 | 2 |
| Q2.5 | 3 |
| Q3 | 4 |
| Q4 | 6 |

So the request's worked example (boundaries at Q1, Q3, Q4) is indices
`0, 4, 6` → sections `(0→4)=2Q`, `(4→6)=1Q` — matching exactly.

If a track has no half-quadrature grid yet (i.e. it hasn't been through
`scripts/product/analyze_new_library_track_v1.py`'s beat/anchor stage, or the
half-quadrature export for New Official Library tracks doesn't exist
yet — see Game 4 spec §14 Q3), annotation cannot start for that track.
This is a prerequisite, not a gap in this design: ground truth is
structurally defined in terms of a grid that must already exist.

---

## 4. Validation

| Rule | Check |
|---|---|
| Strictly increasing | `boundaries` sorted by `halfQuadratureIndex`, no two boundaries share an index |
| Within track | `0 <= halfQuadratureIndex < gridSnapshot.positionCount` for every boundary |
| Valid section duration | for every consecutive pair, `steps = boundaries[i+1].halfQuadratureIndex - boundaries[i].halfQuadratureIndex` must satisfy `steps === 1 \|\| steps % 2 === 0` (1 step = 0.5Q, the one allowed odd case; any other odd step count would be a disallowed `X.5Q` for X≥1) |
| No overlap / no internal gaps | Guaranteed by construction: `DerivedSection[]` is built from consecutive boundary pairs, so adjacent sections always tile with zero gap and zero overlap. The only possible "gaps" are lead-in and tail (below), not internal ones. |
| Grid match | `gridSnapshot.positionCount`/`beatsPerStep` must match the track's current `HalfQuadratureGrid` at load time; mismatch means the underlying analysis changed since annotation and the file should be flagged stale (surfaced to the annotator, not silently trusted) |

### Lead-in / tail — RESOLVED (was Q1, see §9)
**Partial ground truth is explicitly allowed.** An annotator is never
required to cover the whole track. Three zones:

- **`UNANNOTATED_LEAD_IN`** — everything strictly before
  `boundaries[0].halfQuadratureIndex` (this includes, but is not limited
  to, genuine pre-grid audio before `positions[0]` — the annotator may
  also simply choose to start annotating later than index 0; both cases
  are the same zone). Never treated as a section, never inferred.
- **Annotated range** — from `boundaries[0]` to `boundaries[last]`
  inclusive. Within this range, coverage **must** be complete and
  continuous: no gaps, no overlaps (§4's existing rules already guarantee
  this by construction, since `DerivedSection[]` tiles consecutive
  boundaries with zero gap/overlap — that guarantee is unchanged, it now
  just explicitly does not extend outside `[boundaries[0],
  boundaries[last]]`).
- **`UNANNOTATED_TAIL`** — everything strictly after
  `boundaries[last].halfQuadratureIndex`. Same treatment as lead-in:
  never a section, never inferred.

**Saving is valid with a non-empty lead-in and/or tail.** Validation (§4's
table) only applies *within* the annotated range; it never requires or
checks coverage of lead-in/tail. Consumers (§7) must treat both zones as
"no ground truth here," never assume the nearest annotated section
silently extends into them. This is now a resolved decision, not an open
point — see §9.

---

## 5. Storage

`data/new_library_analysis/<track_id>/section_ground_truth.json` — the
exact location proposed in the request, confirmed to be the right choice
because it is **already the real, isolated New Official Library namespace**
this session built for `scripts/product/analyze_new_library_track_v1.py`'s output
(`beat_clock.json`, `three_bit_timeline.json`, etc. all already live at
`data/new_library_analysis/<track_id>/`, using the exact same
`track_id_for(source_url, audio_path)` stable id). No new namespace is
needed:

- **Separated from legacy**: already true of the whole
  `data/new_library_analysis/` tree — never `output/` (legacy/Codex-active).
- **Versionable**: the `version` field (§1) covers schema evolution; the
  file itself is a single JSON overwritten in place. Since there is no
  multi-user collaboration requirement, a full edit-history log is not
  proposed — but writing a `.bak` copy of the previous file before each
  overwrite (mirroring the no-silent-data-loss caution already used
  elsewhere in this project, e.g. the Bandcamp import's no-overwrite
  filename rule) is a cheap, recommended safety net.
- **Associated with the stable trackId**: by construction (directory name
  = `track_id`, `SectionGroundTruth.trackId` duplicated inside the file
  for self-description/integrity checking).
- **Editable/replaceable**: a plain file overwrite; §6 covers the editing
  operations themselves.
- **No Rekordbox dependency**: purely a local JSON file, never touches
  `master.db`.

---

## 6. Editing

Required operations, all pure/local (no multi-user concerns):

- **Add boundary**: append + re-sort by `halfQuadratureIndex`, reject on
  duplicate index (§4).
- **Delete boundary**: remove by `id`; the two sections adjacent to it
  merge into one derived section automatically (no explicit "merge"
  action needed — it falls out of §1.1's derive-don't-store model).
- **Move boundary**: update `halfQuadratureIndex` on the existing `id` (so
  its own `label`/`notes` travel with it), re-validate §4's ordering rule,
  re-sort if needed.
- **Save**: write the file (with the `.bak` safety copy from §5),
  updating `annotatedAt`.
- **Reopen and continue**: load the file, reconstruct `boundaries`,
  re-derive `DerivedSection[]` for display, continue editing from where it
  left off — no session state beyond the file itself.

This is a small, focused tool. It is **not implemented in this turn** —
this document only specifies it so its later implementation has a clear,
already-reviewed contract to build against, following the same
POC-page-per-feature convention already used for Games 1–3
(`quadrature-count-poc.html`, `pivot-match-poc.html`,
`free-pivot-poc.html` → a future `section-ground-truth-poc.html`), reusing
`CDJScreen`/`CDJOverview` in single-deck mode.

---

## 7. Game 4 consumption

`SectionGroundTruth` describes **one track's own structure**, independent
of any specific mix. A given mix plan in Game 4 only cares about the
*portion* of that structure between the plan's own chosen points (Play,
Pivot, Close) — so Game 4 must **slice**, not consume the file whole:

1. Resolve the mix plan's own `Pivot`/`Play`/`Close` `halfQuadratureIndex`
   values for the track in question (from that specific `MixPlan`, per
   the Game 4 spec — never from this file).
2. Compute `DerivedSection[]` from the track's `SectionGroundTruth.boundaries`
   (§1.1).
3. Clip that list to the mix plan's own window (`Play→Pivot` for Track B's
   pre-pivot comparison, `Pivot→Close` for both tracks' post-pivot
   comparison, `Play→Pivot`-equivalent window on Track A too — per the
   Game 4 spec, Track A's pre-pivot window is the same physical span as
   B's `Play→Pivot`).
4. If a mix-plan boundary (e.g. the user's Pivot) falls **inside** a
   ground-truth section rather than exactly on one of its edges, that
   section is clipped at the mix-plan boundary for comparison purposes
   only — the ground-truth file itself is never modified by this process.
5. **`NO_GROUND_TRUTH`, resolved (§9):** if any of Play, Pivot, Close, the
   PRE-PIVOT window, or the POST-PIVOT window falls even partially outside
   the annotated range (§4 — i.e. in `UNANNOTATED_LEAD_IN` or
   `UNANNOTATED_TAIL`), the section/duration/count comparison for that
   window is marked exactly `NO_GROUND_TRUTH` — **never** `incorrect` and
   never silently treated as zero sections or a pass. This is a distinct,
   third state alongside `correct`/`incorrect`, not a variant of either.
   Critically, this only suppresses the **section-comparison** (HUMAN/
   MUSICAL, §11 stages E/F/G/H of the Game 4 spec) for that window — the
   **HARD FACT** temporal checks that don't depend on ground truth at all
   (Pivot/Close on-grid, Play-vs-ideal-launch, typed quadrature count,
   section-sum coherence, matching-span alignment) keep evaluating
   normally as long as the track's half-quadrature grid itself exists
   (§3) — grid absence and ground-truth absence are independent
   conditions, and only the latter triggers `NO_GROUND_TRUTH`.

What this feeds, per the Game 4 spec's §11 stages:

- **Pre-pivot / post-pivot section count** (stages E/G): compare the
  count of the user's own submitted sections in that window against the
  clipped `DerivedSection[]` count — diagnostic/diff, never an absolute
  verdict (Game 4 spec §11).
- **Duration per section** (stages F/H, the HUMAN-GROUND-TRUTH-inheriting
  half): compare each submitted section's duration against the
  corresponding clipped ground-truth section, where a correspondence
  exists (by position/order, not by guessed semantic identity).
- **Section/quadrature matching** (stage I): **not** informed by this
  file at all. Matching is an A↔B pairing that belongs entirely to the
  specific exercise's `MixPlan.matches` (Game 4 spec §8) — ground truth
  here is single-track structure, never a cross-track pairing, exactly as
  the request states.

---

## 8. Deliverable status

This document is the deliverable. No annotation tool, no Game 4 code, no
changes to Games 1–3 or any shared CDJ/visual component were made to
produce it.

---

## 9. Resolved decisions (Q1 was an open question in V1)

**Q1 — Partial annotation tail policy: RESOLVED.** Partial ground truth is
explicitly allowed:

- Before the first annotated boundary → `UNANNOTATED_LEAD_IN`.
- Between the first and last annotated boundary → coverage must be
  **complete and continuous** (§4's existing gap/overlap/duration rules,
  unchanged, now scoped explicitly to this range).
- After the last annotated boundary → `UNANNOTATED_TAIL`.

**Save is valid** even with a non-empty lead-in and/or tail — saving is
never refused for incomplete coverage. Validation only ever checks the
*annotated* range; it never requires or checks lead-in/tail coverage.

**Game 4's behavior outside the annotated range is also resolved (§7):**
if any of Play, Pivot, Close, the PRE-PIVOT window, or the POST-PIVOT
window falls even partially in `UNANNOTATED_LEAD_IN` or
`UNANNOTATED_TAIL`, the section/duration/count comparison for that window
is marked `NO_GROUND_TRUTH` — never `incorrect`. HARD FACT temporal checks
that don't need ground truth (grid alignment, launch math, typed
quadrature counts, sum coherence, matching-span alignment) are
unaffected and keep evaluating normally as long as the underlying
half-quadrature grid exists — grid absence and ground-truth absence are
independent conditions.

No other question in this document is blocking — grid reuse (§3), storage
location (§5), and the derive-don't-store data model (§1) all follow
directly from already-frozen decisions and existing code.
