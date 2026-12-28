// LIBRARY - the tracks PHA knows, organised by Rekordbox's own playlists (read-only, also with Rekordbox open), with a
// detail panel of its own. The same review.entries Preparar uses (one shared useReviewState(), from AppShell.tsx).
// PHA's old user-made libraries are not shown any more (mate, 2026-12-12); their data and commands stay in the backend.
import { useEffect, useMemo, useRef, useState } from 'react'
import { AnimatePresence } from 'motion/react'
import { ChevronDown, Ellipsis, Palette, Plus, RefreshCw, X } from 'lucide-react'
import { colors, dotEdge, inputStyle, segmentedItem, segmentedTrack, REKORDBOX_COLOR_HEX } from '../app/theme'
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
import { ADDED_FILTERS, flattenTree, matchesAdded, matchesQuery, nextSort, phasePlaylists, playlistNode, PLAYLIST_PREFIX, rowsFor, sortRows, totalSeconds, type AddedFilter, type Sort, type SortColumn, type StatusFilter, type TrackRow } from './playlistView'
import { registryKey, unanalyzedImportsWhileReady, resolveEligibleRegistryIds, unanalyzedLegend, withoutPlaylist } from './libraryUnanalyzedLogic'
import { useLocalFiles } from './AddLocalFiles'
import PlaylistTree from './PlaylistTree'
import PlaylistTable, { Pick } from './PlaylistTable'
import PhasesView from './PhasesView'
import TrackDetail from './TrackDetail'
import PlaylistOrderEditor from './PlaylistOrderEditor'
import NewPlaylistPanel from './NewPlaylistPanel'
import AddTracksDialog from './AddTracksDialog'
import FolderDialog, { DeletePlaylistDialog, useFolderWrite, type FolderAction } from './FolderDialogs'
import PlaylistStatusLine from './PlaylistStatusLine'
import { playlistPath } from './playlistStatus'
import { folderOptions } from './newPlaylistLogic'
import LoopPlaylistsPanel from './LoopPlaylistsPanel'
import SelectionBar from './SelectionBar'
import { ColorLegend } from './trackBits'
import { T } from '../texts'
import LoadingIndicator from '../app/LoadingIndicator'
import { Notice } from '../app/Notice'
import { Button } from '../app/ui/Button'
import { Menu, type MenuItem } from '../app/ui/Menu'
import { Dialog } from '../app/ui/Dialog'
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

export type LibraryMode = 'playlist' | 'phases'
type Screen = 'list' | 'order' | 'loops'
type CheckState = 'idle' | 'checking' | 'done' | 'rekordbox_open' | 'error'

export default function LibraryView({ review, dudas, onOpenTrack, onOpenPrepare, playlist, setPlaylist, statusFilter, setStatusFilter, query, setQuery, mode, setMode }: {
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
  mode: LibraryMode
  setMode: (m: LibraryMode) => void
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

  useEffect(() => {
    let cancelled = false
    void reviewApi.playlistView().then((res) => {
      if (cancelled) return
      if (res.ok) setView(res.data)
      setViewError(res.ok ? '' : `${res.error}: ${res.message}`)
    })
    return () => { cancelled = true }
  }, [review.entries, viewVersion])
  const readViewAgain = () => setViewVersion((v) => v + 1)
  // after a folder change the waiting tracks may go to another path
  const folderChanged = () => { readViewAgain(); refreshDiscoverInfo() }
  const changing = useFolderWrite(folderChanged)
  // the last move or delete asked for, to try it again
  const lastChange = useRef<FolderChange | null>(null)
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
  const screen: Screen = screenWanted === 'order' && !(node?.kind === 'playlist' && view) ? 'list' : screenWanted === 'loops' && !view ? 'list' : screenWanted
  const today = new Date().toISOString().slice(0, 10)
  const matches = (row: TrackRow) => matchesQuery(row, query) && (!statusFilter || row.status.group === statusFilter) && matchesAdded(row.addedDate, addedFilter, today)
  const rows = sortRows(listed.filter(matches), sort)
  const filtered = !!query.trim() || !!statusFilter || addedFilter !== 'any'
  // Imports PHA has not analyzed have no status and no date.
  const unanalyzedListed = selection === null || selection === PENDING_SELECTION ? unanalyzedImports : selection === NO_PLAYLIST_GROUP ? loose : []
  const shownImports = statusFilter || addedFilter !== 'any' ? [] : unanalyzedListed.filter((s) => matchesQuery({ title: s.title ?? '', artist: s.artist }, query))
  const phases = phasePlaylists(view).map(({ phase, node: n }) => ({ phase, rows: n ? rowsFor(PLAYLIST_PREFIX + n.id, view, review.entries, review.groups, questions, firstLoad) : null }))
  const opened = (mode === 'phases' ? phases.flatMap((p) => p.rows ?? []) : listed).find((r) => r.rowKey === openKey)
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

  // ---- folders and the open playlist. PHA's «Loops» has none of this. ----
  const isLoop = !!node && ((view?.loopPlaylistIds ?? []).includes(node.id) || (!!view?.loopsFolderId && node.parentId === view.loopsFolderId))
  const isLoopsFolder = (id: string) => id === view?.loopsFolderId
    || !!view?.tree.some((n) => n.id === id && n.parentId === null && n.name.trim().toLowerCase() === t.loops.toLowerCase())
  const folderItems = (id: string): MenuItem[] => {
    const folder = view?.tree.find((n) => n.id === id)
    if (!folder || isLoopsFolder(id)) return []
    const p = T.library.playlists
    return [
      { id: 'nueva-adentro', label: p.nuevaAdentro, onSelect: () => { setCreatingIn(folder.id); setCreating('rail') } },
      { id: 'renombrar', label: p.cambiarNombre, onSelect: () => setFolderAction({ kind: 'rename', node: folder }) },
      { id: 'borrar', label: p.borrarCarpeta, separated: true, onSelect: () => setFolderAction({ kind: 'delete', node: folder }) },
    ]
  }
  const playlistItems = (): MenuItem[] => {
    if (!node || !view) return []
    const p = T.library.playlists
    const places = folderOptions(view.tree.filter((n) => !isLoopsFolder(n.id)), p.afuera)
    return [
      ...places.map((f, i) => ({
        id: `mover-${f.id ?? 'afuera'}`, label: f.label, checked: node.parentId === f.id, heading: i === 0 ? p.moverA : undefined,
        onSelect: () => {
          if (node.parentId === f.id) return
          changePlaylist({ op: 'move', id: node.id, parentId: f.id })
        },
      })),
      { id: 'renombrar', label: p.cambiarNombre, separated: true, onSelect: () => setFolderAction({ kind: 'rename', node }) },
      { id: 'borrar', label: p.borrarPlaylist, onSelect: () => setDeleting(node) },
    ]
  }

  const choose = (id: PlaylistSelection) => {
    changing.clear()
    setPlaylist(id)
    setSort(null)
    setScreen('list')
    setPicked([])
  }

  // told by the line under the playlist; one that is deleted is no longer there, and the list goes back to «Todos»
  const changePlaylist = (change: FolderChange): void => {
    lastChange.current = change
    void changing.write(change)
  }

  if (planningEditor) {
    const { artist, title } = splitArtistTitle(planningEditor.name)
    return <SectionGroundTruthEditor registryTrackId={planningEditor.registryTrackId} title={title} artist={artist} onClose={() => setPlanningEditor(null)} />
  }

  // the window's height: a screen scrolls on its own and the bars and the open track stay below it
  const page = { height: '100vh', display: 'flex', flexDirection: 'column' } as const
  if (screen === 'order' && node && view) {
    return (
      <div style={page}>
        <PlaylistOrderEditor key={node.id} playlistId={node.id} name={node.name} contentIds={node.contentIds}
          rows={rowsFor(PLAYLIST_PREFIX + node.id, view, review.entries, review.groups, questions)}
          onClose={() => setScreen('list')} onSaved={readViewAgain} />
      </div>
    )
  }
  if (screen === 'loops' && view) {
    return <div style={page}><LoopPlaylistsPanel view={view} onClose={() => setScreen('list')} onWritten={readViewAgain} onMarkSections={onOpenPrepare} /></div>
  }

  const filterItems: MenuItem[] = [
    ...STATUS_FILTERS.map(([value, label], i) => ({ id: `estado-${value ?? 'todos'}`, label, checked: statusFilter === value, heading: i === 0 ? t.estado : undefined, onSelect: () => setStatusFilter(value) })),
    ...ADDED_FILTERS.map((f, i) => ({ id: `agregado-${f}`, label: T.library.addedFilter[f], checked: addedFilter === f, heading: i === 0 ? t.agregados : undefined, onSelect: () => setAddedFilter(f) })),
    ...MENU_SORTS.map(([column, label], i) => ({ id: `orden-${column ?? 'propio'}`, label, checked: (sort?.column ?? null) === column, heading: i === 0 ? t.ordenarPor : undefined, onSelect: () => setSort(column ? { column, descending: column === 'added' } : null) })),
  ]
  const filtersOn = (statusFilter ? 1 : 0) + (addedFilter !== 'any' ? 1 : 0)
  const moreItems: MenuItem[] = [
    { id: 'releer', label: t.releer, icon: RefreshCw, onSelect: readAgain },
    ...(view ? [{ id: 'colores', label: t.queColores, icon: Palette, onSelect: () => setShowColours(true) }] : []),
  ]
  const modes = (
    <div style={segmentedTrack}>
      {(['playlist', 'phases'] as const).map((m) => (
        <button type="button" key={m} aria-pressed={mode === m} onClick={() => { setMode(m); setOpenKey(null); setPicked([]) }} style={segmentedItem(mode === m)}>
          {m === 'playlist' ? t.lista : t.fases}
        </button>
      ))}
    </div>
  )
  const total = firstLoad ? undefined : review.entries.length + unanalyzedImports.length
  const heading = node?.name ?? (selection === null ? t.todos : selection === PENDING_SELECTION ? T.library.playlistTree.sinAnalizarTodavia : railWithLoose(rail, loose.length).find((r) => r.id === selection)?.label ?? t.todos)
  const count = waiting ? '' : node
    ? `${t.tracks(node.contentIds.length)} · ${t.minutos(Math.round(totalSeconds(listed) / 60))}`
    : filtered && selection === null
      ? t.algunosDe(rows.length + shownImports.length, total ?? 0)
      : t.tracks(rows.length + shownImports.length)

  return (
    <div style={page}>
      <div data-library-scroll style={{ flex: 1, minHeight: 0, overflow: 'auto' }}>
        {/* the status lines lie over the foot of the page: what is last can still be scrolled above them */}
        <div style={{ maxWidth: 1640, margin: '0 auto', padding: '28px 32px calc(16px + var(--pha-status-h, 0px))', boxSizing: 'border-box' }}>
          <header style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginBottom: 20 }}>
            <h1 style={{ fontSize: 26, fontWeight: 800, letterSpacing: '-0.01em', margin: 0 }}>{t.titulo}</h1>
            {review.loading && !firstLoad && <LoadingIndicator label={t.actualizando} />}
            <span style={{ flex: 1 }} />
            <input type="search" aria-label={t.buscarAyuda} placeholder={t.buscar} value={query} onChange={(e) => setQuery(e.target.value)} style={{ ...inputStyle, flex: '1 1 140px', minWidth: 0, maxWidth: 300 }} />
            {mode === 'playlist' && (
              <Menu label={t.filtrar} data-filter trigger={<>{filtersOn ? t.filtrosPuestos(filtersOn) : t.filtrar}<ChevronDown size={14} aria-hidden /></>} items={filterItems} />
            )}
            <Button onClick={localFiles.choose}><Plus size={15} aria-hidden />{T.library.libraryView.agregarArchivos}</Button>
            {localFiles.field}
            <Menu label={t.mas} trigger={<Ellipsis size={16} aria-hidden />} items={moreItems} />
            {mode === 'phases' && modes}
          </header>

          {checkState === 'checking' && <div style={{ marginBottom: 10 }}><LoadingIndicator label={t.releyendo} /></div>}
          {checkState === 'rekordbox_open' && <Notice kind="warn" style={{ fontSize: 13, marginBottom: 10 }}>{t.releidoCerrado}</Notice>}
          {checkState === 'error' && <ErrorBox what={t.noSeReleyo} still={t.releidoSigue} detail={checkMessage} onRetry={() => void runCheckAnalyzed()} style={{ marginBottom: 10 }} />}
          {viewError && <ErrorBox what={t.noLeyoPlaylists} still={t.sigueLista} detail={viewError} onRetry={readViewAgain} style={{ marginBottom: 10 }} />}
          {review.error && <ErrorBox what={t.noLeyoLista} still={t.siguenPlaylists} detail={review.error} onRetry={() => void review.refresh()} style={{ marginBottom: 10 }} />}

          <div style={{ display: 'flex', gap: 28, alignItems: 'flex-start' }}>
            {mode === 'playlist' && (
              <PlaylistTree
                tree={tree}
                others={railWithLoose(others, loose.length)}
                total={total}
                pending={unanalyzedImports.length}
                selected={selection}
                onSelect={choose}
                loops={{ folderId: view?.loopsFolderId ?? null, ids: new Set(view?.loopPlaylistIds ?? []), open: false, count: view?.loopPlaylistIds?.length || 6 }}
                onLoops={() => { setPicked([]); setOpenKey(null); setScreen('loops') }}
                onNew={view ? {
                  folder: () => { setCreating(null); setFolderAction({ kind: 'new' }) },
                  playlist: () => { setCreatingIn(null); setCreating('rail') },
                } : null}
                newPanel={creating === 'rail' && view ? (
                  <NewPlaylistPanel key={creatingIn ?? 'root'} view={view} contentIds={[]} initialParentId={creatingIn} style={{ left: 0, top: '100%', marginTop: 8 }} onClose={() => setCreating(null)}
                    onCreated={(id) => { readViewAgain(); setPlaylist(PLAYLIST_PREFIX + id) }} />
                ) : null}
                folderItems={folderItems}
              />
            )}
            <div style={{ flex: 1, minWidth: 0 }}>
              {mode === 'playlist' && (
                <div style={{ display: 'flex', alignItems: 'center', gap: 14, marginBottom: 8, flexWrap: 'wrap' }}>
                  <h2 data-list-title style={{ margin: 0, fontSize: 19, fontWeight: 800 }}>{heading}</h2>
                  <span data-list-count style={{ fontSize: 13, color: colors.textDim }}>{count}</span>
                  <span style={{ flex: 1 }} />
                  {node?.kind === 'playlist' && view && !isLoop && <Button kind="primary" small onClick={() => setAdding(true)}><Plus size={15} aria-hidden />{T.library.playlists.agregarTracks}</Button>}
                  {node?.kind === 'playlist' && view && <Button kind="text" onClick={() => { setPicked([]); setOpenKey(null); setScreen('order') }}>{t.cambiarOrden}</Button>}
                  {node?.kind === 'playlist' && view && !isLoop && <Menu label={T.library.playlists.masDeLaPlaylist} data-playlist-menu trigger={<Ellipsis size={16} aria-hidden />} items={playlistItems()} />}
                  {modes}
                </div>
              )}

              {/* a change that was written and did not read back right, on a playlist that is no longer there */}
              {changing.failure && !node && <ErrorBox {...changing.failure} style={{ marginBottom: 10 }} />}
              {mode === 'playlist' && node?.kind === 'playlist' && view && !viewError && !isLoop && (
                <PlaylistStatusLine key={node.id} path={playlistPath(view.tree, node.id)} tracks={summariesRead ? trackSummaries : null} onSent={folderChanged}
                  failure={changing.failure} onRetryChange={() => { if (lastChange.current) changePlaylist(lastChange.current) }} />
              )}

              {localFiles.form}

              {mode === 'phases' && (waiting
                ? <div style={{ padding: 24 }}><LoadingIndicator label={t.cargando} /></div>
                : <div className="pha-enter"><PhasesView columns={phases} matches={(r) => matchesQuery(r, query)} openKey={openKey} onOpen={(r) => setOpenKey(r.rowKey)} /></div>)}

              {mode === 'playlist' && (waiting
                ? <div data-library-loading style={{ padding: 24 }}><LoadingIndicator label={t.cargando} /></div>
                : (
                  <div key={selection ?? 'all'} className="pha-enter">
                    <PlaylistTable
                      rows={rows}
                      junctions={inOrder && !sort && !filtered}
                      sort={sort}
                      onSort={(column) => setSort(nextSort(sort, column))}
                      picked={pickedSet}
                      pickId={pickId}
                      onToggle={toggle}
                      openKey={openKey}
                      onOpen={(r) => setOpenKey(r.rowKey)}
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
                                <td style={{ textAlign: 'center', padding: '9px 8px' }}>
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
                                      <X size={13} aria-hidden />
                                    </Button>
                                  </span>
                                </td>
                              </tr>
                            )
                          })}
                          {rows.length === 0 && shownImports.length === 0 && (
                            <tr>
                              <td colSpan={columns} style={{ padding: 24, textAlign: 'center', color: colors.textFaint }}>
                                {review.loading ? <LoadingIndicator label={t.cargando} /> : filtered ? t.nada : t.playlistVacia}
                              </td>
                            </tr>
                          )}
                        </>
                      )}
                    </PlaylistTable>
                  </div>
                ))}
            </div>
          </div>
        </div>
      </div>

      <div style={{ position: 'relative' }}>
        {creating === 'selection' && view && (
          <NewPlaylistPanel view={view} contentIds={chosenContent} style={{ right: 32, bottom: '100%', marginBottom: 8 }}
            onClose={() => setCreating(null)} onCreated={(id) => { readViewAgain(); setPlaylist(PLAYLIST_PREFIX + id) }} />
        )}
        <AnimatePresence>
          {chosen.length > 0 && (
            <div key="selection" style={{ maxWidth: 1640, margin: '0 auto', padding: '0 32px 14px', boxSizing: 'border-box' }}>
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
            </div>
          )}
        </AnimatePresence>
      </div>

      <AnimatePresence>
        {opened && (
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
            onConfirm={changePlaylist} />
        )}
      </AnimatePresence>
      <AnimatePresence>{removing && <RemoveTrackDialog key="remove" selection={removing} onClose={() => setRemoving(null)} onDone={finishRemove} />}</AnimatePresence>
      <AnimatePresence>
        {showColours && view && (
          <Dialog key="colours" label={t.colores} onClose={() => setShowColours(false)}>
            <h2 style={{ margin: '0 0 14px', fontSize: 16 }}>{t.colores}</h2>
            <ColorLegend legend={view.legend} pads={view.pads} />
            <Button style={{ marginTop: 16 }} onClick={() => setShowColours(false)}>{t.cerrar}</Button>
          </Dialog>
        )}
      </AnimatePresence>
    </div>
  )
}
