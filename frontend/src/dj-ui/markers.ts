// Shared marker type for drawing fixed points (not a live playhead) on the
// CDJ screen components - used by the Mix Trainer's question screens
// (e.g. Quadrature Count's A/B points) without inventing a second,
// duplicate waveform renderer.
export interface Marker {
  timeSeconds: number
  label: string // short, e.g. "A" / "B" (currently unused by drawMarker - no text/badge is rendered)
  color: string
  sublabel?: string // optional, e.g. EASY mode's structural phrase label
  /** Line style. 'dashed' (default, used if omitted) matches every
   * pre-existing marker (Game 1's A/B, Pivot Match's pivots). 'solid' is
   * used by Pivot Match's user-selection/correct-answer markers. */
  style?: 'dashed' | 'solid'
  /** Shadow blur radius in px. Defaults to 5 (matches every pre-existing
   * marker) if omitted. */
  glow?: number
  /** A Rekordbox mark: drawn by MarkStrip above the waveform ('section' = square with `letter`, 'cue' = triangle),
   * never as a line across it. Without it the marker is a plain line (playhead, pivots, the grid...). */
  shape?: 'cue' | 'section'
  letter?: string
  selected?: boolean
}
