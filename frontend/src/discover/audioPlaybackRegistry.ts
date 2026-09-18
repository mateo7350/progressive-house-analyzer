// Single-playback coordination for Discover's in-app previews: claiming
// playback stops whichever preview was playing before, so at most one card
// ever plays at a time. Pure, no DOM - unit-testable with fake stop
// callbacks.
let currentStop: (() => void) | null = null

export function claimPlayback(stop: () => void): void {
  if (currentStop && currentStop !== stop) currentStop()
  currentStop = stop
}

export function releasePlayback(stop: () => void): void {
  if (currentStop === stop) currentStop = null
}

export function hasActivePlayback(): boolean {
  return currentStop !== null
}
