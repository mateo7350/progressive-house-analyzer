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

interface TrainerEligibleTrackResponse {
  registryTrackId: string
  analysisTrackId: string
  artist: string | null
  title: string | null
  bpm: number | null
  durationSeconds: number | null
  rekordboxContentId: string | null
}

let eligibleCache: Promise<EligibleTrack[]> | null = null

async function fetchTrainerEligibleTracks(): Promise<EligibleTrack[]> {
  try {
    const res = await fetch('/api/tracks/trainer-eligible')
    if (!res.ok) return []
    const body = await res.json()
    const tracks: TrainerEligibleTrackResponse[] = Array.isArray(body.tracks) ? body.tracks : []
    // id = analysisTrackId, never registryTrackId - every real Trainer
    // loader (loadQuadratureGrid/loadPssiBoundaries/loadHalfQuadratureGrid/
    // loadBeatGrid/loadRealTrackWaveform) fetches static JSON keyed by that
    // slug, not the registry UUID.
    return tracks.map((t) => ({
      id: t.analysisTrackId,
      name: t.title || t.analysisTrackId,
      artist: t.artist || 'Unknown artist',
      bpm: t.bpm ?? 0,
    }))
  } catch {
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
  return items[Math.floor(Math.random() * items.length)]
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
