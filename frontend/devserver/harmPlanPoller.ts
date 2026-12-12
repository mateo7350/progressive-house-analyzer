// Computes the cue plan of a track PHA analysed, as soon as Rekordbox has its grid: without this a Discover import
// stayed forever "analyzed, no plan" (nothing in the app ever ran the plan batch).
//
// Cheap check every tick, reading only JSON files: a Registry entry with a Rekordbox ContentID, whose analysis stored
// vocal scores, that Rekordbox is done with, and that has no plan record. Only then it spawns
// scripts/product/harm_plan_new_v1.py (read-only on Rekordbox). One track per run, so the batch lock is held for one
// track only and an answer given in Review meanwhile is not blocked for long. A track is tried once per server run.
import { execFile } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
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

  /** ContentIDs that should have a plan and have none, not yet tried in this server run. */
  candidates(): string[] {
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
      if (this.tried.has(contentId)) continue
      if (!existsSync(join(this.dataDir, 'new_library_analysis', trackId, 'vocal_native.json'))) continue
      if (existsSync(join(this.dataDir, 'harm_plans', `${contentId}.json`))) continue
      out.push(contentId)
    }
    return out
  }

  async tick(): Promise<PlanRunResult | null> {
    if (this.ticking) return null
    const [contentId] = this.candidates()
    if (!contentId) return null
    this.ticking = true
    try {
      const result = await this.run(contentId)
      // A run that failed as a whole (no interpreter, a locked batch) is tried again on the next tick.
      if (!result) return null
      this.tried.add(contentId)
      for (const f of result.failed) console.warn(`[pha] no plan for ${f.contentId}: ${f.reason}`)
      // A track Rekordbox has not analysed yet must be looked at again later.
      for (const w of result.waiting) this.tried.delete(w.contentId)
      if (result.computed.length > 0) this.options.onPlanned?.(result.computed.length)
      return result
    } finally {
      this.ticking = false
    }
  }

  private run(contentId: string): Promise<PlanRunResult | null> {
    const args = [this.options.script ?? DEFAULT_SCRIPT, '--content-id', contentId]
    return new Promise((resolve) => {
      execFile(
        this.options.pythonPath ?? DEFAULT_PYTHON_REKORDBOX_AUDIT,
        args,
        { cwd: REPO_ROOT, timeout: this.options.timeoutMs ?? 15 * 60 * 1000, maxBuffer: 16 * 1024 * 1024, windowsHide: true },
        (err, stdout) => {
          if (err || !stdout) return resolve(null)
          try {
            const parsed = JSON.parse(stdout.trim().split('\n').pop() ?? '') as PlanRunResult & { ok?: boolean }
            resolve(parsed.ok ? parsed : null)
          } catch {
            resolve(null)
          }
        },
      )
    })
  }
}
