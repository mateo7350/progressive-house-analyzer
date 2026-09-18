// Shared types for the Mix Trainer's Quadrature Count game (GAME 1).
// Kept separate from UI so question generation/scoring stay pure and
// testable independent of React.

export type Difficulty = 'easy' | 'medium' | 'hard' | 'extreme'

export const DIFFICULTIES: Difficulty[] = ['easy', 'medium', 'hard', 'extreme']

export interface QuadratureGridEntry {
  index: number
  startSeconds: number
  endSeconds: number
  /** Broadband dBFS for this quadrature, already materialized by the
   * (closed) low-end diagnostic timelines - a generic loudness measure,
   * NOT one of that research's low-end-specific fields. Optional so Game 1
   * (which never reads it) is unaffected; used by Game 3's ENERGY
   * CONTINUITY. Absent (undefined) if the export didn't have it. */
  broadbandDbfs?: number
}

export interface QuadratureGrid {
  trackId: string
  n: number
  quadratures: QuadratureGridEntry[]
}

export interface PssiBoundary {
  quadratureIndex: number
  timeSeconds: number
  kind: number
  label: string
}

export interface PssiBoundaries {
  trackId: string
  moodBank: string
  boundaries: PssiBoundary[]
}

export interface Endpoint {
  quadratureIndex: number
  timeSeconds: number
  label?: string // only present for PSSI-sourced endpoints (EASY)
}

export interface Question {
  trackId: string
  difficulty: Difficulty
  a: Endpoint
  b: Endpoint
  correctAnswer: number // abs(b.quadratureIndex - a.quadratureIndex)
}
