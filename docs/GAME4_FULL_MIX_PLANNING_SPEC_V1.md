# Game 4 — Full Mix Planning — Functional Spec V1

Status: **design document only.** Nothing described here has been
implemented. Game 1 (Quadrature Count), Game 2 (Pivot Match), Game 3 (Free
Pivot / Energy Continuity), `MixTrainerApp.tsx`, and every shared CDJ
screen component were only read for this document, never modified.

**Revision note (this update):** the three V1 open questions are now
resolved (§14) and a resolution error in V1 is corrected throughout: V1
incorrectly assumed Game 4 works at full-quadrature resolution only. The
correct minimum structural unit is **0.5Q (half-quadrature = 4 bars = 16
beats)**, matching Game 3's existing half-quadrature grid. Every section
below that referenced full-quadrature-only snapping, `computeIdealLaunch`,
or a new full-quadrature snap function has been corrected.

Scope: this defines the conceptual/functional design for a 4th Mix Trainer
exercise that simulates the full mental process of planning a mix between
two tracks — not just a single micro-skill (counting quadratures, matching
a pivot, judging energy continuity) but the whole PLAY → PIVOT → CLOSE
structure, including how each track's material is broken into sections and
how those sections match against each other.

---

## 1. Concepts

### Track A / Track B
Track A is the track currently playing (the "outgoing" track). Track B is
the track being introduced (the "incoming" track). Both are loaded the
same way Games 2/3 already load two tracks side by side (see §10).

### Quadrature
1 quadrature = 8 bars = 32 beats (4/4) — same unit Games 1–3 already use
(`QUADRATURE_BEATS = 32` in `scripts/run_bass_quality_diagnostic_v1.py`).

### Half-quadrature (structural minimum unit) — **corrected in this revision**
**0.5Q = 4 bars = 16 beats.** This is the minimum structural resolution
for Game 4's Pivot, Close, and section boundaries — the same grid Game 3
already built and uses (`HalfQuadratureGrid`, `beatsPerStep = 16`,
`frontend/public/half-quadrature-grid/<track_id>.json`, produced by
`scripts/export_half_quadrature_energy_for_trainer_v1.py`). Game 4 does
**not** need a new full-quadrature-only snap grid — it reuses Game 3's
half-quadrature grid directly.

**Valid section durations (this revision, current restriction):**
`{ 0.5, 1, 2, 3, 4, 5, ... }` quadratures — i.e. exactly one half-step
value plus whole quadratures. **Not valid for now:** `1.5`, `2.5`, or any
other non-integer value above `0.5` (e.g. a section cannot be declared as
"1.5Q" today). This is a deliberate, explicit restriction for V1 of Game
4, not a technical ceiling — it may be loosened later.

### Pivot
The main point where the mix's attention/transition passes from A to B.
Structurally this is **a synced pair of positions**, not a single instant —
`{ pivotA: on Track A's half-quadrature grid, pivotB: on Track B's
half-quadrature grid }` — exactly the shape Game 3 already uses for its
Pivot A / Pivot B, at the **same 0.5Q resolution** Game 3 already uses.
"The Pivot" in conversation refers to this pair, not one timestamp; a
single track never has a pivot on its own.

### Play
The point on Track B where the user must press play so that B's structure
arrives correctly at the Pivot. Expressed as a **quadrature distance from
the Pivot** (`PLAY → PIVOT = X quadratures`, X drawn from the same valid
set as section durations, §1 above). The Play *click* itself may snap to
the real beat grid (finer than 0.5Q) if the launch-tolerance logic needs
that precision (§5) — the structural boundary (0.5Q) governs Pivot/Close/
sections, not necessarily every pixel of Play's own placement.

### Close (redefined for this game)
**CLOSE = the point up to which Track A is kept in the mix.** After CLOSE,
Track A exits definitively. This is a new concept — Games 1–3 have no
equivalent. It is a single point on Track A's own **half-quadrature
grid** (0.5Q resolution, same as Pivot), always located strictly after
Pivot A.

So the mix is planned as:

```
PLAY (on B)  →  PIVOT (A+B synced)  →  CLOSE (on A)
```

### Section
A **section** is a continuous musical passage governed by the same logic
until a perceptible musical change occurs (an element enters/exits,
texture changes, bass changes, a mini-drop, a fill, a rhythmic or
melodic/harmonic change, or an important change in phrase behavior).
Duration is always expressed in quadratures (from the valid set in §1),
never in raw bars or timestamps.

**Critically: this is the human perceptual definition, not a signal.**
Per the user's explicit instruction, PSSI is **not** assumed to define
sections. PSSI may be investigated later as an *auxiliary* signal, but it
is never automatic ground truth for what a "section" is in this game.

---

## 2. Game loop

Screens (naming follows the existing `Screen` union pattern in
`MixTrainerApp.tsx` / each game's own internal screen state):

1. **menu** — pick Track A and Track B. For now, drawn from the same
   dev/POC pool Games 1–3 use (`TRAINER_TRACKS`) — see §14 Q3 for the
   real-pool roadmap; this does not block building the rest of the game.
2. **mark-pivot** — two-step marking, same flow as Game 3's `pivot-a` →
   `pivot-b` screens, snapped to the **half-quadrature (0.5Q) grid**,
   reusing Game 3's `findNearestHalfQuadraturePosition` **directly** (not
   a new function — corrected from V1, which wrongly proposed a new
   full-quadrature-only snap function).
3. **mark-play** — on Track B's overview, the user clicks/drags to place
   the Play point and types a number answering "PLAY → PIVOT = X
   quadratures" (X from the valid set in §1). Both the click position and
   the typed number are captured and both are checked (§11 stage B/C) —
   the literal "combines Game 1 + Game 2" instruction, not a metaphor.
   The click itself may use Game 2's real-beat `snapToNearestBeat` if
   finer-than-0.5Q precision is needed for launch-tolerance scoring (§5).
4. **mark-close** — on Track A's overview, a single click/drag snapped to
   the **half-quadrature grid** (same resolution as Pivot), constrained to
   be after Pivot A.
5. **sections-pre-pivot** — two-column UI (Track A / Track B), each column
   a vertically-stacked, user-extendable list of section cards; each card
   is `SECTION N` + a quadratures-duration input restricted to the valid
   set (§1). Describes the shared PLAY → PIVOT window on both tracks.
6. **sections-post-pivot** — same UI pattern, describes the PIVOT → CLOSE
   window on **both** tracks — resolved in this revision: Track B's
   post-pivot window is the *same physical span* as Track A's Pivot→Close
   (§14 Q1), not an independently-open window. Visually separated from
   step 5 by an explicit PRE-PIVOT / PIVOT / POST-PIVOT divider (§9).
7. **matching** — the user groups A-section(s) against B-section(s) within
   each phase (pre/post), a many-to-many mapping at section *and*
   quadrature granularity (§8, "Matching").
8. **reveal** — a **hybrid diagnostic report**, resolved in this revision
   (§14 Q2, §11): HARD FACT stages show correct/incorrect + quantitative
   error; HUMAN/MUSICAL stages show a diagnostic comparison against human
   ground truth *when available*, never an absolute verdict. **There is no
   global PASS/FAIL and no single mix-quality score.**

Every screen stays mounted for the session per `MixTrainerApp.tsx`'s
existing pattern (`display:none` toggling, not unmount) so in-progress
marking/section data survives menu navigation, and Game 4 receives the
same `active` prop the other three already check in their countdown
effects — if Game 4 has a timer at all (not required by this spec; Game 3
has no timer either and this document does not add one).

---

## 3. Data model

Purely descriptive — no code is being written yet. Shapes are expressed
in TypeScript-like pseudocode for precision, matching the vocabulary
already used by `pivotMatchTypes.ts` / `freePivotEnergyEngine.ts`.

```
// Corrected in this revision: positions are half-quadrature-grid
// positions (Game 3's HalfQuadraturePosition shape), not a new
// full-quadrature-only QuadraturePosition.
StructuralPosition = {
  track: 'A' | 'B'
  halfQuadratureIndex: number  // index into that track's HalfQuadratureGrid (steps of 16 beats)
  timeSeconds: number          // real time, from the cached Anchor V2 grid
}

Pivot = { a: StructuralPosition; b: StructuralPosition }

PlayPoint = {
  clicked: { timeSeconds: number; track: 'B' }  // may be finer than 0.5Q - see §1/§5
  statedQuadraturesToPivot: number               // from the valid set: {0.5, 1, 2, 3, ...}
}

ClosePoint = StructuralPosition   // on Track A, halfQuadratureIndex > pivot.a.halfQuadratureIndex

Phase = 'pre-pivot' | 'post-pivot'

Section = {
  id: string
  track: 'A' | 'B'
  phase: Phase
  order: number          // position within its column, top to bottom
  quadratures: number    // duration - must be one of {0.5, 1, 2, 3, 4, ...}; 1.5/2.5/etc. not allowed for now
}

MatchLink = {
  phase: Phase
  aSectionIds: string[]   // one or more Section.id from track A, same phase
  bSectionIds: string[]   // one or more Section.id from track B, same phase
  // quadratures spanned is derived (sum of the matched sections on each
  // side), not stored redundantly - see §11 stage I for the coherence
  // check this enables.
}

// New in this revision (§2 "reveal" / §11 hybrid scoring): optional,
// only present for tracks that already have a human-authored reference.
// Never used to auto-generate a verdict - purely for the diagnostic
// comparison the hybrid model allows for HUMAN/MUSICAL stages.
SectionGroundTruth = {
  trackId: string
  phase: Phase
  sections: Array<{ order: number; quadratures: number }>
  source: string   // e.g. "human-annotated-2026-09-17", freeform provenance note
}

MixPlan = {
  trackA: TrackRef
  trackB: TrackRef
  pivot: Pivot
  play: PlayPoint
  close: ClosePoint
  sections: Section[]      // all four lists (A-pre, B-pre, A-post, B-post)
  matches: MatchLink[]
}
```

Notes on the two shared-window anchors this model depends on (see §11 for
how each is validated):

- **Pre-pivot window** = PLAY → PIVOT, on both tracks. `sum(A pre-pivot
  sections)` and `sum(B pre-pivot sections)` should each equal
  `statedQuadraturesToPivot` (same physical duration, same tempo once
  synced).
- **Post-pivot window** = PIVOT → CLOSE-A, on **both** tracks — resolved
  in this revision (§14 Q1). `sum(A post-pivot sections)` must equal
  `sum(B post-pivot sections)`, both equal to
  `close.halfQuadratureIndex - pivot.a.halfQuadratureIndex` (expressed in
  quadratures). Track B may keep playing after the moment that
  corresponds to Track A's CLOSE, but anything past that point is **out
  of scope** for this exercise's sections/matching — it is simply not
  described or matched here.

---

## 4. Reusable from Game 1 (Quadrature Count)

- `checkAnswer`-style exact/tolerance numeric comparison
  (`trainer/quadratureCountEngine.ts`) — directly reusable for validating
  the typed "PLAY → PIVOT = X quadratures" answer (§11 stage C), extended
  only to accept the `{0.5, 1, 2, ...}` valid set instead of integers only.
- `QuadratureGrid` / `QuadratureGridEntry` type and `loadQuadratureGrid` —
  still relevant wherever a *whole*-quadrature reference is useful (e.g.
  displaying "quadrature 7" labels), even though snapping itself now uses
  the half-quadrature grid (§6).
- `CDJScreen` usage pattern with dashed markers for a single deck —
  template for how Game 4 marks Pivot/Play/Close visually.
- The countdown-timer `useEffect` + `active`-prop pause pattern, *if* Game
  4 ends up timed (not required by this spec).

## 5. Reusable from Game 2 (Pivot Match)

- `snapToNearestBeat` and `classifyClick`, **imported and used
  unmodified** — corrected in this revision. V1 wrongly proposed
  "adapting" these into a new quadrature-resolution tolerance scale; in
  fact Game 3 already imports both **verbatim** from
  `pivotMatchEngine.ts` for its own Play/launch step, and Game 4 should do
  the same. `classifyClick` operates on real beat-level error regardless
  of which grid the candidate positions came from, so no new tolerance
  scale needs inventing — the existing EXACT/±1 BEAT/±1 BAR/WRONG buckets
  apply as-is to Game 4's Play step.
- **`computeIdealLaunch` is *not* directly reusable for Game 4** —
  corrected in this revision. That function does 32-beat
  quadrature-*index* arithmetic, which collides whenever two positions
  fall inside the same quadrature — exactly the problem Game 3's own file
  header already documents. Since Game 4's Pivot can now land on a 0.5Q
  boundary, Game 4 needs the same fix Game 3 already has: see §6,
  `computeIdealLaunchFromBeatIndex`.
- The two-step click-then-ENVIAR interaction (never evaluate mid-drag,
  only on explicit submit) — reused for marking Play and Close.
- The 3-marker visual vocabulary (PIVOTS / USER SELECTION / CORRECT
  ANSWER) — reused as a *pattern*, extended with more categories (PLAY,
  CLOSE, section boundaries) since Game 4 has more marker types than Game
  2 (§9).
- The two-`CDJScreen` side-by-side flex layout (Track A left/interactive,
  Track B right) — copied pattern, not a shared component today, but
  stable and directly reusable by copying.
- The explicit framing that PSSI-derived candidates (Down/Chorus proxies)
  are **not** a confirmed Pioneer/musical semantic, just a practical proxy
  — the same epistemic caution applies to anything Game 4 might borrow
  from PSSI later (§12).

## 6. Reusable from Game 3 (Free Pivot / Energy Continuity)

- **`findNearestHalfQuadraturePosition`, imported and used directly** —
  strengthened in this revision from "template" to direct reuse, since
  Game 4's Pivot/Close/section-boundary resolution is now explicitly the
  same 0.5Q grid Game 3 already built.
- **`computeIdealLaunchFromBeatIndex`, imported and used directly** —
  strengthened in this revision from "not needed" to the correct reused
  function for Play-distance math, replacing Game 2's `computeIdealLaunch`
  (§5) precisely because Game 4 shares Game 3's half-quadrature-resolution
  collision problem.
- The two-pivot marking flow (`pivot-a` → `pivot-b` screens) — direct
  template for Game 4's own Pivot A/B marking step.
- The "no automatic scoring where there is no oracle" precedent — this
  revision's hybrid scoring model (§11) generalizes exactly this
  precedent: HUMAN/MUSICAL stages get a diagnostic readout, never a forced
  verdict, the same way Game 3's energy continuity has no correctness
  score, only a descriptive `RISE/DROP/NEUTRAL/UNAVAILABLE` readout.
- Confirmation that real cached Anchor V2 `beat_times` (never re-derived)
  is the correct timing source underlying the half-quadrature grid — same
  discipline applies to any future export feeding Game 4 from New
  Official Library tracks (§14 Q3).

## 7. New logic required

- **Close-point marking**: single point on Track A, after Pivot A, on the
  half-quadrature grid. No existing game marks a point on the *currently
  playing* deck as an "exit" point — new interaction, though mechanically
  a simplified (single-click) version of the existing snap-and-place
  pattern using `findNearestHalfQuadraturePosition`.
- **Section list UI** (four independent lists: A-pre, B-pre, A-post,
  B-post): a repeatable "add section" card with a quadratures-duration
  input restricted to `{0.5, 1, 2, 3, ...}`. No existing game has a
  variable-length, user-authored list like this — new component.
- **Section-sum coherence checker**: compare a phase's per-track section
  sum against its target quadrature count, and (post-pivot, §1/§14 Q1)
  check A's and B's post-pivot sums equal each other, not just each
  "coherent" with a target — new logic.
- **Matching UI**: build many-to-many `MatchLink`s between A-sections and
  B-sections within a phase, and validate that matched groups' quadrature
  spans line up on the shared phase timeline (§11 stage I). No existing
  game has a many-to-many grouping interaction.
- **Marker text rendering**: `drawMarker` in `CDJOverview.tsx` currently
  ignores `Marker.label`/`sublabel` entirely (the field exists but is
  never drawn) — Game 4's "PLAY / PRE-PIVOT / PIVOT / POST-PIVOT / CLOSE"
  vertical concept (§9) needs visible text labels. Extending shared
  `drawMarker` to render `label` when present is additive/backward
  compatible (Games 1–3 never populate it today), but this is an
  implementation-time decision, not something to change now.
- **Hybrid diagnostic report renderer** (§11): a `reveal` screen that
  renders HARD FACT stages as correct/incorrect + numeric error, and
  HUMAN/MUSICAL stages as a neutral diagnostic (optionally diffed against
  `SectionGroundTruth` when one exists for the loaded track pair) — with
  no code path that collapses this into one overall score. New logic;
  no existing game has more than one scoring philosophy to reconcile.
- Whichever export script (if one is needed) produces/extends the
  half-quadrature grid for arbitrary New Official Library tracks,
  following the exact `scripts/export_half_quadrature_energy_for_trainer_v1.py`
  precedent (read-only reshape of already-cached data, never recomputing
  Anchor V2) — relevant once §14 Q3's pool expansion is picked up.

## 8. Matching semantics (elaboration of the source request)

Matching is explicitly **not** assumed to be 1:1 between A-sections and
B-sections. A single A-section can match multiple B-sections and vice
versa; a `MatchLink` groups one or more **section occurrences** (§8.1) on
each side. The only structural requirement is that both sides of a
`MatchLink` fall in the same phase (pre-pivot links never mix with
post-pivot sections) — matching is scoped per phase, not global, because
PLAY→PIVOT and PIVOT→CLOSE are musically distinct passes of the mix.

### 8.1 Section occurrences (implemented, this revision) — matching-only temporal breakdown

A Section with loops plays back in more than one distinct temporal slot in
the actual mix: its own original play-through, then each loop repeat.
Matching needs to reference those slots individually - e.g. Section A1
(base 2Q, loop length 2Q, loop count 1) should be able to match its
**Original** play-through to one B-section and its **Loop 1** repeat to a
*different* B-section, since those really are two separate moments in
time. Before this revision, Matching only ever saw A1 as one
undifferentiated 4Q block, losing that information.

**This never creates a new kind of Section.** A1 is still exactly one
Section everywhere else in the game - section-count validation, Ground
Truth, `effectiveQuadratures`, Structure display. `SectionOccurrence` is a
purely **derived**, matching-only view:

```
SectionOccurrence = {
  sectionId: string
  occurrenceType: 'original' | 'loop'
  loopIndex?: number   // 1-based, only for 'loop'
  quadratures: number  // this slice's own duration
}
```

`deriveSectionOccurrences(section)` (`fullMixPlanningEngine.ts`) computes
this on the fly from the Section's own `quadratures`/
`loopLengthQuadratures`/`loops` - e.g. base=2Q/loopLength=2Q/loops=1 →
`[Original 2Q, Loop 1 2Q]`; base=2Q/loopLength=1Q/loops=2 → `[Original 2Q,
Loop 1 1Q, Loop 2 1Q]`. The sum of an occurrence list always equals
`effectiveQuadratures(section)` exactly (same migration fallback: an
unset `loopLengthQuadratures` with `loops > 0` derives `loopLength =
quadratures`) - nothing here changes the loop model or its formula (§1's
sibling doc note on loops).

`MatchLink.aOccurrenceKeys`/`bOccurrenceKeys` (renamed from
`aSectionIds`/`bSectionIds`) reference occurrences via `occurrenceKey()` -
a stable string id like `"<sectionId>:original"` or
`"<sectionId>:loop:2"` - so `A1.original ↔ B1` and `A1.loop1 ↔ B2` can be
two independent `MatchLink`s (or two occurrence keys within one
many-to-many link). Match consistency (`validateMatchLink`) sums the
resolved quadratures of the selected occurrences on each side, exactly as
before, just at occurrence instead of whole-section granularity.

**UI**: the Matching sub-area (planning and Memory Recall alike) lists
each section's occurrences as individually selectable checkboxes -
`SECTION 1` / `Original — 2Q` / `Loop 1 — 2Q` - rather than one checkbox
per whole section. Reveal shows the human label with no internal ids:
`A Section 1 — Original ↔ B Section 1 — Original` / `A Section 1 — Loop 1
↔ B Section 2 — Original`.

**Memory Test**: Memory Recall's own RECALL MATCHING area lists
occurrences derived from the user's own *reconstructed* sections (never
the original's), so a remembered loop becomes a selectable matching
option the same way it does during planning - matched against `original`
only in Reveal's MEMORY ACCURACY block, by `(order, occurrenceType,
loopIndex)` identity (Section.id is never comparable across the two
plans, same discipline as §16/§17's section/structure comparison).

---

## 9. Front concept (structure only, no visual design)

Two columns, Track A left / Track B right, each a vertical stack of
section cards. Minimum card content: `SECTION N` + a quadratures input.
The column must visibly separate three zones top-to-bottom:

```
PLAY            (Track B only — Track A has no Play marker)
| PRE-PIVOT     (section cards for both columns)
PIVOT           (shown on both columns, synced marker pair)
| POST-PIVOT    (section cards for both columns)
CLOSE           (Track A only — Track B has no Close marker, but its
                 post-pivot sections still stop at the same physical
                 point, per §1/§14 Q1)
```

Eventual connections/matching between A-section and B-section cards
(from §8) should render as some visual link between the two columns, but
the exact treatment (lines, shared color, drag-to-connect, etc.) is left
to a later visual design pass, per the source request ("Claude Design hará
el diseño visual final más adelante"). This document only fixes the
structural requirement: two columns, stacked cards, three labeled zones,
and a data-level link between matched cards.

---

## 10. Relation to existing games — reuse summary

| Existing game | What Game 4 reuses | How |
|---|---|---|
| Game 1 | `checkAnswer` pattern (extended to the `{0.5,1,2,...}` set), `QuadratureGrid`/`loadQuadratureGrid` (whole-quadrature labeling only) | Validating the typed PLAY→PIVOT answer |
| Game 2 | `snapToNearestBeat`, `classifyClick` (both unmodified, direct import), click+ENVIAR flow, 3-marker vocabulary, two-CDJScreen layout | Play click placement + tolerance scoring |
| Game 3 | `findNearestHalfQuadraturePosition`, `computeIdealLaunchFromBeatIndex` (both direct import), two-pivot marking flow, "no oracle → no forced verdict" precedent | Pivot/Close/section-boundary snapping and distance math; hybrid scoring philosophy |

Nothing in Games 1–3 is modified to build Game 4 — every reuse above is
either importing a pure function as-is (`classifyClick`,
`findNearestHalfQuadraturePosition`, `computeIdealLaunchFromBeatIndex`) or
copying an interaction *pattern* into new, Game-4-owned files (new engine
file, new game component), exactly how Game 3 already reused Game 2's
`snapToNearestBeat`/`classifyClick` by import rather than by editing
`pivotMatchEngine.ts`.

---

## 11. Validation model — hybrid scoring (resolved, §14 Q2)

**There is no global PASS/FAIL and no single mix-quality score.** Every
stage is classified as one of:

- **HARD FACT** — mathematically/structurally checkable. Gets a
  correct/incorrect verdict *for that stage* plus a quantitative error
  where relevant (e.g. "off by 1.5 quadratures").
- **HUMAN / MUSICAL GROUND TRUTH** — no automatic oracle exists for
  arbitrary user-picked tracks. Never produces an absolute "wrong". If a
  human-authored `SectionGroundTruth` exists for the loaded track pair,
  show a diagnostic comparison/diff against it; if none exists, show the
  user's own construction with no correctness judgment at all.

| Stage | Check | Classification | Treatment |
|---|---|---|---|
| A. Pivot | Pivot A/B land exactly on the half-quadrature grid | HARD FACT (on-grid) | correct/incorrect (structural, by construction) |
| A. Pivot | Whether this is a *musically sound* transition point | HUMAN/MUSICAL | diagnostic only, no verdict |
| B. Play point | Click matches the ideal launch (via `computeIdealLaunchFromBeatIndex` + `classifyClick`) | HARD FACT | correct/incorrect + beat-error, Game-2-style buckets |
| C. Play→Pivot quadrature count | Typed number matches the actual half-quadrature-index distance | HARD FACT | correct/incorrect + quadrature-error |
| D. Close | On-grid and strictly after Pivot A | HARD FACT | correct/incorrect (structural) |
| D. Close | Whether this is the musically right moment to drop Track A | HUMAN/MUSICAL | diagnostic only, no verdict |
| E. Pre-pivot section count | — | HUMAN/MUSICAL | diagnostic/diff vs. `SectionGroundTruth` if available |
| F. Structural consistency of pre-pivot sections (corrected, see below) | EffectiveSum(A) == EffectiveSum(B) | HARD FACT (structural consistency, not vs. the physical window) | CONSISTENT/MISMATCH + quadrature-delta; inherits E for per-section correctness |
| G. Post-pivot section count | — | HUMAN/MUSICAL | diagnostic/diff vs. `SectionGroundTruth` if available |
| H. Structural consistency of post-pivot sections (corrected, see below) | EffectiveSum(A) == EffectiveSum(B) | HARD FACT (structural consistency, not vs. the physical window) | CONSISTENT/MISMATCH + quadrature-delta; inherits G |
| I. Section/quadrature matching | Matched groups' quadrature spans align on the shared phase timeline | HARD FACT (structural/offset check) | correct/incorrect + offset-error |
| I. Section/quadrature matching | Whether the matched content is musically coherent | HUMAN/MUSICAL | diagnostic only, no verdict |

### Validatable automatically (HARD FACT)
- Pivot/Close are exactly on the half-quadrature grid (structural).
- Typed PLAY→PIVOT count equals the real half-quadrature-index distance.
- Play click vs. ideal launch, bucketed by `classifyClick`'s tolerance.
- Close strictly after Pivot A.
- **Structural consistency (corrected this revision): each phase's Track
  A EFFECTIVE total (loops included) must equal Track B's EFFECTIVE total
  for that phase — never each track's sum independently against the
  physical Play→Pivot/Pivot→Close window.** A track legitimately loops a
  section specifically to stretch its effective duration out to match the
  other track's structure, so `effective != physical window` is expected,
  not an error — the physical window stays computed and displayed exactly
  as before (real, untouched timing math), just as reference context, not
  a Structure correctness target. `checkStructuralConsistency(sections,
  phase)` (`fullMixPlanningEngine.ts`) implements this; the older
  `checkSectionSum(...).correct` (vs. the physical window) is kept only
  for its reference numbers and must never drive a correct/incorrect
  verdict any more.
- Matched groups' quadrature spans agree in position, not just length.

### Requires human ground truth (never an absolute verdict)
- Musical quality of the chosen Pivot.
- Musical quality of the chosen Close point.
- The actual number and boundaries of sections (the core subjective
  judgment this whole game is practicing) — diagnostic/diff only, against
  `SectionGroundTruth` when a track has one.
- Whether a given A/B section matching is musically coherent.

---

## 12. Explicit non-assumption

PSSI is **not** treated as ground truth for sections anywhere in this
design. It may be investigated later purely as an auxiliary signal (e.g.
to suggest candidate section boundaries the user can accept/reject/edit),
but nothing in the validation model in §11 depends on PSSI being correct,
and no stage silently substitutes a PSSI boundary for a human judgment.

---

## 13. Deliverable status

This document is the deliverable. No code, no new engine files, no
changes to `MixTrainerApp.tsx`, Game 1/2/3, or any shared CDJ component
were made to produce it or this revision.

---

## 14. Resolved decisions (were open questions in V1)

**Q1 — Track B's post-pivot section-sum target: RESOLVED.** Within the
evaluated mix interval, Track A and Track B share the same physical
window, `Pivot → Close-A`. Therefore `sum(A post-pivot sections) ==
sum(B post-pivot sections)` for that interval (equality, not mere
coherence). Track B may continue playing past the point corresponding to
Track A's Close, but that continuation is **out of scope** for this
exercise's sections and matching — it is not described, not scored, not
matched.

**Q2 — Overall result model: RESOLVED.** No global PASS/FAIL, no single
mix-quality score. Hybrid model (§11): HARD FACT stages get
correct/incorrect plus a quantitative error; HUMAN/MUSICAL stages never
get an absolute "wrong" — they get a diagnostic readout, compared against
human-authored ground truth (`SectionGroundTruth`, §3) when one exists for
the loaded track pair, and shown without judgment when one doesn't.

**Q3 — Track pool: RESOLVED (roadmap, not a blocker).** The current
2-track pool (`TRAINER_TRACKS`: `running_in_circles`, `escape_velocity`)
is for development, POC, and engine/UI testing only — it is **not** Game
4's final pool. Game 4 is designed so that its future real pool is New
Official Library tracks that have human-authored section ground truth
(§3's `SectionGroundTruth`). Expanding the pool is explicitly **not** a
prerequisite for starting implementation — Game 4 can and should be built
first against the existing 2-track dev pool, with the data model (§3)
already shaped to accept richer tracks/ground truth later without a
redesign.

### Resolution correction carried through this revision
V1 stated Game 4 works at full-quadrature resolution only. This was
wrong: the correct minimum structural unit is 0.5Q (half-quadrature, 16
beats), matching Game 3's grid. Every section referencing pivot/close/
section-boundary snapping, or the ideal-launch computation, has been
corrected above (§1, §2, §3, §5, §6, §10, §11) to use the half-quadrature
grid and `computeIdealLaunchFromBeatIndex` instead of a new
full-quadrature-only mechanism.

---

## 15. Memory Test flow — **implemented** (§15–§18 built and verified)

**Status: implemented.** `FullMixPlanningGame.tsx` and
`fullMixPlanningEngine.ts` now build this flow.

**CORRECTION (this revision, supersedes the version of §15–§18 below where
they conflict): Memory Test evaluates STRUCTURAL memory only.** Pivot A,
Pivot B, Play, and Close were already decided during the original
planning pass — they are **not** re-asked during Memory Test. Only the
four things a mix-planner actually has to remember on a second listen are
tested: PRE/POST-pivot sections on both tracks, each section's base
quadratures/loop length/loop count, and the A↔B matching. Every mention
below of reconstructing Pivot/Play/Close, or of a TIMING comparison in
MEMORY ACCURACY, is superseded by this correction (§15.2, §15.3, §17.1,
§18 are updated accordingly below; §16's data model already supported
this - see its note on why no shape change was needed).

### 15.1 Where it inserts

Current flow (implemented):

```
... → sections (merged Sections + Matching, per the most recent revision) → reveal
```

New flow (designed, not built):

```
... → sections → PLAN COMPLETE → choose:
                    1. START MEMORY TEST   → memory-reconstruction → reveal (with MEMORY block)
                    2. GO TO FINAL VALIDATION → reveal (unchanged, no MEMORY block)
```

`PLAN COMPLETE` is a new, minimal screen — not a data-entry step, just the
fork point. It renders after the existing "Continue to Reveal" action
would have fired; the button previously labeled "Continue to Reveal" is
replaced by these two choices. Choosing **GO TO FINAL VALIDATION** must
behave exactly like today's "Continue to Reveal" — zero change to that
path's behavior, data, or screen.

### 15.2 START MEMORY TEST — sequence (corrected this revision)

1. **Snapshot.** The moment the user picks "Start Memory Test", the
   current `FullMixPlan` is deep-copied into an immutable field
   (`MemorySession.original`, §16). This copy is never mutated again for
   the rest of the session — it is the answer key, not working state.
2. **Reuse timing, don't re-ask it.** `MemorySession.reconstruction`
   starts as a copy of `original`'s own Pivot A, Pivot B, Play (click +
   stated quadratures), and Close — these are fixed, already-decided
   context (they determine the PRE/POST windows and expected quadrature
   targets), not something the user answers a second time. Only
   `reconstruction.sections` and `reconstruction.matches` start blank.
3. **Blind reconstruction screen: Sections only.** The flow goes
   **directly** to the Sections+Matching screen — `pivot-a`, `pivot-b`,
   `play`, and `close` are **skipped entirely** during Memory Test; there
   is nothing to mark there. The user reconstructs PRE-PIVOT sections
   (Track A/B), POST-PIVOT sections (Track A/B), each section's base
   quadratures/loop length/loop count, and the A↔B matching, writing into
   `reconstruction`. Nothing from `original`'s sections/loops/matching is
   displayed, pre-filled, or otherwise accessible (see §15.3).
4. **No exit back into the original plan's data mid-test.** The user
   cannot see `original`'s structural answers until the Reveal screen. If
   they abandon the Memory Test, `reconstruction` is discarded;
   `original`/the real plan is unaffected either way since it was never
   mutated.
5. **Completion.** After the reconstruction's own Sections+Matching step,
   the user reaches Reveal directly (no second "PLAN COMPLETE" fork) —
   Reveal then renders both PLAN VALIDATION (against `original`, exactly
   as today) **and** MEMORY ACCURACY (§17, §18) — structure and matching
   only, no timing rows.

### 15.3 What "hidden" means, per step — **RESOLVED (was Open Question 1)**

**Resolution rule (definitive, from the follow-up instruction): the
reconstruction screens keep today's real click-on-a-CDJ interaction
(reusing the existing CDJScreen component unmodified, same two-deck
layout, Track A left / Track B right), but every derived overlay is
stripped to zero at the moment reconstruction starts.** The waveform
image itself is real audio data (Track A's and Track B's actual ANLZ
waveform, exactly what §1.d's Rekordbox-eligibility gate already
guarantees exists) — it is not "the plan," it is the track, so showing it
is not showing the answer. This resolves the ambiguity the prior revision
flagged: Option B (blank-canvas, click-based) is the chosen design, not
Option A (numeric-only entry). No new no-marker CDJ render mode is
needed beyond passing an empty `markers[]` array — `CDJScreen` /
`CDJOverview` already render correctly with none, since Games 1–3 start
every attempt the same way.

**At the instant reconstruction starts, both decks show ONLY Track A's and
Track B's real waveform - zero markers of any kind (corrected AGAIN this
revision).** An earlier version of this correction rendered Pivot A,
Pivot B, and Close as fixed, non-interactive dashed "context" markers to
orient the user on the PRE-PIVOT/POST-PIVOT window; the definitive rule
from the follow-up instruction reverses that - those markers are hidden
too. The PRE-PIVOT/POST-PIVOT window is still communicated to the user,
just as plain text (the phase-toggle buttons already read "PRE-PIVOT
(target 4Q)" / "POST-PIVOT (target 6Q)", computed from the reused,
internal timing values - §15.2 - with no marker drawn on either waveform).

**Hidden, with no exception:** Pivot A, Pivot B, Play, Ideal Play, Close,
the real Memory Cues, Hot Cues, Section Ground Truth markers, guide/
auxiliary lines, structure labels, original loops, original sections,
original matching, any previous result/correctness message, and any
Q-index label — i.e. `markersA`/`markersB` are simply `[]` for the entire
duration of a reconstruction pass (only the user's own newly-added
sections/loops/matches, once they add them, render as data in the
Sections+Matching column below the decks - never as a CDJ marker, since
Memory Test tests structure, not a redrawn timeline).
- Ground truth (`SectionGroundTruth`) is not shown during reconstruction
  either way — it was never shown during planning either, so this is not
  a new restriction, just a carried-over one.

### 15.3.1 Reconstruction data appears as the user creates it, on a DISTINCT "MEMORY RECALL" UI (corrected this revision)

**Memory Test does not reuse the planning Sections+Matching UI at all.**
An earlier version of this correction reused `renderSectionsColumn` and
the planning Matching block verbatim (just re-pointed at
`reconstruction`); the definitive rule is that this makes the exercise
feel like repeating the planning pass rather than recalling it, so Memory
Test now gets its own, deliberately plainer "MEMORY RECALL" screen:

- **PRE-PIVOT and POST-PIVOT sections shown together** (no phase-toggle
  hiding one at a time) - each with a TRACK A / TRACK B column, a bare "+
  Section" button (not "Add Section" - different wording on purpose), and
  one plain row per section: `Section N` / `Q` / `Loop length` / `Loop
  count` / `Remove`. No card background/border, no color-coded validity
  border, no inline validation error text, no `Effective: NQ` readout, no
  `expected/entered/delta` sum line, and critically no "target NQ" text on
  any heading (that number IS the "expected" value the user must recall,
  so it can never be shown).
- **RECALL MATCHING is its own separate sub-area**, below both phase
  blocks - a plain phase toggle (PRE-PIVOT/POST-PIVOT, no target text
  either), two plain checkbox lists (TRACK A sections / TRACK B sections),
  "Create Match", and a neutral list of created links (`A Section X ↔ B
  Section Y` + Remove) - no consistent/mismatch verdict, no effective-Q
  totals shown.
- **No feedback of any kind while recalling**: no correct/incorrect, no
  expected/delta, no Effective, no unmatched count, no consistent/
  mismatch, no ground truth. All of that only ever appears in Reveal's
  MEMORY ACCURACY block (§17, §18), never during the recall screen itself.

As the user adds sections/loops/matches, only their own new data renders -
read from `reconstruction`'s own growing `sections`/`matches` via the same
underlying handlers planning already uses (`addSection`/`removeSection`/
`handleSectionInputChange`/`handleLoopsInputChange`/
`handleLoopLengthInputChange`/`toggleSelect`/`createMatch`/`removeMatch` -
these already write through `activePlan`/`updatePlan` into
`memory.reconstruction` while reconstructing, unchanged from the prior
revision), just rendered through all-new, simplified JSX instead of
`renderSectionsColumn`/the planning Matching block. Planning's own
Sections+Matching screen (`renderSectionsColumn`, its card styling, its
Effective/expected/consistent readouts) is completely untouched and still
used, unmodified, whenever `reconstructing` is false.

**Hard rule: `original`'s sections/loops/matching and
`reconstruction`'s are never composited into the same view, at any point
in the reconstruction flow.** The moment reconstruction starts, every read
of sections/matches in this screen is `activePlan` (= `reconstruction`),
never `plan`/`original`; `original` is not read again until the Reveal
screen's MEMORY ACCURACY block (§17, §18), and even there it is rendered
as text (section/match diffs), never composited back onto a CDJ or into
the recall UI with the reconstruction's own data.

### 15.4 GO TO FINAL VALIDATION (Option 2)

No new behavior. This is the literal existing "Continue to Reveal" path,
renamed at the fork only. `MemorySession` is never created. Reveal renders
exactly as it does today, with no MEMORY block, no mention of a memory
test having existed.

---

## 16. Memory data model

```
// Deep, independent copy taken the instant "Start Memory Test" is
// pressed. Never mutated afterwards - this is the answer key.
// Reuses the existing FullMixPlan shape verbatim (fullMixPlanningTypes.ts)
// - no new plan shape needed for the "original" side.
MemorySession = {
  original: FullMixPlan        // deep snapshot, frozen
  // CORRECTED this revision: starts as a COPY of original's own timing
  // (pivotAHalfQIndex, pivotBHalfQIndex, playClickedTimeSeconds,
  // statedPlayToPivotQuadratures, closeHalfQIndexOnB) - reused fixed
  // context, never re-answered - and blank only in `sections`/`matches`,
  // the two fields actually being tested. NOT emptyMixPlan() wholesale.
  reconstruction: FullMixPlan
  startedAt: number            // epoch ms, for the record only - no timer/scoring by time
}
```

No shape change was needed on `FullMixPlan` itself to support this
correction - `reconstruction` was always going to be "a second, ordinary
`FullMixPlan`"; only *which fields* it starts pre-filled with changed
(from none, to the timing ones), which is a construction-time detail
(§15.2), not a new field.

No new fields are needed on `Section`, `MatchLink`, or `FullMixPlan`
themselves — `reconstruction` is just a second, ordinary instance of the
same shapes the game already produces. This follows the same "reuse the
existing shape, don't invent a parallel one" discipline already used
elsewhere in this document (e.g. `SectionGroundTruth` reusing `Section`'s
`{order, quadratures}` shape rather than inventing its own).

**Identity problem across the two plans:** `Section.id` and `MatchLink.id`
are generated per-instance (`newId()` in the current implementation) and
are **not** comparable between `original` and `reconstruction` — the user
re-adds sections from scratch during reconstruction, so IDs never match
even for a "correct" answer. The comparison model (§17) therefore never
compares by `id`. It compares by **`(track, phase, order)`** for sections
— i.e. "the Nth section added to Track A's pre-pivot list" — since `order`
is assigned the same way (sequential, per column) in both passes, and by
**resolved order-sets** for matches (a `MatchLink`'s two sides re-expressed
as the `order` numbers of the sections it references, not their ids).
This mirrors how the UI itself already keys section cards (`SECTION N`
is `order`, not `id`) — the user never sees or types raw ids either.

---

## 17. Memory comparison

**Two separate evaluations, never merged into one report or one
verdict**, per the explicit instruction:

- **A. PLAN VALIDATION** — is `original` well-built? This is exactly
  today's Reveal (§11): HARD FACT correct/incorrect vs. grid math, plus
  HUMAN/MUSICAL diagnostic vs. `SectionGroundTruth` when available.
  Unchanged by this revision - and unchanged by the STRUCTURE-only
  correction below (PLAN VALIDATION's own TIMING block still evaluates
  `original`'s Pivot/Play/Close against the grid, exactly as before; that
  is not the same thing as MEMORY ACCURACY comparing `original` against
  `reconstruction`).
- **B. MEMORY ACCURACY** — does `reconstruction` match `original`? A new,
  independent comparison, `original` vs `reconstruction` only. **Never**
  compares `reconstruction` against `SectionGroundTruth` directly — the
  ground truth already had its say in evaluation A; mixing it into B
  would conflate "did you plan it well" with "did you remember your own
  plan," which is exactly what the instruction says to keep apart.

**17.1 Timing: REMOVED (this revision).** Memory Test no longer
reconstructs Pivot A, Pivot B, Play, Play→Pivot Q, or Close at all (§15.2)
— they are reused, fixed context, not re-answered — so there is nothing
to compare here. `original.pivotAHalfQIndex`, `.pivotBHalfQIndex`,
`.playClickedTimeSeconds`, `.statedPlayToPivotQuadratures`, and
`.closeHalfQIndexOnB` are, by construction, always equal to
`reconstruction`'s own (the latter is seeded as a direct copy — §16) for
every completed Memory Test, so a timing comparison would only ever show
"same," which is not a meaningful memory test of anything. MEMORY
ACCURACY (§18) now has exactly two sections: Structure, Matching.

### 17.2 Structure comparison

For each `(track, phase)` quartet (A-pre, B-pre, A-post, B-post):

1. Take `original`'s sections in that quartet, sorted by `order`, and
   `reconstruction`'s the same way.
2. Walk both lists index-by-index (index == `order`, 1-based):
   - Both present → compare `quadratures`, `loops`, `loopLengthQuadratures`
     (via `effectiveQuadratures` for the headline number, plus the raw
     fields for the "what specifically differs" detail) → SAME / BASE
     DIFFERENT / LOOP DIFFERENT / EFFECTIVE DIFFERENT (any combination).
   - Present in `original` only → MISSING SECTION (order N) — the user
     forgot this section existed.
   - Present in `reconstruction` only (index beyond `original`'s length)
     → EXTRA SECTION (order N) — the user invented a section that wasn't
     there.
3. No verdict is derived from `SectionGroundTruth` here — that stays in
   evaluation A only (§17, intro).

This is where the user's own worked example lands:

```
ORIGINAL   A Section 2 — Base 2Q, Loop 1Q x1, Effective 3Q
MEMORY     A Section 2 — Base 2Q, No loop

=> LOOP FORGOTTEN
```
i.e. `quadratures` SAME, `loops`/`loopLengthQuadratures` DIFFERENT (loops
went from 1 to 0) → classified specifically as "LOOP FORGOTTEN" rather
than a generic "different," since that's the one piece of information
that actually changed.

### 17.3 Matching comparison

Re-express every `MatchLink` (both plans, same phase) as
`{ aOrders: number[], bOrders: number[] }` (its section ids resolved to
their `order` values within `original`/`reconstruction` respectively, then
sorted). Compare the two sets of order-pairs per phase:

- Pair present in both (same `aOrders`+`bOrders`) → MATCHED (no line
  needed in the diff — only differences are shown, per the "keep it
  simple" instruction).
- Pair present in `original` only → MISSING LINK.
- Pair present in `reconstruction` only → EXTRA LINK.
- Same `aOrders` but different `bOrders` (or vice versa) in both plans →
  CHANGED LINK (shown as one entry, not as a MISSING + EXTRA pair, since
  that's a more accurate description of what the user actually
  misremembered).

---

## 18. Final Reveal behavior (with Memory Test)

If `MemorySession` exists for this attempt, Reveal keeps the existing
**PLAN VALIDATION** blocks (TIMING / STRUCTURE / GROUND TRUTH / MATCHING,
§11, and the simplified wording from the prior revision) **exactly as
they are** — computed against `original` only, unchanged — and appends
one additional, clearly separate block, **MEMORY ACCURACY**, comparing
`original` vs `reconstruction`. The two are never merged into one
score/diagnostic, per the explicit instruction; they render as two
visually distinct sections of the same Reveal screen.

```
MEMORY ACCURACY
---------------
Structure:
  A Section 2: LOOP FORGOTTEN (Base 2Q same, loop 1Q x1 -> no loop)
  B Section 3: MISSING SECTION
  A Section 4: EXTRA SECTION

Matching:
  A Section 1 <-> B Section 1: MATCHED
  A Section 2 <-> B Section 2: MISSING LINK
```

**No Timing section (corrected this revision, §17.1)** — Pivot/Play/Close
are reused fixed context during Memory Test, never re-answered, so there
is nothing to compare.

If `MemorySession` does not exist (Option 2 was chosen, or the game was
completed before this feature existed), Reveal is **byte-identical** to
its current behavior — no MEMORY heading, no empty-state placeholder, no
trace that a memory test was ever an option.

---

## 19. Open questions

**Q1 — Reconstruction interaction modality: RESOLVED.** Definitive rule
from the follow-up instruction (§15.3): reconstruction shows ONLY the two
tracks' real waveforms (Track A / Track B, same two-CDJ layout, visually
"peladas" — stripped of every overlay), and the click-on-a-CDJ interaction
is kept (this is "Option B" from the prior revision of this document,
now the chosen and only design — "Option A," numeric-only entry, is
dropped). The hidden-set is now explicit and larger than the prior draft
(§15.3): Pivot A/B original, Play original, Ideal Play, Close original,
Memory Cues, Hot Cues, Section Ground Truth markers, any other marker,
auxiliary lines, structure labels, original loops/sections/matching, any
previous result/correctness message, any Q-index label. The user's own
new markers appear normally as they create them during reconstruction
(§15.3.1), and are never composited with `original`'s markers at any
point before Reveal. No further design decision is needed here before
implementation — this closes the only blocking question raised in the
prior revision.

No other blocking question is open. This document's Memory Test design
(§15–§18) is considered implementation-ready as of this revision; the
next step, if requested, is to actually build it (not yet done).

No other blocking question was identified — the fork UX (§15.1), snapshot
timing (§15.2), data model (§16), and comparison logic (§17) do not
depend on how Q1 resolves except for the one Play-row caveat already
noted in §17.1.

**Note (superseded by §20):** Q1's resolution above (waveforms visible,
click-on-CDJ interaction) described the reconstruction UI as it was then
*implemented*. §20 below is a further, DESIGN-ONLY correction that
replaces that UI entirely — Memory Test becomes fully abstract (no
waveforms, no CDJ, no clicks at all) and reorganizes reconstruction
around "Mix Step" decisions instead of separate section/loop/matching
lists. §20 is not yet implemented; until it is, the actually-running code
still matches this section's Q1 resolution and §15.3/§15.3.1 as written.

---

## 20. Memory Test redesign — MIX MAP / DECISION CHAIN (this revision, **DESIGN ONLY — not implemented**)

**Status: design only.** Nothing in this section is built.
`FullMixPlanningGame.tsx`/`fullMixPlanningEngine.ts` are unchanged by this
revision - they still implement the waveform-visible, list-then-matching
Memory Recall UI described in §15.3/§15.3.1/§17.2/§17.3/§18. This section
specifies its replacement, to be implemented in a later turn.

**Revision note (this update, refines the Mix Step model below rather than
replacing it):** the Mix Step *data* shape (§20.3) and its decomposition
into `Section`/`MatchLink` (§20.3.1) are unchanged and still correct - the
correction is entirely about how a Mix Step is *presented and built*.
Explicitly rejected: anything that reads as a form/questionnaire
(independent labeled inputs the user fills in one at a time, a loop
section with three fields always visible whether or not a loop exists).
Required instead: a visual **A ↔ B match block** per step, with Loop
expressed as an optional **action** taken on that block ("+ Add Loop" /
"No extension"), and the phase's Mix Steps read top-to-bottom as an
ordered **chain** - this is what §20.5/§20.7 below now specify, replacing
their earlier form-oriented versions.

### 20.1 Mental model: a chain of decisions, not a list of answers

The previous design (§15.3.1) organized reconstruction as three sequential
phases: rebuild all sections → rebuild all loops → rebuild all matches.
That is not how a DJ actually thinks about a mix they already built. The
real reasoning is a **chain**: *"this section of A goes with this section
of B... then this other section of A goes with these two of B... to make
that close, here I need a loop... then I continue with this next
match..."* Memory Test is redesigned around that unit of thought - the
**Mix Step**, read as one link in an ordered chain, not an isolated
question with isolated fields (§20.1 corrected further this revision:
even within one Mix Step, the fields must not feel like a form - see
§20.5/§20.7).

### 20.2 No-waveform mode (supersedes §15.3's Q1 resolution)

**Memory Test becomes 100% abstract.** Nothing from the original CDJ
visual layer renders during reconstruction any more - no Track A/B
waveform, no `CDJScreen`/`CDJOverview` component at all, no Pivot/Play/
Close markers, no cues, no canvas. This is a stronger hiding rule than
§15.3's (which kept the waveform image itself visible as "just the track,
not the plan"). The physical timing values are still reused internally
exactly as before (§15.2, unchanged - Pivot A/B/Play/Close are still
copied from `original` into `reconstruction` and still silently drive
PRE-PIVOT/POST-PIVOT phase grouping), they are simply never rendered as a
waveform or a marker - the whole screen is form/card based.

### 20.3 The Mix Step

A **Mix Step** is one remembered matching decision: which section(s) on
Track A the user recalls pairing with which section(s) on Track B, in a
given phase, plus - only if needed to make the durations fit - a loop on
one of the referenced sections.

```
MixStepDraft (UI-only working shape - NOT a new field on FullMixPlan,
never persisted as such; see §20.3.1 for how it decomposes into the
EXISTING data model):

MixStepDraft = {
  id: string                     // client-local only, for the card's React key
  phase: 'pre-pivot' | 'post-pivot'
  aSections: Array<{ order: number; quadratures: number }>   // 1+ A sections, each with its own remembered base duration
  bSections: Array<{ order: number; quadratures: number }>   // 1+ B sections, same
  loop: {
    side: 'none' | 'A' | 'B'
    sectionOrder?: number        // required when side !== 'none' - which of
                                  // THIS step's own aSections/bSections it applies to
    loopLengthQuadratures?: number
    loopCount?: number
  }
}
```

This mirrors the worked example exactly:

```
MIX STEP 1
Track A: Section 1 (2Q)
Track B: Section 1 (2Q)
Loop: none

MIX STEP 2
Track A: Section 2 (2Q)
Track B: Section 2 (2Q), Section 3 (2Q)
Loop: side A, section 2, length 2Q, count 1
```

#### 20.3.1 Decomposition into the existing data model — no data model changes

A Mix Step is a friendlier authoring UI over exactly the data
`fullMixPlanningTypes.ts` already has - `Section` (with its
`quadratures`/`loopLengthQuadratures`/`loops`) and `MatchLink` (with its
occurrence keys, §8.1). **No new persisted shape is introduced.** When a
Mix Step is confirmed/saved:

1. For each `{order, quadratures}` in `aSections`/`bSections`: if
   `reconstruction.sections` has no section at that `(track, phase,
   order)` yet, create one (via the same `addSection`-style logic already
   used elsewhere) with that `quadratures` as its base; if one already
   exists (referenced by an earlier Mix Step), update its base only if the
   user changed it here.
2. If `loop.side !== 'none'`: set `loopLengthQuadratures`/`loops` on the
   referenced section (by `loop.sectionOrder`, on the declared side) -
   exactly the same fields §1/loop-model docs already define, unchanged
   formula (`effectiveQuadratures`).
3. Create one `MatchLink` for this phase whose `aOccurrenceKeys`/
   `bOccurrenceKeys` are every `aSections`/`bSections` entry's occurrence
   key(s) - for the section that has the loop, this is BOTH its Original
   and every Loop N occurrence (the whole effective block matches as one
   decision, per the worked example, where A2's Original+Loop1 together
   match B2+B3); for a non-looped section, just its Original occurrence
   (§8.1, `deriveSectionOccurrences`/`occurrenceKey` - already implemented,
   unchanged).

Internally this is indistinguishable from what `renderOccurrenceChecklist`
+ `createMatch` already produce today - the Mix Step redesign changes only
the AUTHORING UI (one integrated card instead of three separate areas),
never the underlying `Section`/`MatchLink` shapes, `deriveSectionOccurrences`,
or `effectiveQuadratures`.

**A section CAN still be split across two different Mix Steps by
occurrence**, exactly as the pre-existing occurrence model already
allows (e.g. A1's Original in one step, A1's Loop 1 in a separate step,
matched to different B sections) - a Mix Step's `aSections`/`bSections`
just needs to let the user pick "Original" vs a specific "Loop N" when a
section already has loop data defined by an earlier step, rather than
always claiming the whole section. This is not a new capability - just
carried over from §8.1, exposed through the Mix Step card instead of a
raw checkbox list.

#### 20.3.2 Canonicalization (BUG 3 fix, this revision - MEMORY ACCURACY comparison only)

**Occurrence-level `MatchLink`s are exactly right for Planning, temporal
(Structure/Matching) validation, and the persisted `FullMixPlan` - never
changed by this fix.** But they are not how a user mentally frames a
decision. `"A2 matched with B2+B3, and I looped A2 to make it fit"` is
ONE mental decision, even though it materializes as **two** `MatchLink`s
once the loop needs its own occurrence
(`A2:original<->B2:original`, `A2:loop:1<->B3:original`). Comparing those
two links independently against a user's (correctly single) reconstructed
Mix Step produced false negatives - `MATCH_CHANGED`/`MIX_STEP_FORGOTTEN`
for a step the user actually remembered exactly right.

**`canonicalizeMixSteps(matches, sections, phase)`** (new,
`fullMixPlanningEngine.ts`) runs before `compareMixSteps` pairs/compares
anything, on BOTH `original` and `reconstruction` independently, and
produces the CONCEPTUAL Mix Steps `compareMixSteps` actually operates on:

- Two `MatchLink`s in the same phase belong to the same conceptual Mix
  Step if they reference the same SECTION (by track+order, ignoring which
  occurrence) on the SAME side - i.e. Original and Loop N occurrences of
  one Section, however split across links, are always the same decision.
  This groups the two-link case above (shared A2) and its mirror
  (`A2<->B2:original` + `A3<->B2:loop:1`, sharing B2 instead) identically.
- Connectivity is transitive, computed via union-find over link indices -
  a chain of links sharing sections in sequence all group into one
  conceptual step. A link sharing nothing with any other stays its own
  single-link group - the common case, and exactly what an un-looped
  `MatchLink` already is.
- A group's conceptual `aRefs`/`bRefs` are the union (deduplicated) of its
  member links' own refs; its loop is whichever referenced section (if
  any) has an actual `'loop'`-type occurrence among those refs (§ loop
  attribution fix below).

No complex optimization needed for V1 - deterministic, and correctly
leaves genuinely-separate decisions (e.g. §20.9's PRE-PIVOT worked example,
where `A1<->B1:original+B1:loop:1` and `A2:original+A2:loop:1<->B2` never
share a section) as two distinct conceptual steps, confirmed by testing.

**Loop attribution (found and fixed alongside canonicalization, not
separately reported before):** determining "does this conceptual step have
a loop" by asking "does ANY same-order section have `loops > 0`" wrongly
attributed a loop to a step that only referenced a section's `Original`
occurrence, whenever a *different* step/link gave that same shared Section
a loop (a Section's loop fields are one GLOBAL property, per § SECTION/
LOOP DEDUPLICATION). Fixed by checking the step's own resolved occurrence
refs for an actual `'loop'`-type entry first, only then resolving that
occurrence's length/count from the Section.

### 20.4 Section references — order only, no original count shown

Sections are referenced, not pre-listed. There is no "+ Section" button
building a flat list up front (§15.3.1's old model) - a section comes into
existence the first time a Mix Step references its `(track, phase,
order)`. The user types/picks "A Section 2", enters its remembered
duration, and it exists from then on, reusable by later Mix Steps
referencing the same order. The original section count is never shown or
hinted at (same rule as before, just relocated: nothing caps how many
distinct section orders the user can reference, and nothing in the UI
reveals how many the original plan actually had).

### 20.5 Loop as an ACTION, not a permanent field group (corrected this revision)

**A Mix Step's default state has no loop UI visible at all** - just the
A↔B match block (§20.7) and a single `+ Add Loop` affordance. The three
loop fields (side/length/count) are never shown pre-emptively "in case
the user needs them"; the card reads "No extension" until the user
explicitly chooses to add one. This is the concrete fix for the earlier
draft's form-like feel (§20 revision note): a permanently-visible `side:
none/A/B` selector next to two number inputs looks and behaves like a
form field group regardless of intent; a single action button that
reveals a compact loop block only when invoked reads as *"for this match,
I do this"* - the actual reasoning moment, not bookkeeping.

Once added:

- **Which side/section**: which of THIS step's own referenced sections
  (by track + order) the loop extends - offered only from the sections
  already present in that same card's A↔B block, never a free picker
  across the whole plan.
- **Length**: quadratures (same validation rule as always - 0.5 or a
  whole number ≥ 1, ≤ that section's own base - §1/loop model, unchanged).
- **Repeats** (count): non-negative integer.
- A `Remove Loop` action returns the card to "No extension" and clears
  the loop fields on that section (only if no OTHER Mix Step in this
  reconstruction still references that section's Loop N occurrences -
  same referential-integrity caveat §16 already notes for the planning
  side's own loop-length-vs-existing-matches edge case, not a new rule).

### 20.5.1 Multi-section match (both directions)

The A↔B block must render naturally with more than one section on
EITHER side, not just B - both directions are ordinary, not a special
case requiring different UI:

```
A Section 2                      A Section 2, A Section 3
    ↕ MATCH ↕                        ↕ MATCH ↕
B Section 2, B Section 3         B Section 4
```

Adding a second (third, ...) reference to either side is a plain
`+ add A section` / `+ add B section` action within the block - never a
forced 1:1 assumption, consistent with §8's "explicitly not 1:1" rule for
Matching in planning.

### 20.5.2 Chain order

Mix Steps within a phase are read top-to-bottom as an ordered sequence
("first I do this, then this, then this") - the vertical position itself
is part of what's being communicated, with a `↓` connector between cards
reinforcing that reading. New steps append via `+ Add Mix Step` at the
end of their phase's chain. **Reordering existing steps is not required
for V1** - if it turns out to be simple to add (e.g. move-up/move-down
buttons) it can be included, but it is not a blocking requirement; the
append-only chain already satisfies the core "read top to bottom" goal
since the user builds it in the order they remember it.

### 20.6 No feedback during recall (reaffirmed, unchanged rule)

Still true, now scoped to Mix Step cards specifically: no correct/
incorrect, no effective-Q readout, no expected/entered/delta, no original
section count, no original matches, no consistency verdict, no ground
truth - none of that renders anywhere on this screen. Everything is
compared only once, in Reveal, after Finish.

### 20.7 UI concept — the Mix Map (structure only, no visual design; corrected this revision)

```
REBUILD YOUR MIX FROM MEMORY

PRE-PIVOT

  MIX STEP 1
  ┌─────────────────┐        ┌─────────────────┐
  │ TRACK A         │  ↕     │ TRACK B         │
  │ Section 1 — 2Q  │ MATCH  │ Section 1 — 2Q  │
  └─────────────────┘        └─────────────────┘
  No extension                          [ + Add Loop ]

  ↓

  MIX STEP 2
  ┌─────────────────┐        ┌──────────────────────────────┐
  │ TRACK A         │  ↕     │ TRACK B                       │
  │ Section 2 — 2Q  │ MATCH  │ Section 2 — 2Q, Section 3 — 2Q│
  │ [+ add A section]        │ [+ add B section]             │
  └─────────────────┘        └──────────────────────────────┘
  LOOP: Track A, Section 2, length 2Q, repeats 1     [ Remove Loop ]

  ↓

  [ + Add Mix Step ]

POST-PIVOT

  [ + Add Mix Step ]

[ Finish Memory Test ]
```

Each phase is one vertical **chain** of Mix Step cards (§20.5.2), `↓`
between them reinforcing the top-to-bottom reading. Every card's core is
the A↔B match block (§20.5.1, natural many-to-many on either side); Loop
starts collapsed to "No extension" / `+ Add Loop` and only expands into
its three fields once explicitly added (§20.5) - never three
always-visible inputs. No CDJ, no waveform, no target/expected text,
no correctness of any kind (§20.6). This directly replaces §15.3.1's
PRE/POST section columns + separate RECALL MATCHING sub-area, and refines
(not replaces) this document's own earlier, more form-like draft of this
same section.

### 20.8 Memory comparison by Mix Step (replaces §17.2/§17.3/§18's Structure/Matching split, for Memory Test only; corrected - multi-issue + one-to-one pairing (BUG 2), and canonicalized decisions, not raw MatchLinks (BUG 3, §20.3.2))

**Reveal's MEMORY ACCURACY block reorganizes around Mix Steps too** -
instead of two separate lists (Structure diffs, then Matching diffs), one
unified list, one entry per CONCEPTUAL ORIGINAL Mix Step (§20.3.2 -
`canonicalizeMixSteps` groups technical `MatchLink`s into mental
decisions first; `compareMixSteps` never compares raw `MatchLink`s 1:1),
each entry combining EVERY independently-detected difference for exactly
the sections that decision involved - never collapsed into one label
(§ BUG 2 correction below).

**Two-part result, corrected this revision:**
- **Presence** - `PAIRED` (an original step was successfully matched to a
  reconstructed one), `MIX_STEP_FORGOTTEN` (no reconstructed counterpart
  found), or `EXTRA_MIX_STEP` (a reconstructed step with no original
  counterpart).
- **Issues** - only meaningful when `PAIRED`: an array that can hold ANY
  combination of `MATCH_CHANGED`, `LOOP_FORGOTTEN`, `LOOP_DIFFERENT`,
  `BASE_DIFFERENT`. An empty array means REMEMBERED. Previously (V1 of
  this section) these five were a single collapsed `status` field checked
  by an if/else-if chain, so a step that BOTH changed its match AND
  misremembered its loop only ever showed `MATCH_CHANGED` - the loop
  difference was silently hidden. Every issue is now detected and shown
  independently.

**Pairing (corrected this revision - BUG 2's second half):** the prior
version identified "the same Mix Step" by A-side section orders alone,
which let two original steps that both reference the same A-section (e.g.
`A2↔B2` and `A2 Loop1↔B3`, §20.3.1's own worked example) collide onto the
same reconstructed step, producing duplicate/redundant comparisons and
never correctly using "one original ↔ at most one reconstruction."
Corrected to a deterministic two-pass, one-to-one `pairMixSteps`:

1. **Exact pairing** - an original step and a still-unused reconstructed
   step whose A-side AND B-side section-order SETS match exactly are
   paired immediately. Handles the ordinary case (one step, differing
   only in loop/base) and correctly keeps two originals that share an
   A-section but differ on B (`A2↔B2` vs `A2 Loop1↔B3`) as two separate
   identities whenever the reconstruction also kept them separate.
2. **Greedy closest-candidate** - any original step still unpaired after
   pass 1 (typically because the match itself changed, so no exact-key
   candidate exists) is paired with the still-unused reconstructed step
   with the highest section-order overlap on either side; a candidate
   with zero overlap is never chosen. This is what lets a changed match
   surface as `MATCH_CHANGED` on an existing step instead of a spurious
   `MIX_STEP_FORGOTTEN` + `EXTRA_MIX_STEP` pair.
3. Every reconstructed step is consumed by at most one original step, by
   construction (`usedRecon` tracked across both passes) - **never** two
   originals paired to the same reconstruction.
4. Any original left unpaired after both passes → `MIX_STEP_FORGOTTEN`.
   Any reconstructed step never consumed → `EXTRA_MIX_STEP`.

**Loop attribution (found and fixed while verifying this correction, not
originally reported but directly relevant):** a Section's loop fields are
one GLOBAL property, shared by every Mix Step that references that
section by order (§ SECTION/LOOP DEDUPLICATION) - so determining "does
this step have a loop" by asking "does ANY same-order section have
`loops > 0`" wrongly attributed a loop to a step that only referenced that
section's `Original` occurrence, whenever a *different* step gave the
same section a loop. Fixed by checking the step's own resolved occurrence
refs for an actual `'loop'`-type entry first, and only then resolving the
loop's length/count from the referenced Section.

**Leftover sections** (in `original`, not referenced by ANY MatchLink in
that phase) are still not forced into a Mix Step - reported separately
under a plain "Unmatched sections" heading (`unmatchedSectionsForMixSteps`,
§8.1-derived, unchanged), exactly as before.

**Worked examples** (from the request):

```
MIX STEP 1
A Section 1 ↔ B Section 1
REMEMBERED

MIX STEP 2
Original:  A Section 2 ↔ B Section 2, B Section 3 · Loop A2: 1Q x1
Memory:    A Section 2 ↔ B Section 2 · Loop A2: 2Q x1
Differences:
- MATCH CHANGED
- LOOP DIFFERENT

MIX STEP 3
Original:  A Section 3 ↔ B Section 4
Memory:    missing
MIX STEP FORGOTTEN
```

No PASS/FAIL anywhere in this list, same as every other diagnostic in
this document (§11, §17) - each Mix Step's issues are independent facts,
never combined into a score.

### 20.9 What this section supersedes

- §15.3 (Memory Test start state) - waveforms are no longer shown at all
  (§20.2), not even "clean." §15.2 (timing reuse, snapshot rule) is
  **unaffected** - still applies verbatim.
- §15.3.1 (PRE/POST section columns + separate RECALL MATCHING) -
  replaced entirely by Mix Step cards (§20.3-§20.7).
- §17.2 (Structure comparison) and §17.3 (Matching comparison) as
  SEPARATE Reveal blocks - their underlying math
  (`compareMemorySections`/`compareMemoryMatching`) is reused verbatim,
  but the presentation merges into one Mix-Step-grouped list (§20.8).
- §18's MEMORY ACCURACY example format - superseded by §20.8's Mix Step
  example above; the heading and the "structure only, no timing" framing
  (§17.1) both still hold.
- §16 (`MemorySession` data model) is **NOT superseded** - `original`/
  `reconstruction`/`startedAt` stay exactly as specified; only how the
  reconstruction UI *authors into* `reconstruction` changes.
- §20.5's own earlier draft (always-visible `side: none/A/B` selector +
  two number inputs) is superseded by §20.5's corrected "Loop as an
  action" version (`+ Add Loop` / "No extension" default) - same fields,
  never pre-emptively visible. §20.7's mockup is likewise replaced by this
  revision's A↔B block + chain (`↓`) version.

### 20.10 Open questions

No blocking open questions. The Mix Step model decomposes cleanly onto
the existing `Section`/`MatchLink`/occurrence data model (§20.3.1) without
requiring any new persisted shape, and the comparison algorithm (§20.8)
is a grouping/renaming layer over the existing, already-implemented
`compareMemorySections`/`compareMemoryMatching` functions - no new
comparison math is required, only a new presentation function
(`compareMixSteps`) that combines their outputs per original `MatchLink`.
Non-blocking defaults chosen rather than left open: (a) sections never
referenced by any match render as a plain "Unmatched sections" list
rather than being forced into a Mix Step (§20.8 step 6); (b) a Mix Step's
loop always targets one specific section named within that same step
(`loop.sectionOrder`), never a section from a different step, keeping
each card self-contained; (c) reordering existing Mix Steps within a
chain is explicitly deferred past V1 (§20.5.2) - append-only via `+ Add
Mix Step` satisfies the "read top to bottom" goal without it, and adding
reorder later is additive, not a redesign.


## Amendment - Booth redesign (2026-09-18, design-v1)

Source: `design-export-v1/Product UX principles/Game 4 CDJ Booth.dc.html`
(approved by the user to replace the Sections/Matching interaction; the
frozen CDJ/waveform components are unchanged).

- Sections screen is now the 3-column "Make the mix" booth: CDJ A | mixer |
  CDJ B (`BoothMixer.tsx`); PRE/POST is switched inside the mixer.
- Section duration is a stepper (whole Q, plus 0.5 below 1) - free-text
  quadratures/loop inputs are gone for planning.
- Loops are beat loops: knob 4 (1/2X) or 8 (2X) starts a loop of that many
  beats, the same knob doubles it (4, 8, 16, 32, 64 - 32 beats = 1Q), and
  the tap after the largest size the section can hold clears it. Stored as
  `loops = 1`, `loopLengthQuadratures = beats / 32`.
- Engine: loop length may now be any positive multiple of 1/8 Q
  (`isValidLoopLength`) instead of only 0.5 / whole Q, still <= the section's
  base duration. Base section durations keep the 0.5-or-whole rule. Internal
  rounding is 1/1000 Q (`roundQ`) so beat-sized loops don't round away.
- Matching is a two-tap pair (Track A section, then Track B section) linking
  the WHOLE section (original + every loop repeat). Per-occurrence and
  many-to-many matching are no longer authored in planning; the engine model
  (`MatchLink` with occurrence keys) and Memory Test / Reveal are unchanged.
- The booth mock's timer, score and Play/CUE buttons are not shown: Game 4
  has no timer or score and the decks here are read-only.
