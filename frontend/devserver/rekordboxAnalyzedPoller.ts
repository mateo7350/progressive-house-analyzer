// Point 5 of this round's "enviar a Rekordbox" automation: periodically asks send_to_rekordbox_v1.py's own
// read-only --check-analyzed whether Rekordbox finished analyzing any track PHA sent it, SOLELY while at least one
// Registry entry is still 'sent_pending_analysis' - never on a fixed schedule regardless of whether there is
// anything to check (that would just open master.db for nothing once nothing is pending). Stops polling the
// moment nothing is pending; the next enqueue (a new Discover import, or the manual "Enviar a Rekordbox" button in
// Library) makes something pending again and polling resumes on the next tick.
//
// Deliberately NOT part of sendToRekordboxQueueStore.ts/Worker.ts: this never touches that queue's own data at
// all (a track sent manually from Library, outside the automatic queue, must be picked up here just the same) -
// it only ever reads data/track_registry.json (cheap, no subprocess) to decide whether to spawn the real
// --check-analyzed call, and that call is the only thing that ever writes (Registry-only, never master.db - see
// send_to_rekordbox_v1.py's own cmd_check_analyzed docstring).
import { execFile } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { REPO_ROOT } from './paths'

const DEFAULT_PYTHON_REKORDBOX_AUDIT = join(REPO_ROOT, '.venv-rekordbox-audit', 'Scripts', 'python.exe')
const DEFAULT_SEND_SCRIPT = join(REPO_ROOT, 'scripts', 'rekordbox_writers', 'send_to_rekordbox_v1.py')
const defaultRegistryPath = (): string => join(process.env.PHA_QUEUE_DIR ?? join(REPO_ROOT, 'data'), 'track_registry.json') // PHA_QUEUE_DIR: see analysisQueueWorker.ts
// Point 5's own "cada 30-60s" - the middle of that range, same reasoning as the send queue's own blocked-retry
// interval (frequent enough that "sin acción manual" feels immediate, never so frequent it's wasteful).
const DEFAULT_INTERVAL_MS = 45 * 1000

export interface RekordboxAnalyzedPollerOptions {
  registryPath?: string
  pythonPath?: string
  sendScript?: string
  dbPath?: string
  intervalMs?: number
  timeoutMs?: number
}

export interface RekordboxAnalyzedPollerStatus {
  lastCheckedAt: string | null
  lastRekordboxOpen: boolean
  /** Cumulative since this poller started (a server restart resets it to 0) - a monotonically increasing counter,
   * never a list, so the frontend only needs to remember the last value it saw (same "seenDoneIds"-style pattern
   * AppShell already uses for the analyze queue) to know whether to re-fetch "sin analizar todavía". */
  advancedCount: number
  pendingCount: number
}

function readJsonSafe(path: string): Record<string, unknown> | null {
  try {
    if (!existsSync(path)) return null
    return JSON.parse(readFileSync(path, 'utf-8')) as Record<string, unknown> | null
  } catch {
    return null
  }
}

export class RekordboxAnalyzedPoller {
  private readonly registryPath: string
  private readonly pythonPath: string
  private readonly sendScript: string
  private readonly dbPath: string | null
  private readonly intervalMs: number
  private readonly timeoutMs: number
  private timer: ReturnType<typeof setInterval> | null = null
  private ticking = false
  private status_: RekordboxAnalyzedPollerStatus = { lastCheckedAt: null, lastRekordboxOpen: false, advancedCount: 0, pendingCount: 0 }

  constructor(options: RekordboxAnalyzedPollerOptions = {}) {
    this.registryPath = options.registryPath ?? defaultRegistryPath()
    this.pythonPath = options.pythonPath ?? DEFAULT_PYTHON_REKORDBOX_AUDIT
    this.sendScript = options.sendScript ?? DEFAULT_SEND_SCRIPT
    this.dbPath = options.dbPath ?? null
    this.intervalMs = options.intervalMs ?? DEFAULT_INTERVAL_MS
    this.timeoutMs = options.timeoutMs ?? 2 * 60 * 1000
  }

  start(): void {
    this.status_.pendingCount = this.countPending()
    this.timer = setInterval(() => void this.tick(), this.intervalMs)
  }

  stop(): void {
    if (this.timer) clearInterval(this.timer)
    this.timer = null
  }

  status(): RekordboxAnalyzedPollerStatus {
    return { ...this.status_ }
  }

  /** Something else moved tracks forward (a plan was computed): screens watching the counter re-fetch. */
  noteAdvanced(count: number): void {
    this.status_.advancedCount += count
  }

  private countPending(): number {
    const doc = readJsonSafe(this.registryPath)
    if (!doc || typeof doc.tracks !== 'object' || doc.tracks === null) return 0
    let count = 0
    for (const entry of Object.values(doc.tracks as Record<string, unknown>)) {
      const dc = (entry as Record<string, unknown>)?.discover_classification as Record<string, unknown> | undefined
      if (dc?.rekordbox_status === 'sent_pending_analysis') count += 1
    }
    return count
  }

  private async tick(): Promise<void> {
    if (this.ticking) return
    const pending = this.countPending()
    this.status_.pendingCount = pending
    if (pending === 0) return
    this.ticking = true
    try {
      const args = [this.sendScript, '--check-analyzed', '--registry-path', this.registryPath]
      if (this.dbPath) args.push('--db-path', this.dbPath)
      const result = await new Promise<{ ok: boolean; rekordboxOpen: boolean; advanced: unknown[] } | null>((resolve) => {
        execFile(this.pythonPath, args, { cwd: REPO_ROOT, timeout: this.timeoutMs, maxBuffer: 16 * 1024 * 1024, windowsHide: true }, (err, stdout) => {
          if (err || !stdout) return resolve(null)
          try {
            const parsed = JSON.parse(stdout) as Record<string, unknown>
            resolve({ ok: Boolean(parsed.ok), rekordboxOpen: Boolean(parsed.rekordboxOpen), advanced: Array.isArray(parsed.advanced_to_analyzed) ? (parsed.advanced_to_analyzed as unknown[]) : [] })
          } catch {
            resolve(null)
          }
        })
      })
      this.status_.lastCheckedAt = new Date().toISOString()
      if (result) {
        this.status_.lastRekordboxOpen = result.rekordboxOpen
        if (result.ok && result.advanced.length > 0) this.status_.advancedCount += result.advanced.length
      }
    } finally {
      this.ticking = false
    }
  }
}
