// localStorage cumulative high score for the Pivot Match game (GAME 2).
// No difficulty dimension (unlike Game 1) - a single running total per
// session, summed until WRONG/timeout. Same try/catch pattern as
// highScoreStorage.ts, kept as a separate file so Game 1 is untouched.

const KEY = 'mixtrainer.pivotMatch.highscore'

export function getHighScore(): number {
  try {
    const raw = localStorage.getItem(KEY)
    const value = raw ? Number.parseInt(raw, 10) : 0
    return Number.isFinite(value) ? value : 0
  } catch {
    return 0
  }
}

export function reportScore(score: number): number {
  const current = getHighScore()
  if (score <= current) return current
  try {
    localStorage.setItem(KEY, String(score))
  } catch {
    // ignore - best effort only
  }
  return score
}
