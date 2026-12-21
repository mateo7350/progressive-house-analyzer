// Per-game "lives" (allowed mistakes before game over) preference for the
// color-practice games, persisted to localStorage. `null` means "Ilimitado"
// (never game over - a wrong answer only resets the streak, as before).
import { T } from '../../texts'
export const LIVES_OPTIONS: (number | null)[] = [1, 3, 5, null]

const DEFAULT_LIVES = 3

export function livesLabel(lives: number | null): string {
  return lives === null ? T.mixTrainer.livesPreference.ilimitado : String(lives)
}

export function getLivesPreference(storageKey: string): number | null {
  try {
    const raw = localStorage.getItem(storageKey)
    if (raw === null) return DEFAULT_LIVES
    if (raw === 'unlimited') return null
    const value = Number.parseInt(raw, 10)
    return Number.isFinite(value) && value > 0 ? value : DEFAULT_LIVES
  } catch {
    return DEFAULT_LIVES
  }
}

export function setLivesPreference(storageKey: string, lives: number | null): void {
  try {
    localStorage.setItem(storageKey, lives === null ? 'unlimited' : String(lives))
  } catch {
    // ignore - best effort only
  }
}
