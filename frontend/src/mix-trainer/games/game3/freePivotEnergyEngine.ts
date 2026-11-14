// Pure logic for GAME 3: FREE PIVOT / ENERGY CONTINUITY.
// No React, no DOM - same separation principle as quadratureCountEngine.ts
// and pivotMatchEngine.ts.
//
// PIVOT SNAP RESOLUTION (confirmed): 16 beats / 4 bars (half of the 32-beat
// quadrature used by Game 1/2). Every pivot position comes from
// halfQuadratureGridData.ts, itself exported from the SAME cached Anchor V2
// beat_times array the 32-beat quadrature grid is built from - never a
// linear interpolation of quadrature start/end.
//
// REUSE: `snapToNearestBeat` and `classifyClick` are imported directly from
// pivotMatchEngine.ts (GAME 2) and used as-is for the launch point - that
// math is granularity-independent (a time-domain beat-error measurement)
// and pivotMatchEngine.ts itself is not modified.
//
// NOT reused verbatim: pivotMatchEngine's `computeIdealLaunch` works in
// 32-beat QUADRATURE-INDEX units. Two different half-quadrature positions
// inside the SAME quadrature share the same quadratureIndex, so reusing
// that function's integer-quadrature subtraction would silently produce a
// wrong ideal launch whenever a pivot lands on a half-quadrature. This file
// has its own `computeIdealLaunchFromBeatIndex`, which applies the exact
// same principle (subtract the two pivots' structural offsets, look the
// result up on Track A's own grid) one level finer, in 16-beat units.

import type { HalfQuadratureGrid, HalfQuadraturePosition } from '../../../data/halfQuadratureGridData'

export type FreePivot = HalfQuadraturePosition

/** Finds the half-quadrature position nearest to `timeSeconds`, optionally
 * restricted to entries satisfying `filter` (used to enforce the Pivot A
 * edge case below by construction). Returns null if no candidate exists. */
export function findNearestHalfQuadraturePosition(grid: HalfQuadratureGrid, timeSeconds: number, filter?: (p: HalfQuadraturePosition) => boolean): FreePivot | null {
  const candidates = filter ? grid.positions.filter(filter) : grid.positions
  if (candidates.length === 0) return null
  let best = candidates[0]
  if (!best) return null
  let bestDist = Math.abs(best.timeSeconds - timeSeconds)
  for (const p of candidates) {
    const d = Math.abs(p.timeSeconds - timeSeconds)
    if (d < bestDist) {
      best = p
      bestDist = d
    }
  }
  return best
}

// EDGE CASE (confirmed): Pivot A needs a preceding 16-beat window to read
// "before" energy from, so the track's very first position (beatIndex 0)
// can never be a valid Pivot A. Enforced by only ever searching positions
// whose before16Dbfs is already known to exist.
export function isPivotACandidate(p: HalfQuadraturePosition): boolean {
  return p.beatIndex > 0
}

/** AUTOSYNC MATH at 16-beat resolution (confirmed): both pivots' beatIndex
 * are always exact multiples of 16 (positions only ever come from the
 * half-quadrature grid), so their difference is always itself a multiple
 * of 16 - meaning the ideal-launch beat position always lands exactly on
 * one of Track A's own half-quadrature positions too. No interpolation
 * needed; if it falls outside Track A's grid, the pairing is invalid. */
export function computeIdealLaunchFromBeatIndex(pivotA: FreePivot, pivotB: FreePivot, gridA: HalfQuadratureGrid): HalfQuadraturePosition | null {
  const idealBeatIndex = pivotA.beatIndex - pivotB.beatIndex
  if (idealBeatIndex < 0) return null
  return gridA.positions.find((p) => p.beatIndex === idealBeatIndex) ?? null
}

export type EnergyDirection = 'RISE' | 'DROP' | 'NEUTRAL' | 'UNAVAILABLE'

export interface EnergyContinuityResult {
  beforeDbfs: number | null
  afterDbfs: number | null
  deltaDb: number | null
  direction: EnergyDirection
}

// Not a quality threshold - just floating-point/measurement noise around a
// literal zero delta, so a delta indistinguishable from 0 reads as NEUTRAL
// instead of flipping between RISE/DROP. No SMOOTH/SMALL DROP/LARGE DROP
// categories exist yet (deliberately, per spec v1).
const NEUTRAL_EPSILON_DB = 0.05

/** ENERGY CONTINUITY at 16-beat resolution (confirmed formula): the 16
 * real beats immediately BEFORE Pivot A (Track A) vs. the 16 real beats
 * immediately AFTER Pivot B (Track B) - taken directly from the
 * half-quadrature grid's precomputed windows, never a full 32-beat
 * quadrature even when the pivot itself is a quadrature start. Never
 * invents a value - if either window's dBFS is missing, returns
 * UNAVAILABLE with null numbers; the caller can still show TIMING results
 * independently. */
export function computeEnergyContinuity(pivotA: FreePivot, pivotB: FreePivot): EnergyContinuityResult {
  const beforeDbfs = pivotA.before16Dbfs
  const afterDbfs = pivotB.after16Dbfs
  if (beforeDbfs == null || afterDbfs == null) {
    return { beforeDbfs, afterDbfs, deltaDb: null, direction: 'UNAVAILABLE' }
  }
  const deltaDb = afterDbfs - beforeDbfs
  const direction: EnergyDirection = Math.abs(deltaDb) <= NEUTRAL_EPSILON_DB ? 'NEUTRAL' : deltaDb > 0 ? 'RISE' : 'DROP'
  return { beforeDbfs, afterDbfs, deltaDb, direction }
}
