// Computes the cue plan of a track PHA analysed, as soon as Rekordbox has its grid: without this a Discover import
// stayed forever "analyzed, no plan" (nothing in the app ever ran the plan batch).
//
// Cheap check every tick, reading only JSON files: a Registry entry with a Rekordbox ContentID, whose analysis stored
// vocal scores, that Rekordbox is done with, and that has no plan record. A track mate added to Rekordbox by hand has no
// Registry entry, so whenever an analysis finishes the script is also asked once which tracks are still without a plan
// (--list). Only then it spawns scripts/product/harm_plan_new_v1.py (read-only on Rekordbox). One track per run, so the
// batch lock is held for one track only and an answer given in Review meanwhile is not blocked for long. A track is tried
// once per server run; one that could not get a plan yet goes to the back of the line, so it never holds up the others.
import { execFile } from 'node:child_process'
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { REPO_ROOT } from './paths'

const DEFAULT_PYTHON_REKORDBOX_AUDIT = join(REPO_ROOT, '.venv-rekordbox-audit', 'Scripts', 'python.exe')
const DEFAULT_SCRIPT = join(REPO_ROOT, 'scripts', 'product', 'harm_plan_new_v1.py')
const DEFAULT_INTERVAL_MS = 45 * 1000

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

  /** ContentIDs that should have a plan and have none, not yet tried in this server run; the next one first. */
  candidates(): string[] {
    // the listed ones first: they are what the screen shows as a system error; a Registry one may be a duplicate the script skips
    const all = [...new Set([...this.listed.filter((id) => this.needsPlan(id)), ...this.fromRegistry()])]
    return [...all.filter((id) => !this.deferred.includes(id)), ...this.deferred.filter((id) => all.includes(id))]
  }

  private needsPlan(contentId: string): boolean {
    return !this.tried.has(contentId) && !existsSync(join(this.dataDir, 'harm_plans', `${contentId}.json`))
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
    if (!signature || signature === this.listedFor) return
    const answer = await this.spawn<{ ok?: boolean; pending?: string[] }>(['--list'])
    if (!answer?.ok || !Array.isArray(answer.pending)) return // asked again on the next tick
    this.listed = answer.pending.filter((id) => /^\w+$/.test(id))
    this.listedFor = signature
  }

  private defer(contentId: string): void {
    this.deferred = [...this.deferred.filter((id) => id !== contentId), contentId]
  }

  async tick(): Promise<PlanRunResult | null> {
    if (this.ticking) return null
    this.ticking = true
    try {
      await this.refreshList()
      const [contentId] = this.candidates()
      if (!contentId) return null
      const result = await this.run(contentId)
      // A run that failed as a whole (no interpreter, a locked batch) is tried again, after the other tracks.
      if (!result) {
        this.defer(contentId)
        return null
      }
      this.tried.add(contentId)
      for (const f of result.failed) console.warn(`[pha] no plan for ${f.contentId}: ${f.reason}`)
      // A track Rekordbox has not analysed yet must be looked at again later.
      for (const w of result.waiting) {
        this.tried.delete(w.contentId)
        this.defer(w.contentId)
      }
      if (result.computed.length > 0) this.options.onPlanned?.(result.computed.length)
      return result
    } finally {
      this.ticking = false
    }
  }

  private async run(contentId: string): Promise<PlanRunResult | null> {
    const parsed = await this.spawn<PlanRunResult & { ok?: boolean }>(['--content-id', contentId])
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
