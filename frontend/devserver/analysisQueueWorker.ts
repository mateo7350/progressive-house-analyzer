// Owns the ONE server-side ANALYZE subprocess at a time (2026-10-07) - the runtime half of
// analysisQueueStore.ts's pure queue/lock logic. Lives for as long as the devserver process does (started once
// from phaApi.ts, for both Vite dev and PHA's own server - same shared instance, so "Analyze" and "Analizar
// todos" really do go through the one lock, not two separate code paths that happen to agree today).
//
// Mirrors analysisProxyPlugin.ts's existing spawn args/timeout/Registry-attach calls exactly - this REPLACES
// that file's in-memory `activeRuns` Map + UnanalyzedTracksSection.tsx's own browser-side loop, not a second,
// competing way of doing the same thing.
import { execFile, spawn, type ChildProcess } from 'node:child_process'
import { setPriority, constants as osConstants, tmpdir } from 'node:os'
import { existsSync, mkdtempSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { randomUUID } from 'node:crypto'
import { attachAnalysisRun, type RegistryWriterOptions } from './registryWriter'
import { REPO_ROOT } from './paths'
import {
  type QueueDocument, type QueueItem,
  loadQueueDoc, saveQueueDocAtomic, readLock, writeLockAtomic, removeLock, isPidAlive,
  addItems, nextRunnable, markRunning, markDone, markFailed, markInterrupted, pauseQueue, resumeQueue, retryItem,
  reconcileOnStartup, removeItem,
} from './analysisQueueStore'

const DEFAULT_PYTHON_MAIN = join(REPO_ROOT, '.venv', 'Scripts', 'python.exe')
const DEFAULT_ANALYZE_SCRIPT = join(REPO_ROOT, 'scripts', 'product', 'analyze_new_library_track_v1.py')
// PHA_QUEUE_DIR: tests point the queue documents at a temp folder (a test that starts createPhaApi() used to rewrite the REAL data/*.json queue files).
const dataDir = (): string => process.env.PHA_QUEUE_DIR ?? join(REPO_ROOT, 'data')
const defaultQueuePath = (): string => join(dataDir(), 'analysis_queue.json')
const defaultLockPath = (): string => join(dataDir(), 'analysis_queue.lock.json')
// Same ceiling analysisProxyPlugin.ts already used - a real run measured ~3 min before chaining Melody
// (~3.5-4 min more, typically); this is a generous ceiling, not an expected duration.
const DEFAULT_TIMEOUT_MS = 35 * 60 * 1000
const TICK_MS = 1000

function readJsonSafe(path: string): Record<string, unknown> | null {
  try {
    if (!existsSync(path)) return null
    return JSON.parse(readFileSync(path, 'utf-8')) as Record<string, unknown> | null
  } catch {
    return null
  }
}

export interface AnalysisQueueWorkerOptions {
  queuePath?: string
  lockPath?: string
  pythonPath?: string
  analyzeScript?: string
  /** Forwarded as --output-root to analyze_new_library_track_v1.py. Omitted in production (the script's own
   * default, data/new_library_analysis relative to ITS OWN file location, is correct there) - only needed for an
   * isolated test copy, where the script file itself is reached through a junction back to the real repo, so
   * Path(__file__).resolve() would otherwise silently resolve to the REAL repo's data/ regardless of which copy
   * spawned it (confirmed the hard way in this round's own end-to-end test - see tests/test_analysis_queue_worker_e2e.py). */
  analysisOutputRoot?: string
  /** Forwarded to every attachAnalysisRun() call (registryWriter.ts) - same isolation reasoning as
   * analysisOutputRoot: track_registry_cli.py's own default registry path is ALSO reached through
   * Path(__file__).resolve() in an isolated test copy, so a test must pass this explicitly rather than trust
   * the default to stay inside the copy. */
  registryOptions?: RegistryWriterOptions
  timeoutMs?: number
  normalizePath?: (p: string) => string
  now?: () => string
}

export class AnalysisQueueWorker {
  private readonly queuePath: string
  private readonly lockPath: string
  private readonly pythonPath: string
  private readonly analyzeScript: string
  private readonly analysisOutputRoot: string | null
  private readonly registryOptions: RegistryWriterOptions
  private readonly timeoutMs: number
  private readonly normalizePath: (p: string) => string
  private readonly now: () => string
  private currentChild: ChildProcess | null = null
  private currentStage: string | null = null
  private ticking = false
  private timer: ReturnType<typeof setInterval> | null = null

  constructor(options: AnalysisQueueWorkerOptions = {}) {
    this.queuePath = options.queuePath ?? defaultQueuePath()
    this.lockPath = options.lockPath ?? defaultLockPath()
    this.pythonPath = options.pythonPath ?? DEFAULT_PYTHON_MAIN
    this.analyzeScript = options.analyzeScript ?? DEFAULT_ANALYZE_SCRIPT
    this.analysisOutputRoot = options.analysisOutputRoot ?? null
    this.registryOptions = options.registryOptions ?? {}
    this.timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS
    this.normalizePath = options.normalizePath ?? ((p) => p.replace(/\\/g, '/').toLowerCase())
    this.now = options.now ?? (() => new Date().toISOString())
  }

  /** Called once when the server starts (point 1 + point 6): reconciles an orphaned lock by PID (never by
   * name), and always leaves the queue paused - never auto-resumes just because the process restarted. */
  start(): QueueDocument {
    const doc = loadQueueDoc(this.queuePath)
    const lock = readLock(this.lockPath)
    const { doc: reconciled, releaseLock } = reconcileOnStartup(doc, lock, isPidAlive)
    if (releaseLock) removeLock(this.lockPath)
    saveQueueDocAtomic(this.queuePath, reconciled)
    this.timer = setInterval(() => void this.tick(), TICK_MS)
    return reconciled
  }

  /** Stops the tick loop - does NOT kill an in-flight child (point 2: pausing finishes the current stage, it
   * never cuts it off). Used on a graceful server shutdown; an in-flight child surviving past this call is
   * exactly the same "orphan lock, recovered by PID on next start" path as any other interruption. */
  stopTicking(): void {
    if (this.timer) clearInterval(this.timer)
    this.timer = null
  }

  status(): QueueDocument & { currentStage: string | null } {
    return { ...loadQueueDoc(this.queuePath), currentStage: this.currentStage }
  }

  /** An explicit "Analyze" / "Analizar todos" click - unlike server startup, this IS the user's OK, so it also
   * resumes the queue if it was paused (point 6). Returns the new items' own ids too (not just the whole doc),
   * so a caller that just enqueued one track can find and poll that exact item afterwards. */
  enqueue(items: Array<{ audioPath: string; sourceUrl?: string | null; label: string; force?: boolean }>): { doc: QueueDocument; addedIds: string[] } {
    const withIds = items.map((i) => ({ id: randomUUID(), ...i }))
    let doc = loadQueueDoc(this.queuePath)
    const before = new Set(doc.items.map((i) => i.id))
    doc = addItems(doc, withIds, this.normalizePath, this.now)
    doc = resumeQueue(doc)
    saveQueueDocAtomic(this.queuePath, doc)
    const addedIds = doc.items.filter((i) => !before.has(i.id)).map((i) => i.id)
    return { doc, addedIds }
  }

  pause(): QueueDocument {
    const doc = pauseQueue(loadQueueDoc(this.queuePath))
    saveQueueDocAtomic(this.queuePath, doc)
    return doc
  }

  resume(): QueueDocument {
    const doc = resumeQueue(loadQueueDoc(this.queuePath))
    saveQueueDocAtomic(this.queuePath, doc)
    return doc
  }

  /** Retries exactly one failed item (point 5) - also resumes the queue, same reasoning as enqueue(). */
  retry(id: string): QueueDocument {
    let doc = retryItem(loadQueueDoc(this.queuePath), id)
    doc = resumeQueue(doc)
    saveQueueDocAtomic(this.queuePath, doc)
    return doc
  }

  /** "Quitar un tema de la cola" (2026-10-08): only a 'queued' or already-finished item - no process involved,
   * so this is plain, safe data removal. Refuses (removed:false) for the currently 'running' item - use stop()
   * for that, which is the only path that ever touches a real process. */
  remove(id: string): { doc: QueueDocument; removed: boolean } {
    const { doc, removed } = removeItem(loadQueueDoc(this.queuePath), id)
    if (removed) saveQueueDocAtomic(this.queuePath, doc)
    return { doc, removed }
  }

  /** "Detener el que corre" (2026-10-08). Only ever acts on `this.currentChild` - the exact process THIS worker
   * itself spawned, never a PID read back from a file - so there is no way to ever point this at the wrong
   * process. Still, per the explicit ask, it verifies via the OS's own process list that the PID's command line
   * really is this analyze script before touching it (defense in depth, not the only guard). Kills the WHOLE
   * process tree (`taskkill /T`), which also reaches the Melody/Vocal GPU-worker subprocesses the orchestrator
   * spawns as real children (confirmed for real in an earlier round of this session - see analysisQueueWorker's
   * priority-inheritance comment above) - none of them are left running or holding GPU memory.
   *
   * After the kill, runItem()'s own `child.on('close', ...)` continues exactly as it already does for any
   * external interruption: no summary.json -> markInterrupted -> the item goes back to 'queued', never 'failed'
   * (so it is never confused with a real pipeline failure needing a manual "Reintentar"). This method additionally
   * pauses the queue right after, so stopping is a deliberate, final stop - the same item doesn't silently start
   * itself again one tick later; the user must explicitly "Reanudar". */
  async stop(): Promise<{ doc: QueueDocument; ok: boolean; message?: string }> {
    const pid = this.currentChild?.pid
    if (!pid) return { doc: loadQueueDoc(this.queuePath), ok: false, message: 'No hay ningún análisis corriendo ahora mismo.' }
    const verified = await this.verifyPidIsAnalyzeProcess(pid)
    if (!verified) {
      console.warn('[analysis-queue] stop() refused: pid', pid, 'no longer looks like an analyze process - not touched')
      return { doc: loadQueueDoc(this.queuePath), ok: false, message: `El PID ${pid} ya no corresponde a un proceso de análisis - no se tocó nada.` }
    }
    await this.killProcessTree(pid)
    const doc = pauseQueue(loadQueueDoc(this.queuePath))
    saveQueueDocAtomic(this.queuePath, doc)
    return { doc, ok: true }
  }

  /** Reads the real, live command line of `pid` from the OS's own process list (PowerShell/WMI, not by name) and
   * confirms it still names THIS worker's own analyze script - the exact "verificá por línea de comando" check
   * asked for, on top of (never instead of) only ever acting on `this.currentChild`'s own pid. */
  private verifyPidIsAnalyzeProcess(pid: number): Promise<boolean> {
    return new Promise((resolve) => {
      execFile('powershell', ['-NoProfile', '-Command', `(Get-CimInstance Win32_Process -Filter "ProcessId=${pid}").CommandLine`], (err, stdout) => {
        if (err) return resolve(false)
        resolve(stdout.includes(this.analyzeScript))
      })
    })
  }

  private killProcessTree(pid: number): Promise<void> {
    return new Promise((resolve) => {
      execFile('taskkill', ['/PID', String(pid), '/T', '/F'], () => resolve())
    })
  }

  private async tick(): Promise<void> {
    if (this.ticking || this.currentChild) return
    this.ticking = true
    try {
      const doc = loadQueueDoc(this.queuePath)
      const item = nextRunnable(doc)
      if (!item) return
      // Refuses to run if another still-alive process already holds the lock (two server instances on
      // different ports, pointed at the same data/ - this session did that routinely for testing).
      const existingLock = readLock(this.lockPath)
      if (existingLock && isPidAlive(existingLock.pid) && existingLock.pid !== process.pid) return
      await this.runItem(item)
    } finally {
      this.ticking = false
    }
  }

  private async runItem(item: QueueItem): Promise<void> {
    saveQueueDocAtomic(this.queuePath, markRunning(loadQueueDoc(this.queuePath), item.id))
    this.currentStage = 'starting'

    const workDir = mkdtempSync(join(tmpdir(), 'pha-analyze-'))
    const statusPath = join(workDir, 'status.json')
    const summaryPath = join(workDir, 'summary.json')
    const args = [this.analyzeScript, '--audio', item.audioPath, '--status-out', statusPath, '--summary-out', summaryPath]
    if (item.sourceUrl) args.push('--source-url', item.sourceUrl)
    if (item.force) args.push('--force')
    if (this.analysisOutputRoot) args.push('--output-root', this.analysisOutputRoot)

    try {
      await attachAnalysisRun(item.audioPath, { status: 'RUNNING' }, this.registryOptions)
    } catch (err) {
      console.warn('[analysis-queue] could not record RUNNING for', item.audioPath, String(err))
    }

    const child = spawn(this.pythonPath, args, { cwd: REPO_ROOT, windowsHide: true })
    this.currentChild = child
    if (child.pid) {
      writeLockAtomic(this.lockPath, { pid: child.pid, itemId: item.id, acquiredAt: this.now() })
      // Point 3: lowered priority so a long analysis never starves the UI/other apps. Windows child processes
      // inherit their parent's priority class by default, so this also covers the melody/vocal GPU-worker
      // subprocesses the orchestrator itself spawns - verified for real in this round's own test, not assumed.
      try {
        setPriority(child.pid, osConstants.priority.PRIORITY_BELOW_NORMAL)
      } catch (err) {
        console.warn('[analysis-queue] could not lower priority for pid', child.pid, String(err))
      }
    }

    let timedOut = false
    const timeoutHandle = setTimeout(() => {
      timedOut = true
      child.kill()
    }, this.timeoutMs)

    const statusPoll = setInterval(() => {
      const s = readJsonSafe(statusPath)
      if (s && typeof s.stage === 'string') this.currentStage = s.stage
    }, 2000)

    const exitCode = await new Promise<number | null>((resolve) => child.on('close', (code) => resolve(code)))
    clearTimeout(timeoutHandle)
    clearInterval(statusPoll)
    this.currentChild = null
    this.currentStage = null
    removeLock(this.lockPath)

    const summary = readJsonSafe(summaryPath) as { final_status?: string; track_id?: string; output_dir?: string; finished_at?: string; error?: string } | null
    let doc = loadQueueDoc(this.queuePath)
    if (summary && summary.final_status === 'READY') {
      doc = markDone(doc, item.id, {
        trackId: (summary.track_id as string | undefined) ?? null,
        outputDir: summary.output_dir ? `data/new_library_analysis/${summary.track_id}` : null,
        finishedAt: (summary.finished_at as string | undefined) ?? null,
      })
    } else if (summary) {
      // The pipeline's OWN try/except decided a real stage failed (or MANUAL_REVIEW) and wrote that down -
      // point 5: a genuine failure, listed with its reason, never silently retried on its own.
      doc = markFailed(doc, item.id, summary.error ?? `final_status=${summary.final_status}`)
    } else if (timedOut) {
      doc = markFailed(doc, item.id, `analyze timed out after ${Math.round(this.timeoutMs / 60000)} minutes`)
    } else {
      // No summary.json at all: analyze_new_library_track_v1.py's own run() always writes one, even on an
      // unexpected exception (see its bottom-level except Exception branch) - so a MISSING summary means
      // something external ended the process (closed window, power cut, OOM) before it ever got there. Point 2:
      // that is an interruption, not a failure - requeued, not failed.
      doc = markInterrupted(doc, item.id, `process exited (code ${exitCode}) with no summary.json - likely cut externally, not a real pipeline failure`)
    }
    saveQueueDocAtomic(this.queuePath, doc)

    try {
      await attachAnalysisRun(
        item.audioPath,
        {
          status: summary?.final_status === 'READY' ? 'READY' : 'FAILED',
          trackId: summary?.track_id ?? null,
          artifactDir: summary?.output_dir ? `data/new_library_analysis/${summary.track_id}` : null,
          analyzedAt: summary?.finished_at ?? null,
        },
        this.registryOptions,
      )
    } catch (err) {
      console.warn('[analysis-queue] could not record terminal analysis state for', item.audioPath, String(err))
    }
  }
}
