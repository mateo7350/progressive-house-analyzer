// Loaders for the Mix Trainer's real data: the quadrature grid (LF Clock V1
// + Anchor V2, exported by scripts/export_quadrature_grid_for_trainer_v1.py)
// and PSSI phrase boundaries already snapped/filtered to that grid
// (scripts/export_pssi_boundaries_for_trainer_v1.py). Both are read-only
// exports; nothing here talks to Rekordbox/ANLZ/DB6 directly - the frontend
// only ever fetches the already-materialized JSON.
//
// Adding a new track to the trainer later only requires running those two
// export scripts for it (PSSI export is optional - a track with no
// pssi-boundaries/<id>.json simply has EASY/MEDIUM unavailable for it) and
// making sure frontend/public/rekordbox-data/<id>.json (waveform) exists.

import type { PssiBoundaries, QuadratureGrid } from './types'

const quadratureCache = new Map<string, Promise<QuadratureGrid | null>>()
const pssiCache = new Map<string, Promise<PssiBoundaries | null>>()

async function fetchQuadratureGridOnce(trackId: string): Promise<QuadratureGrid | null> {
  try {
    const res = await fetch(`/quadrature-grid/${trackId}.json`)
    if (!res.ok) return null
    const raw = await res.json()
    return {
      trackId: raw.track_id,
      n: raw.n,
      quadratures: raw.quadratures.map((q: { index: number; start_seconds: number; end_seconds: number; broadband_dbfs?: number | null }) => ({
        index: q.index,
        startSeconds: q.start_seconds,
        endSeconds: q.end_seconds,
        broadbandDbfs: q.broadband_dbfs ?? undefined,
      })),
    }
  } catch {
    return null
  }
}

async function fetchPssiBoundariesOnce(trackId: string): Promise<PssiBoundaries | null> {
  try {
    const res = await fetch(`/pssi-boundaries/${trackId}.json`)
    if (!res.ok) return null
    const raw = await res.json()
    return {
      trackId: raw.track_id,
      moodBank: raw.mood_bank,
      boundaries: raw.valid_boundaries.map((b: { quadrature_index: number; snapped_time_seconds: number; kind: number; label: string }) => ({
        quadratureIndex: b.quadrature_index,
        timeSeconds: b.snapped_time_seconds,
        kind: b.kind,
        label: b.label,
      })),
    }
  } catch {
    return null
  }
}

export function loadQuadratureGrid(trackId: string): Promise<QuadratureGrid | null> {
  if (!quadratureCache.has(trackId)) quadratureCache.set(trackId, fetchQuadratureGridOnce(trackId))
  return quadratureCache.get(trackId)!
}

export function loadPssiBoundaries(trackId: string): Promise<PssiBoundaries | null> {
  if (!pssiCache.has(trackId)) pssiCache.set(trackId, fetchPssiBoundariesOnce(trackId))
  return pssiCache.get(trackId)!
}

export const TRAINER_TRACKS = [
  { id: 'running_in_circles', label: 'Running In Circles (Dion Paola Aus Remix)' },
  { id: 'escape_velocity', label: 'Escape Velocity (Ezequiel Arias Remix)' },
]
