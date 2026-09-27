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
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { execFile } from 'node:child_process'
import {
  readRegistry,
  writeRegistry,
  listTrackSummaries,
  getTrack,
  resolvePrepareInfo,
  computeGroundTruthRefresh,
  getTrainerEligibleTracks,
  findByAudioPath,
} from './trackRegistryStore'

const ROOT = join(__dirname, '..', '..')
const REGISTRY_PATH = join(ROOT, 'data', 'track_registry.json')
const NEW_LIBRARY_ANALYSIS_DIR = join(ROOT, 'data', 'new_library_analysis')
const REKORDBOX_AUDIT_PYTHON = join(ROOT, '.venv-rekordbox-audit', 'Scripts', 'python.exe')
const REKORDBOX_SYNC_SCRIPT = join(ROOT, 'scripts', 'rekordbox_readers', 'sync_track_registry_rekordbox_facts_v1.py')
const REKORDBOX_SYNC_TIMEOUT_MS = 2 * 60 * 1000

const TRACKS_ITEM_RE = /^\/api\/tracks\/([^/]+)\/(prepare|ground-truth-sync)$/

export function trackRegistryProxyPlugin(): Plugin {
  return {
    name: 'track-registry-dev-proxy',
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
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
            sendJson(200, { tracks: listTrackSummaries(doc) })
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
            body = raw ? JSON.parse(raw) : {}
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
              sendJson(200, { results: JSON.parse(stdout) })
            } catch {
              sendJson(500, { error: 'rekordbox_sync_output_unparseable', detail: stdout })
            }
          })
          return
        }

        const match = reqUrl.pathname.match(TRACKS_ITEM_RE)
        if (match) {
          const registryTrackId = decodeURIComponent(match[1])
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

          if (action === 'ground-truth-sync' && req.method === 'POST') {
            try {
              const doc = readRegistry(REGISTRY_PATH)
              const entry = getTrack(doc, registryTrackId)
              if (!entry) {
                sendJson(404, { error: 'not_found', registryTrackId })
                return
              }
              if (!entry.analysis.track_id) {
                sendJson(400, { error: 'not_analyzed', registryTrackId })
                return
              }

              const groundTruthPathAbs = join(NEW_LIBRARY_ANALYSIS_DIR, entry.analysis.track_id, 'section_ground_truth.json')
              const groundTruthPathRel = `data/new_library_analysis/${entry.analysis.track_id}/section_ground_truth.json`
              const exists = existsSync(groundTruthPathAbs)
              let boundaryCount: number | null = null
              if (exists) {
                // Read-only: count boundaries, never write this file.
                const gt = JSON.parse(readFileSync(groundTruthPathAbs, 'utf-8')) as { boundaries?: unknown[] }
                boundaryCount = Array.isArray(gt.boundaries) ? gt.boundaries.length : 0
              }

              const nowIso = new Date().toISOString()
              entry.ground_truth = computeGroundTruthRefresh(exists, boundaryCount, groundTruthPathRel, nowIso)
              entry.timestamps.updated_at = nowIso
              doc.tracks[registryTrackId] = entry

              writeRegistry(REGISTRY_PATH, doc)
              sendJson(200, { groundTruth: entry.ground_truth })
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

        next()
      })
    },
  }
}
