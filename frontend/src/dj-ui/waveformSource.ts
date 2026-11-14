// Waveform data source abstraction for the CDJ screen POC.
//
// The renderer (CDJWaveform.tsx / CDJOverview.tsx) only ever calls
// `source.sample(band, direction, t)` and linearly walks pixel-by-pixel
// across the canvas. It never generates, smooths, or invents values itself.
//
// This file's `createMockWaveformSource` is the ONLY place that fabricates
// data (synthetic band envelopes + optional visual jitter), ported from the
// Claude Design export's `generateBars` / `sampleAt` / `noise1`. When a real
// Analyzer-backed source is built later, it implements the same
// `WaveformSource` interface with real per-band arrays and no jitter — the
// renderer code does not change. This is the decoupling the port explicitly
// requires: jitter lives only in the mock source, never in the renderer.

export type Band = 'low' | 'mid' | 'high'
export type Direction = 'up' | 'down'

export interface WaveformSource {
  durationSeconds: number
  resolutionPerSecond: number
  /** Value in [0,1] for one band/direction at time t (seconds). Out-of-range t returns 0. */
  sample(band: Band, direction: Direction, t: number): number
}

function mulberry32(seed: number) {
  let a = seed
  return function () {
    a |= 0
    a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

// Deterministic pseudo-noise hash, ported as-is from the Claude Design export.
function noise1(x: number): number {
  const s = Math.sin(x * 12.9898) * 43758.5453123
  return s - Math.floor(s)
}

function sampleAt(arr: Float64Array, idx: number): number {
  const i0 = Math.floor(idx)
  const i1 = i0 + 1
  const f = idx - i0
  const a = arr[Math.max(0, Math.min(arr.length - 1, i0))] ?? 0
  const b = arr[Math.max(0, Math.min(arr.length - 1, i1))] ?? 0
  return a + (b - a) * f
}

const RESOLUTION_PER_SECOND = 20 // synthetic envelope samples per second (mock only)

function generateBandEnvelopes(seed: number, durationSeconds: number, bpm: number) {
  const rand = mulberry32(seed)
  const n = Math.max(1, Math.round(durationSeconds * RESOLUTION_PER_SECOND))
  const beatDur = 60 / bpm
  const sectionLevels = [0.28, 0.55, 0.8, 1.0, 0.35, 0.62, 0.92, 0.3]
  const sectionBeats = 16
  const low = new Float64Array(n)
  const mid = new Float64Array(n)
  const high = new Float64Array(n)
  for (let i = 0; i < n; i += 1) {
    const t = i / RESOLUTION_PER_SECOND
    const beatPos = t / beatDur
    const section = Math.floor(beatPos / sectionBeats) % sectionLevels.length
    const base = sectionLevels[section] ?? 0
    const beatPhase = beatPos % 1
    const kick = Math.max(0, 1 - beatPhase * 6)
    low[i] = Math.min(1, base * 0.55 + kick * 0.55 * base + rand() * 0.12)
    mid[i] = Math.min(1, Math.max(0, base * 0.5 + rand() * 0.28 + Math.sin(beatPos * Math.PI) * 0.08 * base))
    const hatChance = rand()
    high[i] = Math.min(1, Math.max(0, (hatChance > 0.6 ? base * 0.55 + (hatChance - 0.6) * 1.1 : 0) + rand() * 0.06))
  }
  return { low, mid, high }
}

const BAND_NOISE_FREQUENCY: Record<Band, number> = { low: 18, mid: 31, high: 67 }
const BAND_SCALE: Record<Band, number> = { low: 1, mid: 0.8, high: 0.55 }
const DIRECTION_NOISE_OFFSET: Record<Direction, number> = { up: 0, down: 5000 }

/**
 * Mock waveform source: synthetic band envelopes + a very subtle deterministic
 * jitter multiplier (ported from the export's `noise1`), used only to make
 * the mock visual read closer to the reference photos. `jitterAmount` is a
 * single knob (0 disables it entirely) kept separate from the interpolation
 * logic so a future real-data source can reuse `sample()`'s shape without
 * any of this fabrication.
 */
export function createMockWaveformSource(
  seed: number,
  durationSeconds: number,
  bpm: number,
  jitterAmount = 0.15,
): WaveformSource {
  const up = generateBandEnvelopes(seed, durationSeconds, bpm)
  const down = generateBandEnvelopes(seed + 5000, durationSeconds, bpm)
  const arrays: Record<Direction, Record<Band, Float64Array>> = { up, down }

  return {
    durationSeconds,
    resolutionPerSecond: RESOLUTION_PER_SECOND,
    sample(band, direction, t) {
      if (t < 0 || t > durationSeconds) return 0
      const idx = t * RESOLUTION_PER_SECOND
      const raw = sampleAt(arrays[direction][band], idx)
      if (jitterAmount <= 0) return raw * BAND_SCALE[band]
      const freq = BAND_NOISE_FREQUENCY[band]
      const offset = DIRECTION_NOISE_OFFSET[direction] + (band === 'low' ? 1 : band === 'mid' ? 7 : 3)
      const jitter = 1 - jitterAmount + jitterAmount * noise1(t * freq + offset)
      return raw * jitter * BAND_SCALE[band]
    },
  }
}

export function skinColors(mode: 'blue' | 'rgb' | 'threeBand') {
  if (mode === 'blue') return { low: '#1a4fb8', mid: '#3f8ef0', high: '#bfe0ff' }
  if (mode === 'rgb') return { low: '#e0392f', mid: '#33c46a', high: '#4f8bff' }
  return { low: '#2f6fe0', mid: '#dd8b34', high: '#f7f1e2' }
}
