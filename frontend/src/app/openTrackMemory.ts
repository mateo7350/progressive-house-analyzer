// Which track was open in Preparar, so that a reload or a crashed tab comes back to it (its step comes from what is
// already saved). sessionStorage lives through a reload and a restored tab. localStorage is the copy for a browser that
// died: a page that is left in the normal way takes it with it, so opening the app another day starts as always.
const KEY = 'pha:open-track'
let current: string | null = null

const attempt = <T>(read: () => T): T | null => {
  try {
    return read()
  } catch {
    return null // storage switched off or full: the app just does not remember
  }
}

export function rememberOpenTrack(key: string | null): void {
  current = key
  for (const store of [() => sessionStorage, () => localStorage]) {
    attempt(() => (key === null ? store().removeItem(KEY) : store().setItem(KEY, key)))
  }
}

export function recallOpenTrack(): string | null {
  return attempt(() => sessionStorage.getItem(KEY)) ?? attempt(() => localStorage.getItem(KEY))
}

window.addEventListener('pagehide', () => { attempt(() => localStorage.removeItem(KEY)) })
window.addEventListener('pageshow', () => { if (current !== null) rememberOpenTrack(current) })
