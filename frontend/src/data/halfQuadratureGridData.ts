// Loader for GAME 3's half-quadrature (16-beat) pivot grid + ENERGY
// CONTINUITY windows, exported read-only by
// scripts/export_half_quadrature_energy_for_trainer_v1.py into
// frontend/public/half-quadrature-grid/<track_id>.json.
//
// Every position's `timeSeconds` is a REAL timestamp from the same cached
// Anchor V2 beat_times array the 32-beat quadrature-grid export is built
// from - never a linear interpolation of quadrature start/end. Game 1 and
// Game 2 do not use this file at all.

export interface HalfQuadraturePosition {
  beatIndex: number
  timeSeconds: number
  quadratureIndex: number
  isHalf: boolean
  /** broadband_dbfs over the 16 real beats immediately BEFORE this
   * position, or null if unavailable (start of track, or too short a
   * segment) - never invented. */
  before16Dbfs: number | null
  /** broadband_dbfs over the 16 real beats immediately AFTER this
   * position, or null if unavailable (end of track). */
  after16Dbfs: number | null
}

export interface HalfQuadratureGrid {
  trackId: string
  beatsPerStep: number
  positions: HalfQuadraturePosition[]
}

const cache = new Map<string, Promise<HalfQuadratureGrid | null>>()

async function fetchOnce(trackId: string): Promise<HalfQuadratureGrid | null> {
  try {
    const res = await fetch(`/half-quadrature-grid/${trackId}.json`)
    if (!res.ok) return null
    const raw = await res.json()
    return {
      trackId: raw.track_id,
      beatsPerStep: raw.beats_per_step,
      positions: raw.positions.map(
        (p: { beat_index: number; time_seconds: number; quadrature_index: number; is_half: boolean; before_16beats_dbfs: number | null; after_16beats_dbfs: number | null }) => ({
          beatIndex: p.beat_index,
          timeSeconds: p.time_seconds,
          quadratureIndex: p.quadrature_index,
          isHalf: p.is_half,
          before16Dbfs: p.before_16beats_dbfs,
          after16Dbfs: p.after_16beats_dbfs,
        }),
      ),
    }
  } catch {
    return null
  }
}

export function loadHalfQuadratureGrid(trackId: string): Promise<HalfQuadratureGrid | null> {
  if (!cache.has(trackId)) cache.set(trackId, fetchOnce(trackId))
  return cache.get(trackId)!
}
