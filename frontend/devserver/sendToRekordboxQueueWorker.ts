// Owns the "Enviar a Rekordbox" subprocess, one registryTrackId at a time - the runtime half of
// sendToRekordboxQueueStore.ts's pure queue/lock logic. Mirrors analysisQueueWorker.ts's shape closely on purpose
// (same lifetime - started once from phaApi.ts - same PID-checked lock/reconcile discipline), but each run is one
// short execFile of the already-tested scripts/rekordbox_writers/send_to_rekordbox_v1.py --apply, never a
// long-lived spawn()ed child to poll a status file from.
import { execFile, type ChildProcess } from 'node:child_process'
import { join } from 'node:path'
import { randomUUID } from 'node:crypto'
import { REPO_ROOT } from './paths'
import {
  type SendQueueDocument, type SendQueueItem,
  loadQueueDoc, saveQueueDocAtomic, readLock, writeLockAtomic, removeLock, isPidAlive,
  addSendItems, nextRunnable, markRunning, markDone, markFailed, markBlockedRekordboxOpen,
  pauseQueue, resumeQueue, retryItem, reconcileOnStartup, removeItem,
} from './sendToRekordboxQueueStore'

const DEFAULT_PYTHON_REKORDBOX_AUDIT = join(REPO_ROOT, '.venv-rekordbox-audit', 'Scripts', 'python.exe')
const DEFAULT_SEND_SCRIPT = join(REPO_ROOT, 'scripts', 'rekordbox_writers', 'send_to_rekordbox_v1.py')
// PHA_QUEUE_DIR: tests point the queue documents at a temp folder (a test that starts createPhaApi() used to rewrite the REAL data/*.json queue files).
const dataDir = (): string => process.env.PHA_QUEUE_DIR ?? join(REPO_ROOT, 'data')
const defaultQueuePath = (): string => join(dataDir(), 'send_to_rekordbox_queue.json')
const defaultLockPath = (): string => join(dataDir(), 'send_to_rekordbox_queue.lock.json')
const TICK_MS = 1000
// One track's worth of DB work (backup, insert, readback, integrity check) - measured well under a minute for a
// single track in this session's own isolated-copy test; generous ceiling, not an expected duration.
const DEFAULT_TIMEOUT_MS = 5 * 60 * 1000
// Point 4 of this round's design: automatic retry every 30-60s while Rekordbox is open - never faster (that would
// just hammer master.db-adjacent checks for no benefit while the user is still working in Rekordbox).
const DEFAULT_RETRY_BLOCKED_MS = 45 * 1000

export interface SendToRekordboxQueueWorkerOptions {
  queuePath?: string
  lockPath?: string
  pythonPath?: string
  sendScript?: string
  /** Forwarded as --registry-path / --db-path / --config-path - isolated-copy tests only, same reasoning as
   * analysisQueueWorker.ts's own analysisOutputRoot/registryOptions (a script reached through a junction back to
   * the real repo must never fall back to its own real-repo default paths). */
  registryPath?: string
  dbPath?: string
  configPath?: string
  timeoutMs?: number
  retryBlockedMs?: number
  now?: () => string
}

export class SendToRekordboxQueueWorker {
  private readonly queuePath: string
  private readonly lockPath: string
  private readonly pythonPath: string
  private readonly sendScript: string
  private readonly registryPath: string | null
  private readonly dbPath: string | null
  private readonly configPath: string | null
  private readonly timeoutMs: number
  private readonly retryBlockedMs: number
  private readonly now: () => string
  private running = false
  private ticking = false
  private timer: ReturnType<typeof setInterval> | null = null
  // 2026-10-14 (real incident: a test send completed against the real master.db between "pausar" and the next
  // tick, because pausing the QUEUE never touches a run already in flight - see stop() below, the actual fix:
  // a real kill, same mechanism analysisQueueWorker.ts's own stop() already uses for the analyze pipeline, never
  // just a UI-level "looks cancelled"). Only ever the ONE process this worker itself spawned - never a PID read
  // back from a file, so there is no way to ever point this at the wrong process.
  private currentChild: ChildProcess | null = null
  private currentItemId: string | null = null
  private stoppedByUser = false

  constructor(options: SendToRekordboxQueueWorkerOptions = {}) {
    this.queuePath = options.queuePath ?? defaultQueuePath()
    this.lockPath = options.lockPath ?? defaultLockPath()
    this.pythonPath = options.pythonPath ?? DEFAULT_PYTHON_REKORDBOX_AUDIT
    this.sendScript = options.sendScript ?? DEFAULT_SEND_SCRIPT
    this.registryPath = options.registryPath ?? null
    this.dbPath = options.dbPath ?? null
    this.configPath = options.configPath ?? null
    this.timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS
    this.retryBlockedMs = options.retryBlockedMs ?? DEFAULT_RETRY_BLOCKED_MS
    this.now = options.now ?? (() => new Date().toISOString())
  }

  /** Same point 6 reasoning as the analyze queue: always starts paused regardless of how it was left - an
   * explicit enqueue() (every Discover import, automatically - that IS the user's one-time approval for this
   * whole automated feature) resumes it. */
  start(): SendQueueDocument {
    const doc = loadQueueDoc(this.queuePath)
    const lock = readLock(this.lockPath)
    const { doc: reconciled, releaseLock } = reconcileOnStartup(doc, lock, isPidAlive)
    if (releaseLock) removeLock(this.lockPath)
    saveQueueDocAtomic(this.queuePath, reconciled)
    this.timer = setInterval(() => void this.tick(), TICK_MS)
    return reconciled
  }

  stopTicking(): void {
    if (this.timer) clearInterval(this.timer)
    this.timer = null
  }

  status(): SendQueueDocument {
    return loadQueueDoc(this.queuePath)
  }

  /** Enqueues one or more tracks (a Discover import, automatically) and resumes the queue - unlike the analyze
   * queue, there is no separate "Analizar todos" vs single-item path here: every call site (auto-import, a future
   * manual retry-all) goes through this one function. */
  enqueue(items: Array<{ registryTrackId: string; label: string }>): { doc: SendQueueDocument; addedIds: string[] } {
    const withIds = items.map((i) => ({ id: randomUUID(), ...i }))
    let doc = loadQueueDoc(this.queuePath)
    const before = new Set(doc.items.map((i) => i.id))
    doc = addSendItems(doc, withIds, this.now)
    doc = resumeQueue(doc)
    saveQueueDocAtomic(this.queuePath, doc)
    const addedIds = doc.items.filter((i) => !before.has(i.id)).map((i) => i.id)
    return { doc, addedIds }
  }

  pause(): SendQueueDocument {
    const doc = pauseQueue(loadQueueDoc(this.queuePath))
    saveQueueDocAtomic(this.queuePath, doc)
    return doc
  }

  resume(): SendQueueDocument {
    const doc = resumeQueue(loadQueueDoc(this.queuePath))
    saveQueueDocAtomic(this.queuePath, doc)
    return doc
  }

  retry(id: string): SendQueueDocument {
    let doc = retryItem(loadQueueDoc(this.queuePath), id)
    doc = resumeQueue(doc)
    saveQueueDocAtomic(this.queuePath, doc)
    return doc
  }

  /** "Cancelar" (point 3): only a 'queued', 'blocked_rekordbox_open', 'done' or 'failed' item - never the one
   * currently 'running' (see sendToRekordboxQueueStore.removeItem's own docstring - removal is pure data surgery,
   * never a process kill; stop() below is the only thing that ever touches a live send). */
  remove(id: string): { doc: SendQueueDocument; removed: boolean } {
    const { doc, removed } = removeItem(loadQueueDoc(this.queuePath), id)
    if (removed) saveQueueDocAtomic(this.queuePath, doc)
    return { doc, removed }
  }

  /** "Detener" (2026-10-14, added after a real incident: a test send completed for real against master.db in the
   * window between "pausar la cola" and the next 1s tick - pausing the QUEUE was never going to stop a run
   * already in flight). Only ever acts on `this.currentChild` - the exact process THIS worker spawned - verified
   * by its real OS command line first (same two-layer guard analysisQueueWorker.ts's own stop() uses), never
   * trusted by PID alone and never by name.
   *
   * HONEST LIMIT, not glossed over: `send_to_rekordbox_v1.py --apply` does its own backup -> write -> readback ->
   * `db.commit()` inside ONE process, with no mid-run checkpoint this worker can see. A kill BEFORE commit() ever
   * runs leaves the SQLite transaction unwritten (same crash-safety every other writer script in this codebase
   * already relies on - "nothing written" until commit() returns, confirmed by delete_track_v1.py's own design).
   * A kill AFTER commit() already returned is too late - the write already happened, exactly as if "Detener" had
   * never been clicked. There is no way to tell, from here, which one just occurred; the queue entry simply goes
   * back to 'failed' (never a silent retry) with a message that says so plainly, and "Reintentar" on a real
   * duplicate is itself safe - resolve()'s own existing duplicate-by-path check (already tested:
   * test_rejects_a_path_already_present_in_master_db_normalized) refuses a second write to the same path rather
   * than creating a second DjmdContent row, so a retry after an unknown-outcome stop can never double-send. */
  async stop(): Promise<{ doc: SendQueueDocument; ok: boolean; message?: string }> {
    const pid = this.currentChild?.pid
    if (!pid) return { doc: loadQueueDoc(this.queuePath), ok: false, message: 'No hay ningún envío corriendo ahora mismo.' }
    const verified = await this.verifyPidIsSendProcess(pid)
    if (!verified) {
      console.warn('[send-to-rekordbox-queue] stop() refused: pid', pid, 'no longer looks like a send process - not touched')
      return { doc: loadQueueDoc(this.queuePath), ok: false, message: `El PID ${pid} ya no corresponde a un proceso de envío - no se tocó nada.` }
    }
    this.stoppedByUser = true
    await this.killProcessTree(pid)
    // runItem()'s own child-exit handler (below) sees stoppedByUser and marks the item accordingly - this call
    // doesn't itself know the item's terminal state yet, only that the kill signal was sent.
    return { doc: loadQueueDoc(this.queuePath), ok: true }
  }

  private verifyPidIsSendProcess(pid: number): Promise<boolean> {
    return new Promise((resolve) => {
      execFile('powershell', ['-NoProfile', '-Command', `(Get-CimInstance Win32_Process -Filter "ProcessId=${pid}").CommandLine`], (err, stdout) => {
        if (err) return resolve(false)
        resolve(stdout.includes(this.sendScript))
      })
    })
  }

  private killProcessTree(pid: number): Promise<void> {
    return new Promise((resolve) => {
      execFile('taskkill', ['/PID', String(pid), '/T', '/F'], () => resolve())
    })
  }

  private async tick(): Promise<void> {
    if (this.ticking || this.running) return
    this.ticking = true
    try {
      const doc = loadQueueDoc(this.queuePath)
      const item = nextRunnable(doc, this.now)
      if (!item) return
      const existingLock = readLock(this.lockPath)
      if (existingLock && isPidAlive(existingLock.pid) && existingLock.pid !== process.pid) return
      await this.runItem(item)
    } finally {
      this.ticking = false
    }
  }

  private args(registryTrackId: string): string[] {
    const args = [this.sendScript, '--registry-track-ids', registryTrackId, '--apply']
    if (this.registryPath) args.push('--registry-path', this.registryPath)
    if (this.dbPath) args.push('--db-path', this.dbPath)
    if (this.configPath) args.push('--config-path', this.configPath)
    return args
  }

  private async runItem(item: SendQueueItem): Promise<void> {
    saveQueueDocAtomic(this.queuePath, markRunning(loadQueueDoc(this.queuePath), item.id))
    this.running = true
    this.currentItemId = item.id
    this.stoppedByUser = false
    writeLockAtomic(this.lockPath, { pid: process.pid, itemId: item.id, acquiredAt: this.now() })

    const { code, stdout, stderr } = await new Promise<{ code: number | null; stdout: string; stderr: string }>((resolve) => {
      this.currentChild = execFile(
        this.pythonPath,
        this.args(item.registryTrackId),
        { cwd: REPO_ROOT, timeout: this.timeoutMs, maxBuffer: 16 * 1024 * 1024, windowsHide: true },
        (err, stdout, stderr) => resolve({ code: err ? (typeof err.code === 'number' ? err.code : 1) : 0, stdout, stderr }),
      )
    })
    this.running = false
    this.currentChild = null
    this.currentItemId = null
    removeLock(this.lockPath)

    if (this.stoppedByUser) {
      // Honest, not-a-silent-retry outcome - see stop()'s own docstring for why "failed" (never an auto-retried
      // state) is the correct landing spot regardless of whether the kill actually beat commit() or not.
      let doc = markFailed(
        loadQueueDoc(this.queuePath), item.id,
        'Detenido por el usuario - no se sabe con certeza si llegó a escribirse en Rekordbox antes de pararse. Reintentar es seguro: si ya se había escrito, el chequeo de duplicados lo va a rechazar en vez de escribir una segunda vez.',
      )
      saveQueueDocAtomic(this.queuePath, doc)
      return
    }

    let doc = loadQueueDoc(this.queuePath)
    let report: Record<string, unknown> | null = null
    if (stdout && stdout.trim()) {
      try {
        report = JSON.parse(stdout) as Record<string, unknown>
      } catch {
        report = null
      }
    }

    if (report && report.passed === true) {
      // code 0 (clean) or 2 (Rekordbox write passed, Registry status update afterwards failed) - either way the
      // thing this queue exists to do (get the track into Rekordbox) already happened; a code-2 warning is
      // surfaced, never hidden, but never turns an already-successful write into a 'failed' item.
      const readback = Array.isArray(report.readback_after_commit) ? (report.readback_after_commit as Array<Record<string, unknown>>) : []
      const row = readback[0] // single-item batch - exactly one row
      const registryErrors = Array.isArray(report.registry_update_errors) ? (report.registry_update_errors as unknown[]) : []
      doc = markDone(doc, item.id, {
        contentId: row ? String(row.content_id ?? '') : null,
        finishedAt: this.now(),
        registryUpdateWarning: registryErrors.length > 0 ? `El envío a Rekordbox se confirmó, pero no se pudo actualizar el estado en el Registro (ver output/send_to_rekordbox_v1/).` : null,
      })
    } else if (report && report.passed === false) {
      // A real post-write readback/integrity mismatch - genuinely wrong, never auto-retried.
      doc = markFailed(doc, item.id, 'El envío se escribió pero la verificación posterior (readback/integrity) falló - revisá output/send_to_rekordbox_v1/.')
    } else if (code === 0 && report) {
      // --apply was never passed in some other call path, or a dry-run report with no "passed" key reached here -
      // treated as a refusal rather than guessed at, since this worker always calls --apply.
      doc = markFailed(doc, item.id, 'send_to_rekordbox_v1.py no devolvió un resultado de aplicación real (report sin "passed").')
    } else {
      // Nothing parseable on stdout: a SendError raised BEFORE any write (resolve()'s own validation), reported
      // only as a Python traceback on stderr. The last line is the exception's own message (e.g.
      // "send_to_rekordbox_v1.SendError: BLOCKED_REKORDBOX_OPEN: ..."), same convention the existing
      // /api/tracks/send-to-rekordbox route already uses.
      const lastLine = (stderr || '').trim().split('\n').pop() || `exit code ${code}`
      if (lastLine.includes('BLOCKED_REKORDBOX_OPEN')) {
        const retryAt = new Date(Date.parse(this.now()) + this.retryBlockedMs).toISOString()
        doc = markBlockedRekordboxOpen(doc, item.id, retryAt)
      } else {
        doc = markFailed(doc, item.id, lastLine)
      }
    }
    saveQueueDocAtomic(this.queuePath, doc)
  }
}
