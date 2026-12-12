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

import { z } from 'zod'
import { apiGet, apiGetOptional } from '../../api/client'
import { TrainerEligibleSchema } from '../../api/phaSchemas'
import type { PssiBoundaries, QuadratureGrid } from './types'

const RawQuadratureGridSchema = z.object({
  track_id: z.string(),
  n: z.number(),
  quadratures: z.array(z.object({ index: z.number(), start_seconds: z.number(), end_seconds: z.number(), broadband_dbfs: z.number().nullish() })),
})
const RawPssiSchema = z.object({
  track_id: z.string(),
  mood_bank: z.string(),
  valid_boundaries: z.array(z.object({ quadrature_index: z.number(), snapped_time_seconds: z.number(), kind: z.number(), label: z.string() })),
})

const quadratureCache = new Map<string, Promise<QuadratureGrid | null>>()
const pssiCache = new Map<string, Promise<PssiBoundaries | null>>()

async function fetchQuadratureGridOnce(trackId: string): Promise<QuadratureGrid | null> {
  try {
    const raw = await apiGetOptional(`/quadrature-grid/${trackId}.json`, RawQuadratureGridSchema)
    if (!raw) return null
    return {
      trackId: raw.track_id,
      n: raw.n,
      quadratures: raw.quadratures.map((q) => ({
        index: q.index,
        startSeconds: q.start_seconds,
        endSeconds: q.end_seconds,
        broadbandDbfs: q.broadband_dbfs ?? undefined,
      })),
    }
  } catch (err) {
    console.error('[gameData]', err)
    return null
  }
}

async function fetchPssiBoundariesOnce(trackId: string): Promise<PssiBoundaries | null> {
  try {
    const raw = await apiGetOptional(`/pssi-boundaries/${trackId}.json`, RawPssiSchema)
    if (!raw) return null
    return {
      trackId: raw.track_id,
      moodBank: raw.mood_bank,
      boundaries: raw.valid_boundaries.map((b) => ({
        quadratureIndex: b.quadrature_index,
        timeSeconds: b.snapped_time_seconds,
        kind: b.kind,
        label: b.label,
      })),
    }
  } catch (err) {
    console.error('[gameData]', err)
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

// Frozen legacy fallback - the two POC tracks whose data predates the Track
// Registry (see TRACKS_TO_REGISTER in
// scripts/product/backfill_trainer_tracks_track_registry_v1.py). Not used
// directly by any game menu anymore - loadEligibleTracks() below is the
// real, live pool now that both are also registered in the Track Registry.
export const TRAINER_TRACKS = [
  { id: 'running_in_circles', label: 'Running In Circles (Dion Paola Aus Remix)' },
  { id: 'escape_velocity', label: 'Escape Velocity (Ezequiel Arias Remix)' },
]

export interface EligibleTrack {
  id: string
  name: string
  artist: string
  bpm: number
}

let eligibleCache: Promise<EligibleTrack[]> | null = null

async function fetchTrainerEligibleTracks(): Promise<EligibleTrack[]> {
  try {
    const { tracks } = await apiGet('/api/tracks/trainer-eligible', TrainerEligibleSchema)
    // id = analysisTrackId, never registryTrackId - every real Trainer
    // loader (loadQuadratureGrid/loadPssiBoundaries/loadHalfQuadratureGrid/
    // loadBeatGrid/loadRealTrackWaveform) fetches static JSON keyed by that
    // slug, not the registry UUID.
    return tracks.map((t) => ({
      id: t.analysisTrackId,
      name: t.title || t.analysisTrackId,
      artist: t.artist || 'Artista desconocido',
      bpm: t.bpm ?? 0,
    }))
  } catch (err) {
    console.error('[gameData]', err)
    return []
  }
}

/** The real, live Mix Trainer track pool for all 4 games: whatever the
 * Track Registry currently reports as eligible (real Rekordbox import +
 * ANLZ + waveform usable + analysis READY - computed server-side, never
 * persisted, never hardcoded here; same rule Game 4 already used before
 * this was promoted here from fullMixPlanningData.ts). Empty is a valid,
 * expected result (e.g. nothing synced yet) - callers must render "no
 * eligible tracks available," never fall back to a hardcoded/demo track. */
export function loadEligibleTracks(): Promise<EligibleTrack[]> {
  if (!eligibleCache) eligibleCache = fetchTrainerEligibleTracks()
  return eligibleCache
}

/** Picks a uniformly random item - used so a game's default track selection
 * isn't always the same array index (previously always TRAINER_TRACKS[0]).
 * Players can still change the selection via the existing dropdowns. */
export function pickRandom<T>(items: T[]): T {
  return items[Math.floor(Math.random() * items.length)] as T
}

/** Picks two distinct random items from `items` (falls back to the same
 * item twice only if `items` has fewer than 2 entries). Used to randomize
 * which track lands on "A" vs "B" instead of always the array's first two. */
export function pickTwoDistinct<T>(items: T[]): [T, T] {
  if (items.length === 0) throw new Error('pickTwoDistinct: items is empty')
  const first = pickRandom(items)
  const rest = items.filter((item) => item !== first)
  const second = rest.length > 0 ? pickRandom(rest) : first
  return [first, second]
}
