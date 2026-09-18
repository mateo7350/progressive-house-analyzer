// Track pool + combined data loader for GAME 4: FULL MIX PLANNING.
//
// ELIGIBILITY (R6 revision): the candidate pool AND eligibility are now
// both sourced live from the Track Registry
// (GET /api/tracks/trainer-eligible, computed server-side by
// getTrainerEligibleTracks() - never persisted, never a hardcoded list
// here). The underlying gate is unchanged in spirit from the original
// design (real Rekordbox ANLZ waveform must actually resolve - no
// synthetic/mock fallback, ever) but is now derived from cached Registry
// facts (rekordbox.importedStatus/anlzAvailable/waveformUsable +
// analysis.status) refreshed by the separate, explicit R5 sync job,
// instead of a live per-track fetch probe. New Official Library tracks
// that haven't been imported to Rekordbox continue to exist normally
// everywhere else (Discover/Prepare/Analyze/Section Ground Truth/
// Approval) - they simply don't appear in this pool until Rekordbox import
// + a Registry sync confirm real usable ANLZ data for them.
//
// `FullMixTrackDef.id` is deliberately the Registry entry's
// `analysisTrackId` (e.g. 'running_in_circles', not its `registryTrackId`
// UUID) - every real loader below (halfQuadratureGrid/beatGrid/
// realTrackWaveform/groundTruth/memoryCues) fetches static JSON keyed by
// that slug, exactly as it always has. `registryTrackId` is used only to
// ask the backend for the eligible pool in the first place; this file
// never assumes registryTrackId == analysisTrackId == a Rekordbox id.
//
// Deliberately still not an extension of gameData.ts's TRAINER_TRACKS
// (shared by Games 1-3, frozen, untouched by R6) - per the instruction not
// to touch Games 1-3, this file only ever reads their existing public JSON
// exports, never their source list.
import { loadHalfQuadratureGrid, type HalfQuadratureGrid } from '../../../data/halfQuadratureGridData'
import { loadBeatGrid } from '../../shared/beatGridData'
import { loadRealTrackWaveform, type RealTrackWaveform } from '../../../data/realWaveformData'
import type { BeatGrid } from '../../shared/pivotMatchTypes'
import type { SectionGroundTruth } from '../../../prepare/sectionGroundTruth'
import { loadMemoryCueProjection, type MemoryCueProjection } from './memoryCueColors'

export interface FullMixTrackDef {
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

export interface FullMixTrackData {
  id: string
  def: FullMixTrackDef
  halfQuadratureGrid: HalfQuadratureGrid
  beatGrid: BeatGrid
  /** Required, never null, by construction - loadFullMixTrackData()
   * already refuses to return data for a track without real Rekordbox
   * ANLZ waveform (see ELIGIBILITY above). No synthetic/mock fallback. */
  real: RealTrackWaveform
  groundTruth: SectionGroundTruth | null // null means NO_GROUND_TRUTH for this whole track, not an error
  /** Real H/V/R Memory Cue projection (analyze_new_library_track_v1.py's
   * output), when it exists. null for tracks that never went through that
   * real pipeline (e.g. Games 1-3's legacy pool) - never fabricated. */
  memoryCues: MemoryCueProjection | null
  durationSeconds: number
}

async function fetchGroundTruth(trackId: string): Promise<SectionGroundTruth | null> {
  try {
    const res = await fetch(`/api/pha-analysis/section-ground-truth?trackId=${encodeURIComponent(trackId)}`)
    if (!res.ok) return null
    const body = await res.json()
    return body.exists ? body.groundTruth : null
  } catch {
    return null
  }
}

let eligibleCache: Promise<FullMixTrackDef[]> | null = null

async function fetchTrainerEligibleTracks(): Promise<FullMixTrackDef[]> {
  try {
    const res = await fetch('/api/tracks/trainer-eligible')
    if (!res.ok) return []
    const body = await res.json()
    const tracks: TrainerEligibleTrackResponse[] = Array.isArray(body.tracks) ? body.tracks : []
    // id = analysisTrackId, never registryTrackId - see this file's own
    // header note. bpm falls back to 0 only for display purposes if the
    // Registry entry genuinely has no real bpm recorded yet.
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

/** The real, live Game 4 pool: whatever the Registry currently reports as
 * eligible (docs/TRACK_REGISTRY_V1_DESIGN.md section 8.3 - IMPORTED +
 * anlzAvailable + waveformUsable + analysis READY, computed server-side,
 * never persisted, never hardcoded here). Empty is a valid, expected
 * result (e.g. nothing synced yet) - callers must render "No eligible
 * tracks available," never fall back to a hardcoded/demo track. */
export async function loadEligibleTracks(): Promise<FullMixTrackDef[]> {
  if (!eligibleCache) eligibleCache = fetchTrainerEligibleTracks()
  return eligibleCache
}

/** Loads everything one track needs for Game 4. Returns null if the track
 * isn't in the current eligible pool, fails the Rekordbox-ANLZ real-data
 * load (real === null) OR is missing its half-quadrature/beat grid - all
 * are hard requirements, none has a synthetic fallback. Section Ground
 * Truth and Memory Cues stay optional (a track can be Rekordbox-eligible
 * with no ground truth yet - those are independent facts, not a reason to
 * exclude it from Game 4). */
export async function loadFullMixTrackData(trackId: string): Promise<FullMixTrackData | null> {
  const candidates = await loadEligibleTracks()
  const def = candidates.find((t) => t.id === trackId)
  if (!def) return null
  const [halfQuadratureGrid, beatGrid, real, groundTruth, memoryCues] = await Promise.all([
    loadHalfQuadratureGrid(trackId),
    loadBeatGrid(trackId),
    loadRealTrackWaveform(trackId),
    fetchGroundTruth(trackId),
    loadMemoryCueProjection(trackId),
  ])
  if (!halfQuadratureGrid || !beatGrid || !real) return null
  const durationSeconds = halfQuadratureGrid.positions[halfQuadratureGrid.positions.length - 1]?.timeSeconds ?? 0
  return { id: trackId, def, halfQuadratureGrid, beatGrid, real, groundTruth, memoryCues, durationSeconds }
}
