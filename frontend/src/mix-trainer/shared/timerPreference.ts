// Per-game "seconds per question" timer preference for the color-practice
// games, persisted to localStorage. `null` means "Sin límite" (no timer,
// no auto-fail on timeout). Each game passes its own storage key so the
// preference never leaks between game5 and game6.
import { T } from '../../texts'
export const TIMER_OPTIONS: (number | null)[] = [5, 10, 15, null]

const DEFAULT_TIMER_SECONDS = 10

export function timerLabel(seconds: number | null): string {
  return seconds === null ? T.mixTrainer.timerPreference.sinLimite : T.mixTrainer.frame.s(String(seconds))
}

export function getTimerPreference(storageKey: string): number | null {
  try {
    const raw = localStorage.getItem(storageKey)
    if (raw === null) return DEFAULT_TIMER_SECONDS
    if (raw === 'none') return null
    const value = Number.parseInt(raw, 10)
    return Number.isFinite(value) ? value : DEFAULT_TIMER_SECONDS
  } catch {
    return DEFAULT_TIMER_SECONDS
  }
}

export function setTimerPreference(storageKey: string, seconds: number | null): void {
  try {
    localStorage.setItem(storageKey, seconds === null ? 'none' : String(seconds))
  } catch {
    // ignore - best effort only
  }
}
