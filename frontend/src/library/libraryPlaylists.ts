// What the Library screen lists: Rekordbox's own playlists (read-only), in their own order. Pure, so it is tested
// without rendering.
import type { PlaylistView } from '../api/reviewSchemas'
import { normalizePath, type PlaylistGroup, type ReviewEntry } from '../prepare/reviewLogic'
import { trackProgress, type QuestionsByTrack } from '../prepare/steps'
import { T } from '../texts'

/** Rail entry: null = every track, 'pending' = Discover imports PHA has not analyzed yet, otherwise a group id. */
export type PlaylistSelection = string | null
export const PENDING_SELECTION = 'pending'
/** PHA's group of tracks in no playlist (playlists_readonly.py). */
export const NO_PLAYLIST_GROUP = 'none'

export interface RailItem {
  id: string
  label: string
  /** Folder path in Rekordbox ('' at the root and for the groups that are not Rekordbox playlists). */
  folder: string
  count: number
}

export function railItems(groups: PlaylistGroup[]): RailItem[] {
  return groups.map((g) => {
    const parts = g.kind === 'rekordbox' ? g.name.split(' > ') : [g.kind === 'none' ? g.name : g.label]
    return { id: g.id, label: parts[parts.length - 1] ?? g.name, folder: parts.slice(0, -1).join(' > '), count: g.total }
  })
}

/** The rail with the imports that are in no playlist counted under "Sin playlist" (added if the group is empty). */
export function railWithLoose(rail: RailItem[], loose: number): RailItem[] {
  if (loose === 0) return rail
  if (!rail.some((r) => r.id === NO_PLAYLIST_GROUP)) return [...rail, { id: NO_PLAYLIST_GROUP, label: T.library.libraryPlaylists.sinPlaylist, folder: '', count: loose }]
  return rail.map((r) => (r.id === NO_PLAYLIST_GROUP ? { ...r, count: r.count + loose } : r))
}

/** Audio paths of every track that is in some playlist of Rekordbox. */
export function pathsInPlaylists(view: PlaylistView | null): Set<string> {
  const paths = (view?.tree ?? []).filter((n) => n.kind === 'playlist').flatMap((n) => n.contentIds).map((id) => view?.tracks[id]?.path ?? '')
  return new Set(paths.filter(Boolean).map(normalizePath))
}

/** The tracks of the selection: a Rekordbox playlist in its own order, anything else as the list came. */
export function tracksOf<T extends { key: string; groups?: string[] }>(entries: T[], groups: PlaylistGroup[], selection: PlaylistSelection): T[] {
  if (selection === null) return entries
  const group = groups.find((g) => g.id === selection)
  if (group?.keys) {
    const byKey = new Map(entries.map((e) => [e.key, e]))
    return group.keys.map((k) => byKey.get(k)).filter((e): e is T => e !== undefined)
  }
  return entries.filter((e) => (e.groups ?? ['none']).includes(selection))
}

export interface LibraryStatus {
  label: string
  tone: 'danger' | 'warn' | 'good' | 'neutral'
  /** what «Filtrar» asks about; null for a track PHA does not know or has no word on yet */
  group: ReturnType<typeof trackProgress>['group'] | null
  /** the plan was made with older code or data: said apart from what is missing */
  stale: boolean
}

/** Where the track stands, in words - the same answer Preparar gives (prepare/steps.ts). */
export function libraryStatus(e: ReviewEntry, questions: QuestionsByTrack): LibraryStatus {
  const t = T.library.libraryPlaylists
  const progress = trackProgress(e, e.contentId ? questions[e.contentId] ?? [] : [])
  const at = (label: string, tone: LibraryStatus['tone']): LibraryStatus => ({ label, tone, group: progress.group, stale: e.status === 'desactualizado' })
  switch (progress.step) {
    case 'secciones': return at(t.faltanSecciones, 'warn')
    case 'compas': case 'frase': case 'voz': return at(t.faltanDudas, 'warn')
    case 'grilla': return at(t.grillaCorrida, 'warn')
    case 'sin_analisis': return at(t.faltaAnalizarlo, 'warn')
    case 'analizar': return at(t.faltaLaGrilla, 'warn')
    case 'importar': return at(t.faltaImportarlo, 'warn')
    case 'cues': return at(t.sobranCues, 'warn')
    case 'abrir': return at(t.desactualizado, 'warn')
    case 'manual': return at(t.loCambiasteAMano, 'warn')
    case 'revisar': return at(t.paraRevisar, 'warn')
    case 'escribir': return at(t.listoParaEscribir, 'good')
    case 'completo': return at(t.completo, 'neutral')
    case 'preparando': return at(t.preparando, 'neutral')
    case 'error': return at(t.errorDelSistema, 'danger')
  }
}
