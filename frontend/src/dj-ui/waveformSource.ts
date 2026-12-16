// Waveform data source abstraction for the CDJ screen POC.
//
// The renderer (CDJWaveform.tsx / CDJOverview.tsx) only ever calls
// `source.sample(band, direction, t)` and linearly walks pixel-by-pixel
// across the canvas. It never generates, smooths, or invents values itself.
//

type Band = 'low' | 'mid' | 'high'
type Direction = 'up' | 'down'

export interface WaveformSource {
  durationSeconds: number
  resolutionPerSecond: number
  /** Value in [0,1] for one band/direction at time t (seconds). Out-of-range t returns 0. */
  sample(band: Band, direction: Direction, t: number): number
}

export function skinColors(mode: 'blue' | 'rgb' | 'threeBand') {
  if (mode === 'blue') return { low: '#1a4fb8', mid: '#3f8ef0', high: '#bfe0ff' }
  if (mode === 'rgb') return { low: '#e0392f', mid: '#33c46a', high: '#4f8bff' }
  return { low: '#2f6fe0', mid: '#dd8b34', high: '#f7f1e2' }
}
