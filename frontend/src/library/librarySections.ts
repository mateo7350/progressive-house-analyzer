// Library's "Secciones" column and filter: how much of a track's section marks mate has answered.
import type { ReviewEntry } from '../prepare/reviewLogic'
import { T } from '../texts'

export type SectionsState = 'sin_marcar' | 'parciales' | 'completas'

export const SECTIONS_LABEL: Record<SectionsState, string> = { sin_marcar: T.library.librarySections.sinMarcar, parciales: T.library.librarySections.parciales, completas: T.library.librarySections.completas }

/** null = nothing to say yet (no current analysis): the same rule Prepare's own sections filter follows. */
export function sectionsOf(e: Pick<ReviewEntry, 'status' | 'sectionsState'>): SectionsState | null {
  return e.status === 'vigente' ? (e.sectionsState ?? 'sin_marcar') : null
}
