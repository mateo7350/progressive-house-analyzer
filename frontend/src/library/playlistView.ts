// The playlist screen's own logic: Rekordbox's tree and collection joined with what PHA knows about each track.
// Pure (no rendering, no network), so it is tested directly. It only lists and measures: whether two tracks go well
// together is mate's call, never computed here.
import type { PlaylistView } from '../api/reviewSchemas'
import { splitArtistTitle, type PlaylistGroup, type ReviewEntry } from '../prepare/reviewLogic'
import { libraryStatus, tracksOf, type LibraryStatus, type PlaylistSelection } from './libraryPlaylists'
import type { QuestionsByTrack } from '../prepare/steps'
import { SECTIONS_LABEL, sectionsOf, type SectionsState } from './librarySections'
import { T } from '../texts'

type RbTrack = PlaylistView['tracks'][string]
export type TreeNode = PlaylistView['tree'][number]

export interface StripCue { ms: number; color: string | null; comment?: string }
export interface Segment { startSeconds: number; endSeconds: number; color: string | null }

export interface TrackRow {
  rowKey: string
  contentId: string | null
  entry?: ReviewEntry
  rb?: RbTrack
  title: string
  artist: string | null
  bpm: number | null
  tone: string | null
  rating: number | null
  color: string | null
  durationSeconds: number | null
  /** The day Rekordbox says the track joined the collection (YYYY-MM-DD); null when it does not say. */
  addedDate: string | null
  /** The cues the strip draws: Rekordbox's own, or the ones PHA would write when Rekordbox does not have them yet. */
  cues: StripCue[]
  pending: boolean
  segments: Segment[]
  /** Some stretch is voice (pink). null = no cues, so nothing to say. */
  voice: boolean | null
  sections: SectionsState | null
  status: LibraryStatus
  /** Place in the Rekordbox playlist; null outside one. */
  position: number | null
}

export const PLAYLIST_PREFIX = 'rb:'

/** «Filtrar» by where the tracks stand; null = all of them. */
export type StatusFilter = 'falta' | 'listos' | 'completos' | null

export function segmentsOf(cues: StripCue[], durationSeconds: number | null): Segment[] {
  const sorted = [...cues].sort((a, b) => a.ms - b.ms)
  return sorted.map((c, i) => {
    const start = c.ms / 1000
    const next = sorted[i + 1]
    const end = next ? next.ms / 1000 : Math.max(durationSeconds ?? start, start)
    return { startSeconds: start, endSeconds: end, color: c.color }
  })
}

function makeRow(rowKey: string, contentId: string | null, entry: ReviewEntry | undefined, rb: RbTrack | undefined, questions: QuestionsByTrack, position: number | null): TrackRow {
  const named = rb?.title ? { title: rb.title, artist: rb.artist || null } : splitArtistTitle(entry?.name ?? '')
  const pending = entry?.wouldWrite === true && !!rb?.planned
  const cues: StripCue[] = (pending ? rb?.planned : rb?.cues) ?? []
  const durationSeconds = rb?.durationSeconds ?? null
  return {
    rowKey, contentId, entry, rb,
    title: named.title || '—', artist: named.artist,
    bpm: rb?.bpm ?? null, tone: rb?.key ?? null, rating: rb?.rating ?? null, color: rb?.color ?? null, durationSeconds, addedDate: rb?.addedDate ?? null,
    cues, pending, segments: segmentsOf(cues, durationSeconds),
    voice: cues.length ? cues.some((c) => c.color === 'pink') : null,
    sections: entry ? sectionsOf(entry) : null,
    status: entry ? libraryStatus(entry, questions) : { label: T.library.playlistView.noEstaEnPha, tone: 'neutral', group: null, stale: false },
    position,
  }
}

export function playlistNode(view: PlaylistView | null, selection: PlaylistSelection): TreeNode | undefined {
  return selection?.startsWith(PLAYLIST_PREFIX) ? view?.tree.find((n) => n.kind === 'playlist' && PLAYLIST_PREFIX + n.id === selection) : undefined
}

/** The rows of the selection. A Rekordbox playlist is listed whole and in its own order, also the tracks PHA does not
 * know; anything else is PHA's own list, completed with Rekordbox's data. */
export function rowsFor(selection: PlaylistSelection, view: PlaylistView | null, entries: ReviewEntry[], groups: PlaylistGroup[], questions: QuestionsByTrack, loading = false): TrackRow[] {
  const node = playlistNode(view, selection)
  if (node && view) {
    const byContent = new Map(entries.filter((e) => e.contentId).map((e) => [e.contentId as string, e]))
    return node.contentIds.map((id, i) => {
      const row = makeRow(`${id}#${i}`, id, byContent.get(id), view.tracks[id], questions, i + 1)
      // PHA's list has not arrived yet: no saying what it knows
      return loading && !row.entry ? { ...row, status: { label: '', tone: 'neutral' as const, group: null, stale: false } } : row
    })
  }
  return tracksOf(entries, groups, selection).map((e) => makeRow(e.key, e.contentId, e, e.contentId ? view?.tracks[e.contentId] : undefined, questions, null))
}

export function matchesQuery(row: Pick<TrackRow, 'title' | 'artist'>, query: string): boolean {
  return !query.trim() || `${row.artist ?? ''} ${row.title}`.toLowerCase().includes(query.trim().toLowerCase())
}

// ------------------------------------------------------------------ sorting: only what the screen shows
export type SortColumn = 'title' | 'artist' | 'bpm' | 'tone' | 'rating' | 'color' | 'duration' | 'added' | 'voice' | 'sections' | 'status'
export interface Sort { column: SortColumn; descending: boolean }

/** A click on a header: ascending, descending, back to the playlist's own order. The date starts with the newest. */
export function nextSort(current: Sort | null, column: SortColumn): Sort | null {
  const first = column === 'added'
  if (current?.column !== column) return { column, descending: first }
  return current.descending === first ? { column, descending: !first } : null
}

// Rekordbox's own key spellings, in wheel order (1A, 1B, 2A, ...), so sorting by key keeps neighbours together.
const WHEEL = [T.library.playlistView.abm, 'B', T.library.playlistView.ebm, 'F#', T.library.playlistView.bbm, T.library.playlistView.db, T.library.playlistView.fm, T.library.playlistView.ab, T.library.playlistView.cm, T.library.playlistView.eb, T.library.playlistView.gm, T.library.playlistView.bb, T.library.playlistView.dm, 'F', T.library.playlistView.am, 'C', T.library.playlistView.em, 'G', T.library.playlistView.bm, 'D', 'F#m', 'A', T.library.playlistView.dbm, 'E']
const COLOR_ORDER = ['pink', 'red', 'orange', 'yellow', 'green', 'aqua', 'blue', 'purple']

function sortValue(row: TrackRow, column: SortColumn): string | number | null {
  switch (column) {
    case 'title': return row.title.toLowerCase()
    case 'artist': return row.artist?.toLowerCase() ?? null
    case 'bpm': return row.bpm
    case 'tone': {
      if (!row.tone) return null
      const at = WHEEL.indexOf(row.tone)
      return at < 0 ? WHEEL.length : at
    }
    case 'rating': return row.rating
    case 'color': return row.color ? COLOR_ORDER.indexOf(row.color) : null
    case 'duration': return row.durationSeconds
    case 'added': return row.addedDate
    case 'voice': return row.voice === null ? null : row.voice ? 0 : 1
    case 'sections': return row.sections ? Object.keys(SECTIONS_LABEL).indexOf(row.sections) : null
    case 'status': return row.status.label === '—' ? null : row.status.label
  }
}

/** A sorted COPY (rows without the value go last either way); null keeps the given order. */
export function sortRows(rows: TrackRow[], sort: Sort | null): TrackRow[] {
  if (!sort) return rows
  return [...rows].sort((a, b) => {
    const x = sortValue(a, sort.column)
    const y = sortValue(b, sort.column)
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1
    const order = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y))
    return sort.descending ? -order : order
  })
}

// ------------------------------------------------------------------ between two consecutive tracks: data only
export interface Junction { bpmDiff: number | null; toneA: string | null; toneB: string | null; lastColorA: string | null; firstColorB: string | null }

export function junction(a: TrackRow, b: TrackRow): Junction {
  return {
    bpmDiff: a.bpm !== null && b.bpm !== null ? Math.round((b.bpm - a.bpm) * 100) / 100 : null,
    toneA: a.tone, toneB: b.tone,
    lastColorA: a.segments.at(-1)?.color ?? null,
    firstColorB: b.segments[0]?.color ?? null,
  }
}

// ------------------------------------------------------------------ when a track joined the collection
export type AddedFilter = 'any' | 'last30' | 'last90' | 'older180'
export const ADDED_FILTERS: AddedFilter[] = ['any', 'last30', 'last90', 'older180']
const DAY_MS = 86_400_000

/** «25/10/2026» for 2026-10-25; a track with no date says «—». */
export function formatAdded(iso: string | null): string {
  const m = iso ? /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso) : null
  return m ? `${m[3]}/${m[2]}/${m[1]}` : '—'
}

/** Whether a track passes the «Agregados» filter. A track with no date passes only «cualquier fecha». `today` is YYYY-MM-DD. */
export function matchesAdded(addedDate: string | null, filter: AddedFilter, today: string): boolean {
  if (filter === 'any') return true
  if (!addedDate) return false
  const age = Math.floor((Date.parse(today) - Date.parse(addedDate)) / DAY_MS)
  if (Number.isNaN(age)) return false
  return filter === 'last30' ? age <= 30 : filter === 'last90' ? age <= 90 : age > 180
}

export function formatDuration(seconds: number | null): string {
  if (seconds === null) return '—'
  const s = Math.round(seconds)
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const ss = String(s % 60).padStart(2, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`
}

export function totalSeconds(rows: TrackRow[]): number {
  return rows.reduce((sum, r) => sum + (r.durationSeconds ?? 0), 0)
}

// ------------------------------------------------------------------ the tree and the four phases' names
export interface TreeItem { node: TreeNode; depth: number }

/** Depth first, siblings in the order they came (Rekordbox's own). */
export function flattenTree(nodes: TreeNode[]): TreeItem[] {
  const out: TreeItem[] = []
  const walk = (parentId: string | null, depth: number) => {
    for (const node of nodes) {
      if (node.parentId !== parentId) continue
      out.push({ node, depth })
      if (node.kind === 'folder') walk(node.id, depth + 1)
    }
  }
  walk(null, 0)
  return out
}

/** mate's phase playlists: offered first as the destination of an import. */
export const PHASES = [T.library.playlistView.warm, T.library.playlistView.groove, T.library.playlistView.peak, T.library.playlistView.closing] as const

// ------------------------------------------------------------------ PHA's «Loops»
/** Everything only PHA fills: the «Loops» folder (by id, or a folder of that name at the root), what is inside it and the
 *  playlists PHA made for it. The same rule Python applies before writing (playlist_edit_v1.loops_ids). */
export function loopsIds(view: Pick<PlaylistView, 'tree'> & { loopsFolderId?: string | null | undefined; loopPlaylistIds?: string[] | undefined } | null): Set<string> {
  if (!view) return new Set()
  const folders = new Set(view.tree.filter((n) => n.kind === 'folder' && n.parentId === null && n.name.trim().toLowerCase() === 'loops').map((n) => n.id))
  if (view.loopsFolderId) folders.add(view.loopsFolderId)
  const inside = view.tree.filter((n) => n.parentId !== null && folders.has(n.parentId)).map((n) => n.id)
  return new Set([...folders, ...inside, ...(view.loopPlaylistIds ?? [])])
}
