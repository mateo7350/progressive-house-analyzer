// GET /api/training/tracks - what «Encastrar fragmentos» needs of every track with its sections marked, put together
// from what PHA and Rekordbox already have for it: the marks and Rekordbox's facts (review_api's "section-marks"), the
// beat grid PHA saved when it planned the track and the plan's cues. Nothing to import, export or sync, and it is read
// again each time, so a track just marked is there. Read-only.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Middleware } from './middleware'
import { contentCues } from './planCues'
import { REPO_ROOT } from './paths'
import type { RunPython } from './pythonWorker'

export interface MarkedTrack { contentId: string; marks: number[]; title: string; artist: string; key: string; bpm: number; path: string }
export type MarkedTracks = () => Promise<MarkedTrack[]>

export const markedTracks = (runPython: RunPython): MarkedTracks => async () => {
  const result = await runPython('section-marks', {})
  if (result.ok !== true) throw new Error(`SECTION_MARKS: ${String(result.error)} ${String(result.message ?? '')}`)
  return result.tracks as MarkedTrack[]
}

/** The beat grid PHA saved for the track, in seconds; null when there is none yet (it is saved with the plan). */
function beatsOf(dataDir: string, contentId: string): number[] | null {
  try {
    const saved = JSON.parse(readFileSync(join(dataDir, 'harm_grid_cache', `${contentId}.json`), 'utf-8')) as { grid?: { time_ms: number }[] }
    return saved.grid?.length ? saved.grid.map((beat) => beat.time_ms / 1000) : null
  } catch (err) {
    if ((err as NodeJS.ErrnoException).code !== 'ENOENT') console.error('[fitTracks]', contentId, err)
    return null
  }
}

/** A marked track as the game gets it (never its file's path); null while PHA has no grid or no plan for it. */
export function trackForGame(dataDir: string, track: MarkedTrack) {
  const beats = beatsOf(dataDir, track.contentId)
  const cues = contentCues(dataDir, track.contentId)
  if (!beats || !cues) return null
  const { contentId, marks, title, artist, key, bpm } = track
  return { contentId, marks, title, artist, key, bpm, beats, cues: cues.map((c) => ({ start_seconds: c.start_seconds, color: c.color })) }
}

export function createFitTracksApi(list: MarkedTracks, dataDir = join(REPO_ROOT, 'data')): Middleware {
  return async (req, res, next) => {
    const url = new URL(req.url ?? '/', 'http://localhost')
    if (url.pathname !== '/api/training/tracks' || req.method !== 'GET') return next()
    const send = (status: number, body: unknown) => {
      res.statusCode = status
      res.setHeader('Content-Type', 'application/json')
      res.end(JSON.stringify(body))
    }
    try {
      send(200, { ok: true, tracks: (await list()).flatMap((t) => trackForGame(dataDir, t) ?? []) })
    } catch (err) {
      console.error('[fitTracks]', err)
      send(500, { ok: false, error: 'TRACKS_UNREADABLE' })
    }
  }
}
