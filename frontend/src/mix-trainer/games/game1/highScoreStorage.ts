// localStorage high scores for the Quadrature Count game, one slot per
// difficulty. Wrapped in try/catch since localStorage can throw (private
// browsing, disabled storage) - a missing high score should never crash
// the game, just read back as 0.

import type { Difficulty } from '../../shared/types'

const KEY_PREFIX = 'mixtrainer.quadratureCount.highscore.'

export function getHighScore(difficulty: Difficulty): number {
  try {
    const raw = localStorage.getItem(KEY_PREFIX + difficulty)
    const value = raw ? Number.parseInt(raw, 10) : 0
    return Number.isFinite(value) ? value : 0
  } catch {
    return 0
  }
}

/** Updates the stored high score if `score` beats it. Returns the
 * resulting high score (unchanged if `score` didn't beat it). */
export function reportScore(difficulty: Difficulty, score: number): number {
  const current = getHighScore(difficulty)
  if (score <= current) return current
  try {
    localStorage.setItem(KEY_PREFIX + difficulty, String(score))
  } catch {
    // ignore - best effort only
  }
  return score
}
