// Pure question-generation / click-scoring logic for GAME 2: PIVOT MATCH.
// No React, no DOM, no canvas - same separation principle as
// quadratureCountEngine.ts.
//
// PIVOT SELECTION RULE (v1, confirmed):
//   Down/Chorus are PROXIES for "break"/"main" - the "high" mood bank (the
//   only one our 2 trainer tracks use) has no PSSI kind literally meaning
//   break/main. This is the same kind of documented approximation as
//   REKORDBOX_VISUAL_APPROXIMATION for 3-band rendering, NOT a confirmed
//   Pioneer semantic. Do not read "Down"/"Chorus" here as ground truth.
//
//   Pivot A candidate = the quadrature immediately AFTER a PSSI "Down"
//   boundary that leaves >= MIN_POOL_QUADRATURES quadratures until the end
//   of the track.
//   Pivot B candidate = the quadrature immediately BEFORE a PSSI "Chorus"
//   boundary that has >= MIN_POOL_QUADRATURES quadratures since the start
//   of the track.
//   A track with no qualifying Down/Chorus is excluded, never forced.

import type { QuadratureGrid, PssiBoundary } from '../../shared/types'
import type { BeatGrid, ClickBucket, PivotCandidate, PivotMatchQuestion, PivotMatchResult, TrackTrainerData } from '../../shared/pivotMatchTypes'

export const DEFAULT_TIMER_SECONDS = 10.0
export const TIMER_OPTIONS_SECONDS = [5, 10, 15, 20] as const
const MIN_POOL_QUADRATURES = 4

const PSSI_KIND_DOWN = 3
const PSSI_KIND_CHORUS = 5

const POINTS: Record<ClickBucket, number> = { exact: 3, oneBeat: 2, oneBar: 1, wrong: 0 }

// Beat-error thresholds (confirmed). errorBeats is compared by absolute value.
// These drive the EXACT/±1 BEAT/±1 BAR/WRONG feedback buckets only - they
// are NOT the pass/fail line for the game loop (see VALID_WINDOW below).
const THRESHOLD_EXACT_BEATS = 0.25
const THRESHOLD_ONE_BEAT_BEATS = 1.0
const THRESHOLD_ONE_BAR_BEATS = 4.0

// ANSWER TOLERANCE WINDOW (confirmed, configurable): whether a click
// continues the run or ends it is decided by comparing |errorBeats| to a
// configurable window, independent from the feedback buckets above. The UI
// picks one of VALID_WINDOW_OPTIONS_BEATS (or any other value) and passes
// it into isWithinValidWindow() at click time - changing the selected
// window never requires touching this file.
export const DEFAULT_VALID_WINDOW_BEATS = 4
export const VALID_WINDOW_OPTIONS_BEATS = [0, 4, 8] as const

export function isWithinValidWindow(errorBeats: number, validWindowBeats: number): boolean {
  return Math.abs(errorBeats) <= validWindowBeats
}

function findQuadratureByIndex(grid: QuadratureGrid, index: number) {
  return grid.quadratures.find((q) => q.index === index)
}

// PIVOTS ALWAYS AT A QUADRATURE START (confirmed): a pivot's `timeSeconds`
// must equal its own quadratureIndex's `startSeconds` in the real grid,
// never a raw PSSI timestamp, a mid-quadrature point, or an intermediate
// beat. selectPivotACandidates/selectPivotBCandidates already only ever
// build pivots this way (by construction), but every question is still
// re-validated against the grid before being offered - see
// isPivotOnQuadratureStart() below and its use in buildValidQuestions().
const PIVOT_TIME_EPSILON_SECONDS = 1e-6

function isPivotOnQuadratureStart(pivot: PivotCandidate, grid: QuadratureGrid): boolean {
  const entry = findQuadratureByIndex(grid, pivot.quadratureIndex)
  if (!entry) return false
  return Math.abs(entry.startSeconds - pivot.timeSeconds) <= PIVOT_TIME_EPSILON_SECONDS
}

/** Down-derived Pivot A candidates: real PSSI boundaries only, never a
 * random quadrature. */
function selectPivotACandidates(grid: QuadratureGrid, pssi: PssiBoundary[], minPool = MIN_POOL_QUADRATURES): PivotCandidate[] {
  const candidates: PivotCandidate[] = []
  for (const b of pssi) {
    if (b.kind !== PSSI_KIND_DOWN) continue
    if (grid.n - b.quadratureIndex < minPool) continue
    const nextIndex = b.quadratureIndex + 1
    const entry = findQuadratureByIndex(grid, nextIndex)
    if (!entry) continue
    candidates.push({
      quadratureIndex: nextIndex,
      timeSeconds: entry.startSeconds,
      sourceKind: 'down',
      sourceLabel: b.label,
      sourceQuadratureIndex: b.quadratureIndex,
    })
  }
  return candidates
}

/** Chorus-derived Pivot B candidates: real PSSI boundaries only. */
function selectPivotBCandidates(grid: QuadratureGrid, pssi: PssiBoundary[], minPool = MIN_POOL_QUADRATURES): PivotCandidate[] {
  const candidates: PivotCandidate[] = []
  for (const b of pssi) {
    if (b.kind !== PSSI_KIND_CHORUS) continue
    if (b.quadratureIndex - 1 < minPool) continue
    const prevIndex = b.quadratureIndex - 1
    const entry = findQuadratureByIndex(grid, prevIndex)
    if (!entry) continue
    candidates.push({
      quadratureIndex: prevIndex,
      timeSeconds: entry.startSeconds,
      sourceKind: 'chorus',
      sourceLabel: b.label,
      sourceQuadratureIndex: b.quadratureIndex,
    })
  }
  return candidates
}

/** AUTOSYNC MATH: ideal launch is computed purely from quadrature-index
 * offsets (structural units), never by subtracting raw seconds between two
 * tracks that may have different native BPM. Returns null if the resulting
 * launch point falls outside Track A's own grid (invalid pairing - must be
 * excluded, not forced). */
function computeIdealLaunch(pivotA: PivotCandidate, pivotB: PivotCandidate, gridA: QuadratureGrid): { quadratureIndex: number; timeSeconds: number } | null {
  const posPivotA = pivotA.quadratureIndex - 1
  const posPivotB = pivotB.quadratureIndex - 1 // distance of Pivot B from Track B's own start, in quadratures
  const idealLaunchPosition = posPivotA - posPivotB
  const idealLaunchIndex = idealLaunchPosition + 1
  if (idealLaunchIndex < 1 || idealLaunchIndex > gridA.n) return null
  const entry = findQuadratureByIndex(gridA, idealLaunchIndex)
  if (!entry) return null
  return { quadratureIndex: idealLaunchIndex, timeSeconds: entry.startSeconds }
}

/** All valid PivotMatchQuestions across every ordered (trackA != trackB)
 * pair in `tracks`, for every combination of qualifying Pivot A / Pivot B
 * candidates whose ideal launch stays within Track A's grid. */
export function buildValidQuestions(tracks: TrackTrainerData[]): PivotMatchQuestion[] {
  const questions: PivotMatchQuestion[] = []
  for (const trackA of tracks) {
    const pivotACandidates = selectPivotACandidates(trackA.grid, trackA.pssi)
    if (pivotACandidates.length === 0) continue
    for (const trackB of tracks) {
      if (trackB.trackId === trackA.trackId) continue
      const pivotBCandidates = selectPivotBCandidates(trackB.grid, trackB.pssi)
      for (const pivotA of pivotACandidates) {
        if (!isPivotOnQuadratureStart(pivotA, trackA.grid)) continue
        for (const pivotB of pivotBCandidates) {
          if (!isPivotOnQuadratureStart(pivotB, trackB.grid)) continue
          const idealLaunch = computeIdealLaunch(pivotA, pivotB, trackA.grid)
          if (!idealLaunch) continue
          questions.push({ trackAId: trackA.trackId, trackBId: trackB.trackId, pivotA, pivotB, idealLaunch })
        }
      }
    }
  }
  return questions
}

function questionKey(q: PivotMatchQuestion): string {
  return `${q.trackAId}:${q.trackBId}:${q.pivotA.quadratureIndex}:${q.pivotB.quadratureIndex}`
}

/** Picks a random valid question, avoiding an exact repeat of the previous
 * one. Returns null if no valid question exists at all (no track pair
 * produced a qualifying Pivot A / Pivot B combination). */
function generateQuestion(questions: PivotMatchQuestion[], previous: PivotMatchQuestion | null): PivotMatchQuestion | null {
  if (questions.length === 0) return null
  let candidates = questions
  if (previous) {
    const prevKey = questionKey(previous)
    const filtered = questions.filter((q) => questionKey(q) !== prevKey)
    if (filtered.length > 0) candidates = filtered
  }
  return candidates[Math.floor(Math.random() * candidates.length)] ?? null
}

export interface DrawnQuestion<W> {
  question: PivotMatchQuestion
  /** the waveforms of Track A and Track B */
  waveforms: [W, W]
  /** what is left to draw from: a track that turned out to have no waveform is out, and its questions with it */
  questions: PivotMatchQuestion[]
}

/** generateQuestion() for a pool built without the waveforms: only the two tracks of the drawn question are asked for
 * theirs. One without a waveform leaves the pool and another question is drawn, so what can come up is what could when
 * every waveform was downloaded first. Returns null when no question is left. */
export async function drawPlayableQuestion<W>(questions: PivotMatchQuestion[], previous: PivotMatchQuestion | null,
  waveformOf: (trackId: string) => Promise<W | null>): Promise<DrawnQuestion<W> | null> {
  let pool = questions
  for (;;) {
    const question = generateQuestion(pool, previous)
    if (!question) return null
    const [a, b] = await Promise.all([waveformOf(question.trackAId), waveformOf(question.trackBId)])
    if (a && b) return { question, waveforms: [a, b], questions: pool }
    const gone = new Set([...(a ? [] : [question.trackAId]), ...(b ? [] : [question.trackBId])])
    pool = pool.filter((q) => !gone.has(q.trackAId) && !gone.has(q.trackBId))
  }
}

/** Finds the nearest real beat timestamp in `beatGrid` to `timeSeconds`.
 * This is what makes the click's precision beat-accurate rather than
 * limited by the overview canvas's pixel resolution - the raw click is
 * only visual intent, the snapped beat is the assumed PLAY action. */
export function snapToNearestBeat(beatGrid: BeatGrid, timeSeconds: number): number {
  const times = beatGrid.beatTimesSeconds
  if (times.length === 0) return timeSeconds
  // Binary search for the insertion point, then compare the two neighbors.
  let lo = 0
  let hi = times.length - 1
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if ((times[mid] ?? 0) < timeSeconds) lo = mid + 1
    else hi = mid
  }
  const candidates: number[] = []
  const atLo = times[lo]
  if (atLo !== undefined) candidates.push(atLo)
  const before = times[lo - 1]
  if (lo > 0 && before !== undefined) candidates.push(before)
  let best = candidates[0] ?? timeSeconds
  let bestDist = Math.abs(best - timeSeconds)
  for (const c of candidates) {
    const d = Math.abs(c - timeSeconds)
    if (d < bestDist) {
      best = c
      bestDist = d
    }
  }
  return best
}

function classifyByBeats(errorBeats: number): ClickBucket {
  const abs = Math.abs(errorBeats)
  if (abs <= THRESHOLD_EXACT_BEATS) return 'exact'
  if (abs <= THRESHOLD_ONE_BEAT_BEATS) return 'oneBeat'
  if (abs <= THRESHOLD_ONE_BAR_BEATS) return 'oneBar'
  return 'wrong'
}

/** CLICK ANSWER MATH: raw click -> nearest real beat (snap) -> beat-domain
 * error against the ideal launch point, using Track A's own average beat
 * duration (60/bpmA) as the single-track conversion unit - no cross-track
 * seconds are ever compared here, only the already-computed ideal launch
 * (itself derived purely from quadrature-index offsets in computeIdealLaunch). */
export function classifyClick(rawClickTimeSeconds: number, idealLaunchTimeSeconds: number, beatGridA: BeatGrid, bpmA: number): PivotMatchResult {
  const snappedBeatTimeSeconds = snapToNearestBeat(beatGridA, rawClickTimeSeconds)
  const beatDurationSeconds = 60 / bpmA
  const errorBeats = (snappedBeatTimeSeconds - idealLaunchTimeSeconds) / beatDurationSeconds
  const bucket = classifyByBeats(errorBeats)
  return { rawClickTimeSeconds, snappedBeatTimeSeconds, errorBeats, bucket, points: POINTS[bucket] }
}
