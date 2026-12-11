// Library's "Secciones" column and filter: how much of a track's section marks mate has answered.
import type { ReviewEntry } from '../prepare/reviewLogic'

export type SectionsState = 'sin_marcar' | 'parciales' | 'completas'

export const SECTIONS_LABEL: Record<SectionsState, string> = { sin_marcar: 'Sin marcar', parciales: 'Parciales', completas: 'Completas' }

/** null = nothing to say yet (no current analysis): the same rule Prepare's own sections filter follows. */
export function sectionsOf(e: Pick<ReviewEntry, 'status' | 'sectionsState'>): SectionsState | null {
  return e.status === 'vigente' ? (e.sectionsState ?? 'sin_marcar') : null
}
