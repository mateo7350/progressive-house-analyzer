// Shared types for GAME 4: FULL MIX PLANNING. See
// docs/GAME4_FULL_MIX_PLANNING_SPEC_V1.md for the full functional spec
// this implements (including the resolution correction to 0.5Q and the
// hybrid scoring model - no global PASS/FAIL, see fullMixPlanningEngine.ts).
export type TrackSide = 'A' | 'B'
export type Phase = 'pre-pivot' | 'post-pivot'

export interface Section {
  id: string
  track: TrackSide
  phase: Phase
  order: number // position within its column, top to bottom
  quadratures: number // BASE duration - must be 0.5 or a whole number >= 1
  /** How many extra times the looped fragment (loopLengthQuadratures) is
   * played (0 = no loop, played once as base only). */
  loops: number // integer >= 0
  /** Duration of the fragment that repeats - must be <= quadratures (the
   * base). Only meaningful/required when loops > 0; ignored when loops
   * === 0 (may be 0/unset). Extended model (was: looping always repeated
   * the WHOLE section, i.e. effective = quadratures * (1 + loops)) -
   * effectiveQuadratures (fullMixPlanningEngine.ts) =
   * quadratures + (loopLengthQuadratures * loops), always DERIVED, never
   * stored - same "derive, don't duplicate" discipline as Section Ground
   * Truth's own boundaries->sections model. See that function's own
   * comment for the backward-compatible migration fallback when
   * loopLengthQuadratures is unset on older data. */
  loopLengthQuadratures: number
}

/** 'original' = the section's own base play-through; 'loop' = one repeat
 * of its looped fragment (loopIndex 1..loops). See SectionOccurrence and
 * deriveSectionOccurrences (fullMixPlanningEngine.ts) - these are NEVER a
 * new kind of Section, purely a derived temporal breakdown of ONE Section
 * for matching purposes (a section with loops still counts as exactly one
 * Section everywhere else - structure/section-count validation, Ground
 * Truth, effectiveQuadratures - none of that changes). */
export type OccurrenceType = 'original' | 'loop'

/** Derived (never stored) temporal slice of a Section - see
 * deriveSectionOccurrences. Exists only so Matching can reference "this
 * section's 2nd loop repeat" distinctly from "this section's original
 * play-through", since a Section with loops occupies more than one
 * distinct temporal slot in the mix. */
export interface SectionOccurrence {
  sectionId: string
  occurrenceType: OccurrenceType
  loopIndex?: number // 1-based, only present when occurrenceType === 'loop'
  quadratures: number
}

/** aOccurrenceKeys/bOccurrenceKeys reference SectionOccurrences (via
 * occurrenceKey(), fullMixPlanningEngine.ts), not whole Sections directly -
 * e.g. "<sectionId>:original" or "<sectionId>:loop:2" - so a match can
 * connect one specific loop repeat of a Section to a specific section on
 * the other track, not just "this whole Section" as an undifferentiated
 * 4Q block. Still many-to-many: either side may list any number of
 * occurrence keys, from the same or different Sections. */
export interface MatchLink {
  id: string
  phase: Phase
  aOccurrenceKeys: string[]
  bOccurrenceKeys: string[]
}

/** Everything the user has entered so far for one mix-planning attempt.
 * Nothing here is persisted (Game 4 V1 has no save/reopen requirement,
 * unlike the Section Ground Truth editor). */
export interface FullMixPlan {
  trackAId: string
  trackBId: string
  pivotAHalfQIndex: number | null
  pivotBHalfQIndex: number | null
  /** Real click on Track A's beat grid (spec correction, see
   * fullMixPlanningEngine.ts's module docstring: Play is a point on TRACK
   * A - when to press play for B - not on Track B itself). */
  playClickedTimeSeconds: number | null
  statedPlayToPivotQuadratures: number | null
  /** CLOSE A - conceptually "how long does Track A stay present after the
   * Pivot" - but selected and measured on TRACK B's own timeline/grid
   * (corrected: was wrongly measured on Track A's grid in an earlier
   * version of this game). Still internally/conceptually "Close A" (it
   * represents A's exit), the index itself is just on B's grid now. */
  closeHalfQIndexOnB: number | null
  sections: Section[]
  matches: MatchLink[]
}

export function emptyMixPlan(trackAId: string, trackBId: string): FullMixPlan {
  return {
    trackAId,
    trackBId,
    pivotAHalfQIndex: null,
    pivotBHalfQIndex: null,
    playClickedTimeSeconds: null,
    statedPlayToPivotQuadratures: null,
    closeHalfQIndexOnB: null,
    sections: [],
    matches: [],
  }
}
