// PREPARAR: a list of what is left (PrepareList), one track at a time showing only the step it is on (TrackScreen), and one
// screen that writes (WriteScreen). Where each track stands is decided in ONE place: steps.ts. Writing to Rekordbox is always a
// separate, explicit step.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { pageContentStyle } from '../app/theme'
import SectionHeader from '../app/SectionHeader'
import { FOLDER_SAVED, isScreenCovered } from '../app/coveredScreen'
import PrepareList, { type ListTab, type Row } from './PrepareList'
import TrackScreen from './TrackScreen'
import WriteScreen from './WriteScreen'
import { useLoopState } from './loopState'
import { scanNewOfficialLibrary, type LibraryScanResult } from './newLibraryScan'
import { ALL_GROUP, filterByGroup, loadPersistedPlaylistFilter, resolveInitialGroup, savePersistedPlaylistFilter } from './playlistLogic'
import { useRecalc, type DudasState, type ReviewState } from './reviewState'
import { questionsByTrack, trackProgress, type StepKind } from './steps'
import { faint } from './ui'
import { T } from '../texts'

/** The order pending things are done in: grid / compás → sections → phrase → voice → too many cues → the rest. */
const STEP_ORDER: StepKind[] = ['grilla', 'compas', 'secciones', 'frase', 'voz', 'cues', 'abrir', 'revisar', 'manual', 'analizar', 'importar', 'sin_analisis']
const rank = (s: StepKind) => (STEP_ORDER.indexOf(s) + 1) || STEP_ORDER.length + 1

export default function PrepareView({ review, dudas }: { review: ReviewState; dudas: DudasState }) {
  // `review` and `dudas` come from AppShell (never unmounted): leaving Preparar and coming back does not pay the
  // costly fetch again.
  const [tab, setTab] = useState<ListTab>('falta')
  const [writeView, setWriteView] = useState(false)
  const [query, setQuery] = useState('')
  const [chosenPlaylist, setChosenPlaylist] = useState<string | null>(loadPersistedPlaylistFilter)
  const playlist = resolveInitialGroup(review.groups, chosenPlaylist)
  const choosePlaylist = (id: string) => {
    setChosenPlaylist(id)
    savePersistedPlaylistFilter(id === ALL_GROUP ? null : id)
  }

  const byTrack = useMemo(() => questionsByTrack(dudas.questions), [dudas.questions])
  const rows = useMemo((): Row[] => review.entries.map((entry) => ({ entry, progress: trackProgress(entry, entry.contentId ? byTrack[entry.contentId] ?? [] : []) })), [review.entries, byTrack])
  const scoped = useMemo(() => {
    const inScope = new Set(filterByGroup(review.entries, playlist).map((e) => e.key))
    return rows.filter((r) => inScope.has(r.entry.key))
  }, [rows, review.entries, playlist])
  const needle = query.trim().toLowerCase()
  const matches = (r: Row) => !needle || r.entry.name.toLowerCase().includes(needle)
  const faltaByStep = scoped.filter((r) => r.progress.group === 'falta' && matches(r))
    .sort((a, b) => rank(a.progress.step) - rank(b.progress.step) || a.entry.name.localeCompare(b.entry.name))
  const completos = scoped.filter((r) => r.progress.group === 'completos' && matches(r))
  const errors = scoped.filter((r) => r.progress.group === 'error' && matches(r))
  const ready = scoped.filter((r) => r.progress.group === 'listos').map((r) => r.entry)
  const preparingCount = rows.filter((r) => r.progress.group === 'preparando').length
  const loading = !review.loaded || !dudas.loaded

  // While the list is on screen nothing moves under the mouse: a row stays where it was (a calculation that finishes would
  // change its step, and so its place) and a new one goes to the end. Coming back to the list orders it again, and so
  // does another playlist or search: the order kept of the few rows of one filter is not the order of all of them.
  const onList = !review.selectedKey && !writeView && !loading
  const filter = `${playlist}\n${needle}`
  const shown = useRef<{ filter: string; keys: string[] }>({ filter, keys: [] })
  const place = new Map((shown.current.filter === filter ? shown.current.keys : []).map((key, i) => [key, i]))
  const falta = [...faltaByStep].sort((a, b) => (place.get(a.entry.key) ?? place.size) - (place.get(b.entry.key) ?? place.size))
  useEffect(() => { shown.current = { filter, keys: onList ? falta.map((r) => r.entry.key) : [] } })

  // what «Pendientes» showed last: a track that has finished since then is seen leaving when the list comes back
  const lastFalta = useRef<Row[]>([])
  useEffect(() => { if (onList) lastFalta.current = falta })
  const finished = new Set(scoped.filter((r) => r.progress.group === 'listos' || r.progress.group === 'completos').map((r) => r.entry.key))

  const open = review.entries.find((e) => e.key === review.selectedKey) ?? null
  const openRow = rows.find((r) => r.entry.key === review.selectedKey) ?? null

  // a remembered track that is no longer there: the list, never a screen that waits for it
  const gone = review.loaded && !!review.selectedKey && !open
  useEffect(() => { if (gone) review.select(null) }, [gone, review])

  // ---- plans being recalculated --------------------------------------------------------------------------------
  const { refresh: refreshList, loadPreview, select } = review
  const openKey = open?.inRekordbox ? open.key : null
  const calculating = preparingCount + rows.filter((r) => r.progress.group === 'falta' && (r.entry.planMissing || r.entry.status === 'desactualizado')).length
  const recalc = useRecalc(!!open && (!!open.planMissing || (open.status === 'desactualizado' && !open.manualEdit)), calculating, () => {
    // the questions first: once the list says the track is done, they are already there
    void dudas.refresh().then(() => refreshList())
    if (openKey) void loadPreview(openKey)
  })

  // ---- the line of pending tracks: "Track 2 de 7", «Siguiente track» -------------------------------------------
  // the line is the pending list as it was when the first track was opened: answering does not reshuffle it
  const [queue, setQueue] = useState<string[]>([])
  const faltaKeys = falta.map((r) => r.entry.key)
  const line = open && queue.includes(open.key) ? queue : faltaKeys
  const at = open ? line.indexOf(open.key) : -1
  const pending = new Set(faltaKeys)
  const nextKey = [...line.slice(at + 1), ...line.slice(0, Math.max(at, 0))].find((k) => k !== open?.key && pending.has(k)) ?? null
  const next = review.entries.find((e) => e.key === nextKey) ?? null

  const openTrack = useCallback((key: string) => {
    setQueue((q) => (q.includes(key) ? q : faltaKeys))
    select(key)
  }, [faltaKeys, select])
  const toList = () => {
    setQueue([])
    setWriteView(false)
    select(null)
  }
  const toReady = () => {
    select(null)
    setWriteView(true)
  }

  // ---- loop playlists: only read when a screen shows them -------------------------------------------------------
  const loops = useLoopState(openRow?.progress.step === 'completo')
  const loopNames = !open ? null : loops.state
    ? loops.state.playlists.filter((p) => p.willBeCreated && p.entries.some((e) => e.contentId === open.contentId)).map((p) => p.name)
    : loops.error ? [] : null

  // ---- Ctrl+Z = «Deshacer»: the last answer of this session, and back to its track. Not while typing. -------------
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isScreenCovered()) return
      if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.key.toLowerCase() !== 'z') return
      const el = e.target as HTMLElement | null
      if (el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable)) return
      e.preventDefault()
      void dudas.undoLast().then((contentId) => {
        const entry = contentId ? review.entries.find((x) => x.contentId === contentId) : null
        if (entry && entry.key !== review.selectedKey) openTrack(entry.key)
      })
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  // ---- the new-music folder -------------------------------------------------------------------------------------
  const [scanError, setScanError] = useState<string | null>(null)
  const [scan, setScan] = useState<Pick<LibraryScanResult, 'configured' | 'libraryPath' | 'filesFound' | 'invalid'> | null>(null)
  const runScan = useCallback(async () => {
    setScanError(null)
    try {
      const s = await scanNewOfficialLibrary()
      setScan({ configured: s.configured, libraryPath: s.libraryPath, filesFound: s.filesFound, invalid: s.invalid })
    } catch (err) {
      setScanError(err instanceof Error ? err.message : String(err))
    }
  }, [])
  useEffect(() => { void runScan() }, [runScan])
  // this screen stays mounted under Ajustes, so a folder saved there is announced instead
  useEffect(() => {
    const again = () => { void runScan() }
    window.addEventListener(FOLDER_SAVED, again)
    return () => window.removeEventListener(FOLDER_SAVED, again)
  }, [runScan])

  if (review.selectedKey) {
    return (
      <div key={`track-${review.selectedKey}`} className="pha-enter" style={pageContentStyle}>
        {open && openRow && !loading ? (
          <TrackScreen key={open.key} entry={open} progress={openRow.progress} questions={(open.contentId ? byTrack[open.contentId] : undefined) ?? []}
            review={review} dudas={dudas} recalc={recalc} position={at >= 0 && pending.has(open.key) ? { k: at + 1, n: line.length } : null}
            next={next} readyCount={ready.length} loopNames={loopNames} onBack={toList} onNext={() => { if (next) openTrack(next.key) }} onReady={toReady} />
        ) : (
          <div data-loading role="status" style={faint}>{review.error ?? dudas.error ?? T.prepare.preparar.cargando}</div>
        )}
      </div>
    )
  }
  return (
    <div key={writeView ? 'write' : 'list'} className="pha-enter" style={pageContentStyle}>
      {writeView ? (
        <WriteScreen tracks={ready} preparing={scoped.filter((r) => r.progress.group === 'preparando').length} nothingNewWritten={!rows.some((r) => r.progress.group === 'completos' && r.entry.source === 'new')} review={review} onBack={toList} onOpen={(key) => { setWriteView(false); openTrack(key) }}
          onUndone={() => void dudas.refresh()} onMissing={() => { toList(); setTab('falta') }} />
      ) : (
        <>
          <SectionHeader title={T.prepare.preparar.titulo} />
          <PrepareList loading={loading} loadError={review.error ?? dudas.error} tab={tab} onTab={setTab} before={lastFalta.current} finished={finished}
            falta={falta} completos={completos} errors={errors} readyCount={ready.length} preparingCount={preparingCount} calculation={recalc}
            onOpen={openTrack} onReady={toReady} query={query} onQuery={setQuery}
            groups={review.playlistsAvailable ? review.groups : []} playlist={playlist} onPlaylist={choosePlaylist}
            onRefresh={() => { void refreshList(); void dudas.refresh(); void runScan() }} refreshing={review.loading}
            onRemoved={review.removeEntries} scan={scan} scanError={scanError} newCount={review.entries.filter((e) => e.source === 'new').length} />
        </>
      )}
    </div>
  )
}
