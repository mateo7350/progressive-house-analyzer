// «Sacar tema»: the one way to take a track out (it replaced «Quitar de PHA», «Eliminar» and «Olvidar»).
// Pure decisions for RemoveTrackDialog.tsx: where each selected track is, which calls take it out, and when the
// confirm button may be pressed. The one question is whether it ALSO leaves Rekordbox; the default is no.
import type { BatchDeletePreviewRow, DeletePreview } from './reviewLogic'

export interface RemoveTarget {
  /** Unique in the selection (the screen's own row key). */
  id: string
  label: string
  /** The review list's key; absent for a track PHA has not analyzed yet. */
  key?: string
  /** data/track_registry.json id, when the track has a registry entry. */
  registryTrackId?: string
}

/** What the registry side knows about a track (GET /api/tracks/{id}/remove-preview). */
export interface RegistryFacts {
  ok: boolean
  stillInRekordbox?: boolean
  message?: string
}

export type Where = 'rekordbox' | 'rekordbox_unanalyzed' | 'outside'

export interface RemoveRow {
  target: RemoveTarget
  where: Where
  /** Set when the track can also be deleted from Rekordbox from here. */
  preview?: DeletePreview
  /** Why nothing can be done with this track; it is left out of every call. */
  blocked?: string
}

export function classify(target: RemoveTarget, deleteRow: BatchDeletePreviewRow | undefined, registry: RegistryFacts | undefined): RemoveRow {
  if (deleteRow?.ok) return { target, where: 'rekordbox', preview: deleteRow }
  if (deleteRow && deleteRow.error !== 'NOT_IN_REKORDBOX') return { target, where: 'outside', blocked: deleteRow.message ?? deleteRow.error }
  if (target.registryTrackId && !registry?.ok) return { target, where: 'outside', blocked: registry?.message ?? 'No pude leer este tema.' }
  if (!target.key && !target.registryTrackId) return { target, where: 'outside', blocked: 'PHA no tiene datos de este tema.' }
  return { target, where: !target.key && registry?.stillInRekordbox ? 'rekordbox_unanalyzed' : 'outside' }
}

export interface RemovePlan {
  /** Deleted from Rekordbox (and the audio file moved to «Eliminados»). */
  deleteKeys: string[]
  /** Still in Rekordbox, PHA only stops showing them: nothing is moved or deleted. */
  hideKeys: string[]
  /** Not in Rekordbox: PHA stops showing them. */
  forgetKeys: string[]
  /** Their PHA data (and, when Rekordbox does not have them, the audio file) is removed. */
  registry: Array<{ registryTrackId: string; target: RemoveTarget }>
}

export function planRemoval(rows: RemoveRow[], alsoRekordbox: boolean): RemovePlan {
  const plan: RemovePlan = { deleteKeys: [], hideKeys: [], forgetKeys: [], registry: [] }
  for (const row of rows) {
    if (row.blocked) continue
    const { key, registryTrackId } = row.target
    if (row.where === 'rekordbox' && key) (alsoRekordbox ? plan.deleteKeys : plan.hideKeys).push(key)
    else {
      if (key) plan.forgetKeys.push(key)
      if (registryTrackId) plan.registry.push({ registryTrackId, target: row.target })
    }
  }
  return plan
}

/** More than one track leaving Rekordbox at once also needs this typed back. */
export function removeConfirmPhrase(count: number): string {
  return `BORRAR ${count}`
}

export interface RemoveDialogState {
  alsoRekordbox: boolean
  acknowledged: boolean
  typed: string
}

export const DEFAULT_REMOVE_DIALOG_STATE: RemoveDialogState = { alsoRekordbox: false, acknowledged: false, typed: '' }

export function rekordboxDeletions(rows: RemoveRow[], state: RemoveDialogState): number {
  return planRemoval(rows, state.alsoRekordbox).deleteKeys.length
}

export function canConfirmRemove(rows: RemoveRow[], rekordboxOpen: boolean, state: RemoveDialogState): boolean {
  if (!state.acknowledged || !rows.some((r) => !r.blocked)) return false
  const deletions = rekordboxDeletions(rows, state)
  if (deletions > 0 && rekordboxOpen) return false
  return deletions <= 1 || state.typed.trim() === removeConfirmPhrase(deletions)
}

/** What happens to one track, in the words shown before confirming. */
export function outcomeText(row: RemoveRow, alsoRekordbox: boolean): string {
  if (row.blocked) return `No se puede sacar: ${row.blocked}`
  if (row.where === 'rekordbox') {
    return alsoRekordbox
      ? 'Se borra de Rekordbox y su archivo de audio se mueve a «Eliminados».'
      : 'PHA deja de mostrarlo. Rekordbox y el archivo de audio quedan como están.'
  }
  if (row.where === 'rekordbox_unanalyzed') {
    return 'Se borran sus datos de PHA. Rekordbox y el archivo de audio quedan como están; de Rekordbox borralo a mano (PHA todavía no lo analizó).'
  }
  return row.target.registryTrackId
    ? 'No está en Rekordbox: se borran sus datos de PHA y su archivo de audio se mueve a «Eliminados».'
    : 'No está en Rekordbox: PHA deja de mostrarlo.'
}
