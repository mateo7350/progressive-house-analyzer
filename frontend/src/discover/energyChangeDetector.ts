// Energy-change ("break/rise") detector for the Discover preview waveform (2026-10-15). Pure, client-side, no fs/
// network - takes the SAME per-track-normalized RMS envelope PreviewWaveform.tsx already draws and returns
// candidate points where the energy changes a lot and stays changed. This is NOT beat/bar/quadrature detection -
// it never claims musical structure, only "the energy level moved a lot around this time", same honesty rule as
// the rest of this preview (see PreviewWaveform.tsx's own header comment).
//
// Method (validated against 4 real cached tracks before implementing - see the design discussion this followed):
// smooth the envelope lightly (kills single-bucket noise), compare the mean of a short window BEFORE each point
// against a short window AFTER it, keep points whose before/after difference clears a threshold AND stays
// different a bit further out (throws away a single transient blip that snaps back immediately), then de-duplicate
// nearby candidates (keep only the strongest one within MIN_GAP_SECONDS of any other - tuned to 7s, the middle of
// the user's requested 6-8s range, to avoid a cluster of marks on a choppy/stutter-edit breakdown).

export const PEAKS_PER_SECOND = 5 // must match discoverWaveformCache.ts's PREVIEW_PEAKS_PER_SECOND - the envelope
// this operates on is always produced at that rate.

export interface EnergyChange {
  /** Bucket index into the envelope array this came from. */
  bucket: number
  timeSeconds: number
  kind: 'rise' | 'drop'
  /** after-mean minus before-mean, in the envelope's own normalized units (not a real unit, just how big the jump
   * was relative to this track's own typical level). */
  diff: number
}

export interface DetectEnergyChangesOptions {
  /** Half-window (seconds) each side of a candidate point used for the before/after mean comparison. */
  windowSeconds?: number
  /** Minimum |after-mean - before-mean| to count as a candidate at all. */
  threshold?: number
  /** Minimum seconds between two kept marks - the de-duplication/non-max-suppression distance. */
  minGapSeconds?: number
  /** How many seconds further out (past the comparison window) the after-side level must still differ from the
   * before-side level by at least `threshold * sustainFraction` - throws out single blips. */
  minSustainSeconds?: number
  sustainFraction?: number
  /** Light smoothing window (buckets) applied before comparison. */
  smoothWindow?: number
  /** Caps how many marks are returned (strongest |diff| first, then re-sorted by time) - a small card has no room
   * for a dozen ticks even on a track with many real changes. */
  maxMarks?: number
}

const DEFAULTS: Required<DetectEnergyChangesOptions> = {
  windowSeconds: 1.5,
  threshold: 0.35,
  minGapSeconds: 7,
  minSustainSeconds: 2,
  sustainFraction: 0.6,
  smoothWindow: 3,
  maxMarks: 5,
}

function movingAverage(values: number[], window: number): number[] {
  const half = Math.floor(window / 2)
  return values.map((_, i) => {
    let sum = 0
    let count = 0
    for (let j = i - half; j <= i + half; j++) {
      if (j >= 0 && j < values.length) {
        sum += values[j] ?? 0
        count++
      }
    }
    return count ? sum / count : 0
  })
}

function windowMean(values: number[], lo: number, hi: number): number {
  let sum = 0
  let count = 0
  for (let j = Math.max(0, lo); j < Math.min(values.length, hi); j++) {
    sum += values[j] ?? 0
    count++
  }
  return count ? sum / count : 0
}

/** Candidate points where this track's own energy envelope rises or drops a lot and stays that way - see the
 * header comment for the method. Returns at most `maxMarks` points, sorted by time. Empty input / too-short
 * envelope (shorter than the comparison windows) returns []. */
export function detectEnergyChanges(envelope: number[], options: DetectEnergyChangesOptions = {}): EnergyChange[] {
  const opts = { ...DEFAULTS, ...options }
  const n = envelope.length
  const W = Math.round(opts.windowSeconds * PEAKS_PER_SECOND)
  const sustainBuckets = Math.round(opts.minSustainSeconds * PEAKS_PER_SECOND)
  if (n < W * 2 + sustainBuckets + 1) return []
  const smoothed = movingAverage(envelope, opts.smoothWindow)

  const candidates: EnergyChange[] = []
  for (let i = W; i < n - W; i++) {
    const before = windowMean(smoothed, i - W, i)
    const after = windowMean(smoothed, i, i + W)
    const diff = after - before
    if (Math.abs(diff) < opts.threshold) continue
    const sustainedAfter = windowMean(smoothed, i + W, i + W + sustainBuckets)
    if (Math.abs(sustainedAfter - before) < opts.threshold * opts.sustainFraction) continue
    candidates.push({ bucket: i, timeSeconds: i / PEAKS_PER_SECOND, kind: diff > 0 ? 'rise' : 'drop', diff })
  }

  // Non-max suppression: strongest |diff| first, keep only points at least minGapSeconds from an already-kept one.
  candidates.sort((a, b) => Math.abs(b.diff) - Math.abs(a.diff))
  const minGapBuckets = Math.round(opts.minGapSeconds * PEAKS_PER_SECOND)
  const kept: EnergyChange[] = []
  for (const c of candidates) {
    if (kept.every((k) => Math.abs(k.bucket - c.bucket) >= minGapBuckets)) kept.push(c)
  }
  // `kept` is still strongest-first here - cap to maxMarks BEFORE re-sorting by time, so a track with more real
  // changes than fit on a small card keeps its biggest ones, not just whichever happen to come first in time.
  return kept.slice(0, opts.maxMarks).sort((a, b) => a.bucket - b.bucket)
}

export function formatMarkTime(timeSeconds: number): string {
  const s = Math.round(timeSeconds)
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}
