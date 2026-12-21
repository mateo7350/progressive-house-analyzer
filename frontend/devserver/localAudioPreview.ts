// POST /api/library/preview-waveform (2026-10-15): waveform preview for a LOCAL WAV/AIFF file the user is about to
// add via "Agregar archivos" (LibraryView.tsx), BEFORE they commit to importing/analyzing it (the full PHA
// analysis takes several minutes). The whole point is "decide before committing", so this route leaves no trace:
// the uploaded bytes are piped straight into ffmpeg's stdin and are NEVER written to disk - not even a temp file,
// unlike every other upload route in this project (bandcampProxyPlugin.ts's /import, localFileImportPlugin.ts's
// /add-local-files both stage to a temp dir first). That staging exists there because the file is actually being
// kept; here it's a pure decode-and-discard, so a temp file would be pointless disk I/O - ffmpeg can read WAV/AIFF
// sequentially from a pipe with no seeking needed, so stdin works directly.
//
// Reuses rmsEnvelope/normalizeToOwnRange from discoverWaveformCache.ts UNCHANGED - same RMS + per-track-percentile
// scaling Discover's own preview waveform already uses (see that file's header comment for why: true-sample-peak
// on a loud/limited master looks flat next to real Rekordbox data; RMS tracks the energy/density changes that
// genuinely vary). No new caching here (see the design discussion this followed): each file is picked fresh each
// time, decode is well under a second for a local file (no network/streaming involved at all, unlike Bandcamp's
// mp3-128 preview), and the browser's File API never exposes a stable real filesystem path to key a cache by.
import type { Middleware } from './middleware'
import { spawn } from 'node:child_process'
import { extname } from 'node:path'
import type { IncomingMessage } from 'node:http'
import { findFfmpeg } from './rekordboxReviewPlugin'
import { pcm16LEToSamples } from './waveformPeaks'
import { rmsEnvelope, normalizeToOwnRange, PREVIEW_SAMPLE_RATE, PREVIEW_PEAKS_PER_SECOND, SCALE_PERCENTILE } from './discoverWaveformCache'
import { IMPORTABLE_AUDIO_EXTS } from './bandcampProxyPlugin'
import { T } from '../src/texts'

/** Decodes the request body - piped straight into ffmpeg's stdin, never buffered to a file - to raw mono 16-bit
 * PCM. Rejects with ffmpeg's own stderr (truncated) on a non-zero exit, e.g. a file ffmpeg can't parse at all. */
export function decodePcmFromStdin(ffmpeg: string, req: IncomingMessage): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    const args = ['-v', 'error', '-i', 'pipe:0', '-ac', '1', '-ar', String(PREVIEW_SAMPLE_RATE), '-f', 's16le', '-']
    const child = spawn(ffmpeg, args, { stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true })
    const chunks: Buffer[] = []
    child.stdout.on('data', (d) => chunks.push(d))
    let stderr = ''
    child.stderr.on('data', (d) => (stderr += String(d)))
    child.on('error', reject)
    child.on('close', (code) => {
      if (code !== 0) reject(new Error(stderr.slice(0, 300) || T.server.localAudioPreview.ffmpegExitedWithCode(code)))
      else resolve(Buffer.concat(chunks))
    })
    req.on('error', (err) => {
      child.kill()
      reject(err)
    })
    // ffmpeg can close stdin once it has decoded everything it needs - that end/error on the write side is
    // expected, not a real failure; the 'close' handler above (ffmpeg's actual exit code) decides success.
    req.pipe(child.stdin).on('error', () => {})
  })
}

export function createLibraryWaveformPreviewApi(): Middleware {
  return async (req, res, next) => {
    if (!req.url) return next()
    const reqUrl = new URL(req.url, 'http://localhost')
    if (reqUrl.pathname !== '/api/library/preview-waveform' || req.method !== 'POST') return next()

    const sendJson = (status: number, body: unknown) => {
      res.statusCode = status
      res.setHeader('Content-Type', 'application/json')
      res.end(JSON.stringify(body))
    }
    const decodeHeader = (h: string | string[] | undefined) => (typeof h === 'string' ? decodeURIComponent(h) : '')
    const originalFilename = decodeHeader(req.headers['x-pha-filename'])
    const ext = extname(originalFilename).slice(1).toLowerCase()
    if (!IMPORTABLE_AUDIO_EXTS.has(ext)) {
      sendJson(400, { error: 'unsupported_file_type', ext, message: T.server.localAudioPreview.formatoNoSoportadoSoloSe(ext || '?') })
      return
    }
    const ffmpeg = await findFfmpeg()
    if (!ffmpeg) {
      sendJson(500, { error: 'NO_FFMPEG', message: T.server.localAudioPreview.noEncuentroFfmpegRevisaRevisar })
      return
    }
    try {
      const pcm = await decodePcmFromStdin(ffmpeg, req)
      const samples = pcm16LEToSamples(pcm)
      if (samples.length === 0) {
        sendJson(400, { error: 'empty_or_undecodable', message: T.server.localAudioPreview.noPudeLeerAudioDe })
        return
      }
      const raw = rmsEnvelope(samples, PREVIEW_SAMPLE_RATE, PREVIEW_PEAKS_PER_SECOND)
      const envelope = normalizeToOwnRange(raw, SCALE_PERCENTILE)
      const durationMs = Math.round((samples.length / PREVIEW_SAMPLE_RATE) * 1000)
      sendJson(200, { ok: true, peaksPerSecond: PREVIEW_PEAKS_PER_SECOND, durationMs, envelope })
    } catch (err) {
      sendJson(502, { error: 'decode_failed', message: String(err) })
    }
  }
}
