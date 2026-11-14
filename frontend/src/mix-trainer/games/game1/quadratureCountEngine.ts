// Pure question-generation / scoring logic for GAME 1: QUADRATURE COUNT.
// No React, no DOM - kept separate from QuadratureCountGame.tsx on purpose
// so the rules are easy to verify independent of the UI.

import type { Difficulty, Endpoint, PssiBoundaries, Question, QuadratureGrid } from '../../shared/types'

export const TIMER_SECONDS = 10.0

const MAX_DISTANCE: Record<Difficulty, number | null> = {
  easy: 6,
  medium: null,
  hard: 8,
  extreme: null,
}

function pairKey(a: Endpoint, b: Endpoint): string {
  const [lo, hi] = a.quadratureIndex <= b.quadratureIndex ? [a, b] : [b, a]
  return `${lo.quadratureIndex}:${hi.quadratureIndex}`
}

/** All valid (a,b) endpoint pairs for a difficulty, respecting: a != b,
 * max distance (if any), and endpoints only at real complete quadrature
 * starts. EASY/MEDIUM restrict the endpoint pool to PSSI boundaries already
 * snapped+filtered to <=2 beats by the export script; HARD/EXTREME use any
 * quadrature start in the grid. */
export function buildValidPairs(difficulty: Difficulty, grid: QuadratureGrid, pssi: PssiBoundaries | null): Array<[Endpoint, Endpoint]> {
  const usesPssi = difficulty === 'easy' || difficulty === 'medium'
  const endpoints: Endpoint[] = usesPssi
    ? (pssi?.boundaries ?? []).map((b) => ({ quadratureIndex: b.quadratureIndex, timeSeconds: b.timeSeconds, label: difficulty === 'easy' ? b.label : undefined }))
    : grid.quadratures.map((q) => ({ quadratureIndex: q.index, timeSeconds: q.startSeconds }))

  const maxDist = MAX_DISTANCE[difficulty]
  const pairs: Array<[Endpoint, Endpoint]> = []
  for (let i = 0; i < endpoints.length; i += 1) {
    for (let j = i + 1; j < endpoints.length; j += 1) {
      const a = endpoints[i]
      const b = endpoints[j]
      if (!a || !b) continue
      if (a.quadratureIndex === b.quadratureIndex) continue
      const distance = Math.abs(b.quadratureIndex - a.quadratureIndex)
      if (maxDist != null && distance > maxDist) continue
      pairs.push([a, b])
    }
  }
  return pairs
}

/** Picks a random valid pair, avoiding an exact repeat of the previous
 * question (same two endpoints, either order). Randomizes which endpoint
 * is shown as A vs B. Returns null if no valid pair exists (e.g. a track
 * with too few PSSI boundaries for the requested constraint). */
export function generateQuestion(
  trackId: string,
  difficulty: Difficulty,
  grid: QuadratureGrid,
  pssi: PssiBoundaries | null,
  previous: Question | null,
): Question | null {
  const pairs = buildValidPairs(difficulty, grid, pssi)
  if (pairs.length === 0) return null

  let candidates = pairs
  if (previous) {
    const prevKey = pairKey(previous.a, previous.b)
    const filtered = pairs.filter(([a, b]) => pairKey(a, b) !== prevKey)
    if (filtered.length > 0) candidates = filtered
  }

  const picked = candidates[Math.floor(Math.random() * candidates.length)]
  if (!picked) return null
  const [x, y] = picked
  const [a, b] = Math.random() < 0.5 ? [x, y] : [y, x]
  return {
    trackId,
    difficulty,
    a,
    b,
    correctAnswer: Math.abs(b.quadratureIndex - a.quadratureIndex),
  }
}

export function checkAnswer(question: Question, rawInput: string): boolean {
  const trimmed = rawInput.trim()
  if (!/^\d+$/.test(trimmed)) return false
  return Number.parseInt(trimmed, 10) === question.correctAnswer
}
