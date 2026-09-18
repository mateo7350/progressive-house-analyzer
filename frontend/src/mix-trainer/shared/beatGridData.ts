// Loader for the real Rekordbox beat grid (PQTZ), exported read-only by
// scripts/export_beatgrid_for_trainer_v1.py into
// frontend/public/beatgrid/<track_id>.json. Used by GAME 2 (Pivot Match) to
// snap a free-form overview click to the nearest real beat.

import type { BeatGrid } from './pivotMatchTypes'

const cache = new Map<string, Promise<BeatGrid | null>>()

async function fetchOnce(trackId: string): Promise<BeatGrid | null> {
  try {
    const res = await fetch(`/beatgrid/${trackId}.json`)
    if (!res.ok) return null
    const raw = await res.json()
    return { trackId, beatTimesSeconds: raw.beat_times_seconds }
  } catch {
    return null
  }
}

export function loadBeatGrid(trackId: string): Promise<BeatGrid | null> {
  if (!cache.has(trackId)) cache.set(trackId, fetchOnce(trackId))
  return cache.get(trackId)!
}
