// Playback speed shared by every audio player of the app (Review, Preguntas, the quadrature popup, Discover):
// x1 -> x1.5 -> x2 -> x1, one click at a time. It lives here, outside any player component, so a player that is
// remounted (another question, another cue, another mode) keeps the speed the user chose instead of going back to x1.
// Session-only on purpose: reloading the page starts at x1 again. No React here (the hook is usePlaybackRate.ts), so it
// is tested with plain node (devserver/__tests__/editModeLogic.test.ts).
export const PLAYBACK_RATES = [1, 1.5, 2] as const
export type PlaybackRate = (typeof PLAYBACK_RATES)[number]

let current: PlaybackRate = 1
const listeners = new Set<() => void>()

/** The speed after ``rate`` in the cycle; anything unknown goes back to x1. */
export function nextPlaybackRate(rate: number): PlaybackRate {
  const i = PLAYBACK_RATES.indexOf(rate as PlaybackRate)
  return PLAYBACK_RATES[i === -1 ? 0 : (i + 1) % PLAYBACK_RATES.length] ?? 1
}

export function playbackRateLabel(rate: number): string {
  return `x${rate}`
}

export function getPlaybackRate(): PlaybackRate {
  return current
}

export function setPlaybackRate(rate: PlaybackRate): void {
  if (rate === current) return
  current = rate
  for (const l of listeners) l()
}

export function cyclePlaybackRate(): PlaybackRate {
  setPlaybackRate(nextPlaybackRate(current))
  return current
}

export function subscribePlaybackRate(listener: () => void): () => void {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}

/** Sets the speed on an <audio> element. ``defaultPlaybackRate`` too: the browser resets ``playbackRate`` to it every
 * time the element loads a source. */
export function applyPlaybackRate(audio: HTMLAudioElement | null, rate: number): void {
  if (!audio) return
  audio.defaultPlaybackRate = rate
  audio.playbackRate = rate
}
