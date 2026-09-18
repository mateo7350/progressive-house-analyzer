// Display-only hex mapping for the REAL Memory Cue colors produced by
// src/rekordbox_memorycue_colors.py's PRODUCT_STATE_COLOR_BY_BITS labels
// (GREEN/AQUAMARINE/YELLOW/BLUE/PINK/PURPLE/ORANGE/RED). This is purely a
// label->hex lookup for drawing a Marker on the CDJ screen - it does not
// duplicate or reinterpret the frozen bits->color decision itself, which
// is already materialized (as both label and djmd_cue_color) in each
// track's memory_cue_projection.json by the frozen Python pipeline.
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
    const res = await fetch(`/api/pha-analysis/memory-cues?trackId=${encodeURIComponent(trackId)}`)
    if (!res.ok) return null
    const body = await res.json()
    if (!body.exists) return null
    const raw = body.projection as { status: string; cue_count: number; cues: Array<{ start_seconds: number; quadrature: number; state_bits: string; color: string }> }
    return {
      status: raw.status as MemoryCueProjection['status'],
      cueCount: raw.cue_count,
      cues: raw.cues.map((c) => ({ startSeconds: c.start_seconds, quadrature: c.quadrature, stateBits: c.state_bits, color: c.color })),
    }
  } catch {
    return null
  }
}
