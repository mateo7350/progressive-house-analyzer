// Discover imports that failed while another screen was open, for the bar at the top of the app (ImportNoticesBar.tsx,
// mounted once in AppShell.tsx). A successful import needs none: its row in Discover says «Importado».
export interface ImportNotice {
  id: string
  artist: string
  title: string
  /** the real message the server (or the fetch itself) returned */
  message: string
  createdAt: number
}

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

/** An import that failed while the user was somewhere else: it stays until closed by hand. */
export function addImportErrorNotice(artist: string, title: string, message: string): void {
  notices = [...notices, { id: `${Date.now()}-${Math.random().toString(36).slice(2)}`, artist, title, message, createdAt: Date.now() }]
  notify()
}
