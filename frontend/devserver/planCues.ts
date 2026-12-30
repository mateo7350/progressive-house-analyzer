// The cues "Planificar una mezcla" draws are the ones of the track's CURRENT plan (data/harm_plans/<content_id>.json),
// the same list Rekordbox gets. Read-only: nothing is computed here.
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { readRegistry } from './trackRegistryStore'

interface PlanCue {
  start_seconds: number
  quadrature: number
  state_bits: string
  color: string
}

export interface PlanCueProjection {
  status: 'READY'
  cue_count: number
  cues: PlanCue[]
}

/** Null when the track is not in Rekordbox, has no plan yet or the plan cannot be read: the game then shows no cues. */
/** The cues of the current plan of a track of Rekordbox; null without a plan or without cues. */
export function contentCues(dataDir: string, contentId: string): PlanCue[] | null {
  try {
    const path = join(dataDir, 'harm_plans', `${contentId}.json`)
    if (!existsSync(path)) return null
    const cues = (JSON.parse(readFileSync(path, 'utf-8')) as { plan?: { projected_cues?: PlanCue[] } | null }).plan?.projected_cues
    return cues?.length ? cues : null
  } catch (err) {
    console.error('[planCues]', contentId, err)
    return null
  }
}

export function currentPlanCues(dataDir: string, analysisTrackId: string): PlanCueProjection | null {
  try {
    const entry = Object.values(readRegistry(join(dataDir, 'track_registry.json')).tracks).find((t) => t.analysis.track_id === analysisTrackId)
    const contentId = entry?.rekordbox.content_id
    if (!contentId) return null
    const cues = contentCues(dataDir, contentId)
    if (!cues) return null
    return {
      status: 'READY',
      cue_count: cues.length,
      cues: cues.map((c) => ({ start_seconds: c.start_seconds, quadrature: c.quadrature, state_bits: c.state_bits, color: c.color })),
    }
  } catch (err) {
    console.error('[planCues]', analysisTrackId, err)
    return null
  }
}
