// PHA's whole local API as ONE request handler, independent of Vite: the six APIs (Bandcamp/Subsonic, analysis,
// track registry, Discover, Rekordbox review) chained in the same order vite.config.ts used to
// register them as six plugins. The Vite dev server mounts it through phaApiPlugin(); PHA's own server (next step)
// mounts the very same handler, so there is a single version of every route.
import type { Plugin } from 'vite'
import type { Middleware, Next } from './middleware'
import { createAnalysisProxyApi } from './analysisProxyPlugin'
import { createBandcampProxyApi } from './bandcampProxyPlugin'
import { createDiscoverRecommendationsApi } from './discoverRecommendationsPlugin'
import { createFitAudioApi } from './fitAudio'
import { createFitTracksApi, markedTracks } from './fitTracks'
import { createLocalFileImportApi } from './localFileImportPlugin'
import { createLibraryWaveformPreviewApi } from './localAudioPreview'
import { activeReviewRunner, createReviewApi, type ReviewApiOptions } from './rekordboxReviewPlugin'
import { createRequestGuard } from './requestGuard'
import { createTabCrashApi } from './tabCrashApi'
import type { SubsonicCredentials } from './subsonicClient'
import { createTrackRegistryProxyApi } from './trackRegistryProxyPlugin'
import { SendToRekordboxQueueWorker } from './sendToRekordboxQueueWorker'
import { HarmPlanPoller, recalcRoutes } from './harmPlanPoller'
import { RekordboxAnalyzedPoller } from './rekordboxAnalyzedPoller'

export interface PhaApiOptions {
  /** Server-side only (read from frontend/.env.local); never sent to the browser. */
  subsonicCreds?: SubsonicCredentials
  pythonWorkers?: ReviewApiOptions['pythonWorkers']
  /** Who is serving: reported by the identity endpoint. */
  mode?: 'vite' | 'server'
  /** 2026-10-14 (added after a real incident: a live verification of the "Enviar a Rekordbox" queue wrote a test
   * track into the REAL master.db, because "pausar la cola" was the only protection and a tick won the race
   * before the pause landed - see sendToRekordboxQueueWorker.stop()'s own docstring for the fix to that specific
   * race). STRUCTURAL rule from here on: any future live test of this queue (or of the analyzed-poller) MUST set
   * these two from frontend/.env.local (PHA_SEND_TO_REKORDBOX_DB_PATH / _REGISTRY_PATH, read in
   * vite.config.ts/server/phaServer.ts, same pattern as PHA_PYTHON_WORKERS) so the WHOLE running app - every
   * click, not just a one-off Node script - operates against a synthetic Rekordbox-schema SQLite db + registry
   * copy, never the real master.db, with no "pause in time" step required at all. Unset (the default) means real
   * production behavior, unchanged. */
  sendToRekordboxDbPath?: string
  sendToRekordboxRegistryPath?: string
}

/** GET here answers {"app":"pha",...}: how a second start recognises an already running PHA on its port. */
export const PHA_IDENTITY_PATH = '/api/pha-identity'

export interface PhaApi {
  handle: Middleware
  /** Releases what the APIs hold open (today: the review API's long-lived Python process). Idempotent. */
  close: () => Promise<void>
}

/** Runs ``handlers`` in order with connect's semantics (what Vite's dev server uses): each one either answers or
 * calls next(); next(err) with a truthy err skips the rest and hands err to ``done``; a synchronous throw is turned
 * into next(err). Nothing answered -> done(). (Like connect, a rejected async handler is not caught here.) */
export function chainMiddlewares(handlers: Middleware[]): Middleware {
  return (req, res, done) => {
    let i = 0
    const step: Next = (err) => {
      if (err) return done(err)
      const handler = handlers[i++]
      if (!handler) return done()
      try {
        void handler(req, res, step)
      } catch (e) {
        step(e)
      }
    }
    step()
  }
}

export function createPhaApi(options: PhaApiOptions = {}): PhaApi {
  const review = createReviewApi({ pythonWorkers: options.pythonWorkers })
  // 2026-10-07: the server-side ANALYZE queue (analysisQueueWorker.ts) starts here, once per createPhaApi() call -
  // same lifetime as the review Python worker, shared by every route below that touches it ("Analyze" and
  // "Analizar todos" alike). .start() reconciles any orphaned lock from a previous crash and always leaves the
  // queue paused, waiting for an explicit resume/add.
  const analysis = createAnalysisProxyApi()
  analysis.worker.start()
  // 2026-10-14: the "Enviar a Rekordbox" queue + its analyzed-poller start here too, same lifetime as everything
  // else createPhaApi() owns (point 1/5 of the import-automation design) - .start() reconciles an orphaned lock
  // from a previous crash and always leaves the send queue paused (the next Discover import resumes it).
  const trackRegistry = createTrackRegistryProxyApi(
    new SendToRekordboxQueueWorker({
    }),
    new RekordboxAnalyzedPoller({ dbPath: options.sendToRekordboxDbPath, registryPath: options.sendToRekordboxRegistryPath }),
  )
  trackRegistry.sendQueueWorker.start()
  trackRegistry.analyzedPoller.start()
  // Plans of newly analyzed tracks, computed on their own (see harmPlanPoller.ts).
  const plans = new HarmPlanPoller({ registryPath: options.sendToRekordboxRegistryPath, onPlanned: (n) => trackRegistry.analyzedPoller.noteAdvanced(n) })
  plans.start()
  const fitTracks = markedTracks((command, payload) => activeReviewRunner().runPython(command, payload))
  const handle = chainMiddlewares([
    createRequestGuard(), // first: /api/* only from the PHA page or a local program (see requestGuard.ts)
    (req, res, next) => {
      if (req.method !== 'GET' || (req.url ?? '').split('?')[0] !== PHA_IDENTITY_PATH) return next()
      res.statusCode = 200
      res.setHeader('Content-Type', 'application/json; charset=utf-8')
      res.end(JSON.stringify({ app: 'pha', mode: options.mode ?? 'vite', pid: process.pid }))
    },
    createTabCrashApi(),
    createBandcampProxyApi(options.subsonicCreds),
    createLocalFileImportApi(),
    createLibraryWaveformPreviewApi(),
    createFitTracksApi(fitTracks),
    createFitAudioApi(fitTracks),
    analysis.handle,
    trackRegistry.handle,
    createDiscoverRecommendationsApi(),
    recalcRoutes(plans),
    review.handle,
  ])
  let closing: Promise<void> | null = null
  return {
    handle,
    close: () =>
      (closing ??= (async () => {
        analysis.worker.stopTicking()
        trackRegistry.sendQueueWorker.stopTicking()
        trackRegistry.analyzedPoller.stop()
        plans.stop()
        await review.close()
      })()),
  }
}

/** The Vite dev server's way in: one plugin that mounts createPhaApi() and closes it with the server (including the
 * restarts Vite does on a config change: the new server is configured before the old one closes). */
export function phaApiPlugin(options: PhaApiOptions = {}): Plugin {
  let own: PhaApi | null = null
  return {
    name: 'pha-api',
    configureServer(server) {
      const api = createPhaApi(options)
      own = api
      server.httpServer?.once('close', () => void api.close())
      server.middlewares.use(api.handle)
    },
    async closeBundle() {
      await own?.close()
    },
  }
}
