// Local dev-only proxy for the Settings "import a Rekordbox playlist into
// the Mix Trainer" job: registers each track in a real, user-picked
// Rekordbox playlist into the Track Registry, syncs its real anlz/waveform
// facts, and (for whatever ends up eligible) runs the 5 real export
// scripts. Same "spawn the project's own Python process, poll a status
// endpoint" shape as analysisProxyPlugin.ts, generalized to a SEQUENTIAL
// QUEUE of tracks instead of one run, with state PERSISTED TO DISK (not
// just kept in memory) so it survives even a dev server restart, not only
// browser navigation (which already survives for free - the queue runs in
// this Node process, never the browser tab).
//
// Pause only ever takes effect BETWEEN tracks, never mid-track - so a
// track whose persisted status is still "in_progress" can only mean the
// process actually died while working on it (killed/crashed), never a
// normal pause. That's the exact signal the Settings UI uses to show the
// "keep what's done so far, or cancel everything" prompt before doing
// anything else.
import type { Plugin } from 'vite'
import type { Middleware } from './middleware'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, renameSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { tmpdir } from 'node:os'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import { REPO_ROOT } from './paths'

const execFileAsync = promisify(execFile)

export interface BackfillOptions {
  /** Where scripts/ and data/ are looked up; tests point it at a temp folder with stand-in scripts. */
  repoRoot?: string
  pythonMain?: string
  pythonRekordbox?: string
}

function paths(o: BackfillOptions) {
  const root = o.repoRoot ?? REPO_ROOT
  const product = (name: string) => join(root, 'scripts', 'product', name)
  return {
    ROOT: root,
    PYTHON_MAIN: o.pythonMain ?? join(root, '.venv', 'Scripts', 'python.exe'),
    PYTHON_REKORDBOX: o.pythonRekordbox ?? join(root, '.venv-rekordbox-audit', 'Scripts', 'python.exe'),
    JOB_STATE_PATH: join(root, 'data', 'library_backfill_job.json'),
    LIST_PLAYLISTS_SCRIPT: join(root, 'scripts', 'rekordbox_readers', 'list_playlists_v1.py'),
    REGISTER_SCRIPT: product('register_rekordbox_track_v1.py'),
    EXPORT_BEATGRID_SCRIPT: product('export_beatgrid_from_rekordbox_pqtz_v1.py'),
    EXPORT_HALF_QUAD_SCRIPT: product('export_half_quadrature_grid_from_rekordbox_pqtz_v1.py'),
    EXPORT_QUAD_SCRIPT: product('export_quadrature_grid_from_rekordbox_pqtz_v1.py'),
    EXPORT_PSSI_SCRIPT: product('export_pssi_boundaries_from_rekordbox_pqtz_v1.py'),
    EXPORT_WAVEFORM_SCRIPT: product('export_rekordbox_waveform_for_new_library_v1.py'),
  }
}

// one job per server process: createLibraryBackfillApi() sets where it runs
let P = paths({})

const STEP_TIMEOUT_MS = 5 * 60 * 1000 // generous - real steps observed at 1-25s each

type TrackStatus = 'pending' | 'in_progress' | 'eligible' | 'not_eligible' | 'failed'

interface QueueEntry {
  contentId: string
  folderPath: string
  title: string | null
  artist: string | null
  pathExists: boolean
  sourcePlaylist: string
  status: TrackStatus
  detail?: string
}

type JobStatus = 'idle' | 'running' | 'paused' | 'done'

interface JobState {
  status: JobStatus
  playlistNames: string[]
  queue: QueueEntry[]
  currentIndex: number
  startedAt: string | null
  updatedAt: string
  pauseMessage?: string
}

function emptyState(): JobState {
  return { status: 'idle', playlistNames: [], queue: [], currentIndex: 0, startedAt: null, updatedAt: new Date().toISOString() }
}

function readState(): JobState {
  if (!existsSync(P.JOB_STATE_PATH)) return emptyState()
  try {
    return JSON.parse(readFileSync(P.JOB_STATE_PATH, 'utf-8')) as JobState
  } catch {
    return emptyState()
  }
}

// Atomic write: temp file, then rename over the real path - same discipline
// as trackRegistryStore.ts's writeRegistry().
function writeState(state: JobState): void {
  state.updatedAt = new Date().toISOString()
  const dir = dirname(P.JOB_STATE_PATH)
  if (!existsSync(dir)) mkdirSync(dir, { recursive: true })
  const tmpDir = mkdtempSync(join(tmpdir(), 'library-backfill-'))
  const tmpPath = join(tmpDir, 'job.json.tmp')
  writeFileSync(tmpPath, JSON.stringify(state, null, 2), 'utf-8')
  renameSync(tmpPath, P.JOB_STATE_PATH)
}

// In-memory only, never persisted: whether THIS process currently has an
// async loop actively driving the queue. Persisted status alone can't tell
// "genuinely processing right now" apart from "said running last time, but
// whatever was doing it is gone" (crash/restart) - only this flag can, so
// it's exactly what /status uses to compute awaitingResumeDecision.
let loopActive = false
let pauseRequested = false

async function runStep(python: string, script: string, args: string[]): Promise<{ ok: boolean; stdout: string; stderr: string; dbLocked: boolean }> {
  try {
    const { stdout, stderr } = await execFileAsync(python, [script, ...args], { cwd: P.ROOT, timeout: STEP_TIMEOUT_MS, maxBuffer: 64 * 1024 * 1024 })
    return { ok: true, stdout, stderr, dbLocked: false }
  } catch (err) {
    const e = err as { stderr?: string; stdout?: string; message?: string }
    const stderr = String(e?.stderr ?? e?.message ?? err)
    const dbLocked = /database is locked/i.test(stderr)
    return { ok: false, stdout: String(e?.stdout ?? ''), stderr, dbLocked }
  }
}

async function processOneTrack(state: JobState, index: number): Promise<'ok' | 'db_locked'> {
  const entry = state.queue[index]
  if (!entry) return 'ok'
  entry.status = 'in_progress'
  writeState(state)

  const registerArgs = ['--content-id', entry.contentId, '--folder-path', entry.folderPath, '--playlist-name', entry.sourcePlaylist]
  if (entry.title) registerArgs.push('--title', entry.title)
  if (entry.artist) registerArgs.push('--artist', entry.artist)
  if (!entry.pathExists) registerArgs.push('--path-missing')

  const registerResult = await runStep(P.PYTHON_REKORDBOX, P.REGISTER_SCRIPT, registerArgs)
  if (!registerResult.ok) {
    if (registerResult.dbLocked) return 'db_locked'
    entry.status = 'failed'
    entry.detail = registerResult.stderr.slice(0, 500)
    writeState(state)
    return 'ok'
  }

  type RegisterOutput = {
    analysisTrackId?: string
    rekordboxSync?: { status?: string; imported_status?: string; anlz_available?: boolean; waveform_usable?: boolean }
  }
  let parsed = null as RegisterOutput | null
  try {
    parsed = JSON.parse(registerResult.stdout) as RegisterOutput
  } catch {
    // fall through - handled by the !sync check below
  }
  const sync = parsed?.rekordboxSync
  if (sync?.status === 'DB_UNAVAILABLE') return 'db_locked'
  const eligible = sync?.imported_status === 'IMPORTED' && sync?.anlz_available === true && sync?.waveform_usable === true
  if (!eligible) {
    entry.status = 'not_eligible'
    entry.detail = sync ? `imported=${sync.imported_status} anlz=${sync.anlz_available} waveform=${sync.waveform_usable}` : 'unexpected register output'
    writeState(state)
    return 'ok'
  }

  const exportSteps: Array<{ python: string; script: string }> = [
    { python: P.PYTHON_REKORDBOX, script: P.EXPORT_BEATGRID_SCRIPT },
    { python: P.PYTHON_MAIN, script: P.EXPORT_HALF_QUAD_SCRIPT },
    { python: P.PYTHON_MAIN, script: P.EXPORT_QUAD_SCRIPT },
    { python: P.PYTHON_REKORDBOX, script: P.EXPORT_PSSI_SCRIPT },
    { python: P.PYTHON_REKORDBOX, script: P.EXPORT_WAVEFORM_SCRIPT },
  ]
  // The registry entry's own analysis id: the ContentID for a track registered by this job, but a New Library sha
  // id or legacy Trainer slug when the same audio file was already registered (register_rekordbox_track_v1 never
  // duplicates a file) - the Trainer looks its artifacts up by that id, so export under it.
  const exportTrackId = parsed?.analysisTrackId || entry.contentId
  for (const step of exportSteps) {
    const result = await runStep(step.python, step.script, ['--track-id', exportTrackId])
    if (!result.ok) {
      if (result.dbLocked) return 'db_locked'
      entry.status = 'failed'
      entry.detail = result.stderr.slice(0, 500)
      writeState(state)
      return 'ok'
    }
  }

  entry.status = 'eligible'
  writeState(state)
  return 'ok'
}

async function runLoop(): Promise<void> {
  if (loopActive) return
  loopActive = true
  try {
    // eslint-disable-next-line no-constant-condition
    while (true) {
      const state = readState()
      if (state.status !== 'running') break
      if (pauseRequested) {
        state.status = 'paused'
        writeState(state)
        pauseRequested = false
        break
      }
      let idx = state.currentIndex
      while (idx < state.queue.length && state.queue[idx]?.status !== 'pending' && state.queue[idx]?.status !== 'in_progress') idx++
      if (idx >= state.queue.length) {
        state.status = 'done'
        state.currentIndex = idx
        writeState(state)
        break
      }
      state.currentIndex = idx
      const outcome = await processOneTrack(state, idx)
      if (outcome === 'db_locked') {
        const fresh = readState()
        fresh.status = 'paused'
        fresh.pauseMessage = 'Cerrá Rekordbox para continuar - hay un track esperando.'
        writeState(fresh)
        break
      }
      // loop continues: next iteration re-reads state and re-checks
      // status/pauseRequested before touching the next track - this is
      // the "pause only between tracks" boundary.
    }
  } finally {
    loopActive = false
  }
}

/** This plugin's request handler, independent of Vite: devserver/phaApi.ts chains it with the others, for the
 * Vite dev server and for PHA's own server alike. */
export function createLibraryBackfillApi(options: BackfillOptions = {}): Middleware {
  P = paths(options)
  return async (req, res, next) => {
    if (!req.url) return next()
    const reqUrl = new URL(req.url, 'http://localhost')
    const sendJson = (status: number, body: unknown) => {
      res.statusCode = status
      res.setHeader('Content-Type', 'application/json')
      res.end(JSON.stringify(body))
    }

    if (reqUrl.pathname === '/api/library-backfill/playlists' && req.method === 'GET') {
      try {
        const { stdout } = await execFileAsync(P.PYTHON_REKORDBOX, [P.LIST_PLAYLISTS_SCRIPT, '--json'], { cwd: P.ROOT, timeout: 15000 })
        sendJson(200, JSON.parse(stdout))
      } catch (err) {
        const e = err as { stderr?: string; message?: string }
        sendJson(500, { error: 'list_playlists_failed', detail: String(e?.stderr ?? e?.message ?? err) })
      }
      return
    }

    if (reqUrl.pathname === '/api/library-backfill/status' && req.method === 'GET') {
      const state = readState()
      const awaitingResumeDecision = state.status === 'running' && !loopActive
      sendJson(200, { ...state, awaitingResumeDecision })
      return
    }

    if (reqUrl.pathname === '/api/library-backfill/start' && req.method === 'POST') {
      let body: Record<string, unknown>
      try {
        let raw = ''
        for await (const chunk of req) raw += chunk
        body = raw ? (JSON.parse(raw) as Record<string, unknown>) : {}
      } catch {
        sendJson(400, { error: 'invalid_json_body' })
        return
      }
      const playlistNames = Array.isArray(body.playlistNames) ? body.playlistNames.map((n) => String(n)).filter(Boolean) : []
      if (playlistNames.length === 0) {
        sendJson(400, { error: 'missing_playlistNames' })
        return
      }
      const existing = readState()
      if (existing.status === 'running' || existing.status === 'paused') {
        sendJson(409, { error: 'job_already_in_progress', state: existing })
        return
      }

      // Resolve every selected playlist and merge into one queue,
      // deduped by contentId - a track present in more than one
      // selected playlist is only ever processed once.
      const queue: QueueEntry[] = []
      const seenContentIds = new Set<string>()
      for (const playlistName of playlistNames) {
        let resolved: { status: string; entries?: Array<{ status: string; content_id: string; folder_path: string; title: string; artist: string; path_exists: boolean }> }
        try {
          const { stdout } = await execFileAsync(P.PYTHON_REKORDBOX, [P.LIST_PLAYLISTS_SCRIPT, '--playlist-name', playlistName, '--json'], { cwd: P.ROOT, timeout: 15000 })
          resolved = JSON.parse(stdout) as typeof resolved
        } catch (err) {
          const e = err as { stderr?: string; message?: string }
          sendJson(500, { error: 'resolve_playlist_failed', detail: `${playlistName}: ${String(e?.stderr ?? e?.message ?? err)}` })
          return
        }
        if (resolved.status !== 'PLAYLIST_OK') {
          sendJson(400, { error: 'playlist_not_found', status: resolved.status, playlistName })
          return
        }
        for (const e of resolved.entries ?? []) {
          if (e.status !== 'ENTRY_OK' || seenContentIds.has(e.content_id)) continue
          seenContentIds.add(e.content_id)
          queue.push({
            contentId: e.content_id,
            folderPath: e.folder_path,
            title: e.title || null,
            artist: e.artist || null,
            pathExists: e.path_exists,
            sourcePlaylist: playlistName,
            status: 'pending' as TrackStatus,
          })
        }
      }

      const state: JobState = {
        status: 'running',
        playlistNames,
        queue,
        currentIndex: 0,
        startedAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
      }
      writeState(state)
      pauseRequested = false
      void runLoop()
      sendJson(202, state)
      return
    }

    if (reqUrl.pathname === '/api/library-backfill/pause' && req.method === 'POST') {
      pauseRequested = true
      sendJson(200, { ok: true })
      return
    }

    if (reqUrl.pathname === '/api/library-backfill/resume' && req.method === 'POST') {
      const state = readState()
      if (state.status !== 'paused') {
        sendJson(409, { error: 'job_not_paused', state })
        return
      }
      state.status = 'running'
      state.pauseMessage = undefined
      writeState(state)
      pauseRequested = false
      void runLoop()
      sendJson(200, state)
      return
    }

    // Manual reset (e.g. "cancel and pick a different playlist"), as
    // opposed to /resolve-interrupted which only ever fires from the
    // crash-recovery prompt. Only allowed when nothing is actively
    // running - a paused or finished job is always safe to reset since
    // pause never leaves a track mid-way; a running one must be paused
    // first so this can never race the loop's own writes.
    if (reqUrl.pathname === '/api/library-backfill/reset' && req.method === 'POST') {
      const state = readState()
      if (state.status === 'running') {
        sendJson(409, { error: 'job_running', state })
        return
      }
      writeState(emptyState())
      sendJson(200, { ok: true })
      return
    }

    if (reqUrl.pathname === '/api/library-backfill/resolve-interrupted' && req.method === 'POST') {
      let body: Record<string, unknown>
      try {
        let raw = ''
        for await (const chunk of req) raw += chunk
        body = raw ? (JSON.parse(raw) as Record<string, unknown>) : {}
      } catch {
        sendJson(400, { error: 'invalid_json_body' })
        return
      }
      const action = String(body.action ?? '')
      const state = readState()
      if (action === 'cancel_all') {
        writeState(emptyState())
        sendJson(200, { ok: true })
        return
      }
      if (action === 'keep') {
        const inProgress = state.queue.find((q) => q.status === 'in_progress')
        if (inProgress) inProgress.status = 'pending'
        state.status = 'running'
        writeState(state)
        pauseRequested = false
        void runLoop()
        sendJson(200, state)
        return
      }
      sendJson(400, { error: 'invalid_action' })
      return
    }

    next()
  }
}

export function libraryBackfillPlugin(): Plugin {
  return {
    name: 'pha-library-backfill-dev-proxy',
    configureServer(server) {
      server.middlewares.use(createLibraryBackfillApi())
    },
  }
}
