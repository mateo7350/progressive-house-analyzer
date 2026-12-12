// Pure logic for GAME 4: FULL MIX PLANNING. No React, no DOM - same
// separation principle as quadratureCountEngine.ts / pivotMatchEngine.ts /
// freePivotEnergyEngine.ts.
//
// REUSE (imports only, nothing below is modified in the imported files):
//   - findNearestHalfQuadraturePosition, computeIdealLaunchFromBeatIndex
//     (GAME 3) for Pivot A/B snapping and the ideal-launch computation -
//     NOT pivotMatchEngine's computeIdealLaunch, which works in 32-beat
//     quadrature-index units and would collide at half-quadrature
//     resolution (see docs/GAME4_FULL_MIX_PLANNING_SPEC_V1.md §5/§6).
//   - snapToNearestBeat, classifyClick (GAME 2) for the Play click, used
//     completely unmodified, exactly as GAME 3 already reuses them
//     verbatim for its own launch step.
//   - deriveSections (Section Ground Truth editor) for slicing a track's
//     annotated structure to this exercise's own window.
//
// SPEC CORRECTION (implementation-time, confirmed against the actual Game
// 2/3 code): docs/GAME4_FULL_MIX_PLANNING_SPEC_V1.md's data model described
// the Play click as being on Track B. That is not how the reused math
// actually works: computeIdealLaunchFromBeatIndex(pivotA, pivotB, gridA)
// returns a position on TRACK A's own grid (pivotA.beatIndex -
// pivotB.beatIndex, looked up on gridA) - the moment along Track A's
// already-playing timeline where the user presses play for Track B. Every
// existing game's click for this step lands on Track A's overview, never
// Track B's. This file follows that real convention.
//
// SCORING: no global PASS/FAIL, no single mix-quality score (per the spec's
// resolved hybrid model). Every function here returns a diagnostic
// value - correct/incorrect + quantitative error for HARD FACT checks,
// or NO_GROUND_TRUTH/MATCH/MISMATCH for section-ground-truth comparisons -
// never a combined verdict. Combining these into one number is explicitly
// out of scope.
import { findNearestHalfQuadraturePosition, computeIdealLaunchFromBeatIndex } from '../game3/freePivotEnergyEngine'
import { snapToNearestBeat, classifyClick } from '../game2/pivotMatchEngine'
import type { HalfQuadratureGrid, HalfQuadraturePosition } from '../../../data/halfQuadratureGridData'
import type { BeatGrid, PivotMatchResult } from '../../shared/pivotMatchTypes'
import { deriveSections, halfQuadratureIndexToLabel, type SectionGroundTruth, type DerivedSection } from '../../../prepare/sectionGroundTruth'
import type { Section, Phase, TrackSide, MatchLink, FullMixPlan, OccurrenceType, SectionOccurrence } from './fullMixPlanningTypes'

export { halfQuadratureIndexToLabel }

// ---- Pivot / Close snapping (0.5Q resolution, reused from Game 3) ----

export function snapPivot(grid: HalfQuadratureGrid, rawTimeSeconds: number): HalfQuadraturePosition | null {
  return findNearestHalfQuadraturePosition(grid, rawTimeSeconds)
}

/** Close must land after the reference pivot on the SAME grid it's being
 * selected on - enforced here by filtering candidates, not by rejecting
 * after the fact, so an invalid Close can never even be proposed as the
 * "nearest" position. Close A is conceptually about Track A, but is
 * selected on Track B's own grid (see FullMixPlanningGame.tsx's
 * handleClosePointer), so the caller passes Track B's grid and Pivot B's
 * index here - this function itself is grid-agnostic, just a lower-bound
 * filter. */
export function snapClose(grid: HalfQuadratureGrid, rawTimeSeconds: number, referencePivotIndex: number): HalfQuadraturePosition | null {
  return findNearestHalfQuadraturePosition(grid, rawTimeSeconds, (p) => p.beatIndex / 16 > referencePivotIndex)
}

// ---- Play / ideal launch (real-beat resolution on Track A, half-Q pivots) ----

export interface IdealLaunch {
  position: HalfQuadraturePosition
  quadraturesToPivot: number
}

/** The ideal moment (on Track A's grid) to press play for Track B, and how
 * many quadratures that is before Pivot A - both derived, never guessed. */
export function computeIdealLaunch(pivotA: HalfQuadraturePosition, pivotB: HalfQuadraturePosition, gridA: HalfQuadratureGrid): IdealLaunch | null {
  const position = computeIdealLaunchFromBeatIndex(pivotA, pivotB, gridA)
  if (!position) return null
  return { position, quadraturesToPivot: (pivotA.beatIndex - position.beatIndex) / 32 }
}

export function classifyPlayClick(rawClickTimeSeconds: number, idealLaunchTimeSeconds: number, beatGridA: BeatGrid, bpmA: number): PivotMatchResult {
  return classifyClick(rawClickTimeSeconds, idealLaunchTimeSeconds, beatGridA, bpmA)
}

export { snapToNearestBeat }

// ---- Play tolerance (Game 4's OWN classification, deliberately more
// lenient than Game 2's EXACT/±1 BEAT/±1 BAR/WRONG buckets - reused only
// for `errorBeats` itself, which classifyPlayClick above still computes
// unmodified via Game 2's classifyClick/snapToNearestBeat. Only the
// bucketing shown to the user changes here, never the ideal-launch math or
// the measured error itself.) ----

export type PlayToleranceResult = 'ACCEPTABLE' | 'WRONG'

/** 1 quadrature = 32 beats. A full quadrature of error (32 beats or more,
 * either direction) is already WRONG; anything strictly inside that
 * (<=31 beats) is ACCEPTABLE. Deliberately a plain magnitude threshold,
 * not a multi-tier bucket - Game 4's Play step only ever needs "close
 * enough" vs. "not," per this turn's explicit request. */
const PLAY_TOLERANCE_BEATS = 31

export function classifyPlayTolerance(errorBeats: number): PlayToleranceResult {
  return Math.abs(errorBeats) <= PLAY_TOLERANCE_BEATS ? 'ACCEPTABLE' : 'WRONG'
}

/** "6 beats late" / "34 beats early" / "0 beats" - errorBeats > 0 means the
 * click landed AFTER the ideal moment (late), < 0 means before (early),
 * matching classifyClick's own signed-error convention unchanged. */
export function formatPlayError(errorBeats: number): string {
  const rounded = Math.round(Math.abs(errorBeats) * 100) / 100
  if (rounded === 0) return '0 pulsos'
  return `${rounded} pulsos ${errorBeats > 0 ? 'tarde' : 'antes'}`
}

/** HARD FACT (Game 4 spec §11 stage C): does the typed "PLAY -> PIVOT = X
 * quadratures" answer match the real half-quadrature-index distance. */
export function checkStatedQuadratures(stated: number, ideal: number): { correct: boolean; deltaQuadratures: number } {
  const delta = roundQ(stated - ideal)
  return { correct: Math.abs(delta) < 1e-9, deltaQuadratures: delta }
}

// ---- Section duration validity (0.5Q or whole quadratures only) ----

export function isValidSectionDuration(quadratures: number): boolean {
  return quadratures === 0.5 || (Number.isInteger(quadratures) && quadratures >= 1)
}

export const VALID_SECTION_DURATIONS = [0.5, 1, 2, 3, 4, 5, 6, 7, 8] as const

export interface SectionInputValidation {
  valid: boolean
  parsed: number | null
  error?: 'empty' | 'not_a_number' | 'invalid_duration' | 'exceeds_base'
}

/** Explicit trim-then-parse-then-check validation for the free-text
 * quadratures input, deliberately not relying on the HTML <input>'s own
 * type="number" constraints (per the request - those don't reliably block
 * "", whitespace-only, or every disallowed value across browsers). Empty/
 * whitespace-only is its own distinct "no value yet" state, never coerced
 * to 0 - same discipline as the PLAY -> PIVOT input's own fix. */
export function validateSectionQuadratureInput(text: string): SectionInputValidation {
  const trimmed = text.trim()
  if (trimmed === '') return { valid: false, parsed: null, error: 'empty' }
  const n = Number(trimmed)
  if (Number.isNaN(n)) return { valid: false, parsed: null, error: 'not_a_number' }
  if (!isValidSectionDuration(n)) return { valid: false, parsed: null, error: 'invalid_duration' }
  return { valid: true, parsed: n }
}

// ---- Loops (extra full repeats of a section) ----

export function isValidLoopCount(loops: number): boolean {
  return Number.isInteger(loops) && loops >= 0
}

/** Same explicit trim-then-parse-then-check discipline as
 * validateSectionQuadratureInput - loops must be a non-negative integer
 * (0, 1, 2, ...), never empty/negative/decimal/text, and never silently
 * coerced. */
export function validateLoopsInput(text: string): SectionInputValidation {
  const trimmed = text.trim()
  if (trimmed === '') return { valid: false, parsed: null, error: 'empty' }
  const n = Number(trimmed)
  if (Number.isNaN(n)) return { valid: false, parsed: null, error: 'not_a_number' }
  if (!isValidLoopCount(n)) return { valid: false, parsed: null, error: 'invalid_duration' }
  return { valid: true, parsed: n }
}

/** Booth redesign (design-export-v1 "Game 4 CDJ Booth"): a loop is a beat
 * loop, so its length may be any positive multiple of 4 beats (1/8 Q; 32
 * beats = 1 Q), not only 0.5 / whole Q. Base section durations keep their
 * own 0.5-or-whole rule (isValidSectionDuration). */
export function isValidLoopLength(quadratures: number): boolean {
  return quadratures > 0 && Number.isInteger(quadratures * 8)
}

/** Loop Length: the duration of the FRAGMENT that repeats (not necessarily
 * the whole section). Any positive multiple of 4 beats (isValidLoopLength),
 * plus it can never exceed the section's own base quadratures - looping more material than the section actually
 * contains doesn't make sense. Only required/validated when the section
 * actually has loops > 0 - a caller must gate this itself (loops === 0
 * means the loop length field is optional/ignored, per the request). */
export function validateLoopLengthInput(text: string, baseQuadratures: number): SectionInputValidation {
  const trimmed = text.trim()
  if (trimmed === '') return { valid: false, parsed: null, error: 'empty' }
  const n = Number(trimmed)
  if (Number.isNaN(n)) return { valid: false, parsed: null, error: 'not_a_number' }
  if (!isValidLoopLength(n)) return { valid: false, parsed: null, error: 'invalid_duration' }
  if (n > baseQuadratures) return { valid: false, parsed: null, error: 'exceeds_base' }
  return { valid: true, parsed: n }
}

/** effectiveQuadratures = baseQuadratures + (loopLengthQuadratures * loops)
 * - e.g. base 2Q with a 1Q loop fragment repeated once (loops=1) plays the
 * base once (2Q) plus the 1Q fragment one extra time = 3Q total.
 *
 * EXTENDED MODEL (this turn): loops used to always repeat the WHOLE
 * section (effective = base * (1 + loops)). Migration fallback for
 * existing data that predates loopLengthQuadratures: if loops > 0 but
 * loopLengthQuadratures is unset/0 (never entered under the old model),
 * treat the loop length as the full base - reproducing the exact old
 * formula (base + base*loops = base*(1+loops)) without needing any stored
 * migration flag or breaking prior results.
 *
 * Always derived from the section's own base/loops/loopLength fields,
 * never stored separately (§5 - "no redundant source of truth"). This is
 * what every temporal sum/matching check below actually uses - base
 * quadratures alone would undercount a looped section's real duration in
 * the mix. */
export function effectiveQuadratures(section: Section): number {
  if (section.loops <= 0) return roundQ(section.quadratures)
  const loopLength = section.loopLengthQuadratures > 0 ? section.loopLengthQuadratures : section.quadratures
  return roundQ(section.quadratures + loopLength * section.loops)
}

// ---- Section-sum coherence (HARD FACT, Game 4 spec §11 stage F/H) ----
// Uses EFFECTIVE duration (base * (1+loops)), not base alone - a looped
// section occupies more real time in the mix than its base value states.

export function sumQuadratures(sections: Section[]): number {
  return roundQ(sections.reduce((acc, s) => acc + effectiveQuadratures(s), 0))
}

export interface SectionSumCheck {
  phase: Phase
  track: TrackSide
  expectedQuadratures: number
  enteredQuadratures: number
  deltaQuadratures: number
  correct: boolean
}

/** DEPRECATED for correctness display (corrected this revision - see
 * checkStructuralConsistency below): `expectedQuadratures`/
 * `enteredQuadratures`/`deltaQuadratures` are still useful as REFERENCE
 * numbers (the physical Play->Pivot / Pivot->Close window is a real hard
 * fact and stays displayed), but `.correct` must never drive a
 * correct/incorrect verdict for Structure any more - loops legitimately
 * make a track's effective duration exceed the physical window (that is
 * the whole point of looping: stretching a track's material to match the
 * other track's structure), so entered != expectedQuadratures is not an
 * error. Kept only for its reference numbers; callers must not read
 * `.correct`. */
export function checkSectionSum(sections: Section[], phase: Phase, track: TrackSide, expectedQuadratures: number): SectionSumCheck {
  const entered = sumQuadratures(sections.filter((s) => s.phase === phase && s.track === track))
  const delta = roundQ(entered - expectedQuadratures)
  return { phase, track, expectedQuadratures, enteredQuadratures: entered, deltaQuadratures: delta, correct: Math.abs(delta) < 1e-9 }
}

/** A section is the "Main" track for its own phase - PRE-PIVOT is Track A
 * playing out to the crowd (Play → Pivot), POST-PIVOT is Track B playing in
 * (Pivot → Close) - looping the track that's already the one driving the
 * room doesn't make mixing sense. This never blocks the loop (the knob still
 * works, same as any other section) - it only flags it so the UI can warn,
 * per the explicit "let them do it, just mark it wrong" instruction. */
export function isMainLoopViolation(section: Pick<Section, 'track' | 'phase' | 'loops'>): boolean {
  if (section.loops <= 0) return false
  return (section.track === 'A' && section.phase === 'pre-pivot') || (section.track === 'B' && section.phase === 'post-pivot')
}

export interface StructuralConsistencyCheck {
  phase: Phase
  aEffectiveQuadratures: number
  bEffectiveQuadratures: number
  deltaQuadratures: number
  consistent: boolean
}

/** HARD FACT (corrected this revision, replaces per-track vs-physical-
 * window correctness): what actually matters for the mix's effective
 * structure is that Track A's and Track B's EFFECTIVE (loops-included)
 * duration for a phase agree with each other - not that either matches
 * the physical Play->Pivot / Pivot->Close window on its own. A track can
 * legitimately loop a section specifically to stretch its effective
 * duration out to meet the other track's structure, so
 * effective != physical window is expected, not an error. The physical
 * window itself is unaffected by this - it is still computed exactly as
 * before (§ physical timing math untouched) and still shown, just as
 * reference context rather than a Structure correctness target. */
export function checkStructuralConsistency(sections: Section[], phase: Phase): StructuralConsistencyCheck {
  const aEffective = sumQuadratures(sections.filter((s) => s.phase === phase && s.track === 'A'))
  const bEffective = sumQuadratures(sections.filter((s) => s.phase === phase && s.track === 'B'))
  const delta = roundQ(aEffective - bEffective)
  return { phase, aEffectiveQuadratures: aEffective, bEffectiveQuadratures: bEffective, deltaQuadratures: delta, consistent: Math.abs(delta) < 1e-9 }
}

// ---- Section Ground Truth comparison (HUMAN/MUSICAL, never "wrong") ----

export type GroundTruthDiffStatus = 'AVAILABLE' | 'NO_GROUND_TRUTH'

export interface GroundTruthWindowResult {
  status: GroundTruthDiffStatus
  /** Ground-truth sections clipped to [startHalfQIndex, endHalfQIndex] -
   * only meaningful when status === 'AVAILABLE'. Clipping (not exclusion)
   * matches docs/SECTION_GROUND_TRUTH_V1.md §7: a GT section that straddles
   * the window edge is trimmed for comparison, never dropped or invented. */
  sections: DerivedSection[]
}

/** Slices one track's SectionGroundTruth to this exercise's own window.
 * Returns NO_GROUND_TRUTH (never "wrong") if the track has no ground truth
 * at all, or if any part of [startHalfQIndex, endHalfQIndex) falls in that
 * track's UNANNOTATED_LEAD_IN or UNANNOTATED_TAIL
 * (docs/SECTION_GROUND_TRUTH_V1.md §9). */
export function windowGroundTruth(groundTruth: SectionGroundTruth | null, grid: HalfQuadratureGrid, startHalfQIndex: number, endHalfQIndex: number): GroundTruthWindowResult {
  if (!groundTruth || groundTruth.boundaries.length < 2) return { status: 'NO_GROUND_TRUTH', sections: [] }
  const sorted = [...groundTruth.boundaries].sort((a, b) => a.halfQuadratureIndex - b.halfQuadratureIndex)
  const firstBoundary = sorted[0]
  const lastBoundary = sorted[sorted.length - 1]
  if (!firstBoundary || !lastBoundary) return { status: 'NO_GROUND_TRUTH', sections: [] }
  const annotatedStart = firstBoundary.halfQuadratureIndex
  const annotatedEnd = lastBoundary.halfQuadratureIndex
  if (startHalfQIndex < annotatedStart || endHalfQIndex > annotatedEnd) return { status: 'NO_GROUND_TRUTH', sections: [] }

  const all = deriveSections(groundTruth.boundaries, grid)
  const clipped = all
    .filter((s) => s.endHalfQuadratureIndex > startHalfQIndex && s.startHalfQuadratureIndex < endHalfQIndex)
    .map((s) => {
      const start = Math.max(s.startHalfQuadratureIndex, startHalfQIndex)
      const end = Math.min(s.endHalfQuadratureIndex, endHalfQIndex)
      return { ...s, startHalfQuadratureIndex: start, endHalfQuadratureIndex: end, durationQuadratures: roundQ((end - start) / 2), startLabel: halfQuadratureIndexToLabel(start), endLabel: halfQuadratureIndexToLabel(end) }
    })
  return { status: 'AVAILABLE', sections: clipped }
}

export type SectionComparisonStatus = 'MATCH' | 'MISMATCH' | 'NO_GROUND_TRUTH'

export interface SectionComparison {
  phase: Phase
  track: TrackSide
  status: SectionComparisonStatus
  entered: Array<{ order: number; quadratures: number }>
  groundTruth: Array<{ order: number; quadratures: number }> | null
}

/** Compares the user's entered sections against the (possibly-clipped)
 * ground truth for the same window - diagnostic only, per the spec's
 * hybrid model (§11): MISMATCH is a description of a difference, not a
 * verdict that the user is "wrong" (their sections may be a legitimate,
 * differently-drawn read of the same structure). */
export function compareSections(entered: Section[], gtWindow: GroundTruthWindowResult): SectionComparison {
  const enteredList = entered.map((s) => ({ order: s.order, quadratures: s.quadratures }))
  if (gtWindow.status === 'NO_GROUND_TRUTH') {
    return { phase: entered[0]?.phase ?? 'pre-pivot', track: entered[0]?.track ?? 'A', status: 'NO_GROUND_TRUTH', entered: enteredList, groundTruth: null }
  }
  const gtList = gtWindow.sections.map((s) => ({ order: s.index, quadratures: s.durationQuadratures }))
  const sameShape = gtList.length === enteredList.length && gtList.every((g, i) => Math.abs(g.quadratures - (enteredList[i]?.quadratures ?? Number.NaN)) < 1e-9)
  return { phase: entered[0]?.phase ?? 'pre-pivot', track: entered[0]?.track ?? 'A', status: sameShape ? 'MATCH' : 'MISMATCH', entered: enteredList, groundTruth: gtList }
}

// ---- Section occurrences (matching-only temporal breakdown of a Section) ----
// A Section with loops plays back in more than one distinct temporal slot
// (its own original play-through, then each loop repeat) - Matching needs
// to reference those slots individually (e.g. "A1's Loop 1" matched to
// "B2", separately from "A1's Original" matched to "B1"), without this
// EVER becoming a second kind of Section. Occurrences are always DERIVED
// from a Section's own quadratures/loopLengthQuadratures/loops - never
// stored, never counted by section-count validation, Ground Truth, or
// effectiveQuadratures (all of those stay exactly as they were, at the
// Section level). Reuses effectiveQuadratures's own migration fallback
// (loopLength = base when loopLengthQuadratures is unset) so the sum of
// occurrences always equals effectiveQuadratures(section) exactly.

/** e.g. base=2Q, loopLength=2Q, loops=1 -> [Original 2Q, Loop 1 2Q].
 * base=2Q, loopLength=1Q, loops=2 -> [Original 2Q, Loop 1 1Q, Loop 2 1Q].
 * loops=0 -> [Original <base>Q] only. */
export function deriveSectionOccurrences(section: Section): SectionOccurrence[] {
  const occurrences: SectionOccurrence[] = [{ sectionId: section.id, occurrenceType: 'original', quadratures: roundQ(section.quadratures) }]
  if (section.loops > 0) {
    const loopLength = section.loopLengthQuadratures > 0 ? section.loopLengthQuadratures : section.quadratures
    for (let i = 1; i <= section.loops; i++) {
      occurrences.push({ sectionId: section.id, occurrenceType: 'loop', loopIndex: i, quadratures: roundQ(loopLength) })
    }
  }
  return occurrences
}

/** Stable string identity for a SectionOccurrence, used as the atom
 * MatchLink.aOccurrenceKeys/bOccurrenceKeys and the UI's checkbox
 * selection sets reference. Section.id (newId()) is always plain
 * alphanumeric, so ':' is a safe separator. */
export function occurrenceKey(occ: SectionOccurrence): string {
  return occ.occurrenceType === 'loop' ? `${occ.sectionId}:loop:${occ.loopIndex}` : `${occ.sectionId}:original`
}

export function parseOccurrenceKey(key: string): { sectionId: string; occurrenceType: OccurrenceType; loopIndex?: number } {
  const parts = key.split(':')
  const sectionId = parts[0] ?? ''
  if (parts[1] === 'loop') return { sectionId, occurrenceType: 'loop', loopIndex: Number(parts[2]) }
  return { sectionId, occurrenceType: 'original' }
}

/** Resolves an occurrence key back to its quadratures, re-deriving from
 * the referenced Section's CURRENT fields - never a stale cached number.
 * null if the section (or, for a loop key, that specific loop repeat) no
 * longer exists (e.g. the user reduced Loop Count after already matching
 * a since-removed loop occurrence) - callers treat this as 0, not a crash. */
export function resolveOccurrenceQuadratures(key: string, sections: Section[]): number | null {
  const parsed = parseOccurrenceKey(key)
  const section = sections.find((s) => s.id === parsed.sectionId)
  if (!section) return null
  const match = deriveSectionOccurrences(section).find((o) => o.occurrenceType === parsed.occurrenceType && (parsed.occurrenceType !== 'loop' || o.loopIndex === parsed.loopIndex))
  return match ? match.quadratures : null
}

export function sumOccurrenceKeys(keys: string[], sections: Section[]): number {
  return roundQ(keys.reduce((acc, k) => acc + (resolveOccurrenceQuadratures(k, sections) ?? 0), 0))
}

/** Human label with no internal ids - "Section 1 — Original" / "Section 1
 * — Loop 2" - used by Reveal and the live Matching UI alike. null if the
 * key no longer resolves (section/loop removed since the match was made). */
export function describeOccurrenceKey(key: string, sections: Section[]): string | null {
  const parsed = parseOccurrenceKey(key)
  const section = sections.find((s) => s.id === parsed.sectionId)
  if (!section) return null
  return parsed.occurrenceType === 'loop' ? `Section ${section.order} — Loop ${parsed.loopIndex}` : `Section ${section.order} — Original`
}

export function describeOccurrenceKeys(keys: string[], sections: Section[]): string {
  return keys
    .map((k) => describeOccurrenceKey(k, sections))
    .filter((s): s is string => s != null)
    .join(', ')
}

// ---- Matching (many-to-many, at OCCURRENCE granularity - HARD FACT = temporal duration consistency) ----

export interface MatchValidation {
  linkId: string
  phase: Phase
  aQuadratures: number
  bQuadratures: number
  deltaQuadratures: number
  consistent: boolean
}

export function validateMatchLink(link: MatchLink, sections: Section[]): MatchValidation {
  const aQ = sumOccurrenceKeys(link.aOccurrenceKeys, sections)
  const bQ = sumOccurrenceKeys(link.bOccurrenceKeys, sections)
  const delta = roundQ(aQ - bQ)
  return { linkId: link.id, phase: link.phase, aQuadratures: aQ, bQuadratures: bQ, deltaQuadratures: delta, consistent: Math.abs(delta) < 1e-9 }
}

export function unmatchedOccurrences(sections: Section[], matches: MatchLink[]): SectionOccurrence[] {
  const matchedKeys = new Set(matches.flatMap((m) => [...m.aOccurrenceKeys, ...m.bOccurrenceKeys]))
  return sections.flatMap((s) => deriveSectionOccurrences(s)).filter((o) => !matchedKeys.has(occurrenceKey(o)))
}

/** Mix Step presentation (§20) - a whole Section, not an occurrence, is
 * "unmatched" only when NONE of its occurrences appear in any MatchLink -
 * i.e. it never took part in any mix decision at all. Used for Reveal's
 * "UNMATCHED SECTIONS" list, which is never forced into a fake Mix Step
 * (§20.8 step 6). */
export function unmatchedSectionsForMixSteps(sections: Section[], matches: MatchLink[]): Section[] {
  const matchedKeys = new Set(matches.flatMap((m) => [...m.aOccurrenceKeys, ...m.bOccurrenceKeys]))
  return sections.filter((s) => deriveSectionOccurrences(s).every((o) => !matchedKeys.has(occurrenceKey(o))))
}

// ---- Memory Test comparison (MEMORY ACCURACY, docs/GAME4_FULL_MIX_PLANNING_SPEC_V1.md §17) ----
// STRUCTURAL memory only (corrected this revision) - Pivot/Play/Close are
// reused, fixed context during a Memory Test reconstruction pass (see
// FullMixPlanningGame.tsx's startMemoryTest), never re-answered, so there
// is no timing comparison here at all - only sections/loops (§17.2-style)
// and matching (§17.3-style). ORIGINAL plan vs blind RECONSTRUCTION only -
// never touches SectionGroundTruth (that comparison already happened,
// independently, in PLAN VALIDATION above). Section.id/MatchLink.id are
// never comparable across the two plans (the user re-adds sections/matches
// from scratch during reconstruction) - every comparison below is keyed by
// `order` (per track+phase list position), exactly how the UI itself
// already labels section cards ("SECTION N" is `order`, never `id`).

export type MemorySectionStatus = 'SAME' | 'BASE_DIFFERENT' | 'LOOP_LENGTH_DIFFERENT' | 'LOOP_COUNT_DIFFERENT' | 'LOOP_FORGOTTEN' | 'MISSING_SECTION' | 'EXTRA_SECTION'

export interface MemorySectionComparison {
  track: TrackSide
  phase: Phase
  order: number
  status: MemorySectionStatus
  original: Section | null
  reconstructed: Section | null
}

function sortedByOrder(sections: Section[], track: TrackSide, phase: Phase): Section[] {
  return sections.filter((s) => s.track === track && s.phase === phase).sort((a, b) => a.order - b.order)
}

/** Index-aligned by `order` within (track, phase) - see this file's module
 * comment above. A trailing original-only entry is MISSING_SECTION (the
 * user forgot it existed); a trailing reconstruction-only entry is
 * EXTRA_SECTION (the user invented one that wasn't there). LOOP_FORGOTTEN
 * takes priority over BASE_DIFFERENT when both differ, since "forgot the
 * loop entirely" is the more specific, more useful diagnosis. */
export function compareMemorySections(original: Section[], reconstruction: Section[], track: TrackSide, phase: Phase): MemorySectionComparison[] {
  const originalList = sortedByOrder(original, track, phase)
  const reconList = sortedByOrder(reconstruction, track, phase)
  const maxLen = Math.max(originalList.length, reconList.length)
  const results: MemorySectionComparison[] = []
  for (let i = 0; i < maxLen; i++) {
    const o = originalList[i] ?? null
    const r = reconList[i] ?? null
    const order = (o ?? r)!.order
    if (o && !r) {
      results.push({ track, phase, order, status: 'MISSING_SECTION', original: o, reconstructed: null })
      continue
    }
    if (!o && r) {
      results.push({ track, phase, order, status: 'EXTRA_SECTION', original: null, reconstructed: r })
      continue
    }
    if (!o || !r) continue
    const baseSame = Math.abs(o.quadratures - r.quadratures) < 1e-9
    const oLoopLength = o.loopLengthQuadratures > 0 ? o.loopLengthQuadratures : o.quadratures
    const rLoopLength = r.loopLengthQuadratures > 0 ? r.loopLengthQuadratures : r.quadratures
    let status: MemorySectionStatus
    if (o.loops > 0 && r.loops === 0) status = 'LOOP_FORGOTTEN'
    else if (!baseSame) status = 'BASE_DIFFERENT'
    else if (o.loops !== r.loops) status = 'LOOP_COUNT_DIFFERENT'
    else if (o.loops > 0 && Math.abs(oLoopLength - rLoopLength) >= 1e-9) status = 'LOOP_LENGTH_DIFFERENT'
    else status = 'SAME'
    results.push({ track, phase, order, status, original: o, reconstructed: r })
  }
  return results
}

export type MemoryMatchStatus = 'MATCHED' | 'MISSING_LINK' | 'EXTRA_LINK' | 'CHANGED_LINK'

/** Occurrence identity that survives across `original`/`reconstruction`
 * (whose Section.ids never match - see this file's module comment):
 * `order` (which Section, by position) + `occurrenceType`/`loopIndex`
 * (which temporal slice of it). */
export interface OccurrenceOrderRef {
  order: number
  occurrenceType: OccurrenceType
  loopIndex?: number
}

export interface MemoryMatchComparison {
  phase: Phase
  status: MemoryMatchStatus
  aRefs: OccurrenceOrderRef[]
  bRefs: OccurrenceOrderRef[]
  /** Only set for CHANGED_LINK - the original's bRefs, for showing what
   * changed from ("remembered as B Section X" vs. "was actually B Section Y"). */
  originalBRefs?: OccurrenceOrderRef[]
}

function resolveOccurrenceRefs(keys: string[], sections: Section[]): OccurrenceOrderRef[] {
  const byId = new Map(sections.map((s) => [s.id, s]))
  const refs: OccurrenceOrderRef[] = []
  for (const k of keys) {
    const parsed = parseOccurrenceKey(k)
    const section = byId.get(parsed.sectionId)
    if (!section) continue
    const ref: OccurrenceOrderRef = { order: section.order, occurrenceType: parsed.occurrenceType }
    if (parsed.loopIndex != null) ref.loopIndex = parsed.loopIndex
    refs.push(ref)
  }
  return refs.sort((a, b) => a.order - b.order || a.occurrenceType.localeCompare(b.occurrenceType) || (a.loopIndex ?? 0) - (b.loopIndex ?? 0))
}

function refsKey(refs: OccurrenceOrderRef[]): string {
  return refs.map((r) => (r.occurrenceType === 'loop' ? `${r.order}:loop:${r.loopIndex}` : `${r.order}:original`)).join(',')
}

/** Keyed by `aRefs` (never by MatchLink.id, which is never comparable
 * across the two plans - see this file's module comment). A pair present
 * in both with the same bRefs is MATCHED; same aRefs but different bRefs
 * is CHANGED_LINK (one entry, not a MISSING+EXTRA pair, since that more
 * accurately names what was actually misremembered). Occurrence-level
 * (order + occurrenceType/loopIndex), not just section-level - a link
 * remembered against the wrong loop repeat of the same section shows as
 * CHANGED_LINK too. */
export function compareMemoryMatching(original: FullMixPlan, reconstruction: FullMixPlan, phase: Phase): MemoryMatchComparison[] {
  const originalLinks = original.matches
    .filter((m) => m.phase === phase)
    .map((m) => ({ aRefs: resolveOccurrenceRefs(m.aOccurrenceKeys, original.sections), bRefs: resolveOccurrenceRefs(m.bOccurrenceKeys, original.sections) }))
  const reconLinks = reconstruction.matches
    .filter((m) => m.phase === phase)
    .map((m) => ({ aRefs: resolveOccurrenceRefs(m.aOccurrenceKeys, reconstruction.sections), bRefs: resolveOccurrenceRefs(m.bOccurrenceKeys, reconstruction.sections) }))
  const reconByAKey = new Map(reconLinks.map((l) => [refsKey(l.aRefs), l]))
  const matchedReconKeys = new Set<string>()
  const results: MemoryMatchComparison[] = []
  for (const o of originalLinks) {
    const k = refsKey(o.aRefs)
    const r = reconByAKey.get(k)
    if (!r) {
      results.push({ phase, status: 'MISSING_LINK', aRefs: o.aRefs, bRefs: o.bRefs })
      continue
    }
    matchedReconKeys.add(k)
    if (refsKey(o.bRefs) === refsKey(r.bRefs)) {
      results.push({ phase, status: 'MATCHED', aRefs: o.aRefs, bRefs: o.bRefs })
    } else {
      results.push({ phase, status: 'CHANGED_LINK', aRefs: o.aRefs, bRefs: r.bRefs, originalBRefs: o.bRefs })
    }
  }
  for (const r of reconLinks) {
    const k = refsKey(r.aRefs)
    if (!matchedReconKeys.has(k) && !originalLinks.some((o) => refsKey(o.aRefs) === k)) {
      results.push({ phase, status: 'EXTRA_LINK', aRefs: r.aRefs, bRefs: r.bRefs })
    }
  }
  return results
}

// ---- Mix Step model (§20, docs/GAME4_FULL_MIX_PLANNING_SPEC_V1.md) ----
// A Mix Step is a Memory Test AUTHORING concept only - "this section of A
// matched with this of B, and here's the loop needed to make it fit."
// It is never a new persisted shape: decomposeMixSteps() below converts a
// list of them into ordinary Section[]/MatchLink[] (exactly what
// `FullMixPlan.sections`/`.matches` already hold), reusing
// deriveSectionOccurrences/occurrenceKey (§8.1) unchanged. compareMixSteps
// then re-groups the existing per-occurrence match comparison back into
// one entry per original decision, for Reveal's MEMORY ACCURACY (§20.8).

export interface MixStepSectionRefInput {
  order: number
  quadratures: number
}

export interface MixStepLoopInput {
  track: TrackSide
  sectionOrder: number
  loopLengthQuadratures: number
  loops: number
}

export interface MixStepInput {
  id: string
  phase: Phase
  aRefs: MixStepSectionRefInput[]
  bRefs: MixStepSectionRefInput[]
  loop: MixStepLoopInput | null
}

export interface MixStepConflict {
  track: TrackSide
  order: number
  reason: 'duration' | 'loop'
}

export interface MixStepDecomposition {
  sections: Section[]
  matches: MatchLink[]
  conflicts: MixStepConflict[]
}

function newSectionId(): string {
  return Math.random().toString(36).slice(2, 10)
}

/** §20.3.1 - converts a Mix Map (ordered list of Mix Steps, one phase or
 * both mixed together, doesn't matter here) into ordinary
 * Section[]/MatchLink[]. Sections are resolved/deduplicated by
 * `(track, phase, order)` - referencing the same section twice (from two
 * different Mix Steps) reuses the same Section rather than creating a
 * duplicate (§ SECTION DEDUPLICATION). If two references to the same
 * section disagree on base quadratures, or two loop declarations for the
 * same section disagree on length/count, that is reported as a
 * MixStepConflict and NEVER silently resolved - the caller (UI) must
 * block Finish and surface the conflict without revealing which value (if
 * either) matches the original plan. */
export function decomposeMixSteps(steps: MixStepInput[]): MixStepDecomposition {
  const sectionMap = new Map<string, Section>()
  const conflicts: MixStepConflict[] = []

  function keyOf(track: TrackSide, phase: Phase, order: number): string {
    return `${track}:${phase}:${order}`
  }

  function ensureSection(track: TrackSide, phase: Phase, order: number, quadratures: number): Section {
    const key = keyOf(track, phase, order)
    const existing = sectionMap.get(key)
    if (!existing) {
      const section: Section = { id: newSectionId(), track, phase, order, quadratures: roundQ(quadratures), loops: 0, loopLengthQuadratures: 0 }
      sectionMap.set(key, section)
      return section
    }
    if (Math.abs(existing.quadratures - quadratures) > 1e-9) {
      conflicts.push({ track, order, reason: 'duration' })
    }
    return existing
  }

  for (const step of steps) {
    const aSections = step.aRefs.map((r) => ensureSection('A', step.phase, r.order, r.quadratures))
    const bSections = step.bRefs.map((r) => ensureSection('B', step.phase, r.order, r.quadratures))
    if (step.loop) {
      const target = [...aSections, ...bSections].find((s) => s.track === step.loop!.track && s.order === step.loop!.sectionOrder)
      if (target) {
        if (target.loops > 0 && (Math.abs(target.loopLengthQuadratures - step.loop.loopLengthQuadratures) > 1e-9 || target.loops !== step.loop.loops)) {
          conflicts.push({ track: target.track, order: target.order, reason: 'loop' })
        } else {
          target.loopLengthQuadratures = roundQ(step.loop.loopLengthQuadratures)
          target.loops = step.loop.loops
        }
      }
    }
  }

  const matches: MatchLink[] = steps.map((step) => {
    const aKeys = step.aRefs.flatMap((r) => {
      const section = sectionMap.get(keyOf('A', step.phase, r.order))
      return section ? deriveSectionOccurrences(section).map(occurrenceKey) : []
    })
    const bKeys = step.bRefs.flatMap((r) => {
      const section = sectionMap.get(keyOf('B', step.phase, r.order))
      return section ? deriveSectionOccurrences(section).map(occurrenceKey) : []
    })
    return { id: step.id, phase: step.phase, aOccurrenceKeys: aKeys, bOccurrenceKeys: bKeys }
  })

  return { sections: [...sectionMap.values()], matches, conflicts }
}

/** A PAIRED step's independent differences (this revision, BUG 2 fix) -
 * any subset can be present simultaneously (e.g. the user both changed
 * the match AND misremembered the loop) - never collapsed into a single
 * label. `issues.length === 0` on a PAIRED comparison means REMEMBERED. */
export type MixStepIssue = 'LOOP_FORGOTTEN' | 'LOOP_DIFFERENT' | 'BASE_DIFFERENT' | 'MATCH_CHANGED'

/** Presence/absence of the step itself - orthogonal to `issues`, which is
 * only meaningful when `presence === 'PAIRED'`. */
export type MixStepPresence = 'PAIRED' | 'MIX_STEP_FORGOTTEN' | 'EXTRA_MIX_STEP'

export interface MixStepLoopSnapshot {
  track: TrackSide
  order: number
  loopLengthQuadratures: number
  loops: number
}

export interface MixStepSnapshot {
  aRefs: OccurrenceOrderRef[]
  bRefs: OccurrenceOrderRef[]
  loop: MixStepLoopSnapshot | null
}

export interface MixStepComparison {
  phase: Phase
  presence: MixStepPresence
  /** Every difference detected for this PAIRED step - empty means
   * REMEMBERED. Always [] when presence !== 'PAIRED' (nothing to diff
   * against). */
  issues: MixStepIssue[]
  /** null only for EXTRA_MIX_STEP (no corresponding original decision). */
  original: MixStepSnapshot | null
  /** null only for MIX_STEP_FORGOTTEN (never reconstructed/paired). */
  memory: MixStepSnapshot | null
}

// BUG FIXES (this revision):
// 1. `phase` filter - both lookups below used to filter only by `track` +
//    `order`. Section.order is a user-typed label that restarts per phase
//    in the Mix Map UI ("Section 1, Section 2..." exists independently
//    within PRE-PIVOT and again within POST-PIVOT), so the same (track,
//    order) pair can legitimately refer to TWO different sections - one
//    per phase. Omitting the phase filter meant `sections.find(...)`
//    could silently return whichever phase's section happened to come
//    first in the array (typically PRE-PIVOT, since it's authored
//    first), corrupting the POST-PIVOT Mix Step's loop-length/base
//    snapshot with a same-numbered PRE-PIVOT section's values instead.
// 2. Loop ATTRIBUTION (found while verifying the BUG 2 fix's test 8) -
//    findLoopedSection used to decide "does this step have a loop" by
//    scanning `sections` for ANY same-(track,phase,order) section with
//    `loops > 0` - completely ignoring whether THIS STEP's own resolved
//    occurrence refs actually reference a 'loop' occurrence. A Section's
//    loop fields are a single, GLOBAL property shared by every step that
//    references that section by order (§ SECTION/LOOP DEDUPLICATION) -
//    so if step A references only "A2:original" and a separate step B
//    references "A2:loop:1" (the same section, split by occurrence, per
//    §8.1's explicit support for that), the old scan would wrongly report
//    step A as "looped" too, purely because A2 the Section has loops
//    somewhere. Fixed by checking the step's own `refs` for an actual
//    'loop'-type entry first - only then is a loop attributed to it.
function findLoopedSection(track: TrackSide, phase: Phase, refs: OccurrenceOrderRef[], sections: Section[]): Section | null {
  const loopRef = refs.find((r) => r.occurrenceType === 'loop')
  if (!loopRef) return null
  return sections.find((s) => s.track === track && s.phase === phase && s.order === loopRef.order) ?? null
}

function snapshotFromRefs(aRefs: OccurrenceOrderRef[], bRefs: OccurrenceOrderRef[], phase: Phase, sections: Section[]): MixStepSnapshot {
  const loopSection = findLoopedSection('A', phase, aRefs, sections) ?? findLoopedSection('B', phase, bRefs, sections)
  const loop: MixStepLoopSnapshot | null = loopSection
    ? {
        track: loopSection.track,
        order: loopSection.order,
        loopLengthQuadratures: loopSection.loopLengthQuadratures > 0 ? loopSection.loopLengthQuadratures : loopSection.quadratures,
        loops: loopSection.loops,
      }
    : null
  return { aRefs, bRefs, loop }
}

function refKey(r: OccurrenceOrderRef): string {
  return r.occurrenceType === 'loop' ? `${r.order}:loop:${r.loopIndex}` : `${r.order}:original`
}
function dedupRefs(refs: OccurrenceOrderRef[]): OccurrenceOrderRef[] {
  const seen = new Map<string, OccurrenceOrderRef>()
  for (const r of refs) seen.set(refKey(r), r)
  return [...seen.values()].sort((a, b) => a.order - b.order || a.occurrenceType.localeCompare(b.occurrenceType) || (a.loopIndex ?? 0) - (b.loopIndex ?? 0))
}

/** CANONICALIZATION (this revision - Memory Test only, never touches
 * Planning/occurrence matching/the persisted FullMixPlan): occurrence-
 * level MatchLinks are the correct, exact representation for Planning
 * and temporal (Structure/Matching) validation - a Section with a loop
 * genuinely occupies more than one temporal slot, and each slot needs to
 * be individually matchable (§8.1). But that is NOT how a user mentally
 * frames a decision. "A2 matched with B2+B3, and I looped A2 to make it
 * fit" is ONE decision, even though it materializes as two MatchLinks
 * (A2:original<->B2:original, A2:loop:1<->B3:original) once the loop
 * needs its own occurrence. Comparing those two links independently
 * against the user's (correctly single) reconstructed Mix Step produces
 * false negatives (MATCH_CHANGED/MIX_STEP_FORGOTTEN) for a step the user
 * actually remembered correctly.
 *
 * Rule (deterministic, no complex optimization needed for V1): two
 * MatchLinks in the same phase belong to the same conceptual Mix Step if
 * they reference the same SECTION (by track+order, ignoring which
 * occurrence) on the SAME side - i.e. Original and Loop N occurrences of
 * one Section, however they ended up split across links, are always the
 * same decision. This groups the two-link case above (shared A2) and its
 * mirror (`A2<->B2:original` + `A3<->B2:loop:1`, shared B2) identically.
 * Connectivity is transitive (a chain of links sharing sections in
 * sequence all group together), computed via union-find over link
 * indices. A link that shares nothing with any other stays its own
 * single-link group - the common case, and exactly what a MatchLink
 * authored without any loop already is. */
function canonicalizeMixSteps(matches: MatchLink[], sections: Section[], phase: Phase): MixStepSnapshot[] {
  const links = matches.filter((m) => m.phase === phase)
  const linkRefs = links.map((link) => ({
    aRefs: resolveOccurrenceRefs(link.aOccurrenceKeys, sections),
    bRefs: resolveOccurrenceRefs(link.bOccurrenceKeys, sections),
  }))
  const n = links.length
  const parent = Array.from({ length: n }, (_, i) => i)
  function find(x: number): number {
    while (parent[x] !== x) {
      const grandparent = parent[parent[x] ?? x] ?? x
      parent[x] = grandparent
      x = parent[x] ?? x
    }
    return x
  }
  function union(a: number, b: number): void {
    const ra = find(a)
    const rb = find(b)
    if (ra !== rb) parent[ra] = rb
  }
  function sideOrders(refs: OccurrenceOrderRef[]): Set<number> {
    return new Set(refs.map((r) => r.order))
  }
  for (let i = 0; i < n; i++) {
    const refsI = linkRefs[i]
    if (!refsI) continue
    const aI = sideOrders(refsI.aRefs)
    const bI = sideOrders(refsI.bRefs)
    for (let j = i + 1; j < n; j++) {
      const refsJ = linkRefs[j]
      if (!refsJ) continue
      const aJ = sideOrders(refsJ.aRefs)
      const bJ = sideOrders(refsJ.bRefs)
      const sharesA = [...aI].some((o) => aJ.has(o))
      const sharesB = [...bI].some((o) => bJ.has(o))
      if (sharesA || sharesB) union(i, j)
    }
  }
  const groups = new Map<number, number[]>()
  for (let i = 0; i < n; i++) {
    const root = find(i)
    const list = groups.get(root)
    if (list) list.push(i)
    else groups.set(root, [i])
  }
  const result: MixStepSnapshot[] = []
  for (const idxs of groups.values()) {
    const aRefs = dedupRefs(idxs.flatMap((i) => linkRefs[i]?.aRefs ?? []))
    const bRefs = dedupRefs(idxs.flatMap((i) => linkRefs[i]?.bRefs ?? []))
    result.push(snapshotFromRefs(aRefs, bRefs, phase, sections))
  }
  return result
}

function loopSnapshotsEqual(a: MixStepLoopSnapshot | null, b: MixStepLoopSnapshot | null): boolean {
  if (!a && !b) return true
  if (!a || !b) return false
  return a.track === b.track && a.order === b.order && Math.abs(a.loopLengthQuadratures - b.loopLengthQuadratures) < 1e-9 && a.loops === b.loops
}

function mixStepBaseDiffers(snapshot: MixStepSnapshot, phase: Phase, original: FullMixPlan, reconstruction: FullMixPlan): boolean {
  const refs = [...snapshot.aRefs.map((r) => ({ track: 'A' as TrackSide, order: r.order })), ...snapshot.bRefs.map((r) => ({ track: 'B' as TrackSide, order: r.order }))]
  for (const ref of refs) {
    const o = original.sections.find((s) => s.track === ref.track && s.phase === phase && s.order === ref.order)
    const r = reconstruction.sections.find((s) => s.track === ref.track && s.phase === phase && s.order === ref.order)
    if (o && r && Math.abs(o.quadratures - r.quadratures) > 1e-9) return true
  }
  return false
}

/** Unique, sorted section orders referenced on one side of a step -
 * deliberately SECTION-level, never occurrence-level (a step's full
 * occurrence set expands/contracts exactly when a loop is added/removed,
 * which must never itself decide pairing - see the module note on
 * `pairMixSteps` below). */
function orderSet(refs: OccurrenceOrderRef[]): number[] {
  return [...new Set(refs.map((r) => r.order))].sort((a, b) => a - b)
}
function orderSetKey(orders: number[]): string {
  return orders.join(',')
}
/** How many section orders two sides have in common - used only to rank
 * candidates once exact identity (§ pairMixSteps pass 1) fails to find one,
 * never as the primary identity itself. */
function orderOverlap(a: number[], b: number[]): number {
  const setB = new Set(b)
  return a.filter((x) => setB.has(x)).length
}

/** BUG 2 fix (this revision) - pairs each ORIGINAL Mix Step with at most
 * one RECONSTRUCTION Mix Step, one-to-one, never letting two originals
 * consume the same reconstructed step. Two passes, deterministic, no
 * complex optimization needed for V1:
 *
 * 1. EXACT pairing - an original step and a still-unused reconstructed
 *    step whose A-side AND B-side section-order SETS match exactly are
 *    paired immediately. This is what makes the ordinary case (test 1-6:
 *    one original step, one corresponding reconstruction step, differing
 *    only in loop/base) pair correctly and deterministically, and what
 *    correctly keeps two originals that reference the same A-section by
 *    different B-sections (§ BUG 2 example - `A2↔B2` vs `A2 Loop1↔B3`)
 *    as two SEPARATE identities whenever the reconstruction also kept
 *    them separate (test 7).
 * 2. GREEDY closest-candidate - for any original step still unpaired
 *    after pass 1 (typically because the match itself changed - MATCH_
 *    CHANGED, so no exact-key reconstruction step exists), pick the
 *    still-unused reconstructed step with the highest section-order
 *    overlap (on either side) and pair it, so a changed match is reported
 *    as MATCH_CHANGED on an existing step rather than as a spurious
 *    MIX_STEP_FORGOTTEN + EXTRA_MIX_STEP pair. A candidate with zero
 *    overlap is never chosen - "no relation at all" stays unpaired.
 *
 * Any original left unpaired after both passes is MIX_STEP_FORGOTTEN; any
 * reconstruction step never consumed by either pass is EXTRA_MIX_STEP -
 * each reconstructed step is consumed at most once, by construction. */
function pairMixSteps(originalSnaps: MixStepSnapshot[], reconSnaps: MixStepSnapshot[]): Array<number | null> {
  const usedRecon = new Array(reconSnaps.length).fill(false)
  const pairing: Array<number | null> = new Array<number | null>(originalSnaps.length).fill(null)

  for (let i = 0; i < originalSnaps.length; i++) {
    const originalSnap = originalSnaps[i]
    if (!originalSnap) continue
    const oAKey = orderSetKey(orderSet(originalSnap.aRefs))
    const oBKey = orderSetKey(orderSet(originalSnap.bRefs))
    const j = reconSnaps.findIndex((r, idx) => !usedRecon[idx] && orderSetKey(orderSet(r.aRefs)) === oAKey && orderSetKey(orderSet(r.bRefs)) === oBKey)
    if (j !== -1) {
      pairing[i] = j
      usedRecon[j] = true
    }
  }

  for (let i = 0; i < originalSnaps.length; i++) {
    if (pairing[i] !== null) continue
    const originalSnap = originalSnaps[i]
    if (!originalSnap) continue
    const oA = orderSet(originalSnap.aRefs)
    const oB = orderSet(originalSnap.bRefs)
    let bestIdx = -1
    let bestScore = 0
    for (let j = 0; j < reconSnaps.length; j++) {
      if (usedRecon[j]) continue
      const reconSnap = reconSnaps[j]
      if (!reconSnap) continue
      const score = orderOverlap(oA, orderSet(reconSnap.aRefs)) + orderOverlap(oB, orderSet(reconSnap.bRefs))
      if (score > bestScore) {
        bestScore = score
        bestIdx = j
      }
    }
    if (bestIdx !== -1) {
      pairing[i] = bestIdx
      usedRecon[bestIdx] = true
    }
  }

  return pairing
}

/** §20.8 (corrected this revision - BUG 1: phase-aware loop/base lookup;
 * BUG 2: multi-issue `issues[]` instead of a single collapsed status, and
 * one-to-one pairing instead of ambiguous A-side-only identity; BUG 3
 * fix, this revision - CANONICALIZATION: compares CONCEPTUAL Mix Steps,
 * not raw MatchLinks 1:1) - one entry per conceptual ORIGINAL Mix Step
 * (§ canonicalizeMixSteps - a single mental decision, which may span
 * several occurrence-level MatchLinks once a loop needs its own
 * occurrence), combining every independently-detected difference for
 * exactly the sections that decision involved. Sections never referenced
 * by ANY match are NOT covered here - see unmatchedSectionsForMixSteps
 * for those, reported separately in Reveal as "UNMATCHED SECTIONS", never
 * forced into a fake Mix Step. */
export function compareMixSteps(original: FullMixPlan, reconstruction: FullMixPlan, phase: Phase): MixStepComparison[] {
  const originalSnaps = canonicalizeMixSteps(original.matches, original.sections, phase)
  const reconSnaps = canonicalizeMixSteps(reconstruction.matches, reconstruction.sections, phase)
  const pairing = pairMixSteps(originalSnaps, reconSnaps)
  const usedRecon = new Set(pairing.filter((j): j is number => j != null))

  const results: MixStepComparison[] = []
  for (let i = 0; i < originalSnaps.length; i++) {
    const oSnap = originalSnaps[i]
    if (!oSnap) continue
    const j = pairing[i]
    if (j == null) {
      results.push({ phase, presence: 'MIX_STEP_FORGOTTEN', issues: [], original: oSnap, memory: null })
      continue
    }
    const rSnap = reconSnaps[j]
    if (!rSnap) continue
    const issues: MixStepIssue[] = []
    if (orderSetKey(orderSet(oSnap.aRefs)) !== orderSetKey(orderSet(rSnap.aRefs)) || orderSetKey(orderSet(oSnap.bRefs)) !== orderSetKey(orderSet(rSnap.bRefs))) {
      issues.push('MATCH_CHANGED')
    }
    if (oSnap.loop && !rSnap.loop) {
      issues.push('LOOP_FORGOTTEN')
    } else if (!loopSnapshotsEqual(oSnap.loop, rSnap.loop)) {
      issues.push('LOOP_DIFFERENT')
    }
    if (mixStepBaseDiffers(oSnap, phase, original, reconstruction)) {
      issues.push('BASE_DIFFERENT')
    }
    results.push({ phase, presence: 'PAIRED', issues, original: oSnap, memory: rSnap })
  }
  for (let j = 0; j < reconSnaps.length; j++) {
    if (!usedRecon.has(j)) {
      results.push({ phase, presence: 'EXTRA_MIX_STEP', issues: [], original: null, memory: reconSnaps[j] ?? null })
    }
  }

  return results
}

// Rounds to 1/1000 Q: fine enough for beat-sized loop lengths (1 beat =
// 1/32 Q = 0.03125 Q), unchanged for every 0.5Q-grid value.
function roundQ(n: number): number {
  return Math.round(n * 1000) / 1000
}
