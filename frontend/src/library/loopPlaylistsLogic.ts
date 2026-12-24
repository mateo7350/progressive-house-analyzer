// «Playlists de loops»: what the screen sends back to the write and how it words each line. Nothing here decides which track
// belongs in which playlist (that is Python's rule) and nothing here writes anything.
import type { LoopKey, LoopPlaylistsState, LoopWriteReport, PlaylistView } from '../api/reviewSchemas'
import { T } from '../texts'

export const loopId = (loop: LoopKey): string => String(loop)

/** The lists the person is looking at, by playlist: exactly what Python compares with what the rule gives now. Only the playlists
 * the write would keep (the colour ones, and «Sin armonía» once it has something). */
export function expectedLists(state: LoopPlaylistsState): Record<string, string[]> {
  const out: Record<string, string[]> = {}
  for (const p of state.playlists) if (p.willBeCreated) out[loopId(p.loop)] = p.entries.map((e) => e.contentId)
  return out
}

/** «Artista — Título» of a track the screen can read from Rekordbox's own view; the bare id when it cannot. */
export function trackLabel(contentId: string, tracks: PlaylistView['tracks']): string {
  const t = tracks[contentId]
  if (!t) return contentId
  const who = [t.artist, t.title].map((s) => s.trim()).filter(Boolean)
  return who.length === 0 ? T.library.loopPlaylistsPanel.sinTitulo : who.join(' — ')
}

/** One line of the confirmation: what happens to one playlist. */
export function writeLine(item: LoopWriteReport['playlists'][number]): string {
  const t = T.library.loopPlaylistsPanel
  const renamed = item.renamedFrom ? ` ${t.estadoRenombrar(item.renamedFrom, item.name)}` : ''
  return `${statusLine(item, t)}${renamed}`
}

function statusLine(item: LoopWriteReport['playlists'][number], t: typeof T.library.loopPlaylistsPanel): string {
  switch (item.status) {
    case 'create': return t.estadoCrear(item.name, item.added)
    case 'update': return t.estadoActualizar(item.name, item.added, item.removed)
    case 'unchanged': return t.estadoSinCambios(item.name)
    case 'edited_by_hand': return t.estadoEditada(item.name)
    case 'deleted_by_hand': return t.estadoBorrada(item.name)
    default: return item.name
  }
}

/** Does the write have anything to do? (a playlist created, or a track entering / leaving one) */
export function hasChanges(report: LoopWriteReport): boolean {
  return report.folder === 'create' || report.playlists.some((p) => p.status === 'create' || p.status === 'update' || p.renamedFrom !== null)
}

/** The playlists a write has something to say about: those that change, and those changed by hand that it will leave alone. */
export function changedPlaylists(report: LoopWriteReport): LoopWriteReport['playlists'] {
  return report.playlists.filter((p) => p.status !== 'unchanged' || p.renamedFrom !== null)
}

/** Is a write about to do exactly what the person was shown? */
export function sameChanges(now: LoopWriteReport, shown: LoopWriteReport): boolean {
  const said = (r: LoopWriteReport): string => JSON.stringify([r.folder, changedPlaylists(r).map((p) => [p.loop, p.status, p.addedTitles, p.removedTitles, p.renamedFrom])])
  return said(now) === said(shown)
}

/** The decision a person's button means for a track in a playlist, given what the screen knows of it. */
export type RowKind = 'natural' | 'pinned' | 'excluded-by-rule' | 'excluded-by-hand'
export function rowKind(entry: { pinned: boolean } | null, excluded: { reason: string } | null): RowKind {
  if (entry) return entry.pinned ? 'pinned' : 'natural'
  return excluded?.reason === 'manual' ? 'excluded-by-hand' : 'excluded-by-rule'
}
