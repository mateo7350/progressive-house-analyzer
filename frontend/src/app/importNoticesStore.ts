// Global, transient feed of Discover import results (success/error) - so a fixed bar at the top of the screen
// (ImportNoticesBar.tsx, mounted once in AppShell.tsx, which never unmounts) can show them regardless of which
// section is open, same pattern as analysisRunsStore.ts/AnalysisRunsBar.tsx for ANALYZE runs. Never persisted to
// localStorage on purpose - these are one-shot UI feedback for an import that already finished (success or
// failure), not state to resume after a page refresh.
export interface ImportNotice {
  id: string
  kind: 'success' | 'error'
  artist: string
  title: string
  /** Only for 'error' - the real message the server (or the fetch itself) returned. */
  message?: string
  createdAt: number
}

// "un tiempo largo" (2026-10-07): a success notice clears itself after this long if never dismissed by hand. An
// error notice has no timeout at all - it only ever clears when the user closes it (req. 2: "no desaparece solo").
const SUCCESS_TTL_MS = 20_000

let notices: ImportNotice[] = []
const listeners = new Set<() => void>()

function notify() {
  for (const l of listeners) l()
}

export function subscribe(fn: () => void): () => void {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

export function getNotices(): ImportNotice[] {
  return notices
}

export function dismissNotice(id: string) {
  notices = notices.filter((n) => n.id !== id)
  notify()
}

function addNotice(n: Omit<ImportNotice, 'id' | 'createdAt'>): string {
  const id = `${Date.now()}-${Math.random().toString(36).slice(2)}`
  notices = [...notices, { ...n, id, createdAt: Date.now() }]
  notify()
  if (n.kind === 'success') {
    setTimeout(() => dismissNotice(id), SUCCESS_TTL_MS)
  }
  return id
}

export function addImportSuccessNotice(artist: string, title: string): string {
  return addNotice({ kind: 'success', artist, title })
}

export function addImportErrorNotice(artist: string, title: string, message: string): string {
  return addNotice({ kind: 'error', artist, title, message })
}
