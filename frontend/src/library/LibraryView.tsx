// LIBRARY - the tracks PHA knows, organised by Rekordbox's own playlists (read-only, also with Rekordbox open), with a
// detail panel of its own. The same review.entries Preparar uses (one shared useReviewState(), from AppShell.tsx).
// PHA's old user-made libraries are not shown any more (mate, 2026-12-12); their data and commands stay in the backend.
import { useEffect, useMemo, useRef, useState } from 'react'
import { AnimatePresence } from 'motion/react'
import * as m from 'motion/react-m'
import { ArrowUpDown, ChevronDown, FilePlus, Folder, FolderInput, GripVertical, List, ListFilter, ListMusic, Pencil, Plus, RefreshCw, Search, Trash2, X } from '../app/ui/icons'
import { colors, dotEdge, inputStyle, REKORDBOX_COLOR_HEX } from '../app/theme'
import { artistLabel } from '../app/trackLabel'
import { normalizePath, splitArtistTitle } from '../prepare/reviewLogic'
import { questionsByTrack } from '../prepare/steps'
import RemoveTrackDialog, { type RemoveSelection } from '../prepare/RemoveTrackDialog'
import { reviewApi, type FolderChange } from '../prepare/reviewApi'
import { colourWord } from '../prepare/writeScreenLogic'
import SectionGroundTruthEditor from '../prepare/SectionGroundTruthEditor'
import type { PlaylistView } from '../api/reviewSchemas'
import type { DudasState, ReviewState } from '../prepare/reviewState'
import { apiFetchJson, apiTry } from '../api/client'
import { CheckAnalyzedSchema, TrackListSchema, type TrackSummary } from '../api/phaSchemas'
import { NO_PLAYLIST_GROUP, PENDING_SELECTION, pathsInPlaylists, railItems, railWithLoose, type PlaylistSelection } from './libraryPlaylists'
import { ADDED_FILTERS, flattenTree, loopsIds, matchesAdded, matchesQuery, nextSort, playlistNode, PLAYLIST_PREFIX, rowsFor, sortRows, totalSeconds, type AddedFilter, type Sort, type SortColumn, type StatusFilter, type TrackRow, type TreeNode } from './playlistView'
import { registryKey, unanalyzedImportsWhileReady, resolveEligibleRegistryIds, unanalyzedLegend, withoutPlaylist } from './libraryUnanalyzedLogic'
import { useLocalFiles } from './AddLocalFiles'
import PlaylistTree, { type RowMenu } from './PlaylistTree'
import PlaylistTable, { Pick } from './PlaylistTable'
import TrackDetail from './TrackDetail'
import { OrderBar, OrderSavedBar } from './OrderBar'
import type { OrderMode } from './useOrderMode'
import { useRowDrag } from './useRowDrag'
import { hasRepeats, isDirty, move, moveTo, putBack, removedIds, take } from './playlistOrderLogic'
import NewPlaylistPanel from './NewPlaylistPanel'
import AddTracksDialog from './AddTracksDialog'
import FolderDialog, { DeletePlaylistDialog, useFolderWrite, type FolderAction } from './FolderDialogs'
import PlaylistStatusLine from './PlaylistStatusLine'
import StatusMark from './StatusMark'
import { playlistPath } from './playlistStatus'
import { folderOptions } from './newPlaylistLogic'
import LoopPlaylistsPanel from './LoopPlaylistsPanel'
import SelectionBar from './SelectionBar'
import { ColorRingIcon } from './trackBits'
import ColorWheelDialog from './ColorWheelDialog'
import { T } from '../texts'
import LoadingIndicator from '../app/LoadingIndicator'
import { Notice } from '../app/Notice'
import { Button } from '../app/ui/Button'
import { Menu, type MenuItem } from '../app/ui/Menu'
import { ErrorBox } from '../app/ui/ErrorBox'
import { Folding } from '../app/ui/Folding'

// 2026-10-07 (Discover "Fase 1" point 4): where a Discover-imported track stands in "Enviar a Rekordbox" - no chip for a
// track that never went through Discover's import ("importado" must never be confused with "no data").
const REKORDBOX_STATUS_LABEL: Record<string, string> = { imported: T.library.libraryView.importado, sent_pending_analysis: T.library.libraryView.enviado, analyzed: T.library.libraryView.analizado }

const STATUS_FILTERS: Array<[StatusFilter, string]> = [[null, T.library.biblio.todos], ['falta', T.library.biblio.pendientes], ['listos', T.library.biblio.listos], ['completos', T.library.biblio.completos]]

/** Orders the table's headers do not offer. The date starts with the newest. */
const MENU_SORTS: Array<[SortColumn | null, string]> = [
  [null, T.library.biblio.ordenPropio], ['artist', T.library.biblio.columnaArtista], ['color', T.library.playlistTable.color],
  ['added', T.library.biblio.porAgregado], ['voice', T.library.biblio.porVoz], ['sections', T.library.biblio.porSecciones],
]

type Screen = 'list' | 'loops'
/** «19:26» */
const clock = (at: Date): string => `${String(at.getHours()).padStart(2, '0')}:${String(at.getMinutes()).padStart(2, '0')}`
type CheckState = 'idle' | 'checking' | 'done' | 'rekordbox_open' | 'error'

export default function LibraryView({ review, dudas, onOpenTrack, onOpenPrepare, playlist, setPlaylist, statusFilter, setStatusFilter, query, setQuery, order }: {
  review: ReviewState
  dudas: DudasState
  onOpenTrack?: (key: string) => void
  onOpenPrepare: () => void
  // The playlist, filter and search live in AppShell.tsx: this view unmounts on every section switch and what the user
  // was looking at must survive the round trip.
  playlist: PlaylistSelection
  setPlaylist: (p: PlaylistSelection) => void
  statusFilter: StatusFilter
  setStatusFilter: (f: StatusFilter) => void
  query: string
  setQuery: (q: string) => void
  /** «Cambiar el orden»: lives above, so the draft outlives a visit to another section */
  order: OrderMode
}) {
  const t = T.library.biblio
  const [openKey, setOpenKey] = useState<string | null>(null)
  const [planningEditor, setPlanningEditor] = useState<{ registryTrackId: string; name: string } | null>(null)
  const [sort, setSort] = useState<Sort | null>(null)
  const [view, setView] = useState<PlaylistView | null>(null)
  // something was written to Rekordbox, or the person asked: read the playlists again
  const [viewVersion, setViewVersion] = useState(0)
  const [viewError, setViewError] = useState('')
  const [screenWanted, setScreen] = useState<Screen>('list')
  const [creating, setCreating] = useState<'rail' | 'selection' | null>(null)
  // the folder «Nueva playlist adentro» was pressed on
  const [creatingIn, setCreatingIn] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)
  const [folderAction, setFolderAction] = useState<FolderAction | null>(null)
  const [showColours, setShowColours] = useState(false)
  // when the track joined the collection: to look at what is new, or to leave the old ones aside
  const [addedFilter, setAddedFilter] = useState<AddedFilter>('any')
  // the chosen tracks, in the order they were chosen
  const [picked, setPicked] = useState<string[]>([])
  const pickedSet = useMemo(() => new Set(picked), [picked])
  const toggle = (id: string) => setPicked((now) => (now.includes(id) ? now.filter((x) => x !== id) : [...now, id]))

  const [viewReading, setViewReading] = useState(true)
  useEffect(() => {
    let cancelled = false
    setViewReading(true)
    void reviewApi.playlistView().then((res) => {
      if (cancelled) return
      setViewReading(false)
      if (res.ok) setView(res.data)
      setViewError(res.ok ? '' : `${res.error}: ${res.message}`)
    })
    return () => { cancelled = true }
  }, [review.entries, viewVersion])
  const readViewAgain = () => setViewVersion((v) => v + 1)
  // after a folder change the waiting tracks may go to another path
  const folderChanged = () => { readViewAgain(); refreshDiscoverInfo() }
  const changing = useFolderWrite(folderChanged)
  // the last move or delete asked for, with the name of what it changes: to say it and to try it again
  const [asked, setAsked] = useState<{ change: FolderChange; name: string } | null>(null)
  const [repeated, setRepeated] = useState(false)
  const [deleting, setDeleting] = useState<PlaylistView['tree'][number] | null>(null)
  const questions = useMemo(() => questionsByTrack(dudas.questions), [dudas.questions])

  // every Registry track summary, from /api/tracks: the chip of a real row, and the imports PHA has not analyzed yet
  const [trackSummaries, setTrackSummaries] = useState<TrackSummary[]>([])
  const [summariesRead, setSummariesRead] = useState(false)
  const refreshDiscoverInfo = () => {
    // additive - Library still shows everything else without this (the failure is recorded by the client)
    void apiTry('/api/tracks', TrackListSchema).then((r) => { if (r.ok) { setTrackSummaries(r.data.tracks); setSummariesRead(true) } })
  }

  // «Releer Rekordbox»: read-only on master.db; with Rekordbox open it says so instead of failing. Also run once when
  // the screen opens.
  const [checkState, setCheckState] = useState<CheckState>('idle')
  const [checkMessage, setCheckMessage] = useState('')
  const runCheckAnalyzed = async () => {
    setCheckState('checking')
    setCheckMessage('')
    try {
      const res = await apiFetchJson('/api/tracks/check-analyzed', { method: 'POST' })
      const body = CheckAnalyzedSchema.parse(res.json ?? {})
      if (!res.ok) {
        setCheckState('error')
        setCheckMessage(body.message || body.error || T.library.libraryView.http(res.status))
        return
      }
      if (body.rekordboxOpen) {
        setCheckState('rekordbox_open')
        return
      }
      setCheckState('done')
      refreshDiscoverInfo() // always, not only when something advanced - keeps the view current either way
    } catch (err) {
      setCheckState('error')
      setCheckMessage(err instanceof Error ? err.message : String(err))
    }
  }
  useEffect(() => {
    refreshDiscoverInfo()
    void runCheckAnalyzed()
  }, [])
  const readAgain = () => { void runCheckAnalyzed(); readViewAgain(); void review.refresh() }
  // the three readings behind «Releer Rekordbox»; the time is told only when all of them went well
  const reading = review.loading || checkState === 'checking' || viewReading
  const readOk = !reading && checkState === 'done' && !viewError && !review.error
  const [readAt, setReadAt] = useState('')
  useEffect(() => { if (!reading) setReadAt(readOk ? clock(new Date()) : '') }, [reading, readOk])
  const scroller = useRef<HTMLDivElement>(null)

  const discoverInfoByPath = new Map<string, TrackSummary>()
  for (const s of trackSummaries) if (s.rekordboxStatus) discoverInfoByPath.set(normalizePath(s.audioPath), s)
  // An import whose path has no review.entries match (PHA never analyzed it) is a row of its own. While review.loading
  // is true, review.entries is still empty and every registry track would look unanalyzed, so there are none until then.
  const analyzedPaths = new Set(review.entries.map((e) => normalizePath(e.path)))
  const unanalyzedImports = unanalyzedImportsWhileReady(trackSummaries, analyzedPaths, normalizePath, review.loading)

  const localFiles = useLocalFiles(() => { void review.refresh(); refreshDiscoverInfo() })

  // ---- «Sacar»: the rows being taken out, shown in RemoveTrackDialog (null = closed). ----
  const [removing, setRemoving] = useState<RemoveSelection[] | null>(null)
  const unanalyzedByKey = new Map(unanalyzedImports.map((s) => [registryKey(s.registryTrackId), s]))
  const entryByKey = new Map(review.entries.map((e) => [e.key, e]))
  const startRemove = (keys: string[]) => {
    const targets = keys.flatMap((k): RemoveSelection[] => {
      const e = entryByKey.get(k)
      if (e) return [{ id: k, key: k, path: e.path, label: e.name }]
      const s = unanalyzedByKey.get(k)
      return s ? [{ id: k, registryTrackId: s.registryTrackId, label: s.title || s.artist || T.library.libraryView.sinTitulo }] : []
    })
    if (targets.length > 0) setRemoving(targets)
  }
  const finishRemove = (ids: string[]) => {
    review.removeEntries(ids)
    refreshDiscoverInfo()
    setPicked((now) => now.filter((x) => !ids.includes(x)))
  }

  // A selection that no longer exists (a playlist deleted in Rekordbox, nothing pending any more) falls back to all.
  const rail = railItems(review.groups)
  const tree = useMemo(() => (view ? flattenTree(view.tree) : []), [view])
  // PHA's own groups go under Rekordbox's tree; its playlists too only while the tree could not be read
  const others = rail.filter((r) => !view || !r.id.startsWith(PLAYLIST_PREFIX))
  const node = playlistNode(view, playlist)
  // Imports with no destination and in no playlist of Rekordbox are listed under "Sin playlist" with the rest of them
  const loose = withoutPlaylist(unanalyzedImports, pathsInPlaylists(view), normalizePath)
  const known = playlist === null || !!node || (playlist === PENDING_SELECTION ? unanalyzedImports.length > 0 : railWithLoose(rail, loose.length).some((r) => r.id === playlist))
  const selection = known || review.loading || (!view && !viewError) ? playlist : null
  const firstLoad = review.loading && review.entries.length === 0
  const waiting = firstLoad || (!!selection?.startsWith(PLAYLIST_PREFIX) && !view && !viewError)
  const listed = selection === PENDING_SELECTION ? [] : rowsFor(selection, view, review.entries, review.groups, questions, firstLoad)
  const inOrder = !!node
  const screen: Screen = screenWanted === 'loops' && !view ? 'list' : screenWanted
  const today = new Date().toISOString().slice(0, 10)
  const matches = (row: TrackRow) => matchesQuery(row, query) && (!statusFilter || row.status.group === statusFilter) && matchesAdded(row.addedDate, addedFilter, today)
  const rows = sortRows(listed.filter(matches), sort)
  const filtered = !!query.trim() || !!statusFilter || addedFilter !== 'any'
  const showAll = () => { setQuery(''); setStatusFilter(null); setAddedFilter('any') }
  // Imports PHA has not analyzed have no status and no date.
  const unanalyzedListed = selection === null || selection === PENDING_SELECTION ? unanalyzedImports : selection === NO_PLAYLIST_GROUP ? loose : []
  const shownImports = statusFilter || addedFilter !== 'any' ? [] : unanalyzedListed.filter((s) => matchesQuery({ title: s.title ?? '', artist: s.artist }, query))
  const opened = listed.find((r) => r.rowKey === openKey)
  const playlistsOf = (row: TrackRow) => row.contentId && view
    ? view.tree.filter((n) => n.kind === 'playlist' && n.contentIds.includes(row.contentId as string)).map((n) => n.name)
    : rail.filter((r) => row.entry?.groups?.includes(r.id) && r.id !== 'none').map((r) => r.label)

  // ---- what the chosen rows are ----
  const pickId = (row: TrackRow): string | null => row.entry?.key ?? (row.contentId ? `c:${row.contentId}` : null)
  const rowByPick = new Map(listed.flatMap((r) => { const id = pickId(r); return id ? [[id, r] as const] : [] }))
  const chosen = picked.filter((id) => rowByPick.has(id) || unanalyzedByKey.has(id))
  const chosenContent = [...new Set(chosen.flatMap((id) => rowByPick.get(id)?.contentId ?? []))]
  const chosenRemovable = chosen.filter((id) => entryByKey.has(id) || unanalyzedByKey.has(id))
  const sendIds = resolveEligibleRegistryIds(
    new Set(chosen),
    (key) => {
      const e = entryByKey.get(key)
      const info = e ? discoverInfoByPath.get(normalizePath(e.path)) : undefined
      return info && info.rekordboxStatus === 'imported' ? info.registryTrackId : null
    },
    unanalyzedImports,
  )

  // ---- «Cambiar el orden»: the same table, with the draft in it ----
  const ordering = order.mode && node && order.mode.playlistId === node.id ? order.mode : null
  const drag = useRowDrag(scroller, (from, to) => order.change((d) => moveTo(d, from, to)))
  // the tracks of the draft, also the ones taken out, whatever Rekordbox says by now. Kept while the draft is moved
  // around: the table draws again only the rows that change
  const original = ordering?.draft.original
  const draftRows = useMemo(() => original && view && node
    ? new Map(rowsFor(PLAYLIST_PREFIX + node.id, { ...view, tree: view.tree.map((n) => (n.id === node.id ? { ...n, contentIds: original } : n)) }, review.entries, review.groups, questions, firstLoad)
      .map((r) => [r.contentId as string, r]))
    : null, [original, view, node, review.entries, review.groups, questions, firstLoad])
  const ordered = ordering && draftRows ? ordering.draft.order.flatMap((id, i) => { const r = draftRows.get(id); return r ? [{ ...r, position: i + 1 }] : [] }) : null
  const removed = ordering ? removedIds(ordering.draft) : []
  const contentKey = node?.contentIds.join() ?? ''
  useEffect(() => { if (node) order.follow(node.contentIds) }, [contentKey, ordering?.playlistId])
  /** Before going elsewhere: with changes it stays, and the bar says why. */
  const leave = (): boolean => {
    if (!order.mode) return true
    if (order.mode.saving || isDirty(order.mode.draft)) { order.block(); return false }
    order.exit()
    return true
  }
  const startOrder = () => {
    if (!node) return
    if (hasRepeats(node.contentIds)) { setRepeated(true); return }
    showAll()
    setSort(null)
    setPicked([])
    setOpenKey(null)
    order.enter(node.id, node.name, node.contentIds)
  }
  const saveOrder = () => void order.save((playlistId, ids) => {
    // shown at once in its new order; the reading that follows confirms it
    setView((now) => now && { ...now, tree: now.tree.map((n) => (n.id === playlistId ? { ...n, contentIds: ids } : n)) })
    readViewAgain()
  })

  // ---- folders and playlists: each one's menu. PHA's «Loops» has none. ----
  const loopOnly = useMemo(() => loopsIds(view), [view])
  const changePlaylist = (change: FolderChange, name: string): void => {
    setAsked({ change, name })
    void changing.write(change)
  }
  const menuOf = (target: TreeNode): RowMenu | null => {
    if (!view || target.kind === 'smart' || loopOnly.has(target.id)) return null
    const p = T.library.playlists
    if (target.kind === 'folder') {
      return {
        label: p.masDeLaCarpeta(target.name),
        header: { icon: Folder, name: target.name, where: p.esCarpeta },
        items: [
          { id: 'nueva-adentro', label: p.nuevaAdentro, icon: Plus, onSelect: () => { setCreatingIn(target.id); setCreating('rail') } },
          { id: 'renombrar', label: p.cambiarNombre, icon: Pencil, onSelect: () => setFolderAction({ kind: 'rename', node: target }) },
          { id: 'borrar', label: p.borrarCarpeta, icon: Trash2, separated: true, onSelect: () => setFolderAction({ kind: 'delete', node: target }) },
        ],
      }
    }
    const parent = view.tree.find((n) => n.id === target.parentId)
    const places = folderOptions(view.tree.filter((n) => !loopOnly.has(n.id)), p.sinCarpeta)
    return {
      label: p.masDeLaPlaylist(target.name),
      header: { icon: ListMusic, name: target.name, where: parent ? p.esPlaylist(parent.name) : p.esPlaylistSuelta },
      items: [
        { id: 'renombrar', label: p.cambiarNombre, icon: Pencil, onSelect: () => setFolderAction({ kind: 'rename', node: target }) },
        {
          id: 'mover', label: p.moverOtra, icon: FolderInput,
          sub: {
            title: p.moverTitulo(target.name), note: p.moverNota,
            items: places.map((f) => ({
              id: `mover-${f.id ?? 'afuera'}`, label: f.id ? playlistPath(view.tree, f.id) : f.label, icon: f.id ? Folder : List,
              disabled: target.parentId === f.id || changing.saving, aside: target.parentId === f.id ? p.estaAca : undefined,
              onSelect: () => changePlaylist({ op: 'move', id: target.id, parentId: f.id }, target.name),
            })),
          },
        },
        {
          id: 'borrar', label: p.borrarPlaylist, icon: Trash2, separated: true, disabled: changing.saving,
          onSelect: () => { if (order.mode?.playlistId !== target.id || leave()) setDeleting(target) },
        },
      ],
    }
  }
  // told above the list, with the name of what could not be changed
  const failure = changing.failure && asked
    ? { ...changing.failure, what: asked.change.op === 'move' ? T.library.playlists.noSeMovio(asked.name) : T.library.playlists.noSeBorroLa(asked.name) }
    : null
  const failedHere = !!failure && !!node && !!asked && 'id' in asked.change && asked.change.id === node.id

  const choose = (id: PlaylistSelection) => {
    if (order.mode && id === PLAYLIST_PREFIX + order.mode.playlistId) return
    if (!leave()) return
    changing.clear()
    order.closeSaved()
    setRepeated(false)
    setPlaylist(id)
    setSort(null)
    setScreen('list')
    setPicked([])
  }
  const created = (id: string) => {
    readViewAgain()
    if (leave()) setPlaylist(PLAYLIST_PREFIX + id)
  }

  if (planningEditor) {
    const { artist, title } = splitArtistTitle(planningEditor.name)
    return <SectionGroundTruthEditor registryTrackId={planningEditor.registryTrackId} title={title} artist={artist} onClose={() => setPlanningEditor(null)} />
  }

  // the window's height: a screen scrolls on its own and the bars and the open track stay below it
  const page = { height: '100vh', display: 'flex', flexDirection: 'column' } as const
  if (screen === 'loops' && view) {
    return <div style={page}><LoopPlaylistsPanel view={view} onClose={() => setScreen('list')} onWritten={readViewAgain} onMarkSections={onOpenPrepare} /></div>
  }

  const filterItems: MenuItem[] = [
    ...STATUS_FILTERS.map(([value, label], i) => ({ id: `estado-${value ?? 'todos'}`, label, checked: statusFilter === value, heading: i === 0 ? t.estado : undefined, onSelect: () => setStatusFilter(value) })),
    ...ADDED_FILTERS.map((f, i) => ({ id: `agregado-${f}`, label: T.library.addedFilter[f], checked: addedFilter === f, heading: i === 0 ? t.agregados : undefined, onSelect: () => setAddedFilter(f) })),
    ...MENU_SORTS.map(([column, label], i) => ({ id: `orden-${column ?? 'propio'}`, label, checked: (sort?.column ?? null) === column, heading: i === 0 ? t.ordenarPor : undefined, onSelect: () => setSort(column ? { column, descending: column === 'added' } : null) })),
  ]
  const filtersOn = (statusFilter ? 1 : 0) + (addedFilter !== 'any' ? 1 : 0)
  const total = firstLoad ? undefined : review.entries.length + unanalyzedImports.length
  const heading = node?.name ?? (selection === null ? t.todos : selection === PENDING_SELECTION ? T.library.playlistTree.sinAnalizarTodavia : railWithLoose(rail, loose.length).find((r) => r.id === selection)?.label ?? t.todos)
  const all = node ? node.contentIds.length : listed.length + unanalyzedListed.length
  const count = waiting ? ''
    : filtered && !ordering ? t.algunosDe(rows.length + shownImports.length, all)
    : `${t.tracks(all)} · ${t.duracion(Math.round(totalSeconds(listed) / 60))}`
  const actions = node?.kind === 'playlist' && !!view
  const protectedNode = !!node && loopOnly.has(node.id)

  // one notice about reading at a time, and only the most serious one
  const trouble = review.error ? <ErrorBox what={t.noLeyoLista} still={t.siguenPlaylists} detail={review.error} onRetry={() => void review.refresh()} style={{ marginBottom: 14 }} />
    : viewError ? <ErrorBox what={t.noLeyoPlaylists} still={t.sigueLista} detail={viewError} onRetry={readViewAgain} style={{ marginBottom: 14 }} />
    : checkState === 'error' ? <ErrorBox what={t.noSeReleyo} still={t.releidoSigue} detail={checkMessage} onRetry={() => void runCheckAnalyzed()} style={{ marginBottom: 14 }} />
    : checkState === 'rekordbox_open' ? <Notice kind="warn" style={{ fontSize: 13, marginBottom: 14 }}>{t.releidoCerrado}</Notice>
    : null

  const status = ordering && (ordering.saving || isDirty(ordering.draft))
    ? (
      <div data-playlist-status={ordering.saving ? 'sync' : 'pending'} role="status" style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
        <StatusMark kind={ordering.saving ? 'sync' : 'pending'} word={ordering.saving ? T.library.playlists.sincronizando : T.library.playlistOrderEditor.sinGuardar} />
      </div>
    )
    : node?.kind === 'playlist' && view && !viewError && !protectedNode && (
      <PlaylistStatusLine key={node.id} path={playlistPath(view.tree, node.id)} tracks={summariesRead ? trackSummaries : null} onSent={folderChanged}
        failure={failedHere ? failure : null} onRetryChange={() => { if (asked) changePlaylist(asked.change, asked.name) }} />
    )

  return (
    <div style={page} onDragOver={ordering ? drag.over : undefined} onDrop={ordering ? (e) => e.preventDefault() : undefined}>
      {/* no scroll anchoring while ordering: the page would jump to follow a row that moved, under the pointer */}
      <m.div ref={scroller} layoutScroll data-library-scroll style={{ flex: 1, minHeight: 0, overflow: 'auto', overflowAnchor: ordering ? 'none' : undefined }}>
        {/* the status lines lie over the foot of the page: what is last can still be scrolled above them */}
        <div style={{ maxWidth: 1640, margin: '0 auto', padding: '28px 32px calc(16px + var(--pha-status-h, 0px))', boxSizing: 'border-box' }}>
          <header style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap', marginBottom: 20 }}>
            <h1 style={{ fontSize: 26, fontWeight: 800, letterSpacing: '-0.01em', margin: '0 4px 0 0' }}>{t.titulo}</h1>
            {/* the only notice that something is being read; on the first load the list says it instead */}
            <Button data-reread onClick={readAgain} disabled={reading}>
              <RefreshCw aria-hidden className={reading && !waiting ? 'pha-spin' : undefined} />
              <span className="pha-stack">
                <span data-off={reading && !waiting ? true : undefined}>{t.releer}</span>
                <span data-off={reading && !waiting ? undefined : true}>{t.actualizando}</span>
              </span>
            </Button>
            {!reading && readAt && <span data-read-at style={{ fontSize: 12, color: colors.textFaint }}>{t.leido(readAt)}</span>}
            <span style={{ flex: 1 }} />
            <Button onClick={localFiles.choose}><FilePlus aria-hidden />{T.library.libraryView.agregarArchivos}</Button>
            {localFiles.field}
          </header>

          {trouble}

          <div style={{ display: 'flex', gap: 28, alignItems: 'flex-start' }}>
            <PlaylistTree
              tree={tree}
              others={railWithLoose(others, loose.length)}
              total={total}
              pending={unanalyzedImports.length}
              selected={selection}
              onSelect={choose}
              loops={view ? { folderId: view.loopsFolderId ?? null, ids: new Set(view.loopPlaylistIds ?? []), count: view.loopPlaylistIds?.length || 6, onOpen: () => { if (!leave()) return; setPicked([]); setOpenKey(null); setScreen('loops') } } : null}
              onNew={view ? {
                folder: () => { setCreating(null); setFolderAction({ kind: 'new' }) },
                playlist: () => { setCreatingIn(null); setCreating('rail') },
              } : null}
              menuOf={menuOf}
              busyId={changing.saving && asked && 'id' in asked.change ? asked.change.id : null}
              travelled={asked?.change.op === 'move' ? asked.change.id : null}
            />
            <div style={{ flex: 1, minWidth: 0 }}>
              {failure && !failedHere && <ErrorBox {...failure} data-change-error onRetry={() => { if (asked) changePlaylist(asked.change, asked.name) }} style={{ marginBottom: 10 }} />}

              <div style={{ display: 'flex', alignItems: 'center', gap: 12, minHeight: 36, flexWrap: 'wrap' }}>
                <h2 data-list-title style={{ margin: 0, fontSize: 22, fontWeight: 800 }}>{heading}</h2>
                <span style={{ flex: 1 }} />
                {actions && (
                  <div style={{ display: 'flex', gap: 14, visibility: ordering ? 'hidden' : undefined }}>
                    <Button data-order-start onClick={startOrder} disabled={protectedNode}><ArrowUpDown aria-hidden />{t.cambiarOrden}</Button>
                    {!protectedNode && <Button kind="primary" onClick={() => setAdding(true)}><Plus aria-hidden />{T.library.playlists.agregarTracks}</Button>}
                  </div>
                )}
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 18, flexWrap: 'wrap', minHeight: 30, marginBottom: 10, fontSize: 13 }}>
                <span data-list-count style={{ color: colors.textDim }}>{count}</span>
                {status}
              </div>
              {repeated && node && <Notice kind="warn" role="alert" style={{ fontSize: 13, marginBottom: 10 }}>{T.library.playlistOrderEditor.conRepetidos}</Notice>}

              {/* one place for both: the search and filters, or while ordering the help; so the rows do not move */}
              <div className="pha-toolbar">
                <div data-off={ordering ? true : undefined} style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                  <div style={{ position: 'relative', flex: '1 1 130px', maxWidth: 333, display: 'flex' }}>
                    <Search aria-hidden style={{ position: 'absolute', left: 12, top: 10, color: colors.textFaint, pointerEvents: 'none' }} />
                    <input type="search" aria-label={t.buscarAyuda} placeholder={t.buscarEn(heading)} value={query} onChange={(e) => setQuery(e.target.value)} style={{ ...inputStyle, width: '100%', boxSizing: 'border-box', paddingLeft: 36 }} />
                  </div>
                  <Menu left label={t.filtrar} data-filter trigger={<><ListFilter aria-hidden />{filtersOn ? t.filtrosPuestos(filtersOn) : t.filtrar}<ChevronDown aria-hidden /></>} items={filterItems} />
                  <span style={{ flex: 1 }} />
                  {view && <Button kind="text" data-colours onClick={() => setShowColours(true)}><ColorRingIcon />{t.queColores}</Button>}
                </div>
                <div data-off={ordering ? undefined : true} data-order-help style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 13, color: colors.textDim }}>
                  <GripVertical aria-hidden />{T.library.playlistOrderEditor.ayuda}
                </div>
              </div>

              {localFiles.form}

              {waiting
                ? <div data-library-loading style={{ padding: 24 }}><LoadingIndicator label={t.cargando} /></div>
                : (
                  <div key={selection ?? 'all'} className="pha-enter">
                    <PlaylistTable
                      rows={ordered ?? rows}
                      junctions={!!ordering || (inOrder && !sort && !filtered)}
                      sort={sort}
                      onSort={(column) => setSort(nextSort(sort, column))}
                      picked={pickedSet}
                      pickId={pickId}
                      onToggle={toggle}
                      openKey={openKey}
                      onOpen={(r) => setOpenKey(r.rowKey)}
                      ordering={ordering ? {
                        busy: ordering.saving, dragging: drag.dragging, onDragStart: drag.start, onDragEnd: drag.end,
                        onMove: (i, by) => order.change((d) => move(d, i, by)), onTake: (i) => order.change((d) => take(d, i)),
                      } : undefined}
                    >
                      {(columns) => (
                        <>
                          {shownImports.map((s) => {
                            const key = registryKey(s.registryTrackId)
                            const name = s.title || s.artist || T.library.libraryView.sinTitulo
                            // 'analyzed' is already a real Rekordbox track: nothing to send, and it is PHA's own
                            // pipeline that is missing, which its legend says.
                            const inRekordbox = s.rekordboxStatus === 'analyzed'
                            const legend = unanalyzedLegend(s.rekordboxStatus)
                            const isPicked = pickedSet.has(key)
                            return (
                              <tr key={key} data-import-row className="pha-lib-row" data-picked={isPicked} title={T.library.libraryView.todaviaNoAnalizadoPorPha}
                                onClick={() => { if (picked.length) toggle(key) }} style={{ borderTop: `1px solid ${colors.divider}`, cursor: picked.length ? 'pointer' : 'default' }}>
                                <td style={{ textAlign: 'center', padding: '9px 4px' }}>
                                  <Pick number={null} label={t.elegir(name)} checked={isPicked} disabled={false} title={inRekordbox ? T.library.libraryView.yaEstaEnRekordboxNo : undefined} onChange={() => toggle(key)} />
                                </td>
                                <td style={{ padding: '9px 8px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={name}>
                                  <div style={{ fontWeight: 700, fontSize: 14 }}>{s.title || '—'}</div>
                                  <div style={{ color: colors.textDim, fontSize: 12 }}>{artistLabel(s.artist)}</div>
                                </td>
                                <td colSpan={columns - 2} style={{ padding: '9px 8px' }}>
                                  <span style={{ display: 'inline-flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', fontSize: 12, color: colors.textDim }}>
                                    <span style={{ color: colors.textFaint }}>{legend}</span>
                                    {s.rekordboxStatus && <span style={{ fontWeight: 700 }}>{REKORDBOX_STATUS_LABEL[s.rekordboxStatus] ?? s.rekordboxStatus}</span>}
                                    {s.rating !== null && <span>{'★'.repeat(s.rating)}</span>}
                                    {s.color && <span title={colourWord(s.color)} style={{ width: 9, height: 9, borderRadius: '50%', boxShadow: dotEdge, background: REKORDBOX_COLOR_HEX[s.color] ?? colors.textFaint }} />}
                                    <Button kind="text" small title={T.library.libraryView.sacarTema} aria-label={T.library.libraryView.sacarTema} onClick={(e) => { e.stopPropagation(); startRemove([key]) }} style={{ padding: '0 6px' }}>
                                      <X aria-hidden />
                                    </Button>
                                  </span>
                                </td>
                              </tr>
                            )
                          })}
                          {rows.length === 0 && shownImports.length === 0 && (
                            <tr>
                              <td colSpan={columns} style={{ padding: 24, textAlign: 'center', color: colors.textFaint }}>
                                {filtered && all > 0
                                  ? <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12 }}>{t.nada}<Button data-show-all onClick={showAll}>{t.verTodos}</Button></div>
                                  : review.loading ? null : t.playlistVacia}
                              </td>
                            </tr>
                          )}
                        </>
                      )}
                    </PlaylistTable>
                  </div>
                )}

              {ordering && removed.length > 0 && (
                <div data-order-removed style={{ marginTop: 24, fontSize: 13 }}>
                  <div style={{ color: colors.textDim, marginBottom: 10 }}>{T.library.playlistOrderEditor.sacados(removed.length)}</div>
                  {removed.map((id) => (
                    <div key={id} style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '3px 0' }}>
                      <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', color: colors.textDim }}>{draftRows?.get(id)?.title ?? id}</span>
                      <Button small disabled={ordering.saving} onClick={() => order.change((d) => putBack(d, id))}>{T.library.playlistOrderEditor.volverAPoner}</Button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </m.div>

      <div style={{ position: 'relative' }}>
        <AnimatePresence>
          {(ordering || order.saved || chosen.length > 0) && (
            <div key="bars" style={{ maxWidth: 1640, margin: '0 auto', padding: '0 32px 14px', boxSizing: 'border-box' }}>
              {ordering
                ? <OrderBar mode={ordering} repeats={hasRepeats(node?.contentIds ?? [])} onSave={saveOrder} onDiscard={order.exit} />
                : chosen.length > 0 ? (
                  <SelectionBar
                    count={chosen.length}
                    contentIds={chosenContent}
                    removableKeys={chosenRemovable}
                    sendIds={sendIds}
                    view={view}
                    onNewWith={() => setCreating('selection')}
                    onRemove={startRemove}
                    onClear={() => { setPicked([]); setCreating(null) }}
                    onWritten={readViewAgain}
                    onSent={() => { refreshDiscoverInfo(); readViewAgain() }}
                  />
                ) : order.saved && <OrderSavedBar name={order.saved.name} count={order.saved.count} onClose={order.closeSaved} />}
            </div>
          )}
        </AnimatePresence>
      </div>

      <AnimatePresence>
        {opened && !ordering && (
          <Folding key="detail">
            <TrackDetail
              key={opened.rowKey}
              row={opened}
              questions={questions}
              playlists={playlistsOf(opened)}
              preview={opened.entry ? review.previews[opened.entry.key] : undefined}
              previewError={opened.entry ? review.previewErrors[opened.entry.key] : undefined}
              loadPreview={(k) => void review.loadPreview(k)}
              onClose={() => setOpenKey(null)}
              onEditPlanningSections={(registryTrackId) => setPlanningEditor({ registryTrackId, name: opened.entry!.name })}
              onOpenInPrepare={onOpenTrack && opened.entry ? () => onOpenTrack(opened.entry!.key) : undefined}
              onRemove={opened.entry ? () => startRemove([opened.entry!.key]) : undefined}
            />
          </Folding>
        )}
      </AnimatePresence>

      <AnimatePresence>
        {creating && view && (
          <NewPlaylistPanel key={`new-${creating}-${creatingIn ?? 'root'}`} view={view} contentIds={creating === 'selection' ? chosenContent : []} initialParentId={creating === 'rail' ? creatingIn : null}
            onClose={() => setCreating(null)} onCreated={created} />
        )}
      </AnimatePresence>
      <AnimatePresence>
        {adding && view && node && (
          <AddTracksDialog key="add" view={view} playlist={node} onClose={() => setAdding(false)} onAdded={() => { changing.clear(); readViewAgain() }} />
        )}
      </AnimatePresence>
      <AnimatePresence>
        {folderAction && view && (
          <FolderDialog key="folder" action={folderAction} tree={view.tree} onClose={() => setFolderAction(null)} onDone={() => { changing.clear(); folderChanged() }} />
        )}
      </AnimatePresence>
      <AnimatePresence>
        {deleting && view && (
          <DeletePlaylistDialog key="delete-playlist" node={deleting} path={playlistPath(view.tree, deleting.id)} onClose={() => setDeleting(null)}
            onConfirm={(change) => changePlaylist(change, deleting.name)} />
        )}
      </AnimatePresence>
      <AnimatePresence>{removing && <RemoveTrackDialog key="remove" selection={removing} onClose={() => setRemoving(null)} onDone={finishRemove} />}</AnimatePresence>
      <AnimatePresence>
        {showColours && view && <ColorWheelDialog key="colours" pads={view.pads} onClose={() => setShowColours(false)} />}
      </AnimatePresence>
    </div>
  )
}
