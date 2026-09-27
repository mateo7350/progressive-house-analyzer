// Global, persistent registry of in-flight/just-finished real ANALYZE runs (runPhaAnalysis, phaAnalysis.ts) - so a
// bottom status bar (AnalysisRunsBar.tsx, mounted once in AppShell.tsx, which never unmounts) can show progress
// regardless of which tab/section is open, and survive a full page refresh. The Python pipeline itself is a
// server-side subprocess (spawned by analysisProxyPlugin.ts) that keeps running independently of the browser tab -
// refreshing or navigating away never stops it, it just stops the UI from watching it. This module is the fix for
// that second part: `runId`s of still-running analyses are persisted to localStorage, and AppShell.tsx resumes
// polling each one on mount (resumeInFlightRuns) instead of losing track of it.
export interface AnalysisRunEntry {
  runId: string
  audioPath: string
  label: string
  stage: string | null
  status: 'running' | 'done' | 'error'
  error?: string
  startedAt: number
}

const STORAGE_KEY = 'pha.analysisRuns.v1'
// How long a finished (done/error) entry stays in the bar before it's dropped, so a completed run is still visible
// for a moment instead of just vanishing the instant it finishes.
const FINISHED_TTL_MS = 8000

function loadPersisted(): AnalysisRunEntry[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw) as AnalysisRunEntry[]
    // Only 'running' entries are ever persisted (see persist() below), but guard anyway in case of a stale shape.
    return Array.isArray(parsed) ? parsed.filter((r) => r && r.status === 'running') : []
  } catch {
    return []
  }
}

let runs: AnalysisRunEntry[] = loadPersisted()
const listeners = new Set<() => void>()

function notify() {
  for (const l of listeners) l()
}

// Only 'running' entries are worth restoring after a refresh - a finished one's own TTL timeout wouldn't survive
// the reload anyway, and re-showing a stale "done"/"error" toast from a previous session would be confusing.
function persist() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(runs.filter((r) => r.status === 'running')))
  } catch {
    // best-effort only - a private window or full storage must never break analysis itself
  }
}

export function subscribe(fn: () => void): () => void {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

export function getRuns(): AnalysisRunEntry[] {
  return runs
}

/** Runs still marked 'running' right now - on app start this is whatever was persisted from before a page
 * refresh (the initial `runs` value below comes from the same loadPersisted()), so AppShell.tsx can resume
 * polling each of these via phaAnalysis.ts's pollAnalysisRun instead of leaving them stuck showing "running"
 * forever with nothing actually watching them. */
export function getRunsToResume(): AnalysisRunEntry[] {
  return runs.filter((r) => r.status === 'running')
}

export function registerRun(runId: string, audioPath: string, label: string) {
  runs = [...runs, { runId, audioPath, label, stage: 'starting', status: 'running', startedAt: Date.now() }]
  persist()
  notify()
}

export function updateStage(runId: string, stage: string) {
  runs = runs.map((r) => (r.runId === runId ? { ...r, stage } : r))
  notify()
}

export function completeRun(runId: string, ok: boolean, error?: string) {
  runs = runs.map((r) => (r.runId === runId ? { ...r, status: ok ? 'done' : 'error', error } : r))
  persist()
  notify()
  setTimeout(() => {
    runs = runs.filter((r) => r.runId !== runId)
    notify()
  }, FINISHED_TTL_MS)
}

export function dismissRun(runId: string) {
  runs = runs.filter((r) => r.runId !== runId)
  persist()
  notify()
}
