// Which track was open in Preparar, so that a reload or a crashed tab comes back to it (its step comes from what is
// already saved). Opening the app anew starts as always: sessionStorage only counts when the page was reloaded or
// restored. localStorage is the copy for a browser that died: a page that is left in the normal way takes it with it.
const KEY = 'pha:open-track'
let current: string | null = null

const attempt = <T>(read: () => T): T | null => {
  try {
    return read()
  } catch {
    return null // storage switched off or full: the app just does not remember
  }
}

/** The track open right now, or null. */
export const openTrackNow = (): string | null => current

export function rememberOpenTrack(key: string | null): void {
  current = key
  for (const store of [() => sessionStorage, () => localStorage]) {
    attempt(() => (key === null ? store().removeItem(KEY) : store().setItem(KEY, key)))
  }
}

function cameBack(): boolean {
  const [entry] = performance.getEntriesByType('navigation')
  return !!entry && (entry as PerformanceNavigationTiming).type !== 'navigate'
}

export function recallOpenTrack(): string | null {
  return (cameBack() ? attempt(() => sessionStorage.getItem(KEY)) : null) ?? attempt(() => localStorage.getItem(KEY))
}

window.addEventListener('pagehide', () => { attempt(() => localStorage.removeItem(KEY)) })
window.addEventListener('pageshow', () => { if (current !== null) rememberOpenTrack(current) })
