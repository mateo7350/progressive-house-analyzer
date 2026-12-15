// Display-only hex mapping for the memory cue color labels of the track's plan
// (GREEN/AQUAMARINE/YELLOW/BLUE/PINK/PURPLE/ORANGE/RED). A label->hex lookup
// for drawing a Marker on the CDJ screen; the color itself is decided by the plan.
export const MEMORY_CUE_COLOR_HEX: Record<string, string> = {
  GREEN: '#31b65b',
  AQUAMARINE: '#25cdb4',
  YELLOW: '#e2bc2d',
  BLUE: '#3777dd',
  PINK: '#e86eae',
  PURPLE: '#9b59c8',
  ORANGE: '#e88635',
  RED: '#e64b4b',
}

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
    console.error('[memoryCueColors]', trackId, err)
    return null
  }
}
