// Manager for ONE long-lived Python process (scripts/rekordbox_writers/review_worker.py) that answers review_api.py's
// read-only commands without paying Python's start-up + data load on every request (plan step 2 of option B).
//
// Used by rekordboxReviewPlugin.ts through createReviewPythonRunner, ONLY when PHA_PYTHON_WORKERS=on (default off - see
// pythonWorkersEnabled; with it off no long-lived process is ever started). Everything here degrades to plan B,
// `fallback`: the one-process-per-request runner the app has always used (rekordboxReviewPlugin.ts's runPython,
// unchanged), so the worst case is exactly the old behaviour.
//
// Rules:
// - Whitelist: only read-only commands are ever sent to the worker; anything else is refused HERE, before sending
//   (review_worker.py has the same whitelist on its side).
// - Never queue: if the worker is busy (one request at a time), still starting, restarting or disabled, the request
//   goes to plan B immediately - nothing ever waits behind a 10 s review-list.
// - Every response line must be valid JSON with the id of the pending request; anything else (garbage, stray text, an
//   unknown id), a timeout or a crash kills the whole process tree and the pending request is retried ONCE in plan B
//   (safe: only reads get here).
// - 3 failures within 5 minutes -> plan B for the rest of the session, with a warning on the server console.
// - Windows: a venv's python.exe is a launcher that runs the real interpreter as a child, so shutdown kills the whole
//   tree (taskkill /T /F on the launcher, plus the real interpreter's pid it reports in its ready line). If Node dies
//   abruptly the worker exits by itself: its stdin reaches EOF and it watches --parent-pid.
// - Recycled (restarted while idle) above a memory cap, after many requests, and when a watched .py file changes.
import { execFile, execFileSync, spawn, type ChildProcess } from 'node:child_process'
import { readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'

export type RunPython = (command: string, payload: Record<string, unknown>) => Promise<Record<string, unknown>>

/** Same list as ALLOWED_COMMANDS in scripts/rekordbox_writers/review_worker.py (a test keeps them equal). */
export const WORKER_ALLOWED_COMMANDS: ReadonlySet<string> = new Set([
  'status', 'health', 'library-list', 'vocal-policy', 'vocal-list', 'vocal-siblings', 'vocal-audio-info',
  'preview', 'delete-preview', 'delete-preview-batch', 'waveform-3band', 'unanalyzed-tracks', 'review-list',
  'question-list',
])

export const LONG_COMMANDS: ReadonlySet<string> = new Set(['review-list', 'unanalyzed-tracks', 'vocal-list', 'question-list'])

// Measured on the real library (259 tracks, 466 read-only requests): ~67 MB at start, ~881 MB after the first
// review-list, plateau ~985 MB, no growth over repeated review-lists. 2 GB leaves room for the library to roughly
// double before a recycle would trigger during normal use.
export const DEFAULT_MEMORY_CAP_MB = 2048
// No leak was measured; this is only a safety net (a heavy session is a few hundred to ~1000 requests).
export const DEFAULT_MAX_REQUESTS = 5000

/** The rollback switch: the worker is used only when PHA_PYTHON_WORKERS is exactly "on". Default: off. */
export function pythonWorkersEnabled(env: NodeJS.ProcessEnv = process.env): boolean {
  return (env.PHA_PYTHON_WORKERS ?? '').trim().toLowerCase() === 'on'
}

/** Whether this request may be sent to the worker at all (mirrors review_worker.check_allowed). */
export function workerCommandAllowed(command: string, payload: Record<string, unknown>): boolean {
  if (!WORKER_ALLOWED_COMMANDS.has(command)) return false
  if (command === 'vocal-policy' && payload && payload.rule) return false // saving the vocal policy is a write
  return true
}

/** What the review plugin needs from a manager (an interface, so tests can pass a spy). */
export interface WorkerManagerLike {
  run: RunPython
  start: () => void
  shutdown: () => Promise<void>
}

export interface ReviewPythonRunner {
  /** Use this instead of the spawn runner: whitelisted reads -> manager, everything else -> spawnRun unchanged. */
  runPython: RunPython
  /** null when the switch is off: no long-lived process exists at all. */
  manager: WorkerManagerLike | null
  close: () => Promise<void>
}

/** Wires the manager into a plugin. Switch off (the default, also when the variable is missing) -> runPython IS
 * spawnRun and createManager is never called. Switch on -> the manager (whose plan B is spawnRun itself) is started
 * now, and only requests that pass workerCommandAllowed ever reach it; writes always go straight to spawnRun. */
export function createReviewPythonRunner(deps: {
  spawnRun: RunPython
  createManager: (fallback: RunPython) => WorkerManagerLike
  env?: NodeJS.ProcessEnv
  log?: WorkerLog
}): ReviewPythonRunner {
  if (!pythonWorkersEnabled(deps.env ?? process.env)) {
    return { runPython: deps.spawnRun, manager: null, close: async () => {} }
  }
  const manager = deps.createManager(deps.spawnRun)
  manager.start()
  ;(deps.log ?? console).info('[python-worker] PHA_PYTHON_WORKERS=on: proceso permanente para las consultas de lectura de Revisión.')
  let closing: Promise<void> | null = null
  return {
    runPython: (command, payload) => (workerCommandAllowed(command, payload) ? manager.run(command, payload) : deps.spawnRun(command, payload)),
    manager,
    close: () => (closing ??= manager.shutdown()),
  }
}

export interface WorkerLog {
  info: (msg: string) => void
  warn: (msg: string) => void
}

export interface PythonWorkerOptions {
  python: string
  script: string
  cwd: string
  /** Plan B: today's one-process-per-request runner. */
  fallback: RunPython
  args?: string[]
  env?: NodeJS.ProcessEnv
  timeoutMs?: number // default 30 s
  longTimeoutMs?: number // default 120 s, for LONG_COMMANDS
  longCommands?: ReadonlySet<string>
  readyTimeoutMs?: number // default 60 s
  maxFailures?: number // default 3 ...
  failureWindowMs?: number // ... within 5 minutes
  shutdownGraceMs?: number // default 2 s between closing stdin and killing the tree
  memoryCapMb?: number
  memoryCheckIntervalMs?: number // default 15 s (checked after a request, never during one)
  measureMemoryMb?: (pid: number) => Promise<number | null>
  maxRequests?: number
  /** Directories whose *.py files (recursively) are the worker's code; a change restarts it. */
  watchDirs?: string[]
  watchIntervalMs?: number // default 1 s
  log?: WorkerLog
  now?: () => number
}

interface Pending {
  id: number
  command: string
  payload: Record<string, unknown>
  resolve: (value: Record<string, unknown>) => void
  timer: NodeJS.Timeout
}

interface Handle {
  proc: ChildProcess
  launcherPid: number | undefined
  realPid: number | null // the real interpreter (reported in the ready line)
  ready: boolean
  finished: boolean // failed or being stopped: ignore anything else it says
  exited: boolean
  served: number
  buffer: string
  readyTimer: NodeJS.Timeout
  exitPromise: Promise<void>
}

export interface WorkerStats {
  disabled: boolean
  starts: number
  failures: number
  recycles: number
  servedByWorker: number
  servedByFallback: number
  refused: number
  launcherPid: number | null
  realPid: number | null
  ready: boolean
  busy: boolean
}

function killTree(pids: (number | null | undefined)[]): Promise<void> {
  const alive = pids.filter((p): p is number => typeof p === 'number' && p > 0)
  if (process.platform !== 'win32') {
    for (const pid of alive) {
      try { process.kill(pid, 'SIGKILL') } catch { /* already gone */ }
    }
    return Promise.resolve()
  }
  return Promise.all(alive.map((pid) => new Promise<void>((resolve) => {
    execFile('taskkill', ['/T', '/F', '/PID', String(pid)], { windowsHide: true }, () => resolve())
  }))).then(() => undefined)
}

function killTreeSync(pids: (number | null | undefined)[]): void {
  for (const pid of pids) {
    if (typeof pid !== 'number' || pid <= 0) continue
    try {
      if (process.platform === 'win32') execFileSync('taskkill', ['/T', '/F', '/PID', String(pid)], { windowsHide: true, stdio: 'ignore' })
      else process.kill(pid, 'SIGKILL')
    } catch { /* already gone */ }
  }
}

/** Working set (Windows) / RSS in MB of one process, or null if it cannot be read. */
export function defaultMeasureMemoryMb(pid: number): Promise<number | null> {
  return new Promise((resolve) => {
    if (process.platform === 'win32') {
      execFile('tasklist', ['/FI', `PID eq ${pid}`, '/FO', 'CSV', '/NH'], { windowsHide: true }, (err, stdout) => {
        // "python.exe","1234","Console","1","881.234 K"  (thousands separator depends on the locale)
        const fields = err ? null : String(stdout).trim().match(/"([^"]*)"/g)
        const kb = fields && fields.length >= 5 ? Number(fields[4].replace(/[^0-9]/g, '')) : NaN
        resolve(Number.isFinite(kb) && kb > 0 ? kb / 1024 : null)
      })
    } else {
      execFile('ps', ['-o', 'rss=', '-p', String(pid)], (err, stdout) => {
        const kb = err ? NaN : Number(String(stdout).trim())
        resolve(Number.isFinite(kb) && kb > 0 ? kb / 1024 : null)
      })
    }
  })
}

/** mtime+size of every *.py under the watched directories (recursive), as one comparable string. */
export function codeSignature(dirs: string[]): string {
  const parts: string[] = []
  const walk = (dir: string) => {
    let entries
    try {
      entries = readdirSync(dir, { withFileTypes: true })
    } catch {
      parts.push(`${dir}:missing`)
      return
    }
    for (const e of entries) {
      const p = join(dir, e.name)
      if (e.isDirectory()) {
        if (e.name !== '__pycache__') walk(p)
      } else if (e.name.endsWith('.py')) {
        try {
          const st = statSync(p)
          parts.push(`${p}:${st.mtimeMs}:${st.size}`)
        } catch { parts.push(`${p}:gone`) }
      }
    }
  }
  for (const d of dirs) walk(d)
  return parts.sort().join('\n')
}

export class PythonWorkerManager {
  private readonly o: Required<Omit<PythonWorkerOptions, 'args' | 'env'>> & Pick<PythonWorkerOptions, 'args' | 'env'>
  private handle: Handle | null = null
  private pending: Pending | null = null
  private nextId = 1
  private failureTimes: number[] = []
  private disabled = false
  private shuttingDown = false
  private recycleReason: string | null = null
  private lastMemoryCheck = 0
  private codeSig: string | null = null
  private lastCodeCheck = 0
  private readonly stopping = new Set<Promise<void>>()
  private readonly counters = { starts: 0, failures: 0, recycles: 0, servedByWorker: 0, servedByFallback: 0, refused: 0 }
  private readonly onNodeExit = () => this.killNowSync()

  constructor(options: PythonWorkerOptions) {
    this.o = {
      timeoutMs: 30_000,
      longTimeoutMs: 120_000,
      longCommands: LONG_COMMANDS,
      readyTimeoutMs: 60_000,
      maxFailures: 3,
      failureWindowMs: 5 * 60_000,
      shutdownGraceMs: 2_000,
      memoryCapMb: DEFAULT_MEMORY_CAP_MB,
      memoryCheckIntervalMs: 15_000,
      measureMemoryMb: defaultMeasureMemoryMb,
      maxRequests: DEFAULT_MAX_REQUESTS,
      watchDirs: [],
      watchIntervalMs: 1_000,
      log: { info: (m) => console.info(m), warn: (m) => console.warn(m) },
      now: () => Date.now(),
      ...options,
    }
    if (this.o.watchDirs.length) this.codeSig = codeSignature(this.o.watchDirs)
    process.once('exit', this.onNodeExit)
  }

  /** Answers one request: worker when free, plan B otherwise. Refuses (rejects) anything off the whitelist. */
  run(command: string, payload: Record<string, unknown> = {}): Promise<Record<string, unknown>> {
    if (!workerCommandAllowed(command, payload)) {
      this.counters.refused++
      return Promise.reject(new Error(`COMMAND_NOT_ALLOWED: '${command}' no es una consulta de solo lectura; el gestor del proceso permanente no la envía.`))
    }
    if (this.disabled || this.shuttingDown) return this.viaFallback(command, payload)
    this.checkCode()
    const h = this.handle
    if (!h) {
      this.start()
      return this.viaFallback(command, payload)
    }
    if (!h.ready || this.pending || this.recycleReason) return this.viaFallback(command, payload)
    return this.viaWorker(h, command, payload)
  }

  /** Starts the worker if it is not running (it answers once its ready line arrives). */
  start(): void {
    if (this.handle || this.disabled || this.shuttingDown) return
    this.counters.starts++
    const proc = spawn(this.o.python, [this.o.script, '--parent-pid', String(process.pid), ...(this.o.args ?? [])], {
      cwd: this.o.cwd, env: this.o.env ?? process.env, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true,
    })
    let markExited: () => void = () => {}
    const h: Handle = {
      proc, launcherPid: proc.pid, realPid: null, ready: false, finished: false, exited: false, served: 0, buffer: '',
      readyTimer: setTimeout(() => this.fail(h, `no estuvo listo en ${this.o.readyTimeoutMs} ms`), this.o.readyTimeoutMs),
      exitPromise: new Promise<void>((resolve) => { markExited = resolve }),
    }
    this.handle = h
    proc.on('exit', (code, signal) => {
      h.exited = true
      clearTimeout(h.readyTimer)
      markExited()
      this.fail(h, `el proceso terminó (código ${code ?? signal})`)
    })
    proc.on('error', (err) => this.fail(h, `no se pudo usar el proceso: ${err.message}`))
    proc.stdin?.on('error', () => { /* EPIPE after a crash: the exit handler deals with it */ })
    proc.stdout?.setEncoding('utf8')
    proc.stdout?.on('data', (chunk: string) => this.onData(h, chunk))
    proc.stderr?.setEncoding('utf8')
    proc.stderr?.on('data', (chunk: string) => {
      for (const line of chunk.split(/\r?\n/)) if (line.trim()) this.o.log.info(`[python-worker] ${line}`)
    })
  }

  /** Closes stdin, waits the grace period, then kills the whole tree. Later requests go to plan B. */
  async shutdown(): Promise<void> {
    this.shuttingDown = true
    process.removeListener('exit', this.onNodeExit)
    const h = this.handle
    if (h) await this.stop(h)
    await Promise.all([...this.stopping])
  }

  stats(): WorkerStats {
    const h = this.handle
    return {
      ...this.counters,
      disabled: this.disabled,
      launcherPid: h?.launcherPid ?? null,
      realPid: h?.realPid ?? null,
      ready: !!h?.ready,
      busy: !!this.pending,
    }
  }

  // ---- internals -------------------------------------------------------------------------------------------------

  private viaFallback(command: string, payload: Record<string, unknown>): Promise<Record<string, unknown>> {
    this.counters.servedByFallback++
    return this.o.fallback(command, payload)
  }

  private viaWorker(h: Handle, command: string, payload: Record<string, unknown>): Promise<Record<string, unknown>> {
    return new Promise((resolve) => {
      const id = this.nextId++
      const limit = this.o.longCommands.has(command) ? this.o.longTimeoutMs : this.o.timeoutMs
      const timer = setTimeout(() => this.fail(h, `'${command}' superó el tiempo límite de ${limit} ms`), limit)
      this.pending = { id, command, payload, resolve, timer }
      try {
        h.proc.stdin!.write(JSON.stringify({ id, command, payload }) + '\n')
      } catch (err) {
        this.fail(h, `no se pudo enviar el pedido: ${(err as Error).message}`)
      }
    })
  }

  private onData(h: Handle, chunk: string): void {
    if (h.finished) return
    h.buffer += chunk
    let nl: number
    while (!h.finished && (nl = h.buffer.indexOf('\n')) >= 0) {
      const line = h.buffer.slice(0, nl).replace(/\r$/, '')
      h.buffer = h.buffer.slice(nl + 1)
      this.onLine(h, line)
    }
  }

  private onLine(h: Handle, line: string): void {
    let msg: unknown
    try {
      msg = JSON.parse(line)
    } catch {
      return this.fail(h, `respuesta que no es JSON: ${JSON.stringify(line.slice(0, 120))}`)
    }
    const m = msg as { id?: unknown; ready?: unknown; pid?: unknown; result?: unknown }
    if (!h.ready) {
      if (m && typeof m === 'object' && m.id === null && m.ready === true) {
        h.ready = true
        h.realPid = typeof m.pid === 'number' ? m.pid : null
        clearTimeout(h.readyTimer)
        return
      }
      return this.fail(h, `primera línea inesperada: ${JSON.stringify(line.slice(0, 120))}`)
    }
    const p = this.pending
    const validResult = m && typeof m === 'object' && m.result !== null && typeof m.result === 'object' && !Array.isArray(m.result)
    if (!p || m.id !== p.id || !validResult) {
      return this.fail(h, `respuesta que no corresponde a un pedido pendiente: ${JSON.stringify(line.slice(0, 120))}`)
    }
    clearTimeout(p.timer)
    this.pending = null
    h.served++
    this.counters.servedByWorker++
    p.resolve(m.result as Record<string, unknown>)
    this.afterRequest(h)
  }

  /** A failure of this worker: count it, kill its tree, retry the pending request once in plan B. */
  private fail(h: Handle, reason: string): void {
    if (h.finished) return
    h.finished = true
    clearTimeout(h.readyTimer)
    if (this.handle === h) this.handle = null
    const p = this.pending
    if (p) {
      clearTimeout(p.timer)
      this.pending = null
      p.resolve(this.viaFallback(p.command, p.payload) as unknown as Record<string, unknown>)
    }
    if (this.shuttingDown) return
    this.counters.failures++
    this.o.log.warn(`[python-worker] falla: ${reason}.${p ? ` Se reintenta '${p.command}' en modo proceso nuevo.` : ''}`)
    this.track(killTree([h.launcherPid, h.realPid]))
    const now = this.o.now()
    this.failureTimes = [...this.failureTimes.filter((t) => now - t < this.o.failureWindowMs), now]
    if (this.failureTimes.length >= this.o.maxFailures) {
      this.disabled = true
      this.o.log.warn(`[python-worker] ${this.failureTimes.length} fallas en ${Math.round(this.o.failureWindowMs / 60000)} minutos: `
        + 'se desactiva el proceso permanente por el resto de la sesión; todas las consultas usan el modo proceso nuevo (como antes).')
    }
    // Not restarted here: the next request starts a fresh one (and is itself answered by plan B meanwhile).
  }

  /** Runs after each completed request, i.e. only while the worker is idle. */
  private afterRequest(h: Handle): void {
    if (h.served >= this.o.maxRequests) this.recycleReason ??= `${h.served} pedidos atendidos`
    const now = this.o.now()
    const pid = h.realPid ?? h.launcherPid
    if (!this.recycleReason && pid && now - this.lastMemoryCheck >= this.o.memoryCheckIntervalMs) {
      this.lastMemoryCheck = now
      this.o.measureMemoryMb(pid).then((mb) => {
        if (mb !== null && mb > this.o.memoryCapMb && this.handle === h) {
          this.recycleReason ??= `memoria ${Math.round(mb)} MB > tope ${this.o.memoryCapMb} MB`
          if (!this.pending) this.recycle()
        }
      }, () => {})
    }
    if (this.recycleReason) this.recycle()
  }

  /** If the worker's .py files changed, restart it (now if idle, else right after the current request). */
  private checkCode(): void {
    if (!this.o.watchDirs.length) return
    const now = this.o.now()
    if (now - this.lastCodeCheck < this.o.watchIntervalMs) return
    this.lastCodeCheck = now
    const sig = codeSignature(this.o.watchDirs)
    if (sig === this.codeSig) return
    this.codeSig = sig
    if (!this.handle) return // the next start loads the new code anyway
    this.recycleReason ??= 'cambió el código Python'
    if (!this.pending) this.recycle()
  }

  /** Planned restart while idle: stop the current worker gracefully and start a new one right away. */
  private recycle(): void {
    const reason = this.recycleReason
    const h = this.handle
    this.recycleReason = null
    if (!h || this.pending) return
    this.counters.recycles++
    this.o.log.info(`[python-worker] reinicio planificado (${reason}).`)
    this.handle = null
    this.track(this.stop(h))
    this.start()
  }

  /** Graceful stop of one worker: close stdin, wait up to the grace period, then kill the whole tree regardless. */
  private async stop(h: Handle): Promise<void> {
    h.finished = true
    clearTimeout(h.readyTimer)
    if (this.handle === h) this.handle = null
    const p = this.pending
    if (p) {
      clearTimeout(p.timer)
      this.pending = null
      p.resolve(this.viaFallback(p.command, p.payload) as unknown as Record<string, unknown>)
    }
    try { h.proc.stdin?.end() } catch { /* already closed */ }
    await Promise.race([h.exitPromise, new Promise((r) => setTimeout(r, this.o.shutdownGraceMs))])
    await killTree([h.launcherPid, h.realPid])
  }

  private track(p: Promise<void>): void {
    this.stopping.add(p)
    p.finally(() => this.stopping.delete(p))
  }

  /** Node is exiting: nothing async can run any more, so kill the tree synchronously. */
  private killNowSync(): void {
    const h = this.handle
    if (h && !h.exited) killTreeSync([h.launcherPid, h.realPid])
  }
}
