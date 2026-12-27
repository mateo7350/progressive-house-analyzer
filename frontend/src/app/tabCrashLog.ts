// A tab that dies leaves no trace of its own (point 8). While the app is open it keeps, in this tab's storage, where it
// is; leaving normally takes that away. Finding it after a reload means the page died without leaving: it is reported to
// PHA's server, which keeps it in data/tab_crashes.jsonl. Only the tab: if the whole browser dies, nothing is left here.
const KEY = 'pha:tab-alive'
const BEAT_MS = 5000

export interface TabRecord { since: string; lastSeen: string; section: string; track: string | null; playing: boolean; heapMB: number | null }

/** What the previous page of this tab left behind, when it is the trace of a death: only after a reload (a new or
 * duplicated tab may carry a copy of the record of a page that is alive). */
export function diedBefore(stored: string | null, navigation: string): TabRecord | null {
  if (!stored || navigation !== 'reload') return null
  try {
    return JSON.parse(stored) as TabRecord
  } catch {
    return null
  }
}

let section = ''
let beat = (): void => undefined
/** The screen changed: written at once, not at the next beat. */
export function noteSection(name: string): void {
  section = name
  beat()
}

export function startTabCrashLog(openTrack: () => string | null): void {
  try {
    const since = new Date().toISOString()
    beat = (): void => {
      const heap = (performance as { memory?: { usedJSHeapSize: number } }).memory?.usedJSHeapSize
      const record: TabRecord = { since, lastSeen: new Date().toISOString(), section, track: openTrack(),
        playing: [...document.querySelectorAll('audio')].some((a) => !a.paused), heapMB: heap ? Math.round(heap / 1e6) : null }
      try { sessionStorage.setItem(KEY, JSON.stringify(record)) } catch { /* storage full: no record */ }
    }
    const [entry] = performance.getEntriesByType('navigation')
    const died = diedBefore(sessionStorage.getItem(KEY), (entry as PerformanceNavigationTiming | undefined)?.type ?? '')
    if (died) void fetch('/api/tab-crash', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(died) }).catch(() => undefined)
    beat()
    window.setInterval(() => beat(), BEAT_MS)
    window.addEventListener('pagehide', () => sessionStorage.removeItem(KEY))
    window.addEventListener('pageshow', () => beat())
  } catch {
    // storage switched off or full: the app just keeps no record
  }
}
