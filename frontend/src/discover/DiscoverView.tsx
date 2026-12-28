// Descubrir: one field (a genre, words or a Bandcamp link), «Para vos» under it, one release per row. Written against
// DiscoveryProvider (discoveryProvider.ts); everything Bandcamp-specific lives in bandcampDiscoveryProvider.ts.
//
// Bandcamp's discover endpoint only filters by its own top-level genres (house and progressive house are not among
// them), so words narrow the already-fetched releases by title, artist and tags on this side.
//
// Nothing is bought or claimed: «Abrir en Bandcamp» opens the release page and the user does the rest by hand.
import { useEffect, useRef, useState } from 'react'
import { Ellipsis, CircleAlert } from 'lucide-react'
import { AnimatePresence } from 'motion/react'
import * as m from 'motion/react-m'
import { colors, inputStyle, pageContentStyle } from '../app/theme'
import { artistLabel } from '../app/trackLabel'
import { useTiming } from '../app/useTiming'
import { Button } from '../app/ui/Button'
import { Menu } from '../app/ui/Menu'
import { Checkbox } from '../app/ui/Checkbox'
import { Dialog } from '../app/ui/Dialog'
import { ErrorBox } from '../app/ui/ErrorBox'
import { ActionBar } from '../app/ui/ActionBar'
import { Folding } from '../app/ui/Folding'
import { Notice } from '../app/Notice'
import { apiTry } from '../api/client'
import { DiscardedListSchema, type DiscardedItem } from '../api/discoverSchemas'
import { useDestinations } from '../library/DestinationPicker'
import { T } from '../texts'
import { BandcampDiscoveryProvider } from './bandcampDiscoveryProvider'
import { BandcampSubsonicCollectionProvider, type CollectionStatus, type OwnedMatch } from './bandcampCollectionProvider'
import type { DiscoveryResult, ReleaseError, SearchDiagnostics, SearchProgress } from './discoveryProvider'
import { getCachedRecommendations, loadRecommendations, recommendationsProgress, stopRecommendations, type RecommendationsBatch } from './recommendationsCache'
import { asBandcampLink, clock, listTime, parseQuery } from './discoverViewLogic'
import { choose, discardRelease, downloadOwned, importFile, markOpened, undiscardRelease, useDiscoverStore, type ImportOutcome } from './discoverStore'
import { paginate, PAGE_SIZE } from './pagination'
import ResultRow from './ResultRow'

const provider = new BandcampDiscoveryProvider()
const collectionProvider = new BandcampSubsonicCollectionProvider()
const MAX_CONCURRENT_MATCH_LOOKUPS = 16
const UNDO_MS = 10_000

const t = T.discover.discoverView

const RELEASE_ERRORS: Record<ReleaseError, string> = {
  invalid_url: t.noEsUnLinkDe,
  not_a_release: t.esaPaginaNoTieneLista,
  rate_limited: t.bandcampFrenoElPedido,
  network_error: t.noSePudoConectar,
  schema_error: t.bandcampDevolvioAlgoInesperado,
}

const COLLECTION_WORDS: Record<CollectionStatus, string> = {
  connected: t.coleccionMarcada,
  not_configured: t.coleccionSinConfigurar,
  auth_failed: t.coleccionRechazada,
  unavailable: t.coleccionNoDisponible,
}

type Mode = 'para' | 'search' | 'link'

interface Search {
  text: string
  results: DiscoveryResult[]
  running: boolean
  stopped: boolean
  progress: SearchProgress | null
  diagnostics: SearchDiagnostics | null
  /** when the search finished: the countdown of a pause starts here */
  endedAt: number
}

/** A search that broke down (no connection, an answer that makes no sense): what was asked and the technical words. */
interface Problem {
  words: string
  what: string
  detail: string
}

/** A step counted by real answers: the bar, «12 de 90» and «Parar». With nothing counted yet it shows no number. */
function Progress({ title, progress, onStop }: { title: string; progress: SearchProgress | null; onStop?: (() => void) | undefined }) {
  const percent = progress?.total ? Math.round((progress.done / progress.total) * 100) : 0
  return (
    <div data-progress style={{ display: 'flex', alignItems: 'center', gap: 14, padding: '6px 0 14px' }}>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, fontSize: 12.5, marginBottom: 6 }}>
          <b>{title}</b>
          {progress?.total ? <span data-count style={{ color: colors.textDim, fontVariantNumeric: 'tabular-nums' }}>{t.pedido(progress.done, progress.total)}</span> : null}
        </div>
        <div role="progressbar" aria-label={title} aria-valuemin={0} aria-valuemax={100} {...(progress?.total ? { 'aria-valuenow': percent } : {})} style={{ height: 4, borderRadius: 2, background: colors.rail, overflow: 'hidden' }}>
          <div style={{ width: `${percent}%`, height: '100%', background: colors.limeEdge, transition: 'width var(--pha-base) var(--pha-ease)' }} />
        </div>
      </div>
      {onStop && <Button small onClick={onStop}>{t.parar}</Button>}
    </div>
  )
}

/** Bandcamp refused some requests: what there is stays, and «Seguir» asks again for the rest. The countdown only
 *  exists when Bandcamp said how long to wait. */
function Pause({ found, until, asked, onGo }: { found: number; until: number; asked: boolean; onGo: () => void }) {
  const [now, setNow] = useState(() => Date.now())
  const left = Math.max(0, (until - now) / 1000)
  useEffect(() => {
    if (until <= Date.now()) return
    const timer = window.setInterval(() => setNow(Date.now()), 500)
    return () => window.clearInterval(timer)
  }, [until])
  return (
    <div data-pause role="status" style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap', border: `1px solid ${colors.buttonBorder}`, borderRadius: 10, padding: '12px 16px', marginBottom: 12 }}>
      <CircleAlert size={16} aria-hidden />
      <div style={{ flex: '1 1 260px', minWidth: 0 }}>
        <b style={{ fontSize: 13.5 }}>{asked ? t.pausaTitulo : t.sinRespuestaTitulo}</b>
        <div style={{ fontSize: 12.5, color: colors.textDim }}>{found > 0 ? t.pausaConAlgo(found) : t.pausaSinNada}</div>
      </div>
      <Button onClick={onGo} disabled={left > 0}>{left > 0 ? t.seguirEn(clock(left)) : t.seguir}</Button>
    </div>
  )
}

export default function DiscoverView({ onImported, onMarkSections }: { onImported?: (result: ImportOutcome) => void; onMarkSections?: (audioPath: string | undefined) => void } = {}) {
  const destinations = useDestinations()
  const store = useDiscoverStore()
  const { base } = useTiming()
  const [text, setText] = useState('')
  const [mode, setMode] = useState<Mode>('para')
  const [onlyFree, setOnlyFree] = useState(false)
  const [page, setPage] = useState(1)

  const [batch, setBatch] = useState<RecommendationsBatch | null>(getCachedRecommendations)
  const [loadingPara, setLoadingPara] = useState(false)
  const [paraProgress, setParaProgress] = useState<SearchProgress | null>(null)
  const [paraFailed, setParaFailed] = useState<string | null>(null)

  const [search, setSearch] = useState<Search | null>(null)
  const [problem, setProblem] = useState<Problem | null>(null)
  const running = useRef<AbortController | null>(null)

  const [release, setRelease] = useState<{ title: string; artist: string; tracks: DiscoveryResult[] } | null>(null)
  const [linkBusy, setLinkBusy] = useState(false)
  const [linkFailed, setLinkFailed] = useState<string | null>(null)

  const [wanted, setWanted] = useState<string | null>(null)
  const [audio, setAudio] = useState<{ id: string; playing: boolean } | null>(null)
  const [embed, setEmbed] = useState<string | null>(null)
  const toggles = useRef<Record<string, () => void>>({})

  const [collection, setCollection] = useState<'busy' | CollectionStatus | null>(null)
  const [owned, setOwned] = useState<Record<string, OwnedMatch>>({})
  const [discarded, setDiscarded] = useState<DiscardedItem[]>([])
  const [discardedOpen, setDiscardedOpen] = useState(false)
  const [undo, setUndo] = useState<DiscoveryResult | null>(null)

  const refreshDiscarded = (): void => {
    void apiTry('/api/discover/discarded', DiscardedListSchema).then((r) => { if (r.ok) setDiscarded(r.data.discarded) })
  }

  /** «Para vos»: the list on screen stays while a new one is put together, and if that one comes to nothing. */
  async function loadPara(force: boolean): Promise<void> {
    setLoadingPara(true)
    setParaFailed(null)
    setParaProgress(null)
    try {
      const next = await loadRecommendations(force)
      setBatch((prev) => (prev?.results.length && (next.stopped || next.results.length === 0) ? { ...prev, stopped: next.stopped, partial: next.partial, rateLimited: next.rateLimited, retryAfterSeconds: next.retryAfterSeconds, at: prev.at } : next))
      setPage(1)
    } catch (err) {
      setParaFailed(err instanceof Error ? err.message : String(err))
    } finally {
      setLoadingPara(false)
    }
  }

  useEffect(() => {
    refreshDiscarded()
    if (!getCachedRecommendations()) void loadPara(false)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (!loadingPara) return
    const timer = window.setInterval(() => { void recommendationsProgress().then((p) => { if (p) setParaProgress(p) }) }, 400)
    return () => window.clearInterval(timer)
  }, [loadingPara])

  useEffect(() => {
    if (!undo) return
    const timer = window.setTimeout(() => setUndo(null), UNDO_MS)
    return () => window.clearTimeout(timer)
  }, [undo])

  /** `keep`: «Seguir» after a pause asks again and only adds to what is already on screen. What Bandcamp did answer is
   *  kept by the server for ten minutes, so only the rest is asked of it again. */
  async function runSearch(words: string, keep: boolean): Promise<void> {
    running.current?.abort()
    const control = new AbortController()
    running.current = control
    const before = keep && search ? search.results : []
    const merged = (found: DiscoveryResult[]): DiscoveryResult[] => (before.length ? [...before, ...found.filter((r) => !before.some((b) => b.id === r.id))] : found)
    const live = (patch: Partial<Search>): void => { if (!control.signal.aborted) setSearch((s) => (s ? { ...s, ...patch } : s)) }
    // what is on screen now, to go back to if this search breaks down with nothing
    const back = { mode, search: search && { ...search, running: false }, page }
    setSearch({ text: words, results: before, running: true, stopped: false, progress: null, diagnostics: null, endedAt: 0 })
    setMode('search')
    setPage(1)
    setLinkFailed(null)
    setProblem(null)
    const { tag, keyword } = parseQuery(words)
    const brokeDown = (what: string, detail: string, found: number): void => {
      if (control.signal.aborted) return
      setProblem({ words, what, detail })
      if (found > 0 || before.length > 0) return
      setMode(back.mode)
      setSearch(back.search)
      setPage(back.page)
    }
    try {
      const { results, diagnostics } = await provider.search(keyword, { tag, includeReview: false }, {
        signal: control.signal,
        onProgress: (progress) => live({ progress }),
        onFound: (found) => live({ results: merged(found) }),
      })
      live({ results: merged(results), diagnostics, running: false, endedAt: Date.now() })
      if (!diagnostics.rateLimited && (diagnostics.networkError || diagnostics.schemaError)) {
        brokeDown(diagnostics.networkError ? t.sinConexion : t.respuestaRara, JSON.stringify({ search: words, ...diagnostics }), results.length)
      }
    } catch (err) {
      live({ running: false })
      brokeDown(t.noPudeBuscar, err instanceof Error ? err.message : String(err), 0)
    }
  }

  function stopSearch(): void {
    running.current?.abort()
    setSearch((s) => (s ? { ...s, running: false, stopped: true } : s))
  }

  /** A link: every track of the release, from its own page (one request). */
  async function openLink(url: string): Promise<void> {
    if (linkBusy) return
    setLinkBusy(true)
    setLinkFailed(null)
    try {
      const outcome = await provider.inspectRelease(url)
      let next = outcome.ok ? { title: outcome.release.title, artist: outcome.release.artist, tracks: outcome.tracks } : null
      if (!outcome.ok && outcome.error === 'not_a_release') {
        const one = await provider.inspectUrl(url) // a page with no track list still is one release
        if (one.ok) next = { title: one.result.title, artist: one.result.artist, tracks: [one.result] }
      }
      if (!next) {
        if (!outcome.ok) setLinkFailed(RELEASE_ERRORS[outcome.error])
        return
      }
      running.current?.abort()
      setProblem(null)
      setRelease(next)
      setMode('link')
      setPage(1)
    } catch (err) {
      setLinkFailed(err instanceof Error ? err.message : String(err))
    } finally {
      setLinkBusy(false)
    }
  }

  function submit(): void {
    if (!text.trim()) return
    setProblem(null)
    const link = asBandcampLink(text)
    if (link) void openLink(link)
    else void runSearch(text.trim(), false)
  }

  const pool = mode === 'para' ? batch?.results ?? [] : mode === 'search' ? search?.results ?? [] : release?.tracks ?? []
  const shown = pool.filter((r) => !store.hidden[r.id])
  const priced = onlyFree ? shown.filter((r) => r.pricing.status === 'FREE_NYP') : shown
  const { visible, totalPages, currentPage } = paginate(priced, page, PAGE_SIZE)

  async function markOwned(): Promise<void> {
    setCollection('busy')
    const status = await collectionProvider.connect()
    if (status === 'connected') {
      // one lookup per release on screen, capped: only on this explicit press, never in the background
      const targets = priced.slice(0, MAX_CONCURRENT_MATCH_LOOKUPS)
      const matches = await Promise.all(targets.map((r) => collectionProvider.findOwnedRelease({ artist: r.artist, title: r.title })))
      setOwned((prev) => ({ ...prev, ...Object.fromEntries(targets.flatMap((r, i) => (matches[i] ? [[r.id, matches[i]]] : []))) }))
    }
    setCollection(status)
  }

  function toggleAudio(r: DiscoveryResult): void {
    if (r.streamPath) {
      setEmbed(null)
      setAudio((a) => (a?.id === r.id ? a : { id: r.id, playing: false }))
      toggles.current[r.id]?.()
      return
    }
    setEmbed((id) => (id === r.id ? null : r.id)) // one official player at a time: taking it away stops its audio
  }

  function discard(r: DiscoveryResult): void {
    void discardRelease(r).then(refreshDiscarded)
    setUndo(r)
    if (embed === r.id) setEmbed(null)
    if (wanted === r.id) setWanted(null)
  }

  const heading = mode === 'para'
    ? { title: t.paraVos, note: batch ? listTime(batch.at) : '' }
    : mode === 'search'
      ? { title: t.busqueda(search?.text ?? ''), note: search && !search.running && priced.length > 0 ? t.encontrados(priced.length) : '' }
      : { title: t.lanzamiento(release?.title ?? '', release?.artist ?? ''), note: t.tracks(priced.length) }

  const diagnostics = mode === 'search' ? search?.diagnostics : null
  const paused = mode === 'para' && !loadingPara && batch?.partial && !batch.stopped
    ? { asked: batch.rateLimited, until: batch.at + (batch.retryAfterSeconds ?? 0) * 1000, go: () => void loadPara(true) }
    : diagnostics?.rateLimited && search
      ? { asked: true, until: search.endedAt + (diagnostics.retryAfterSeconds ?? 0) * 1000, go: () => void runSearch(search.text, true) }
      : null
  const busy = mode === 'para' ? loadingPara : mode === 'search' && !!search?.running

  const menu = [
    { id: 'mios', label: t.marcarLosQueTengo, onSelect: () => void markOwned() },
    { id: 'actualizar', label: t.actualizarParaVos, onSelect: () => { setMode('para'); void loadPara(true) } },
    { id: 'descartados', label: t.descartados(discarded.length), onSelect: () => setDiscardedOpen(true) },
  ]

  return (
    <div style={pageContentStyle}>
      <header style={{ display: 'flex', alignItems: 'baseline', gap: 14, flexWrap: 'wrap', marginBottom: 20 }}>
        <h1 style={{ fontSize: 26, fontWeight: 800, letterSpacing: '-0.01em', margin: 0 }}>{t.descubrir}</h1>
        <span style={{ fontSize: 12.5, color: colors.textDim }}>{t.nadaSolo}</span>
        <span style={{ flex: 1 }} />
        <Menu label={t.mas} trigger={<Ellipsis size={16} aria-hidden />} items={menu} />
      </header>

      <form role="search" onSubmit={(e) => { e.preventDefault(); submit() }} style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', marginBottom: 6 }}>
        <input aria-label={t.campo} placeholder={t.campo} value={text} onChange={(e) => { setText(e.target.value); setLinkFailed(null) }} aria-invalid={!!linkFailed}
          style={{ ...inputStyle, flex: '1 1 320px', minWidth: 0, height: 40 }} />
        <Button type="submit" disabled={!text.trim() || linkBusy}>{t.buscar}</Button>
        <label style={{ display: 'flex', gap: 8, alignItems: 'center', fontSize: 12.5, cursor: 'pointer' }}>
          <Checkbox checked={onlyFree} onChange={(e) => { setOnlyFree(e.target.checked); setPage(1) }} />
          {t.soloGratis}
        </label>
      </form>
      {linkFailed && <Notice kind="error" data-link-error style={{ fontSize: 12.5 }}>{linkFailed}</Notice>}
      {linkBusy && <Progress title={t.abriendoElLink} progress={null} />}

      <div style={{ display: 'flex', alignItems: 'baseline', gap: 12, flexWrap: 'wrap', margin: '18px 0 10px' }}>
        <h2 data-heading style={{ fontSize: 17, fontWeight: 800, margin: 0, minWidth: 0 }}>{heading.title}</h2>
        <span style={{ fontSize: 12.5, color: colors.textDim }}>{heading.note}</span>
        <span style={{ flex: 1 }} />
        {mode !== 'para' && <Button kind="text" small onClick={() => { running.current?.abort(); setProblem(null); setMode('para'); setPage(1); if (!batch && !loadingPara) void loadPara(false) }}>{t.volverAParaVos}</Button>}
      </div>

      {collection === 'busy' && <Progress title={t.revisandoColeccion} progress={null} />}
      {collection && collection !== 'busy' && <div data-collection style={{ fontSize: 12.5, color: colors.textDim, marginBottom: 10 }}>{COLLECTION_WORDS[collection]}</div>}

      {mode === 'para' && loadingPara && (
        <Progress title={paraProgress?.phase === 'releases' ? t.mirandoCadaUno : t.armandoParaVos} progress={paraProgress} onStop={stopRecommendations} />
      )}
      {mode === 'search' && search?.running && (
        <Progress title={search.progress?.phase === 'releases' ? t.mirandoCadaUno : t.buscandoEnBandcamp} progress={search.progress} onStop={stopSearch} />
      )}

      {mode === 'search' && search?.stopped && <div data-stopped style={{ fontSize: 12.5, color: colors.textDim, marginBottom: 10 }}>{t.paraste(priced.length)}</div>}
      {paused && <Pause key={paused.until} found={priced.length} until={paused.until} asked={paused.asked} onGo={paused.go} />}

      {mode === 'para' && paraFailed && (
        <ErrorBox what={t.noPudeArmarParaVos} still={t.podesBuscar} detail={paraFailed} onRetry={() => void loadPara(true)} style={{ marginBottom: 12 }} />
      )}
      {problem && (
        <ErrorBox what={problem.what} still={t.loEncontradoSigue} detail={problem.detail} onRetry={() => void runSearch(problem.words, mode === 'search' && search?.text === problem.words)} style={{ marginBottom: 12 }} />
      )}

      <ul data-results style={{ margin: 0, padding: 0, borderTop: visible.length ? `1px solid ${colors.divider}` : undefined }}>
        <AnimatePresence initial={false}>
          {visible.map((r) => (
            <ResultRow
              key={r.id}
              result={r}
              choice={store.choices[r.id]}
              fetching={store.fetching[r.id]}
              owned={owned[r.id]}
              opened={!!store.opened[r.id]}
              wanted={wanted === r.id}
              destinations={destinations}
              audio={audio?.id === r.id ? (audio.playing ? 'playing' : 'paused') : undefined}
              embed={embed === r.id}
              onToggleAudio={() => toggleAudio(r)}
              registerToggle={(fn) => {
                if (fn) { toggles.current[r.id] = fn; return }
                delete toggles.current[r.id]
                setAudio((a) => (a?.id === r.id ? null : a)) // the row left the screen: its audio stopped with it
              }}
              onPlayingChange={(playing) => setAudio((a) => (playing ? { id: r.id, playing: true } : a?.id === r.id ? { id: r.id, playing: false } : a))}
              onWant={() => setWanted((id) => (id === r.id ? null : r.id))}
              onDiscard={() => discard(r)}
              onChoose={(patch) => choose(r.id, patch)}
              onOpenBandcamp={() => { window.open(provider.acquire(r).checkoutUrl, '_blank', 'noopener'); markOpened(r.id) }}
              onFile={(file) => void importFile(r, file, (outcome) => onImported?.(outcome))}
              onDownload={() => void downloadOwned(r, owned[r.id]?.matchedAlbumId, collectionProvider)}
              onMarkSections={(path) => onMarkSections?.(path)}
            />
          ))}
        </AnimatePresence>
      </ul>

      {!busy && !linkBusy && !paused && priced.length === 0 && !(mode === 'para' && (paraFailed || !batch)) && !(mode === 'search' && problem) && (
        <div data-empty style={{ padding: '18px 4px', fontSize: 13, color: colors.textDim }}>
          {shown.length > 0 ? t.nadaConEsePrecio : mode === 'search' ? (search?.stopped ? '' : t.nadaEncontrado) : t.sinResultados}
        </div>
      )}

      {totalPages > 1 && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginTop: 16, justifyContent: 'center' }}>
          <Button onClick={() => setPage((p) => Math.max(1, p - 1))} disabled={currentPage === 1}>{t.anterior}</Button>
          <span style={{ fontSize: 12, color: colors.textDim }}>{t.pagina(currentPage, totalPages, priced.length)}</span>
          <Button onClick={() => setPage((p) => Math.min(totalPages, p + 1))} disabled={currentPage === totalPages}>{t.siguiente}</Button>
        </div>
      )}

      <AnimatePresence>
        {discardedOpen && (
          <Dialog label={t.descartadosTitulo} onClose={() => setDiscardedOpen(false)}>
            <h2 style={{ margin: '0 0 10px', fontSize: 16 }}>{t.descartadosTitulo}</h2>
            {discarded.length === 0 && <div style={{ fontSize: 13, color: colors.textDim }}>{t.nadaDescartado}</div>}
            <div style={{ maxHeight: '50vh', overflowY: 'auto' }}>
              <AnimatePresence initial={false}>
                {discarded.map((d) => (
                  <Folding key={d.url}>
                    <div data-discarded style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '6px 0', borderBottom: `1px solid ${colors.divider}`, fontSize: 12.5 }}>
                      <div style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        <b>{d.title}</b> <span style={{ color: colors.textDim }}>· {artistLabel(d.artist)}</span>
                      </div>
                      <Button small onClick={() => void undiscardRelease(d.url).then(refreshDiscarded)}>{t.deshacer}</Button>
                    </div>
                  </Folding>
                ))}
              </AnimatePresence>
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 12 }}>
              <Button onClick={() => setDiscardedOpen(false)}>{t.cerrar}</Button>
            </div>
          </Dialog>
        )}
      </AnimatePresence>

      <AnimatePresence>
        {undo && (
          <m.div key="undo" exit={{ opacity: 0 }} transition={base} style={{ position: 'fixed', left: '50%', bottom: 16, transform: 'translateX(-50%)', zIndex: 800 }}>
            <ActionBar role="status" data-undo>
              <span style={{ fontSize: 13 }}>{t.sacaste(undo.title)}</span>
              <Button small onClick={() => { void undiscardRelease(undo.sourceUrl).then(refreshDiscarded); setUndo(null) }}>{t.deshacer}</Button>
            </ActionBar>
          </m.div>
        )}
      </AnimatePresence>
    </div>
  )
}
