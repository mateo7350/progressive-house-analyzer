// localStorage high score (best streak) for the Color Meaning game. Wrapped
// in try/catch since localStorage can throw (private browsing, disabled
// storage) - a missing high score should never crash the game, just read
// back as 0. Same pattern as games/game1/highScoreStorage.ts.
const KEY = 'mixtrainer.colorMeaning.highscore'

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
