// Pure math for a scrubbable audio player (seek bar drag/click <-> currentTime, mm:ss formatting). Used by
// ScrubbablePlayer.tsx wherever a fragment plays (currently the "Vocales" question clip); kept separate from the
// React component so the interaction itself is testable with plain node (devserver/__tests__/audioPlayerLogic.test.ts).
export const SEEK_BAR_MAX = 1000

function clamp(lo: number, hi: number, v: number): number {
  return Math.max(lo, Math.min(hi, v))
}

export function formatTime(seconds: number): string {
  const s = Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** A usable duration: > 0 and finite. A streamed/piped clip's container often reports 0, NaN or Infinity - all of
 * those must disable/zero the bar, not just "duration <= 0" (Infinity passes that check and breaks the math). */
export function isValidDuration(duration: number): boolean {
  return Number.isFinite(duration) && duration > 0
}

/** Where the seek-bar thumb sits (0..SEEK_BAR_MAX) for the given playback position. */
export function seekBarValue(current: number, duration: number): number {
  if (!isValidDuration(duration)) return 0
  return Math.round(clamp(0, 1, current / duration) * SEEK_BAR_MAX)
}

/** The audio.currentTime a drag/click to ``value`` (0..SEEK_BAR_MAX) should jump to. */
export function seekBarToTime(value: number, duration: number): number {
  if (!isValidDuration(duration)) return 0
  return clamp(0, duration, (clamp(0, SEEK_BAR_MAX, value) / SEEK_BAR_MAX) * duration)
}
