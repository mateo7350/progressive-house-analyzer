// Dev-only Vite middleware exposing the minimum Track Registry read/refresh
// operations Prepare needs (R3 scope, docs/TRACK_REGISTRY_V1_DESIGN.md
// section 14 "Frontend Boundary" - React never reads/writes
// data/track_registry.json directly). No framework - same raw
// server.middlewares.use + manual pathname parsing pattern already used by
// analysisProxyPlugin.ts / bandcampProxyPlugin.ts.
//
// Registration (registerTrack) is NOT exposed here - only
// scripts/product/backfill_track_registry_v1.py (Python) creates entries,
// per R2/R3 scope. This plugin is mostly read/refresh: ground-truth-sync
// re-derives ground_truth.* from the real section_ground_truth.json file
// (never writes that file itself, never invents a boundary count);
// rekordbox-sync (R5) never opens master.db from Node at all - it only
// ever spawns the real, strictly-read-only Python sync script under
// .venv-rekordbox-audit and relays its JSON output. Every actual Rekordbox
// read, and the only write to data/track_registry.json from Rekordbox
// facts, happens inside that Python process.
import type { Plugin } from 'vite'
import type { Middleware } from './middleware'
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { execFile } from 'node:child_process'
import {
  readRegistry,
  listTrackSummaries,
  getTrack,
  resolvePrepareInfo,
  getTrainerEligibleTracks,
  findByAudioPath,
} from './trackRegistryStore'
import { syncGroundTruth } from './registryWriter'
import { REPO_ROOT } from './paths'
import { SendToRekordboxQueueWorker } from './sendToRekordboxQueueWorker'
import { RekordboxAnalyzedPoller } from './rekordboxAnalyzedPoller'

const ROOT = REPO_ROOT
const REGISTRY_PATH = join(ROOT, 'data', 'track_registry.json')
// Read directly (never through Python) - same plain-JSON file forgotten_tracks.py itself reads/writes; this route
// is read-only either way, so there is no write-path duplication to worry about (see listTrackSummaries's own
// isForgotten docstring for why this is needed at all).
const FORGOTTEN_PATH = join(ROOT, 'data', 'review_decisions', '_forgotten.json')
function readForgottenKeys(): Set<string> {
  try {
    if (!existsSync(FORGOTTEN_PATH)) return new Set()
    const parsed = JSON.parse(readFileSync(FORGOTTEN_PATH, 'utf-8')) as Record<string, unknown>
    return new Set(Object.keys(parsed))
  } catch {
    return new Set() // a corrupt/missing archive just means "nothing known to be forgotten", never a hard error
  }
}
const REKORDBOX_AUDIT_PYTHON = join(ROOT, '.venv-rekordbox-audit', 'Scripts', 'python.exe')
const REKORDBOX_SYNC_SCRIPT = join(ROOT, 'scripts', 'rekordbox_readers', 'sync_track_registry_rekordbox_facts_v1.py')
const REKORDBOX_SYNC_TIMEOUT_MS = 2 * 60 * 1000
// 2026-10-07 (Discover "Fase 2"): "Enviar a Rekordbox" - spawns scripts/rekordbox_writers/send_to_rekordbox_v1.py,
// the ONLY place that writes master.db for this feature (dry-run by default; `apply:true` is the real write,
// requires Rekordbox closed, backs up before writing - see that script's own docstring for the full protocol).
const SEND_TO_REKORDBOX_SCRIPT = join(ROOT, 'scripts', 'rekordbox_writers', 'send_to_rekordbox_v1.py')
const SEND_TO_REKORDBOX_TIMEOUT_MS = 5 * 60 * 1000

const TRACKS_ITEM_RE = /^\/api\/tracks\/([^/]+)\/(prepare|ground-truth-sync|remove-preview|remove)$/
// 2026-10-14 ("Quitar de PHA"): plain `.venv` is enough - remove_from_pha_v1.py never imports pyrekordbox, never
// opens master.db (that is the whole point of this being distinct from "Eliminar track"/send-to-rekordbox above,
// which DO need .venv-rekordbox-audit). See that script's own module docstring.
const MAIN_PYTHON = join(ROOT, '.venv', 'Scripts', 'python.exe')
const REMOVE_FROM_PHA_SCRIPT = join(ROOT, 'scripts', 'rekordbox_writers', 'remove_from_pha_v1.py')
const REMOVE_FROM_PHA_TIMEOUT_MS = 60 * 1000

/** This plugin's request handler, independent of Vite: devserver/phaApi.ts chains it with the others, for the
 * Vite dev server and for PHA's own server alike. Also returns the "Enviar a Rekordbox" queue worker and the
 * analyzed-poller (2026-10-14, point 1/5 of the import-automation design) so phaApi.ts can start/stop them with
 * the same lifetime as every other long-lived piece it owns (the analyze queue, the review Python worker). */
export function createTrackRegistryProxyApi(
  sendQueueWorker: SendToRekordboxQueueWorker = new SendToRekordboxQueueWorker(),
  analyzedPoller: RekordboxAnalyzedPoller = new RekordboxAnalyzedPoller(),
): { handle: Middleware; sendQueueWorker: SendToRekordboxQueueWorker; analyzedPoller: RekordboxAnalyzedPoller } {
  const handle: Middleware = async (req, res, next) => {
    if (!req.url) return next()
    const reqUrl = new URL(req.url, 'http://localhost')
    const sendJson = (status: number, body: unknown) => {
      res.statusCode = status
      res.setHeader('Content-Type', 'application/json')
      res.end(JSON.stringify(body))
    }

    if (reqUrl.pathname === '/api/tracks' && req.method === 'GET') {
      try {
        const doc = readRegistry(REGISTRY_PATH)
        sendJson(200, { tracks: listTrackSummaries(doc, readForgottenKeys()) })
      } catch (err) {
        sendJson(500, { error: `registry_read_failed: ${String(err)}` })
      }
      return
    }

    // Resolves a ReviewEntry's path to a registryTrackId, if any - so Pipeline (which only has ReviewEntry,
    // never a registryTrackId, unlike the old mock Track data) can still offer "Edit Sections (Ground Truth)"
    // for a track that IS registered. Wraps the existing findByAudioPath (already used server-side by
    // attachAnalysisRun) in a route - no new lookup logic. null is a normal "not registered yet" result, not
    // an error - same treatment attachAnalysisRun already gives it.
    if (reqUrl.pathname === '/api/tracks/by-path' && req.method === 'GET') {
      const path = reqUrl.searchParams.get('path') ?? ''
      if (!path) {
        sendJson(400, { error: 'missing_path' })
        return
      }
      try {
        const doc = readRegistry(REGISTRY_PATH)
        const entry = findByAudioPath(doc, path)
        sendJson(200, { registryTrackId: entry?.registry_track_id ?? null })
      } catch (err) {
        sendJson(500, { error: `registry_read_failed: ${String(err)}` })
      }
      return
    }

    // R6: Mix Trainer's real track pool, computed live from the
    // Registry - never a hardcoded list, never a persisted eligibility
    // flag. Returns only what a Trainer loader needs (never the full
    // Registry entry).
    if (reqUrl.pathname === '/api/tracks/trainer-eligible' && req.method === 'GET') {
      try {
        const doc = readRegistry(REGISTRY_PATH)
        sendJson(200, { tracks: getTrainerEligibleTracks(doc) })
      } catch (err) {
        sendJson(500, { error: `registry_read_failed: ${String(err)}` })
      }
      return
    }

    // R5: read-only Rekordbox fact sync. This route never touches
    // master.db itself - it only spawns
    // scripts/rekordbox_readers/sync_track_registry_rekordbox_facts_v1.py
    // under .venv-rekordbox-audit (the only venv with pyrekordbox) and
    // relays its JSON output verbatim. That script is the one and only
    // place any Rekordbox read happens; this route cannot write
    // Rekordbox even in principle, since it never imports pyrekordbox.
    if (reqUrl.pathname === '/api/tracks/rekordbox-sync' && req.method === 'POST') {
      let body: Record<string, unknown> = {}
      try {
        let raw = ''
        for await (const chunk of req) raw += chunk
        body = raw ? (JSON.parse(raw) as Record<string, unknown>) : {}
      } catch {
        sendJson(400, { error: 'invalid_json_body' })
        return
      }
      if (!existsSync(REKORDBOX_AUDIT_PYTHON)) {
        sendJson(500, { error: 'rekordbox_audit_venv_not_found', detail: REKORDBOX_AUDIT_PYTHON })
        return
      }
      const registryTrackId = typeof body.registryTrackId === 'string' ? body.registryTrackId : null
      const args = [REKORDBOX_SYNC_SCRIPT, ...(registryTrackId ? ['--track-id', registryTrackId] : ['--all'])]
      execFile(REKORDBOX_AUDIT_PYTHON, args, { cwd: ROOT, timeout: REKORDBOX_SYNC_TIMEOUT_MS, maxBuffer: 16 * 1024 * 1024 }, (err, stdout, stderr) => {
        if (err) {
          sendJson(500, { error: 'rekordbox_sync_failed', detail: stderr || String(err) })
          return
        }
        try {
          sendJson(200, { results: JSON.parse(stdout) as unknown })
        } catch {
          sendJson(500, { error: 'rekordbox_sync_output_unparseable', detail: stdout })
        }
      })
      return
    }

    // 2026-10-07 (Discover "Fase 2"): "Enviar a Rekordbox" - dry-run by default (apply:true is the real write).
    // This route only ever spawns send_to_rekordbox_v1.py under .venv-rekordbox-audit and relays its JSON output
    // or its SendError message verbatim; it never opens master.db from Node, same discipline as rekordbox-sync
    // above. registryTrackIds is the exact, explicit set the UI selected - never "everything imported".
    if (reqUrl.pathname === '/api/tracks/send-to-rekordbox' && req.method === 'POST') {
      let body: Record<string, unknown> = {}
      try {
        let raw = ''
        for await (const chunk of req) raw += chunk
        body = raw ? (JSON.parse(raw) as Record<string, unknown>) : {}
      } catch {
        sendJson(400, { error: 'invalid_json_body' })
        return
      }
      if (!existsSync(REKORDBOX_AUDIT_PYTHON)) {
        sendJson(500, { error: 'rekordbox_audit_venv_not_found', detail: REKORDBOX_AUDIT_PYTHON })
        return
      }
      const ids = Array.isArray(body.registryTrackIds) ? body.registryTrackIds.filter((v): v is string => typeof v === 'string') : []
      if (ids.length === 0) {
        sendJson(400, { error: 'missing_registry_track_ids' })
        return
      }
      const args = [SEND_TO_REKORDBOX_SCRIPT, '--registry-track-ids', ...ids]
      if (body.apply === true) args.push('--apply')
      execFile(REKORDBOX_AUDIT_PYTHON, args, { cwd: ROOT, timeout: SEND_TO_REKORDBOX_TIMEOUT_MS, maxBuffer: 16 * 1024 * 1024 }, (err, stdout, stderr) => {
        // Exit 0: dry-run or a fully passed apply. Exit 2: the Rekordbox write itself passed, but updating the
        // Registry's own status afterwards failed - still a printed report (registry_update_errors inside it),
        // never silently swallowed. Exit 1 covers two different shapes: a validation refusal raised BEFORE any
        // write was attempted (SendError, nothing on stdout - the real error is the last stderr line) vs. a
        // write that completed but whose own readback/integrity check failed (report.json IS on stdout, with
        // "passed": false) - stdout is tried first since it is the more specific, structured answer.
        if (stdout && stdout.trim()) {
          try {
            const parsed = JSON.parse(stdout) as unknown
            sendJson(!err ? 200 : err.code === 2 ? 207 : 500, parsed)
            return
          } catch {
            // fall through to the stderr-based report below
          }
        }
        if (err) {
          const lastLine = (stderr || '').trim().split('\n').pop() || String(err)
          sendJson(400, { error: 'send_to_rekordbox_refused', message: lastLine })
          return
        }
        sendJson(500, { error: 'send_to_rekordbox_output_unparseable', detail: stdout })
      })
      return
    }

    // Read-only on master.db (never backs up, never writes it) - advances the Registry's OWN
    // discover_classification.rekordbox_status from "sent_pending_analysis" to "analyzed" once Rekordbox itself
    // has filled in BPM/AnalysisDataPath/a readable grid for that track.
    if (reqUrl.pathname === '/api/tracks/check-analyzed' && req.method === 'POST') {
      if (!existsSync(REKORDBOX_AUDIT_PYTHON)) {
        sendJson(500, { error: 'rekordbox_audit_venv_not_found', detail: REKORDBOX_AUDIT_PYTHON })
        return
      }
      execFile(REKORDBOX_AUDIT_PYTHON, [SEND_TO_REKORDBOX_SCRIPT, '--check-analyzed'], { cwd: ROOT, timeout: SEND_TO_REKORDBOX_TIMEOUT_MS, maxBuffer: 16 * 1024 * 1024 }, (err, stdout, stderr) => {
        if (err) {
          sendJson(500, { error: 'check_analyzed_failed', detail: stderr || String(err) })
          return
        }
        try {
          sendJson(200, JSON.parse(stdout))
        } catch {
          sendJson(500, { error: 'check_analyzed_output_unparseable', detail: stdout })
        }
      })
      return
    }

    const match = reqUrl.pathname.match(TRACKS_ITEM_RE)
    if (match) {
      const registryTrackId = decodeURIComponent(match[1] ?? '')
      const action = match[2]

      if (action === 'prepare' && req.method === 'GET') {
        try {
          const doc = readRegistry(REGISTRY_PATH)
          const entry = getTrack(doc, registryTrackId)
          if (!entry) {
            sendJson(404, { error: 'not_found', registryTrackId })
            return
          }
          sendJson(200, resolvePrepareInfo(entry))
        } catch (err) {
          sendJson(500, { error: `registry_read_failed: ${String(err)}` })
        }
        return
      }

      // "Quitar de PHA" (2026-10-14) - preview is read-only (nothing moved/deleted/written); the real removal
      // requires confirm:true in the body, same gate remove_from_pha_v1.py itself enforces server-side (this
      // route's own `confirm` check is a convenience, never the only guard). Never opens master.db - see
      // REMOVE_FROM_PHA_SCRIPT's own module docstring and this plugin's MAIN_PYTHON comment above.
      if (action === 'remove-preview' && req.method === 'GET') {
        if (!existsSync(MAIN_PYTHON)) {
          sendJson(500, { error: 'main_venv_not_found', detail: MAIN_PYTHON })
          return
        }
        execFile(MAIN_PYTHON, [REMOVE_FROM_PHA_SCRIPT, '--registry-track-id', registryTrackId], { cwd: ROOT, timeout: REMOVE_FROM_PHA_TIMEOUT_MS, maxBuffer: 16 * 1024 * 1024 }, (err, stdout, stderr) => {
          if (err) {
            sendJson(500, { error: 'remove_preview_failed', detail: stderr || String(err) })
            return
          }
          try {
            sendJson(200, JSON.parse(stdout))
          } catch {
            sendJson(500, { error: 'remove_preview_output_unparseable', detail: stdout })
          }
        })
        return
      }

      if (action === 'remove' && req.method === 'POST') {
        let body: Record<string, unknown> = {}
        try {
          let raw = ''
          for await (const chunk of req) raw += chunk
          body = raw ? (JSON.parse(raw) as Record<string, unknown>) : {}
        } catch {
          sendJson(400, { error: 'invalid_json_body' })
          return
        }
        if (body.confirm !== true) {
          sendJson(400, { error: 'confirm_required' })
          return
        }
        if (!existsSync(MAIN_PYTHON)) {
          sendJson(500, { error: 'main_venv_not_found', detail: MAIN_PYTHON })
          return
        }
        execFile(MAIN_PYTHON, [REMOVE_FROM_PHA_SCRIPT, '--registry-track-id', registryTrackId, '--confirm'], { cwd: ROOT, timeout: REMOVE_FROM_PHA_TIMEOUT_MS, maxBuffer: 16 * 1024 * 1024 }, (err, stdout, stderr) => {
          if (stdout && stdout.trim()) {
            try {
              const parsed = JSON.parse(stdout) as { ok?: boolean }
              sendJson(parsed.ok ? 200 : 400, parsed)
              return
            } catch {
              // fall through to the stderr-based report below
            }
          }
          const lastLine = (stderr || '').trim().split('\n').pop() || String(err)
          sendJson(500, { error: 'remove_failed', message: lastLine })
        })
        return
      }

      if (action === 'ground-truth-sync' && req.method === 'POST') {
        // The write itself (re-read the GT file, store presence + boundary count) runs in
        // scripts/product/track_registry_cli.py via registryWriter.ts - this route never writes the registry
        // and only ever READS section_ground_truth.json (through that script).
        try {
          const result = await syncGroundTruth(registryTrackId)
          if (result.status === 'not_found') {
            sendJson(404, { error: 'not_found', registryTrackId })
            return
          }
          if (result.status === 'not_analyzed') {
            sendJson(400, { error: 'not_analyzed', registryTrackId })
            return
          }
          sendJson(200, { groundTruth: result.groundTruth })
        } catch (err) {
          // Per instruction: a Registry sync failure after a successful
          // GT save must be reported clearly, never presented as if the
          // GT save itself failed, and must never touch
          // section_ground_truth.json (this route only ever reads it).
          sendJson(500, { error: `registry_sync_failed: ${String(err)}` })
        }
        return
      }
    }

    // ---- "Enviar a Rekordbox" automático (2026-10-14, point 1-4 of the import-automation design): persistent
    // queue, one registryTrackId at a time, mirrors analysisQueueWorker.ts's own HTTP surface (queue/add/pause/
    // resume/retry/remove below) almost one to one. The Discover import flow (AppShell.tsx) is the ONLY caller
    // that auto-enqueues; the manual "Enviar a Rekordbox" button above (send-to-rekordbox) is untouched and keeps
    // working standalone - resolve()'s own "status must be 'imported'" check (send_to_rekordbox_v1.py) is what
    // keeps the two from ever double-sending the same track (see test_send_to_rekordbox_v1.py's own coverage).
    if (reqUrl.pathname === '/api/tracks/send-queue' && req.method === 'GET') {
      sendJson(200, sendQueueWorker.status())
      return
    }
    if (reqUrl.pathname === '/api/tracks/send-queue/add' && req.method === 'POST') {
      let body: Record<string, unknown> = {}
      try {
        let raw = ''
        for await (const chunk of req) raw += chunk
        body = raw ? (JSON.parse(raw) as Record<string, unknown>) : {}
      } catch {
        sendJson(400, { error: 'invalid_json_body' })
        return
      }
      const items = Array.isArray(body.items) ? body.items : []
      const normalized = items
        .map((i) => ({
          registryTrackId: String((i as Record<string, unknown>)?.registryTrackId ?? ''),
          label: String((i as Record<string, unknown>)?.label ?? (i as Record<string, unknown>)?.registryTrackId ?? ''),
        }))
        .filter((i) => i.registryTrackId)
      if (normalized.length === 0) {
        sendJson(400, { error: 'missing_items' })
        return
      }
      const { doc, addedIds } = sendQueueWorker.enqueue(normalized)
      sendJson(202, { ...doc, addedIds })
      return
    }
    if (reqUrl.pathname === '/api/tracks/send-queue/pause' && req.method === 'POST') {
      sendJson(200, sendQueueWorker.pause())
      return
    }
    if (reqUrl.pathname === '/api/tracks/send-queue/resume' && req.method === 'POST') {
      sendJson(200, sendQueueWorker.resume())
      return
    }
    if (reqUrl.pathname === '/api/tracks/send-queue/retry' && req.method === 'POST') {
      let body: Record<string, unknown> = {}
      try {
        let raw = ''
        for await (const chunk of req) raw += chunk
        body = raw ? (JSON.parse(raw) as Record<string, unknown>) : {}
      } catch {
        sendJson(400, { error: 'invalid_json_body' })
        return
      }
      const id = String(body.id ?? '')
      if (!id) {
        sendJson(400, { error: 'missing_id' })
        return
      }
      sendJson(200, sendQueueWorker.retry(id))
      return
    }
    // "Cancelar" (point 3): only a queued/blocked/finished item - see sendToRekordboxQueueStore.removeItem's own
    // docstring for why a 'running' item is always refused here (no "stop" exists for this queue).
    if (reqUrl.pathname === '/api/tracks/send-queue/remove' && req.method === 'POST') {
      let body: Record<string, unknown> = {}
      try {
        let raw = ''
        for await (const chunk of req) raw += chunk
        body = raw ? (JSON.parse(raw) as Record<string, unknown>) : {}
      } catch {
        sendJson(400, { error: 'invalid_json_body' })
        return
      }
      const id = String(body.id ?? '')
      if (!id) {
        sendJson(400, { error: 'missing_id' })
        return
      }
      const { doc, removed } = sendQueueWorker.remove(id)
      sendJson(200, { ...doc, removed })
      return
    }

    // "Detener" (2026-10-14, added after a real incident - see sendToRekordboxQueueWorker.stop()'s own docstring
    // for the full honesty-about-timing reasoning): kills the one process THIS worker itself spawned, verified by
    // its real command line first, never by name/PID alone.
    if (reqUrl.pathname === '/api/tracks/send-queue/stop' && req.method === 'POST') {
      const { doc, ok, message } = await sendQueueWorker.stop()
      sendJson(200, { ...doc, ok, message: message ?? null })
      return
    }

    // Point 5: the automatic --check-analyzed poller's own status, so the frontend (UnanalyzedTracksSection.tsx)
    // can notice "something just got analyzed" live, without needing to poll master.db itself - it only reads
    // this cumulative counter (see rekordboxAnalyzedPoller.ts's own docstring on why it's a counter, not a list).
    if (reqUrl.pathname === '/api/tracks/analyzed-poll-status' && req.method === 'GET') {
      sendJson(200, analyzedPoller.status())
      return
    }

    next()
  }
  return { handle, sendQueueWorker, analyzedPoller }
}

export function trackRegistryProxyPlugin(): Plugin {
  return {
    name: 'track-registry-dev-proxy',
    configureServer(server) {
      const { handle, sendQueueWorker, analyzedPoller } = createTrackRegistryProxyApi()
      sendQueueWorker.start()
      analyzedPoller.start()
      server.httpServer?.once('close', () => {
        sendQueueWorker.stopTicking()
        analyzedPoller.stop()
      })
      server.middlewares.use(handle)
    },
  }
}
