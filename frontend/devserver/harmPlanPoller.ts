// Computes the cue plan of a track PHA analysed, as soon as Rekordbox has its grid: without this a Discover import
// stayed forever "analyzed, no plan" (nothing in the app ever ran the plan batch).
//
// Cheap check every tick, reading only JSON files: a Registry entry with a Rekordbox ContentID, whose analysis stored
// vocal scores, that Rekordbox is done with, and that has no plan record. A track mate added to Rekordbox by hand has no
// Registry entry, so whenever an analysis finishes the script is also asked once which tracks are still without a plan
// (--list). Only then it spawns scripts/product/harm_plan_new_v1.py (read-only on Rekordbox), one process per track. A track
// is tried once per server run; one that could not get a plan yet goes to the back of the line, so it never holds up the others.
//
// Several tracks are calculated at once: each process does the heavy audio half without any lock and only its short plan
// step waits for the batch lock, so an answer given meanwhile is not blocked for long. How many is set by one core left free
// and by the memory there is; they run below normal priority, so whatever plays does not cut. A track the person opens goes
// first and, if it is already being calculated, is not started again.
//
// Out-of-date plans are brought up to date too (2026-12-23): the track the person has open goes FIRST (prioritize()), and the
// new music's stale plans wait at the back of the line (--list's "stale"). The library that already existed is only recalculated
// when opened (scripts/product/recalc_baseline_v1.py). Nothing here ever writes Rekordbox. The queue is worked out from the plans
// themselves, so closing the app loses nothing.
import { execFile } from 'node:child_process'
import { availableParallelism, constants, freemem, setPriority } from 'node:os'
import type { Middleware } from './middleware'
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { REPO_ROOT } from './paths'

const DEFAULT_PYTHON_REKORDBOX_AUDIT = join(REPO_ROOT, '.venv-rekordbox-audit', 'Scripts', 'python.exe')
const DEFAULT_SCRIPT = join(REPO_ROOT, 'scripts', 'product', 'harm_plan_new_v1.py')
const DEFAULT_INTERVAL_MS = 45 * 1000
/** How often --list is asked again without a new analysis: a plan goes stale when the grid or PHA changes. */
const RELIST_MS = 10 * 60 * 1000
// Measured 2026-12-26: one cold calculation peaks at 1.6 to 2.3 GB. Never more than 4, and always a core left free.
const RUN_BYTES = 2.5 * 1024 ** 3
const SPARE_BYTES = 3 * 1024 ** 3
const MAX_RUNS = 4
/** A run this young has not taken its memory yet, so what is free does not show it. */
const GROWING_MS = 60_000
const STAGE_PREFIX = 'PHA_STAGE '

export interface HarmPlanPollerOptions {
  dataDir?: string
  registryPath?: string
  pythonPath?: string
  script?: string
  intervalMs?: number
  timeoutMs?: number
  /** Called with how many tracks got a plan, so screens that list them know to re-fetch. */
  onPlanned?: (count: number) => void
  /** How many at once, whatever the machine has (tests). */
  maxRuns?: number
}

export interface PlanRunResult {
  computed: string[]
  failed: { contentId: string; reason: string }[]
  waiting: { contentId: string; reason: string | null }[]
}

/** A real step of a calculation (scripts/product/plan_stages_v1.py): how long it took, or has been taking. */
interface RunStage {
  stage: string
  seconds: number
  running: boolean
}

type Steps = Map<string, { startedAt: number; seconds: number | null }>

export interface RecalcStatus {
  /** The tracks being calculated now. */
  running: string[]
  /** Waiting for their turn, next one first. */
  queued: string[]
  /** What each running calculation has really done so far. */
  stages: Record<string, RunStage[]>
  /** The tracks that were waiting together: how many are done, and - after 3, from the real pace - how long is left. */
  batch: { done: number; total: number; secondsLeft: number | null } | null
  /** Runs finished so far: the screen re-reads its list when it grows. */
  finished: number
  /** Tracks asked for that did not get a plan, and why. */
  failed: Record<string, string>
}

export class HarmPlanPoller {
  private readonly dataDir: string
  private readonly registryPath: string
  private readonly options: HarmPlanPollerOptions
  private readonly tried = new Set<string>()
  /** Tracks that did not get a plan last time, oldest first: looked at again after all the others. */
  private deferred: string[] = []
  /** What --list answered, and the finished analyses it was asked about. */
  private listed: string[] = []
  private listedFor = ''
  private listedAt = 0
  private stale: string[] = []
  /** Opened in the screen: before anything else, even if already tried. */
  private urgent: string[] = []
  private startedAt = new Map<string, number>()
  private readonly running = new Map<string, Steps>()
  /** Asked to be calculated again while running: something it reads changed (the person saved its sections). */
  private readonly again = new Set<string>()
  private batch: { ids: Set<string>; done: Set<string>; startedAt: number } | null = null
  private finished = 0
  private readonly failed: Record<string, string> = {}
  private timer: ReturnType<typeof setInterval> | null = null
  private ticking = false

  constructor(options: HarmPlanPollerOptions = {}) {
    this.options = options
    this.dataDir = options.dataDir ?? process.env.PHA_QUEUE_DIR ?? join(REPO_ROOT, 'data')
    this.registryPath = options.registryPath ?? join(this.dataDir, 'track_registry.json')
  }

  start(): void {
    if (process.env.PHA_TEST_RUN === '1') return // tests drive tick() themselves, with their own folders
    this.timer = setInterval(() => void this.tick(), this.options.intervalMs ?? DEFAULT_INTERVAL_MS)
  }

  stop(): void {
    if (this.timer) clearInterval(this.timer)
    this.timer = null
  }

  /** The screen opened this track and its plan is missing or out of date: it goes first. ``again``: what the plan reads has
   *  just changed, so a calculation already under way is followed by another one. */
  prioritize(contentId: string, again = false): RecalcStatus {
    delete this.failed[contentId]
    if (this.running.has(contentId)) {
      if (again) this.again.add(contentId)
    } else if (!this.urgent.includes(contentId)) this.urgent = [contentId, ...this.urgent]
    if (this.timer) void this.tick()
    return this.status()
  }

  status(): RecalcStatus {
    const now = Date.now()
    const stages: Record<string, RunStage[]> = {}
    for (const [id, steps] of this.running) {
      stages[id] = [...steps].map(([stage, t]) => ({ stage, seconds: t.seconds ?? Math.round((now - t.startedAt) / 100) / 10, running: t.seconds === null }))
    }
    let batch: RecalcStatus['batch'] = null
    if (this.batch) {
      const done = this.batch.done.size
      const total = this.batch.ids.size
      const secondsLeft = done >= 3 && total > done ? Math.round((((now - this.batch.startedAt) / done) * (total - done)) / 1000) : null
      batch = { done, total, secondsLeft }
    }
    const queued = this.candidates().filter((id) => !this.running.has(id))
    return { running: [...this.running.keys()], queued, stages, batch, finished: this.finished, failed: { ...this.failed } }
  }

  /** ContentIDs waiting for a run, the next one first: opened ones, then tracks without a plan, then stale ones. */
  candidates(): string[] {
    // the listed ones first: they are what the screen shows as a system error; a Registry one may be a duplicate the script skips
    const all = [...new Set([...this.listed.filter((id) => this.needsPlan(id)), ...this.fromRegistry()])]
    const missing = [...all.filter((id) => !this.deferred.includes(id)), ...this.deferred.filter((id) => all.includes(id))]
    const stale = this.stale.filter((id) => !this.tried.has(id) && !missing.includes(id))
    return [...new Set([...this.urgent, ...missing, ...stale])]
  }

  private hasRecord(contentId: string): boolean {
    return existsSync(join(this.dataDir, 'harm_plans', `${contentId}.json`))
  }

  private needsPlan(contentId: string): boolean {
    return !this.tried.has(contentId) && !this.hasRecord(contentId)
  }

  private fromRegistry(): string[] {
    let tracks: Record<string, unknown>
    try {
      tracks = (JSON.parse(readFileSync(this.registryPath, 'utf-8')) as { tracks?: Record<string, unknown> }).tracks ?? {}
    } catch {
      return []
    }
    const out: string[] = []
    for (const raw of Object.values(tracks)) {
      const entry = raw as {
        rekordbox?: { content_id?: string | null }
        analysis?: { track_id?: string | null }
        discover_classification?: { rekordbox_status?: string | null }
      }
      const contentId = entry.rekordbox?.content_id
      const trackId = entry.analysis?.track_id
      if (!contentId || !trackId || !/^[\w.-]+$/.test(trackId) || !/^\w+$/.test(contentId)) continue
      if (entry.discover_classification?.rekordbox_status === 'sent_pending_analysis') continue
      if (!this.needsPlan(contentId)) continue
      if (!existsSync(join(this.dataDir, 'new_library_analysis', trackId, 'vocal_native.json'))) continue
      out.push(contentId)
    }
    return out
  }

  /** One line per finished analysis (summary.json is written last): it changes when there is something new to ask about. */
  private finishedAnalyses(): string {
    const root = join(this.dataDir, 'new_library_analysis')
    try {
      return readdirSync(root)
        .filter((name) => existsSync(join(root, name, 'vocal_native.json')) && existsSync(join(root, name, 'summary.json')))
        .map((name) => `${name}:${statSync(join(root, name, 'summary.json')).mtimeMs}`)
        .join('|')
    } catch {
      return ''
    }
  }

  private async refreshList(): Promise<void> {
    const signature = this.finishedAnalyses()
    const newAnalysis = !!signature && signature !== this.listedFor
    // a data folder without plans has nothing that can go stale (and a test's empty folder must never start a run)
    const due = existsSync(join(this.dataDir, 'harm_plans')) && Date.now() - this.listedAt >= RELIST_MS
    if (!newAnalysis && !due) return
    const answer = await this.spawn<{ ok?: boolean; pending?: string[]; stale?: string[] }>(['--list'])
    if (!answer?.ok || !Array.isArray(answer.pending)) return // asked again on the next tick
    this.listed = answer.pending.filter((id) => /^\w+$/.test(id))
    this.stale = (answer.stale ?? []).filter((id) => /^\w+$/.test(id))
    for (const id of this.stale) this.tried.delete(id) // it can go stale again after an earlier run
    this.listedFor = signature
    this.listedAt = Date.now()
  }

  private defer(contentId: string): void {
    this.deferred = [...this.deferred.filter((id) => id !== contentId), contentId]
  }

  /** How many more calculations may start now: one always may. */
  private freeSlots(urgent: boolean): number {
    const n = this.running.size
    const cap = this.options.maxRuns ?? Math.max(1, Math.min(MAX_RUNS, availableParallelism() - 1))
    const growing = [...this.startedAt.values()].filter((at) => Date.now() - at < GROWING_MS).length
    const byMemory = this.options.maxRuns === undefined ? Math.floor((freemem() - SPARE_BYTES) / RUN_BYTES) - growing : cap
    const free = Math.max(0, Math.min(cap + (urgent ? 1 : 0) - n, byMemory)) // an opened track may take one more
    return n === 0 ? Math.max(1, free) : free
  }

  /** Starts as many waiting tracks as there is room for. Resolves with the first one started, once it is done. */
  async tick(): Promise<PlanRunResult | null> {
    if (this.ticking) return null
    this.ticking = true
    const started: Promise<PlanRunResult | null>[] = []
    try {
      if (this.urgent.length === 0) await this.refreshList() // an opened track never waits for the list
      const waiting = this.candidates().filter((id) => !this.running.has(id))
      if (waiting.length > 0) {
        this.batch ??= { ids: new Set(), done: new Set(), startedAt: Date.now() }
        for (const id of [...this.running.keys(), ...waiting]) this.batch.ids.add(id)
      }
      const room = this.freeSlots(this.urgent.length > 0)
      for (const id of waiting.slice(0, room)) started.push(this.calculate(id))
    } finally {
      this.ticking = false
    }
    return started[0] ?? null
  }

  private async calculate(contentId: string): Promise<PlanRunResult | null> {
    const asked = this.urgent.includes(contentId)
    this.urgent = this.urgent.filter((id) => id !== contentId)
    const steps: Steps = new Map()
    this.running.set(contentId, steps)
    this.startedAt.set(contentId, Date.now())
    let result: PlanRunResult | null = null
    try {
      result = await this.run(contentId, steps, !asked)
    } finally {
      this.running.delete(contentId)
      this.startedAt.delete(contentId)
      this.settle(contentId, result, asked)
    }
    if (result && this.timer) void this.tick() // the freed place is taken at once
    return result
  }

  private settle(contentId: string, result: PlanRunResult | null, asked: boolean): void {
    const again = this.again.delete(contentId)
    // A run that failed as a whole (no interpreter, a locked batch) is tried again, after the other tracks.
    if (!result) {
      this.defer(contentId)
      if (asked) this.urgent = [...this.urgent, contentId]
      this.batch?.ids.delete(contentId)
    } else {
      this.finished += 1
      this.tried.add(contentId)
      this.stale = this.stale.filter((id) => id !== contentId)
      this.batch?.done.add(contentId)
      for (const f of result.failed) {
        console.warn(`[pha] no plan for ${f.contentId}: ${f.reason}`)
        this.failed[f.contentId] = f.reason
      }
      // A track Rekordbox has not analysed yet must be looked at again later.
      for (const w of result.waiting) {
        this.tried.delete(w.contentId)
        this.defer(w.contentId)
        this.batch?.ids.delete(w.contentId)
        this.batch?.done.delete(w.contentId)
        if (asked) this.failed[w.contentId] = w.reason ?? ''
      }
      if (again) this.urgent = [contentId, ...this.urgent]
      if (result.computed.length > 0) this.options.onPlanned?.(result.computed.length)
    }
    if (this.batch && this.running.size === 0 && [...this.batch.ids].every((id) => this.batch?.done.has(id))) this.batch = null
  }

  private async run(contentId: string, steps: Steps, background: boolean): Promise<PlanRunResult | null> {
    const refresh = this.hasRecord(contentId) ? ['--refresh'] : []
    let rest = ''
    const onStderr = (chunk: string) => {
      const lines = (rest + chunk).split('\n')
      rest = lines.pop() ?? ''
      for (const line of lines) {
        if (!line.startsWith(STAGE_PREFIX)) continue
        try {
          const step = JSON.parse(line.slice(STAGE_PREFIX.length)) as { stage?: unknown; state?: unknown; seconds?: unknown }
          if (typeof step.stage !== 'string') continue
          if (step.state === 'start') steps.set(step.stage, { startedAt: Date.now(), seconds: null })
          else if (step.state === 'done') steps.set(step.stage, { startedAt: Date.now(), seconds: Number(step.seconds) || 0 })
        } catch {
          // a line cut short or not ours
        }
      }
    }
    const parsed = await this.spawn<PlanRunResult & { ok?: boolean }>(['--content-id', contentId, ...refresh], { onStderr, background })
    return parsed?.ok ? parsed : null
  }

  /** harm_plan_new_v1.py with these arguments: the JSON on its last line, or null if the run failed. */
  private spawn<T>(args: string[], how: { onStderr?: (chunk: string) => void; background?: boolean } = {}): Promise<T | null> {
    return new Promise((resolve) => {
      const child = execFile(
        this.options.pythonPath ?? DEFAULT_PYTHON_REKORDBOX_AUDIT,
        [this.options.script ?? DEFAULT_SCRIPT, ...args],
        { cwd: REPO_ROOT, timeout: this.options.timeoutMs ?? 15 * 60 * 1000, maxBuffer: 16 * 1024 * 1024, windowsHide: true },
        (err, stdout) => {
          if (err || !stdout) return resolve(null)
          try {
            resolve(JSON.parse(stdout.trim().split('\n').pop() ?? '') as T)
          } catch {
            resolve(null)
          }
        },
      )
      // below normal: its own children inherit it, and whatever is playing goes first
      if (how.background && child.pid) {
        try {
          setPriority(child.pid, constants.priority.PRIORITY_BELOW_NORMAL)
        } catch {
          // already gone
        }
      }
      if (how.onStderr) child.stderr?.on('data', (chunk) => how.onStderr?.(String(chunk)))
    })
  }
}

const RECALC_PATH = '/api/rekordbox-review/recalculate'
const STATUS_PATH = '/api/rekordbox-review/recalc-status'

/** POST recalculate {contentId}: that track goes first. GET recalc-status: what is being calculated. Neither writes anything. */
export function recalcRoutes(poller: HarmPlanPoller): Middleware {
  return async (req, res, next) => {
    const path = (req.url ?? '').split('?')[0]
    if (path !== RECALC_PATH && path !== STATUS_PATH) return next()
    const send = (status: number, body: unknown) => {
      res.statusCode = status
      res.setHeader('Content-Type', 'application/json; charset=utf-8')
      res.end(JSON.stringify(body))
    }
    if (path === STATUS_PATH && req.method === 'GET') return send(200, { ok: true, ...poller.status() })
    if (path !== RECALC_PATH || req.method !== 'POST') return send(405, { ok: false, error: 'METHOD' })
    let contentId: unknown
    let again: unknown
    try {
      let raw = ''
      for await (const chunk of req) {
        raw += chunk
        if (raw.length > 4096) break
      }
      ;({ contentId, again } = JSON.parse(raw) as { contentId?: unknown; again?: unknown })
    } catch {
      contentId = undefined
    }
    if (typeof contentId !== 'string' || !/^\w{1,64}$/.test(contentId)) return send(400, { ok: false, error: 'BAD_KEY' })
    send(200, { ok: true, ...poller.prioritize(contentId, again === true) })
  }
}
