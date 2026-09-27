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
import { existsSync, mkdtempSync, mkdirSync, readFileSync, writeFileSync, copyFileSync, rmSync } from 'node:fs'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { execFile } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { attachAnalysisRun } from './registryWriter'

const ROOT = join(__dirname, '..', '..')
const PYTHON_MAIN = join(ROOT, '.venv', 'Scripts', 'python.exe')
const ANALYZE_SCRIPT = join(ROOT, 'scripts', 'product', 'analyze_new_library_track_v1.py')
const NEW_LIBRARY_ANALYSIS_DIR = join(ROOT, 'data', 'new_library_analysis')
// Anchor V2 alone allows up to 1800s; the vocal specialist subprocess is
// bounded the same way; HPSS/DSP stages are fast. 20 minutes is a generous
// ceiling, not an expected duration - a real run on one track took ~3 min.
const ANALYZE_TIMEOUT_MS = 20 * 60 * 1000

interface RunState {
  runId: string
  statusPath: string
  summaryPath: string
  workDir: string
  audioPath: string
}

const activeRuns = new Map<string, RunState>()

function readJsonSafe(path: string): unknown | null {
  try {
    if (!existsSync(path)) return null
    return JSON.parse(readFileSync(path, 'utf-8'))
  } catch {
    return null
  }
}

export function analysisProxyPlugin(): Plugin {
  return {
    name: 'pha-analysis-dev-proxy',
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        if (!req.url) return next()
        const reqUrl = new URL(req.url, 'http://localhost')
        const sendJson = (status: number, body: unknown) => {
          res.statusCode = status
          res.setHeader('Content-Type', 'application/json')
          res.end(JSON.stringify(body))
        }

        if (reqUrl.pathname === '/api/pha-analysis/run' && req.method === 'POST') {
          let body: Record<string, unknown>
          try {
            let raw = ''
            for await (const chunk of req) raw += chunk
            body = raw ? JSON.parse(raw) : {}
          } catch {
            sendJson(400, { error: 'invalid_json_body' })
            return
          }
          const audioPath = String(body.audioPath ?? '')
          const sourceUrl = body.sourceUrl ? String(body.sourceUrl) : ''
          const force = body.force === true
          if (!audioPath) {
            sendJson(400, { error: 'missing_audioPath' })
            return
          }
          if (!existsSync(PYTHON_MAIN)) {
            sendJson(500, { error: 'main_venv_not_found', detail: PYTHON_MAIN })
            return
          }

          const runId = randomUUID()
          const workDir = mkdtempSync(join(tmpdir(), 'pha-analyze-'))
          const statusPath = join(workDir, 'status.json')
          const summaryPath = join(workDir, 'summary.json')
          activeRuns.set(runId, { runId, statusPath, summaryPath, workDir, audioPath })
          sendJson(202, { runId })

          // R4: attach RUNNING to the Registry entry for this audioPath, if
          // one exists (a track analyzed without ever going through the R4
          // import flow - e.g. R2's one-time backfill case - simply has no
          // match, and attachAnalysisRun returns null; that's expected, not
          // an error, and never creates a new entry here).
          try {
            await attachAnalysisRun(audioPath, { status: 'RUNNING' })
          } catch (err) {
            console.warn('[registry] could not record RUNNING for', audioPath, String(err))
            // Non-fatal: a Registry write hiccup must never block Analyze
            // itself, which has already been kicked off below.
          }

          const args = [ANALYZE_SCRIPT, '--audio', audioPath, '--status-out', statusPath, '--summary-out', summaryPath]
          if (sourceUrl) args.push('--source-url', sourceUrl)
          // For a track that already has SOME analysis (e.g. an old-library track re-analyzed after it came back
          // with 0 cues - every stage's own JSON is otherwise reused, per analyze_new_library_track_v1.py's own
          // "incremental unless --force" contract) - never set for the plain "never analyzed" case, which has
          // nothing to force past anyway.
          if (force) args.push('--force')
          execFile(PYTHON_MAIN, args, { cwd: ROOT, timeout: ANALYZE_TIMEOUT_MS, maxBuffer: 64 * 1024 * 1024 }, () => {
            // Completion (success or failure) is observed by the client via
            // /status - summary.json (written by the script itself on every
            // path, including caught failures) is the source of truth, not
            // this callback's exit code.
          })
          return
        }

        if (reqUrl.pathname === '/api/pha-analysis/status' && req.method === 'GET') {
          const runId = reqUrl.searchParams.get('runId') || ''
          const state = activeRuns.get(runId)
          if (!state) {
            sendJson(404, { error: 'unknown_runId' })
            return
          }
          const summary = readJsonSafe(state.summaryPath) as
            | { final_status?: string; track_id?: string; output_dir?: string; finished_at?: string }
            | null
          const status = readJsonSafe(state.statusPath)
          sendJson(200, { status, summary })
          if (summary) {
            // R4: attach the terminal analysis state to the SAME Registry
            // entry attached to RUNNING above (same audioPath, so
            // attachAnalysisRun resolves the same entry - never a new one).
            // The Registry schema's analysis.status enum (NOT_ANALYZED/
            // RUNNING/READY/FAILED/STALE, docs/TRACK_REGISTRY_V1_DESIGN.md
            // section 6) has no MANUAL_REVIEW bucket - a summary.json
            // final_status of anything other than READY is recorded as
            // FAILED here rather than inventing a new enum value outside an
            // approved schema change.
            try {
              await attachAnalysisRun(state.audioPath, {
                status: summary.final_status === 'READY' ? 'READY' : 'FAILED',
                trackId: summary.track_id ?? null,
                artifactDir: summary.output_dir ? `data/new_library_analysis/${summary.track_id}` : null,
                analyzedAt: summary.finished_at ?? null,
              })
            } catch (err) {
              console.warn('[registry] could not record the final analysis state for', state.audioPath, String(err))
              // Non-fatal - the real analysis artifacts already exist and
              // are the source of truth regardless of this index update.
            }

            // Run finished (success or failure) - the temp dir has served
            // its purpose, the real per-track artifacts already live under
            // data/new_library_analysis/<track_id>/.
            try {
              rmSync(state.workDir, { recursive: true, force: true })
            } catch {
              // best-effort cleanup only
            }
            activeRuns.delete(runId)
          }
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
            body = raw ? JSON.parse(raw) : {}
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
            const steps = Number(sorted[i + 1].halfQuadratureIndex) - Number(sorted[i].halfQuadratureIndex)
            if (steps <= 0) errors.push('boundaries not strictly increasing')
            else if (steps !== 1 && steps % 2 !== 0) errors.push(`invalid section duration between index ${sorted[i].halfQuadratureIndex} and ${sorted[i + 1].halfQuadratureIndex}`)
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
      })
    },
  }
}
