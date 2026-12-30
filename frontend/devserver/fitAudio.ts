// GET /api/training/segment?trackId=&from=&length=&tempo= - the sound of one stretch of one marked track, for the two
// decks of «Encastrar fragmentos». Read-only: ffmpeg reads the track's own file and writes straight into the answer
// (raw stereo 16-bit 44100 Hz), so nothing is ever left on disk. `tempo` changes the speed without changing the pitch,
// which is how track B is brought to A's BPM. The path is the one Rekordbox has for that id, never one from the request.
import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { extname } from 'node:path'
import type { MarkedTrack, MarkedTracks } from './fitTracks'
import type { Middleware } from './middleware'
import { findFfmpeg } from './rekordboxReviewPlugin'

export const SEGMENT_RATE = 44100
/** How early an MP3 comes out of the decoder against Rekordbox's clock (1105 samples; grid_offset_review_v1 has the
 *  same figure, measured on the real library). Sent along for when the game cannot measure it. */
const MP3_LEAD_SECONDS = 1105 / 44100
const AUDIO_EXTENSIONS = new Set(['.wav', '.mp3', '.flac', '.m4a', '.aiff', '.aif', '.ogg'])
const SAFE_ID = /^[A-Za-z0-9_.-]{1,80}$/
const MAX_SECONDS = 20 * 60

export interface Segment { trackId: string; from: number; length: number; tempo: number }

/** null = not a request this answers: a bad id, a range outside a track, or a speed beyond the CDJ's ±6 % (and a hair). */
export function parseSegment(query: URLSearchParams): Segment | null {
  const trackId = query.get('trackId') ?? ''
  const [from, length, tempo] = ['from', 'length', 'tempo'].map((key) => Number(query.get(key) ?? (key === 'tempo' ? '1' : 'x'))) as [number, number, number]
  if (!SAFE_ID.test(trackId) || !Number.isFinite(from) || !Number.isFinite(length) || !Number.isFinite(tempo)) return null
  if (from < 0 || from > MAX_SECONDS || length <= 0 || length > MAX_SECONDS || tempo < 0.93 || tempo > 1.07) return null
  return { trackId, from, length, tempo }
}

export function segmentArgs(path: string, segment: Segment): string[] {
  const speed = Math.abs(segment.tempo - 1) > 0.0001 ? ['-af', `atempo=${segment.tempo.toFixed(6)}`] : []
  return ['-v', 'error', '-ss', segment.from.toFixed(4), '-t', segment.length.toFixed(4), '-i', path, '-vn', ...speed, '-ac', '2', '-ar', String(SEGMENT_RATE), '-f', 's16le', 'pipe:1']
}

/** The track's audio file, or null when there is none to play. */
export function trackAudioPath(tracks: MarkedTrack[], trackId: string): string | null {
  const path = tracks.find((t) => t.contentId === trackId)?.path
  return path && AUDIO_EXTENSIONS.has(extname(path).toLowerCase()) && existsSync(path) ? path : null
}

export function createFitAudioApi(list: MarkedTracks): Middleware {
  return async (req, res, next) => {
    const url = new URL(req.url ?? '/', 'http://localhost')
    if (url.pathname !== '/api/training/segment' || req.method !== 'GET') return next()
    const fail = (status: number, error: string) => {
      res.statusCode = status
      res.setHeader('Content-Type', 'application/json')
      res.end(JSON.stringify({ ok: false, error }))
    }
    const segment = parseSegment(url.searchParams)
    if (!segment) return fail(400, 'BAD_SEGMENT')
    let path: string | null
    try {
      path = trackAudioPath(await list(), segment.trackId)
    } catch (err) {
      console.error('[fitAudio]', err)
      return fail(500, 'TRACKS_UNREADABLE')
    }
    if (!path) return fail(404, 'NO_AUDIO')
    const ffmpeg = await findFfmpeg()
    if (!ffmpeg) return fail(500, 'NO_FFMPEG')
    const child = spawn(ffmpeg, segmentArgs(path, segment), { stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true })
    let said = ''
    child.stderr.on('data', (d) => { said = (said + String(d)).slice(-400) })
    child.stdout.once('data', (first: Buffer) => {
      res.statusCode = 200
      res.setHeader('Content-Type', 'application/octet-stream')
      res.setHeader('X-Pha-Lead-Seconds', String(extname(path).toLowerCase() === '.mp3' ? MP3_LEAD_SECONDS : 0))
      res.write(first)
      child.stdout.pipe(res)
    })
    child.on('error', (err) => {
      console.error('[fitAudio]', err)
      if (!res.headersSent) fail(500, 'DECODE_FAILED')
    })
    child.on('close', (code) => {
      if (code !== 0 && code !== null) console.error('[fitAudio]', said)
      if (!res.headersSent) fail(500, 'DECODE_FAILED')
      else if (code !== 0) res.destroy() // cut short: the game must not take half a stretch for the whole one
    })
    // the game was left, or the round changed: stop reading
    res.on('close', () => child.kill())
  }
}
