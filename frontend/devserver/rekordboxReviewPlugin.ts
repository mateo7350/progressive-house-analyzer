// Dev-only Vite middleware for the Prepare "Para revisar" / "Vocales" flows. All logic lives in
// scripts/rekordbox_writers/review_api.py (spawned under .venv-rekordbox-audit, the only venv with pyrekordbox) and in
// reviewGuards.ts. master.db is only ever opened read-only, except by the `write` route, which runs the all-or-nothing
// rekordbox_sync writer after every guard has passed.
//
// One route is not JSON: GET vocal-audio streams ONLY the audio fragment of one quadrature, for a track already
// registered in the library. The client sends contentId + quadrature (validated in reviewGuards.ts); the filesystem
// path is always resolved server-side by review_api.py (vocal-audio-info), from its own registered contexts - a
// request naming an unregistered or arbitrary path is rejected there (UNKNOWN_TRACK / NO_AUDIO), and this file never
// reads a path out of the request itself, so there is no path-traversal surface here.
import type { Plugin } from 'vite'
import { existsSync } from 'node:fs'
import { execFile, spawn } from 'node:child_process'
import type { IncomingMessage, ServerResponse } from 'node:http'
import { join } from 'node:path'
import { MESSAGES_ES, REVIEW_BASE, createReviewHandler, parseAudioClipQuery, parseCueAudioQuery, parseRangeHeader, parseWaveformQuery, type RunPython } from './reviewGuards'
import { WAVEFORM_SAMPLE_RATE, waveformFor } from './waveformCache'

const ROOT = join(__dirname, '..', '..')
const PYTHON = join(ROOT, '.venv-rekordbox-audit', 'Scripts', 'python.exe')
const SCRIPT = join(ROOT, 'scripts', 'rekordbox_writers', 'review_api.py')
const TIMEOUT_MS = 10 * 60 * 1000
const MAX_BODY_BYTES = 1024 * 1024
const AUDIO_ERROR_STATUS: Record<string, number> = { UNKNOWN_TRACK: 404, NO_AUDIO: 404, BAD_QUADRATURE: 400 }
// Mirrors scripts/rekordbox_writers/vocal_questions.py's AUDIO_EXTENSIONS - the "Para revisar" audio player
// (cue-audio/waveform) re-checks it here too, since its path comes from the `preview` command rather than a
// command that already does this check itself (vocal-audio-info does; preview does not, because non-audio/mock
// tracks are valid there).
const AUDIO_EXTENSIONS = ['.wav', '.mp3', '.flac', '.m4a', '.aiff', '.aif', '.ogg']
// Gitignored local-runtime location (see frontend/.gitignore's `.local/`), same convention as localConfig.ts.
const WAVEFORM_CACHE_DIR = join(__dirname, '..', '.local', 'waveform-cache')

const runPython: RunPython = (command, payload) =>
  new Promise((resolve, reject) => {
    if (!existsSync(PYTHON)) return reject(new Error(`python_not_found: ${PYTHON}`))
    const child = execFile(PYTHON, [SCRIPT, command], { cwd: ROOT, timeout: TIMEOUT_MS, maxBuffer: 64 * 1024 * 1024, encoding: 'utf8' }, (err, stdout, stderr) => {
      try {
        resolve(JSON.parse(stdout))
      } catch {
        reject(new Error(err ? `${String(err)} ${stderr}` : `unparseable_output: ${stdout.slice(0, 200)}`))
      }
    })
    child.stdin?.end(JSON.stringify(payload))
  })

let ffmpegPathPromise: Promise<string | null> | null = null

/** Resolves the ffmpeg already on PATH once (nothing is installed or downloaded here). */
function findFfmpeg(): Promise<string | null> {
  if (!ffmpegPathPromise) {
    ffmpegPathPromise = new Promise((resolve) => {
      const finder = process.platform === 'win32' ? 'where' : 'which'
      execFile(finder, ['ffmpeg'], (err, stdout) => resolve(err ? null : stdout.split(/\r?\n/)[0].trim() || null))
    })
  }
  return ffmpegPathPromise
}

/** Re-asks the existing `preview` command for ``key``'s path, fresh - never a path the client might send. No
 * Python change needed: `preview` already returns `path` (it's how ReviewEntry.path reaches the browser in the
 * first place); this just calls it again and validates the result is a real, registered audio file. Shared by
 * /cue-audio and /waveform so both routes resolve a track's audio the exact same (safe) way. */
async function resolveAudioPath(key: string): Promise<{ ok: true; path: string } | { ok: false; status: number; body: Record<string, unknown> }> {
  let result: Record<string, unknown>
  try {
    result = await runPython('preview', { key })
  } catch (err) {
    return { ok: false, status: 500, body: { ok: false, error: 'PYTHON_FAILED', message: MESSAGES_ES.pythonFailed, detail: String(err) } }
  }
  if (result.ok === false) {
    const code = String(result.error ?? 'INTERNAL')
    return { ok: false, status: AUDIO_ERROR_STATUS[code] ?? 500, body: { ok: false, error: code, message: result.message } }
  }
  const path = String(result.path ?? '')
  const ext = path.slice(path.lastIndexOf('.')).toLowerCase()
  if (!path || !AUDIO_EXTENSIONS.includes(ext) || !existsSync(path)) {
    return { ok: false, status: 404, body: { ok: false, error: 'NO_AUDIO', message: 'No encuentro el archivo de audio de este track.' } }
  }
  return { ok: true, path }
}

/** Decodes ``path`` to raw mono 16-bit PCM at WAVEFORM_SAMPLE_RATE via ffmpeg - only the waveform's envelope is
 * needed, not audio quality, so this stays low-rate and fast. Feeds waveformCache.waveformFor's ``decodePcm``. */
function decodePcm(ffmpeg: string, path: string): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    const args = ['-v', 'error', '-i', path, '-ac', '1', '-ar', String(WAVEFORM_SAMPLE_RATE), '-f', 's16le', '-']
    const child = spawn(ffmpeg, args, { stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true })
    const chunks: Buffer[] = []
    child.stdout.on('data', (d) => chunks.push(d))
    let stderr = ''
    child.stderr.on('data', (d) => (stderr += String(d)))
    child.on('error', reject)
    child.on('close', (code) => {
      if (code !== 0) reject(new Error(stderr.slice(0, 300) || `ffmpeg exited with code ${code}`))
      else resolve(Buffer.concat(chunks))
    })
  })
}

/** Pipes an ffmpeg cut of ``path`` (already server-resolved by the caller, never a client-given string) to the
 * response as mp3. Shared by /vocal-audio and /cue-audio so the two routes stay byte-for-byte consistent. */
function streamClip(req: IncomingMessage, res: ServerResponse, send: (status: number, body: unknown) => void, ffmpeg: string, path: string, startSeconds: number, durationSeconds: number) {
  const args = ['-v', 'error', '-ss', String(startSeconds), '-i', path, '-t', String(durationSeconds), '-f', 'mp3', '-q:a', '4', '-']
  const child = spawn(ffmpeg, args, { stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true })
  let stderr = ''
  child.stderr.on('data', (d) => (stderr += String(d)))
  child.on('error', () => {
    if (!res.headersSent) send(500, { ok: false, error: 'FFMPEG_FAILED', message: 'No pude recortar el audio.' })
  })
  child.stdout.once('data', () => {
    res.statusCode = 200
    res.setHeader('Content-Type', 'audio/mpeg')
    res.setHeader('Cache-Control', 'no-store')
  })
  child.stdout.pipe(res)
  child.on('close', (code) => {
    if (code !== 0 && !res.headersSent) send(500, { ok: false, error: 'FFMPEG_FAILED', message: `No pude recortar el audio: ${stderr.slice(0, 200)}` })
  })
  req.on('close', () => child.kill())
}

/** Transcodes the WHOLE remaining track (from ``startSeconds`` to real EOF) into memory first, then serves it with
 * real HTTP Range/206 support - unlike streamClip's direct pipe (no Content-Length, no Accept-Ranges), which
 * Chrome's <audio> element reliably rejects with MEDIA_ERR_SRC_NOT_SUPPORTED for anything beyond a very small
 * file. Confirmed by direct investigation (driving a real browser against this exact endpoint): Chrome issues a
 * follow-up Range request while resolving metadata for a larger stream, and gives up entirely - "stuck at
 * 0:00/0:00" - when the server can't honor it; adding real Range support was the only thing that fixed it in
 * testing, regardless of preload value, VBR vs CBR, or streaming-vs-single-write timing (all independently ruled
 * out). Used only for full-track mode ("Escuchar completo") - the short pad-bounded clip stays on streamClip's
 * cheaper direct pipe, which has always worked fine at that size. */
function bufferAndServeWithRange(req: IncomingMessage, res: ServerResponse, send: (status: number, body: unknown) => void, ffmpeg: string, path: string, startSeconds: number) {
  const args = ['-v', 'error', '-ss', String(startSeconds), '-i', path, '-f', 'mp3', '-q:a', '4', '-']
  const child = spawn(ffmpeg, args, { stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true })
  const chunks: Buffer[] = []
  let stderr = ''
  child.stdout.on('data', (d) => chunks.push(d))
  child.stderr.on('data', (d) => (stderr += String(d)))
  child.on('error', () => {
    if (!res.headersSent) send(500, { ok: false, error: 'FFMPEG_FAILED', message: 'No pude preparar el audio.' })
  })
  child.on('close', (code) => {
    if (res.headersSent) return
    if (code !== 0) {
      send(500, { ok: false, error: 'FFMPEG_FAILED', message: `No pude preparar el audio: ${stderr.slice(0, 200)}` })
      return
    }
    const buf = Buffer.concat(chunks)
    const range = parseRangeHeader(req.headers.range, buf.length)
    if (range === 'unsatisfiable') {
      res.statusCode = 416
      res.setHeader('Content-Range', `bytes */${buf.length}`)
      res.end()
      return
    }
    if (range === 'none') {
      res.writeHead(200, { 'Content-Type': 'audio/mpeg', 'Cache-Control': 'no-store', 'Accept-Ranges': 'bytes', 'Content-Length': String(buf.length) })
      res.end(buf)
      return
    }
    res.writeHead(206, {
      'Content-Type': 'audio/mpeg', 'Cache-Control': 'no-store', 'Accept-Ranges': 'bytes',
      'Content-Range': `bytes ${range.start}-${range.end}/${buf.length}`, 'Content-Length': String(range.end - range.start + 1),
    })
    res.end(buf.subarray(range.start, range.end + 1))
  })
  req.on('close', () => child.kill())
}

export function rekordboxReviewPlugin(): Plugin {
  const handler = createReviewHandler({ runPython })
  return {
    name: 'rekordbox-review-dev-proxy',
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        if (!req.url) return next()
        const url = new URL(req.url, 'http://localhost')
        if (!url.pathname.startsWith(REVIEW_BASE + '/')) return next()
        const send = (status: number, body: unknown) => {
          res.statusCode = status
          res.setHeader('Content-Type', 'application/json; charset=utf-8')
          res.end(JSON.stringify(body))
        }

        if (url.pathname === `${REVIEW_BASE}/vocal-audio` && req.method === 'GET') {
          const parsed = parseAudioClipQuery(url.searchParams)
          if (!parsed.ok) return send(400, { ok: false, error: 'BAD_REQUEST', message: parsed.message })
          let info: Record<string, unknown>
          try {
            info = await runPython('vocal-audio-info', { contentId: parsed.value.contentId, quadrature: parsed.value.quadrature, pad: parsed.value.pad, full: parsed.value.full })
          } catch (err) {
            return send(500, { ok: false, error: 'PYTHON_FAILED', message: MESSAGES_ES.pythonFailed, detail: String(err) })
          }
          if (info.ok === false) {
            const code = String(info.error ?? 'INTERNAL')
            return send(AUDIO_ERROR_STATUS[code] ?? 500, { ok: false, error: code, message: info.message })
          }
          const ffmpeg = await findFfmpeg()
          if (!ffmpeg) return send(500, { ok: false, error: 'NO_FFMPEG', message: 'No encuentro ffmpeg: revisá «Revisar el sistema» en Configuración.' })
          // The path comes only from review_api.py's own resolution above, never from this request.
          if (parsed.value.full) bufferAndServeWithRange(req, res, send, ffmpeg, String(info.path), Number(info.startSeconds))
          else streamClip(req, res, send, ffmpeg, String(info.path), Number(info.startSeconds), Number(info.durationSeconds))
          return
        }

        if (url.pathname === `${REVIEW_BASE}/cue-audio` && req.method === 'GET') {
          const parsed = parseCueAudioQuery(url.searchParams)
          if (!parsed.ok) return send(400, { ok: false, error: 'BAD_REQUEST', message: parsed.message })
          const resolved = await resolveAudioPath(parsed.value.key)
          if (!resolved.ok) return send(resolved.status, resolved.body)
          const { centerMs, pad, full } = parsed.value
          // full: true streams the whole track (startSeconds 0, real EOF via bufferAndServeWithRange - no
          // duration hint needed there) instead of the pad-bounded clip around centerMs.
          const startSeconds = full ? 0 : Math.max(0, centerMs / 1000 - pad)
          const durationSeconds = Math.max(0, centerMs / 1000 + pad - startSeconds)
          const ffmpeg = await findFfmpeg()
          if (!ffmpeg) return send(500, { ok: false, error: 'NO_FFMPEG', message: 'No encuentro ffmpeg: revisá «Revisar el sistema» en Configuración.' })
          if (full) bufferAndServeWithRange(req, res, send, ffmpeg, resolved.path, startSeconds)
          else streamClip(req, res, send, ffmpeg, resolved.path, startSeconds, durationSeconds)
          return
        }

        if (url.pathname === `${REVIEW_BASE}/waveform` && req.method === 'GET') {
          const parsed = parseWaveformQuery(url.searchParams)
          if (!parsed.ok) return send(400, { ok: false, error: 'BAD_REQUEST', message: parsed.message })
          const resolved = await resolveAudioPath(parsed.value.key)
          if (!resolved.ok) return send(resolved.status, resolved.body)
          const ffmpeg = await findFfmpeg()
          if (!ffmpeg) return send(500, { ok: false, error: 'NO_FFMPEG', message: 'No encuentro ffmpeg: revisá «Revisar el sistema» en Configuración.' })
          try {
            const result = await waveformFor(WAVEFORM_CACHE_DIR, resolved.path, (path) => decodePcm(ffmpeg, path))
            return send(200, { ok: true, ...result })
          } catch (err) {
            return send(500, { ok: false, error: 'WAVEFORM_FAILED', message: 'No pude generar la forma de onda de este track.', detail: String(err) })
          }
        }

        let body: Record<string, unknown> | null = {}
        if (req.method === 'POST') {
          try {
            let raw = ''
            for await (const chunk of req) {
              raw += chunk
              if (raw.length > MAX_BODY_BYTES) throw new Error('too_large')
            }
            body = raw ? JSON.parse(raw) : {}
            if (body === null || typeof body !== 'object' || Array.isArray(body)) body = null
          } catch {
            body = null
          }
        }
        const out = await handler.handle(req.method ?? 'GET', url.pathname, url.searchParams, body)
        if (!out) return next()
        send(out.status, out.body)
      })
    },
  }
}
