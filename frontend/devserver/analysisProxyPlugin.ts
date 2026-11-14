// Local dev-only proxy for running the REAL Analyze pipeline
// (scripts/analyze_new_library_track_v1.py) on New Official Library
// tracks. Unrelated to Bandcamp - kept as its own plugin file since this
// spawns the project's own Python process, not anything Bandcamp-related.
//
// Scope (mirrors the rest of devserver/*): this only ever spawns the one
// new orchestrator script, which itself only imports frozen Python modules
// (never edits them) and writes its own isolated output under
// data/new_library_analysis/<track_id>/ - never into output/ (legacy/
// Codex-active namespace) and never into master.db. See that script's own
// docstring for the full scope contract.
import type { Plugin } from 'vite'
import type { Middleware } from './middleware'
import { existsSync, mkdirSync, writeFileSync, copyFileSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { AnalysisQueueWorker } from './analysisQueueWorker'
import { REPO_ROOT } from './paths'

const ROOT = REPO_ROOT
const NEW_LIBRARY_ANALYSIS_DIR = join(ROOT, 'data', 'new_library_analysis')

function readJsonSafe(path: string): unknown | null {
  try {
    if (!existsSync(path)) return null
    return JSON.parse(readFileSync(path, 'utf-8'))
  } catch {
    return null
  }
}

/** This plugin's request handler, independent of Vite: devserver/phaApi.ts chains it with the others, for the
 * Vite dev server and for PHA's own server alike. Returns the queue worker too, so phaApi.ts can start it once
 * at server boot (reconciling any orphaned lock) and stop its tick loop on a graceful shutdown.
 *
 * 2026-10-07 (server-side ANALYZE queue): the lone "Analyze" button and "Analizar todos" (UnanalyzedTracksSection
 * .tsx) now both go through analysisQueueWorker.ts's one shared queue/lock instead of this file spawning its own
 * execFile per request - two tabs or two clicks can no longer start two analyses at once (Melody alone uses
 * ~4GB). See analysisQueueStore.ts's own header for the full design. */
export function createAnalysisProxyApi(worker: AnalysisQueueWorker = new AnalysisQueueWorker()): { handle: Middleware; worker: AnalysisQueueWorker } {
  const handle: Middleware = async (req, res, next) => {
    if (!req.url) return next()
    const reqUrl = new URL(req.url, 'http://localhost')
    const sendJson = (status: number, body: unknown) => {
      res.statusCode = status
      res.setHeader('Content-Type', 'application/json')
      res.end(JSON.stringify(body))
    }

    // ---- Compat shim: the lone "Analyze" button (PrepareView.tsx), "Analizar seleccionados"
    // (BatchAnalyzeDialog.tsx) and "Reanalizar" (ReviewSection.tsx) all still call phaAnalysis.ts's
    // runPhaAnalysis(), which POSTs here and polls /status - unchanged on the CLIENT side. What changed is that
    // this now enqueues one item into the SAME shared queue/lock as "Analizar todos" (point 6), instead of
    // spawning its own execFile per request - so none of those three call sites can race "Analizar todos" (or
    // each other) into running Melody/Vocal twice at once.
    if (reqUrl.pathname === '/api/pha-analysis/run' && req.method === 'POST') {
      let body: Record<string, unknown>
      try {
        let raw = ''
        for await (const chunk of req) raw += chunk
        body = raw ? (JSON.parse(raw) as Record<string, unknown>) : {}
      } catch {
        sendJson(400, { error: 'invalid_json_body' })
        return
      }
      const audioPath = String(body.audioPath ?? '')
      const sourceUrl = body.sourceUrl ? String(body.sourceUrl) : null
      const force = body.force === true
      if (!audioPath) {
        sendJson(400, { error: 'missing_audioPath' })
        return
      }
      const { addedIds } = worker.enqueue([{ audioPath, sourceUrl, force, label: audioPath.split(/[\\/]/).pop() || audioPath }])
      sendJson(202, { runId: addedIds[0] })
      return
    }

    if (reqUrl.pathname === '/api/pha-analysis/status' && req.method === 'GET') {
      const runId = reqUrl.searchParams.get('runId') || ''
      const current = worker.status()
      const item = current.items.find((i) => i.id === runId)
      if (!item) {
        sendJson(404, { error: 'unknown_runId' })
        return
      }
      if (item.status === 'queued' || item.status === 'running') {
        sendJson(200, { status: { stage: item.status === 'running' ? current.currentStage : null }, summary: null })
        return
      }
      const summary =
        item.status === 'done'
          ? { final_status: 'READY', track_id: item.trackId, output_dir: item.outputDir, finished_at: item.finishedAt }
          : { final_status: 'FAILED', error: item.error }
      sendJson(200, { status: null, summary })
      return
    }

    if (reqUrl.pathname === '/api/pha-analysis/queue' && req.method === 'GET') {
      sendJson(200, worker.status())
      return
    }

    if (reqUrl.pathname === '/api/pha-analysis/queue/add' && req.method === 'POST') {
      let body: Record<string, unknown>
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
          audioPath: String((i as Record<string, unknown>)?.audioPath ?? ''),
          sourceUrl: (i as Record<string, unknown>)?.sourceUrl ? String((i as Record<string, unknown>).sourceUrl) : null,
          label: String((i as Record<string, unknown>)?.label ?? (i as Record<string, unknown>)?.audioPath ?? ''),
        }))
        .filter((i) => i.audioPath)
      if (normalized.length === 0) {
        sendJson(400, { error: 'missing_items' })
        return
      }
      const { doc, addedIds } = worker.enqueue(normalized)
      sendJson(202, { ...doc, addedIds })
      return
    }

    if (reqUrl.pathname === '/api/pha-analysis/queue/pause' && req.method === 'POST') {
      sendJson(200, worker.pause())
      return
    }

    if (reqUrl.pathname === '/api/pha-analysis/queue/resume' && req.method === 'POST') {
      sendJson(200, worker.resume())
      return
    }

    if (reqUrl.pathname === '/api/pha-analysis/queue/retry' && req.method === 'POST') {
      let body: Record<string, unknown>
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
      sendJson(200, worker.retry(id))
      return
    }

    // "Quitar un tema de la cola" (2026-10-08): only a 'queued' or finished item - pure data removal, no process
    // involved. Refuses (ok:false) for the item currently 'running' - that one only ever goes through /queue/stop.
    if (reqUrl.pathname === '/api/pha-analysis/queue/remove' && req.method === 'POST') {
      let body: Record<string, unknown>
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
      const { doc, removed } = worker.remove(id)
      sendJson(200, { ...doc, removed })
      return
    }

    // "Detener el que corre" (2026-10-08): kills the real analyze process (and its whole tree - Melody/Vocal GPU
    // workers included), verified by command line first, never by name. See analysisQueueWorker.ts's stop() for
    // the full safety reasoning. The item goes back to 'queued' (same as any other external interruption) and
    // the queue is paused right after, so it needs an explicit "Reanudar" rather than silently restarting itself.
    if (reqUrl.pathname === '/api/pha-analysis/queue/stop' && req.method === 'POST') {
      const { doc, ok, message } = await worker.stop()
      sendJson(200, { ...doc, ok, message: message ?? null })
      return
    }

    // ---- Memory Cue projection read (real H/V/R analysis output) ----
    // Read-only passthrough of the already-computed
    // memory_cue_projection.json for a New Official Library track, so
    // the frontend can render the track's REAL cues (color +
    // start_seconds) instead of showing none at all. Never recomputes
    // anything - analyze_new_library_track_v1.py already wrote this
    // file; this route only reads it back.
    if (reqUrl.pathname === '/api/pha-analysis/memory-cues' && req.method === 'GET') {
      const trackId = reqUrl.searchParams.get('trackId') || ''
      if (!trackId) {
        sendJson(400, { error: 'missing_trackId' })
        return
      }
      const filePath = join(NEW_LIBRARY_ANALYSIS_DIR, trackId, 'memory_cue_projection.json')
      const projection = readJsonSafe(filePath)
      sendJson(200, { exists: projection != null, projection })
      return
    }

    // ---- Section Ground Truth (docs/SECTION_GROUND_TRUTH_V1.md) ----
    // Plain read/write of one JSON file per track, under the SAME
    // isolated New Official Library namespace analyze_new_library_track_v1.py
    // already writes to. No subprocess, no Rekordbox, never touches
    // output/ (legacy). Client-side validation (sectionGroundTruth.ts)
    // is the primary gate; this mirrors the same rules server-side as
    // defense in depth, never as the only check.

    if (reqUrl.pathname === '/api/pha-analysis/section-ground-truth' && req.method === 'GET') {
      const trackId = reqUrl.searchParams.get('trackId') || ''
      if (!trackId) {
        sendJson(400, { error: 'missing_trackId' })
        return
      }
      const filePath = join(NEW_LIBRARY_ANALYSIS_DIR, trackId, 'section_ground_truth.json')
      const groundTruth = readJsonSafe(filePath)
      sendJson(200, { exists: groundTruth != null, groundTruth })
      return
    }

    if (reqUrl.pathname === '/api/pha-analysis/section-ground-truth' && req.method === 'POST') {
      let body: Record<string, unknown>
      try {
        let raw = ''
        for await (const chunk of req) raw += chunk
        body = raw ? (JSON.parse(raw) as Record<string, unknown>) : {}
      } catch {
        sendJson(400, { error: 'invalid_json_body' })
        return
      }
      const trackId = String(body.trackId ?? '')
      const boundaries = Array.isArray(body.boundaries) ? (body.boundaries as Array<{ id: unknown; halfQuadratureIndex: unknown }>) : null
      const gridSnapshot = body.gridSnapshot as { beatsPerStep?: unknown; positionCount?: unknown } | undefined
      if (!trackId || !boundaries || !gridSnapshot || typeof gridSnapshot.positionCount !== 'number') {
        sendJson(400, { error: 'invalid_payload' })
        return
      }

      // Mirror sectionGroundTruth.ts's validateBoundaries() rules -
      // defense in depth, not the primary gate (the client already
      // disables Save while its own validation reports errors).
      const errors: string[] = []
      const sorted = [...boundaries].sort((a, b) => Number(a.halfQuadratureIndex) - Number(b.halfQuadratureIndex))
      const seen = new Set<number>()
      for (const b of sorted) {
        const idx = Number(b.halfQuadratureIndex)
        if (seen.has(idx)) errors.push(`duplicate boundary at index ${idx}`)
        seen.add(idx)
        if (idx < 0 || idx >= Number(gridSnapshot.positionCount)) errors.push(`boundary index ${idx} out of range`)
      }
      for (let i = 0; i < sorted.length - 1; i++) {
        const cur = sorted[i]
        const nxt = sorted[i + 1]
        if (!cur || !nxt) continue
        const steps = Number(nxt.halfQuadratureIndex) - Number(cur.halfQuadratureIndex)
        if (steps <= 0) errors.push('boundaries not strictly increasing')
        else if (steps !== 1 && steps % 2 !== 0) errors.push(`invalid section duration between index ${cur.halfQuadratureIndex} and ${nxt.halfQuadratureIndex}`)
      }
      if (errors.length > 0) {
        sendJson(400, { error: 'validation_failed', details: errors })
        return
      }

      const trackDir = join(NEW_LIBRARY_ANALYSIS_DIR, trackId)
      const filePath = join(trackDir, 'section_ground_truth.json')
      try {
        if (!existsSync(trackDir)) mkdirSync(trackDir, { recursive: true })
        if (existsSync(filePath)) copyFileSync(filePath, `${filePath}.bak`)
        writeFileSync(filePath, JSON.stringify(body, null, 2), 'utf-8')
      } catch (err) {
        sendJson(500, { error: `write_failed: ${String(err)}` })
        return
      }
      sendJson(200, { ok: true })
      return
    }

    next()
  }
  return { handle, worker }
}

export function analysisProxyPlugin(): Plugin {
  return {
    name: 'pha-analysis-dev-proxy',
    configureServer(server) {
      const { handle, worker } = createAnalysisProxyApi()
      worker.start()
      server.httpServer?.once('close', () => worker.stopTicking())
      server.middlewares.use(handle)
    },
  }
}
