// The memory cues of a track's current PHA plan, as the screens that draw them read them.
import { apiGetOptional } from '../../../api/client'
import { MemoryCuesSchema } from '../../../api/phaSchemas'

export interface RealMemoryCue {
  startSeconds: number
  quadrature: number
  stateBits: string
  color: string
}

export interface MemoryCueProjection {
  status: 'READY' | 'MANUAL_REVIEW' | 'FAILED'
  cueCount: number
  cues: RealMemoryCue[]
}

export async function loadMemoryCueProjection(trackId: string): Promise<MemoryCueProjection | null> {
  try {
    const body = await apiGetOptional(`/api/pha-analysis/memory-cues?trackId=${encodeURIComponent(trackId)}`, MemoryCuesSchema)
    if (!body?.exists || !body.projection) return null
    const raw = body.projection
    return {
      status: raw.status,
      cueCount: raw.cue_count,
      cues: raw.cues.map((c) => ({ startSeconds: c.start_seconds, quadrature: c.quadrature, stateBits: c.state_bits, color: c.color })),
    }
  } catch (err) {
    console.error('[memoryCues]', trackId, err)
    return null
  }
}
