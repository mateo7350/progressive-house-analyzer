// Shared types for GAME 2: PIVOT MATCH. Kept separate from Game 1's
// types.ts on purpose - the two games share the underlying QuadratureGrid /
// PssiBoundaries data shapes (imported, not duplicated) but have unrelated
// question/answer shapes.

import type { PssiBoundary, QuadratureGrid } from './types'

export interface BeatGrid {
  trackId: string
  beatTimesSeconds: number[] // real PQTZ beat timestamps, ascending
}

/** A structural anchor point derived from a real PSSI boundary - never a
 * random quadrature. `sourceKind`/`sourceLabel` record which PSSI boundary
 * it was derived from, for display/debugging; they are proxies (Down ~=
 * "break", Chorus ~= "main"), not confirmed Pioneer semantics. */
export interface PivotCandidate {
  quadratureIndex: number // 1-indexed, matches QuadratureGrid
  timeSeconds: number
  sourceKind: 'down' | 'chorus'
  sourceLabel: string
  sourceQuadratureIndex: number // the PSSI boundary's own quadrature index (before the +1/-1 offset)
}

export interface PivotMatchQuestion {
  trackAId: string
  trackBId: string
  pivotA: PivotCandidate
  pivotB: PivotCandidate
  /** The launch point on Track A's own timeline/grid such that, with
   * autosync ON, Track B's pivot lands exactly on Track A's pivot. Computed
   * from quadrature-index offsets only (see pivotMatchEngine.ts), never
   * from raw cross-track seconds. */
  idealLaunch: { quadratureIndex: number; timeSeconds: number }
}

export type ClickBucket = 'exact' | 'oneBeat' | 'oneBar' | 'wrong'

export interface PivotMatchResult {
  rawClickTimeSeconds: number
  snappedBeatTimeSeconds: number
  errorBeats: number // signed
  bucket: ClickBucket
  points: number
}

export interface TrackTrainerData {
  trackId: string
  grid: QuadratureGrid
  pssi: PssiBoundary[]
  beatGrid: BeatGrid
  bpm: number
}
