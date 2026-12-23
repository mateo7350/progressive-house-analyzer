// Computes the cue plan of a track PHA analysed, as soon as Rekordbox has its grid: without this a Discover import
// stayed forever "analyzed, no plan" (nothing in the app ever ran the plan batch).
//
// Cheap check every tick, reading only JSON files: a Registry entry with a Rekordbox ContentID, whose analysis stored
// vocal scores, that Rekordbox is done with, and that has no plan record. A track mate added to Rekordbox by hand has no
// Registry entry, so whenever an analysis finishes the script is also asked once which tracks are still without a plan
// (--list). Only then it spawns scripts/product/harm_plan_new_v1.py (read-only on Rekordbox). One track per run, so the
// batch lock is held for one track only and an answer given in Review meanwhile is not blocked for long. A track is tried
// once per server run; one that could not get a plan yet goes to the back of the line, so it never holds up the others.
//
// Out-of-date plans are brought up to date too (2026-12-23): the track the person has open goes FIRST (prioritize()), and the
// new music's stale plans wait at the back of the line (--list's "stale"). The library that already existed is only recalculated
// when opened (scripts/product/recalc_baseline_v1.py). Nothing here ever writes Rekordbox. The queue is worked out from the plans
// themselves, so closing the app loses nothing.
import { execFile } from 'node:child_process'
import type { Middleware } from './middleware'
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { REPO_ROOT } from './paths'

const DEFAULT_PYTHON_REKORDBOX_AUDIT = join(REPO_ROOT, '.venv-rekordbox-audit', 'Scripts', 'python.exe')
const DEFAULT_SCRIPT = join(REPO_ROOT, 'scripts', 'product', 'harm_plan_new_v1.py')
const DEFAULT_INTERVAL_MS = 45 * 1000
/** How often --list is asked again without a new analysis: a plan goes stale when the grid or PHA changes. */
const RELIST_MS = 10 * 60 * 1000

export interface HarmPlanPollerOptions {
  dataDir?: string
  registryPath?: string
  pythonPath?: string
  script?: string
  intervalMs?: number
  timeoutMs?: number
  /** Called with how many tracks got a plan, so screens that list them know to re-fetch. */
  onPlanned?: (count: number) => void
}

export interface PlanRunResult {
  computed: string[]
  failed: { contentId: string; reason: string }[]
  waiting: { contentId: string; reason: string | null }[]
}

export interface RecalcStatus {
  /** The track being calculated now. */
  running: string | null
  /** Asked for by the screen and waiting, next one first. */
  queued: string[]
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
  private running: string | null = null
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

  /** The screen opened this track and its plan is missing or out of date: it goes first. */
  prioritize(contentId: string): RecalcStatus {
    delete this.failed[contentId]
    if (contentId !== this.running && !this.urgent.includes(contentId)) this.urgent = [contentId, ...this.urgent]
    if (this.timer) void this.tick()
    return this.status()
  }

  status(): RecalcStatus {
    return { running: this.running, queued: [...this.urgent], finished: this.finished, failed: { ...this.failed } }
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

  async tick(): Promise<PlanRunResult | null> {
    if (this.ticking) return null
    this.ticking = true
    let ran: PlanRunResult | null = null
    try {
      if (this.urgent.length === 0) await this.refreshList() // an opened track never waits for the list
      const [contentId] = this.candidates()
      if (!contentId) return null
      this.running = contentId
      const asked = this.urgent.includes(contentId)
      this.urgent = this.urgent.filter((id) => id !== contentId)
      const result = await this.run(contentId)
      this.running = null
      // A run that failed as a whole (no interpreter, a locked batch) is tried again, after the other tracks.
      if (!result) {
        this.defer(contentId)
        if (asked) this.urgent = [...this.urgent, contentId]
        return null
      }
      ran = result
      this.finished += 1
      this.tried.add(contentId)
      this.stale = this.stale.filter((id) => id !== contentId)
      for (const f of result.failed) {
        console.warn(`[pha] no plan for ${f.contentId}: ${f.reason}`)
        this.failed[f.contentId] = f.reason
      }
      // A track Rekordbox has not analysed yet must be looked at again later.
      for (const w of result.waiting) {
        this.tried.delete(w.contentId)
        this.defer(w.contentId)
        if (asked) this.failed[w.contentId] = w.reason ?? ''
      }
      if (result.computed.length > 0) this.options.onPlanned?.(result.computed.length)
      return result
    } finally {
      this.running = null
      this.ticking = false
      if (ran && this.timer && this.urgent.length > 0) void this.tick()
    }
  }

  private async run(contentId: string): Promise<PlanRunResult | null> {
    const refresh = this.hasRecord(contentId) ? ['--refresh'] : []
    const parsed = await this.spawn<PlanRunResult & { ok?: boolean }>(['--content-id', contentId, ...refresh])
    return parsed?.ok ? parsed : null
  }

  /** harm_plan_new_v1.py with these arguments: the JSON on its last line, or null if the run failed. */
  private spawn<T>(args: string[]): Promise<T | null> {
    return new Promise((resolve) => {
      execFile(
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
    try {
      let raw = ''
      for await (const chunk of req) {
        raw += chunk
        if (raw.length > 4096) break
      }
      contentId = (JSON.parse(raw) as { contentId?: unknown }).contentId
    } catch {
      contentId = undefined
    }
    if (typeof contentId !== 'string' || !/^\w{1,64}$/.test(contentId)) return send(400, { ok: false, error: 'BAD_KEY' })
    send(200, { ok: true, ...poller.prioritize(contentId) })
  }
}
