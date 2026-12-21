// DISCOVER V1 - real Bandcamp vertical slice: SEARCH -> RESULTS -> PRELISTEN
// -> CLASSIFY -> OPEN IN BANDCAMP. Written against DiscoveryProvider
// (discoveryProvider.ts) only - this component never imports anything
// Bandcamp-specific; that all lives in bandcampDiscoveryProvider.ts.
//
// Confirmed limitation (see docs/BANDCAMP_INTEGRATION_RESEARCH_V1.md §4 and
// docs/DISCOVER_FUNCTIONAL_AUDIT_V1.md §2, re-verified this turn):
// Bandcamp's discover endpoint's `g` genre param only accepts its own
// top-level genre buckets (all ~22 of them confirmed live and offered in
// GENRE_OPTIONS below - "house"/"progressive-house" specifically silently
// fall back to the same results as "all", since neither is a real
// top-level bucket). There is no confirmed way to ask Bandcamp itself for
// "progressive house" as a genre-param value. So V1 narrows toward that
// sound with a client-side keyword+tag filter over the already-fetched
// results (title/artist/tags) plus relevanceEngine.ts's tag rules, instead
// of pretending a Bandcamp-side sub-genre filter exists.
//
// No checkout/claim/purchase is ever automated: "Open in Bandcamp" just
// opens the real release URL in a new tab (provider.acquire()) - the user
// completes name-your-price/email/claim entirely by hand.
import { artistLabel, isMissingArtist } from '../app/trackLabel'
import { useEffect, useRef, useState } from 'react'
import { Play, Pause, Square, ExternalLink, Download, RefreshCw, Check, Upload, Search as SearchIcon } from 'lucide-react'
import { colors, inputStyle, buttonPrimary, buttonSecondary, buttonDisabled, pageContentStyle, segmentedTrack, segmentedItem, pillStyle, tagStyle, FONT_MONO } from '../app/theme'
import SectionHeader from '../app/SectionHeader'
import { BandcampDiscoveryProvider } from './bandcampDiscoveryProvider'
import { BandcampSubsonicCollectionProvider, type CollectionStatus, type OwnedMatch } from './bandcampCollectionProvider'
import type { DiscoveryResult, InspectError, ReleaseError, PricingStatus, SearchDiagnostics } from './discoveryProvider'
import type { RekordboxColor } from '../app/types/track'
import { paginate, PAGE_SIZE } from './pagination'
import InlineAudioPlayer from './InlineAudioPlayer'
import { getCachedRecommendations, loadRecommendations as loadRecommendationsCache } from './recommendationsCache'
import { SkeletonCards } from '../app/LoadingSkeleton'
import { openInBandcampLabel } from './discoverViewLogic'
import LoadingIndicator, { LoadingErrorNotice } from '../app/LoadingIndicator'
import { apiFetchJson, apiTry } from '../api/client'
import { DiscardedListSchema, DiscardResultSchema, ImportResultSchema, type DiscardedItem } from '../api/discoverSchemas'
import DestinationPicker, { useDestinations } from '../library/DestinationPicker'
import { destinationValue, NO_DESTINATION, type DestinationDraft } from '../library/destinationLogic'
import { T } from '../texts'

const provider = new BandcampDiscoveryProvider()
const collectionProvider = new BandcampSubsonicCollectionProvider()
const MAX_CONCURRENT_MATCH_LOOKUPS = 16

const COLOR_OPTIONS: Exclude<RekordboxColor, null>[] = ['pink', 'red', 'orange', 'yellow', 'green', 'aqua', 'blue', 'purple']
const COLOR_HEX: Record<string, string> = {
  pink: '#ff5cb3',
  red: '#ff5c5c',
  orange: '#ff8c1a',
  yellow: '#ffd166',
  green: '#4ee08a',
  aqua: '#3fd4d4',
  blue: '#3b7fd9',
  purple: '#b06cf2',
}

// Real, live-verified Bandcamp top-level genre buckets for the `g` param
// on /api/discover/3/get_web (docs/BANDCAMP_INTEGRATION_RESEARCH_V1.md §4).
// Every value below was queried directly against the real endpoint this
// turn and confirmed to return genre-specific results (not a silent
// fallback to "all") - see docs/DISCOVER_FUNCTIONAL_AUDIT_V1.md §2 for the
// exact verification. "house"/"progressive-house" are deliberately NOT
// listed: both were tested and confirmed to silently fall back to "all"
// (they are sub-genre tags, not top-level buckets) - Bandcamp's own
// top-level genre list simply has no such bucket. Narrowing toward
// progressive house specifically stays the job of the keyword filter and
// relevanceEngine.ts's tag rules, never this dropdown.
const GENRE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: 'all', label: T.discover.discoverView.todosLosGeneros },
  { value: 'electronic', label: T.discover.discoverView.electronica },
  { value: 'alternative', label: T.discover.discoverView.alternativa },
  { value: 'ambient', label: T.discover.discoverView.ambient },
  { value: 'blues', label: T.discover.discoverView.blues },
  { value: 'classical', label: T.discover.discoverView.clasica },
  { value: 'comedy', label: T.discover.discoverView.comedia },
  { value: 'country', label: T.discover.discoverView.country },
  { value: 'devotional', label: T.discover.discoverView.devocional },
  { value: 'experimental', label: T.discover.discoverView.experimental },
  { value: 'folk', label: T.discover.discoverView.folk },
  { value: 'hip-hop-rap', label: 'Hip-Hop/Rap' },
  { value: 'jazz', label: T.discover.discoverView.jazz },
  { value: 'kids', label: T.discover.discoverView.infantil },
  { value: 'metal', label: T.discover.discoverView.metal },
  { value: 'pop', label: T.discover.discoverView.pop },
  { value: 'punk', label: T.discover.discoverView.punk },
  { value: 'r-b-soul', label: T.discover.discoverView.rbSoul },
  { value: 'reggae', label: T.discover.discoverView.reggae },
  { value: 'rock', label: T.discover.discoverView.rock },
  { value: 'soundtrack', label: T.discover.discoverView.bandasSonoras },
  { value: 'spoken-word', label: T.discover.discoverView.hablado },
  { value: 'world', label: T.discover.discoverView.musicasDelMundo },
]

const PRICING_LABEL: Record<PricingStatus, string> = {
  FREE_NYP: T.discover.discoverView.gratisAVoluntad0,
  MINIMUM_PRICE: T.discover.discoverView.aVoluntadConMinimo,
  FIXED_PRICE: T.discover.discoverView.precioFijo,
  UNKNOWN: T.discover.discoverView.precioDesconocido,
}
const PRICING_COLOR: Record<PricingStatus, string> = {
  FREE_NYP: colors.good,
  MINIMUM_PRICE: colors.warn,
  FIXED_PRICE: colors.textDim,
  UNKNOWN: colors.textFaint,
}

const PRICING_WASH: Record<PricingStatus, string> = {
  FREE_NYP: colors.goodWash,
  MINIMUM_PRICE: colors.warnWash,
  FIXED_PRICE: colors.neutralWash,
  UNKNOWN: colors.neutralWash,
}

const INSPECT_ERROR_MESSAGE: Record<InspectError, string> = {
  invalid_url: T.discover.discoverView.noEsUnLinkValido,
  rate_limited: T.discover.discoverView.bandcampFrenoElPedidoPor,
  network_error: T.discover.discoverView.noSePudoConectarCon2,
  schema_error: T.discover.discoverView.bandcampDevolvioAlgoInesperadoPara2,
}

const RELEASE_ERROR_MESSAGE: Record<ReleaseError, string> = {
  ...INSPECT_ERROR_MESSAGE,
  invalid_url: T.discover.discoverView.noEsUnLinkDe,
  not_a_release: T.discover.discoverView.esaPaginaNoTieneLista,
}

function formatPrice(r: DiscoveryResult): string | null {
  const { pricing } = r
  if (pricing.status === 'UNKNOWN') return null
  const currency = pricing.currency ?? 'USD'
  if (pricing.status === 'FREE_NYP') return T.discover.discoverView.desde0
  if (pricing.minimumPrice != null) return T.discover.discoverView.min(currency, pricing.minimumPrice.toFixed(2))
  return null
}

interface ClassifyState {
  rating?: number
  color?: RekordboxColor
  comment: string
  destination?: DestinationDraft
}


interface ImportResult {
  kind: 'success' | 'error'
  artist: string
  title: string
  message?: string
  /** 2026-10-14 (import-automation): the Registry entry id for a successful single-file import, so the caller
   * (AppShell.tsx) can auto-enqueue "Enviar a Rekordbox" without the user clicking anything - bandcampProxyPlugin.ts
   * already returns this per file (`files[i].registry.registryTrackId`), it just never left this component before.
   * Left undefined for a multi-file import (a .zip release) or when the Registry write itself failed - the
   * automatic send only ever applies to the one-file, cleanly-registered case. */
  registryTrackId?: string
}

export default function DiscoverView({ onImported }: { onImported?: (result: ImportResult) => void } = {}) {
  const destinations = useDestinations()
  const [query, setQuery] = useState('')
  const [genre, setGenre] = useState('all')
  // Only Free/NYP $0 is a live, client-side filter over `allResults` -
  // never a separate fetch/algorithm, and never needs "Search" clicked
  // again to take effect. Composes with either Search results or
  // Recommended-for-you results identically (docs/DISCOVER_RECOMMENDATION_MEMORY_V1.md §8).
  const [nameYourPriceOnly, setNameYourPriceOnly] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // The full pool from the last search() call OR the last recommendations
  // load - can be much larger than one UI page. `page` indexes into this.
  const [allResults, setAllResults] = useState<DiscoveryResult[] | null>(null)
  const [page, setPage] = useState(1)
  const [diagnostics, setDiagnostics] = useState<SearchDiagnostics | null>(null)
  // 'recommended' loads automatically on mount from Taste Memory
  // (docs/DISCOVER_RECOMMENDATION_MEMORY_V1.md); 'search' replaces it only
  // when the user explicitly searches. The user never has to understand
  // this distinction technically - it's one Discover surface either way.
  const [resultMode, setResultMode] = useState<'search' | 'recommended' | 'release'>('recommended')
  // "Load from link": an album/EP page shown track by track. One request.
  const [releaseUrlInput, setReleaseUrlInput] = useState('')
  const [releaseLoading, setReleaseLoading] = useState(false)
  const [releaseError, setReleaseError] = useState<string | null>(null)
  const [releaseInfo, setReleaseInfo] = useState<{ title: string; artist: string } | null>(null)
  const [recommendationsLoading, setRecommendationsLoading] = useState(false)
  // Design: Recommended / Search segmented control. Pure view state - it only
  // decides which controls are visible; the data flow is unchanged.
  const [showSearch, setShowSearch] = useState(false)
  const [recommendationsPartial, setRecommendationsPartial] = useState(false)

  // "No me interesa" (2026-10-14): exact-URL exclusion only, never fed into the taste-memory scoring itself (see
  // discoverDiscarded.ts's own header comment). `discardingIds` is just per-button loading state; the actual
  // source of truth is the server's own data/discover_discarded.json, re-fetched after every discard/undiscard
  // rather than guessed at client-side.
  const [discardedList, setDiscardedList] = useState<DiscardedItem[]>([])
  const [discardedOpen, setDiscardedOpen] = useState(false)
  const [discardingIds, setDiscardingIds] = useState<Set<string>>(new Set())

  const refreshDiscarded = () => {
    // additive - the panel just stays at whatever it last had (a failure is recorded by the API client)
    void apiTry('/api/discover/discarded', DiscardedListSchema).then((r) => { if (r.ok) setDiscardedList(r.data.discarded) })
  }
  useEffect(() => {
    refreshDiscarded()
  }, [])

  async function handleDiscard(r: DiscoveryResult) {
    setDiscardingIds((prev) => new Set(prev).add(r.id))
    try {
      await apiTry('/api/discover/discard', DiscardResultSchema, { method: 'POST', body: { url: r.sourceUrl, title: r.title, artist: r.artist } })
      // Drops it from the list on screen right away - "no aparece en el próximo refresh" is the server-side
      // guarantee (buildOnce's own discardedUrls filter), but making the user wait for a refresh to see THIS
      // card disappear would feel broken even though it worked.
      setAllResults((prev) => (prev ? prev.filter((x) => x.id !== r.id) : prev))
      refreshDiscarded()
    } finally {
      setDiscardingIds((prev) => {
        const next = new Set(prev)
        next.delete(r.id)
        return next
      })
    }
  }

  async function handleUndiscard(url: string) {
    await apiTry('/api/discover/undiscard', DiscardResultSchema, { method: 'DELETE', body: { url } })
    refreshDiscarded()
  }

  // Classification lives here, outside of `results` - it survives a new
  // search or opening Bandcamp in another tab, for as long as this page
  // stays mounted (Shell V1: no persistence beyond that yet).
  const [classify, setClassify] = useState<Record<string, ClassifyState>>({})
  const [openedIds, setOpenedIds] = useState<Set<string>>(new Set())
  const [playingId, setPlayingId] = useState<string | null>(null)
  // In-app stream previews (recommendation cards): the big artwork Play
  // button drives the same InlineAudioPlayer as the small control below it.
  const streamToggles = useRef<Record<string, () => void>>({})
  const [streamPlayingId, setStreamPlayingId] = useState<string | null>(null)

  // ACQUIRED state (§4/§5): separate from discovery/relevance/pricing on
  // purpose - BandcampCollectionProvider is a different responsibility
  // (owned music via Subsonic) from BandcampDiscoveryProvider (not-yet-owned
  // music). Populated only on explicit "Refresh Collection" clicks, never
  // polled automatically (§5: "No hacer polling constante").
  const [collectionStatus, setCollectionStatus] = useState<CollectionStatus | null>(null)
  const [ownedInfo, setOwnedInfo] = useState<Record<string, OwnedMatch>>({})
  const [refreshingCollection, setRefreshingCollection] = useState(false)
  const [downloadState, setDownloadState] = useState<Record<string, 'idle' | 'downloading' | 'done' | 'error'>>({})
  const [downloadError, setDownloadError] = useState<Record<string, string>>({})
  const [downloadedPaths, setDownloadedPaths] = useState<Record<string, string[]>>({})

  // Manual import (FREE_NYP $0 path, §"NUEVO FLUJO DUAL" branch A): Subsonic
  // only sees Bandcamp Collection, and a $0 name-your-price release is never
  // added to Collection (confirmed - Bandcamp requires typing "0" by hand,
  // there is no $0 checkout URL). So for these, the user downloads by hand
  // on Bandcamp and hands PHA the resulting file directly - no fuzzy
  // matching, the import is always tied to the exact card it was started
  // from (result.id), same as every other per-card state map here.
  const [importState, setImportState] = useState<Record<string, 'idle' | 'importing' | 'done' | 'error'>>({})
  const [importError, setImportError] = useState<Record<string, string>>({})
  const [importedPaths, setImportedPaths] = useState<Record<string, string[]>>({})

  // ADD / INSPECT BANDCAMP URL - a manual single-URL lookup, reusing the
  // exact same provider path (fetch/parse/relevance/pricing) as Search.
  // Inspected results are kept separate from `results` (their own list, own
  // section) since they can legitimately be REVIEW/NO_MATCH/paid - things
  // Search's default display policy would normally hide - and are not
  // subject to Search's relevance/pricing filters.
  const [bandcampUrlInput, setBandcampUrlInput] = useState('')
  const [inspecting, setInspecting] = useState(false)
  const [inspectError, setInspectError] = useState<string | null>(null)
  const [inspectedResults, setInspectedResults] = useState<DiscoveryResult[]>([])

  async function runSearch() {
    setLoading(true)
    setError(null)
    setDiagnostics(null)
    setResultMode('search')
    setShowSearch(true)
    setPage(1) // any new search resets to page 1
    try {
      const { results: r, diagnostics: d } = await provider.search(query, { tag: genre, includeReview: false })
      setAllResults(r)
      setDiagnostics(d)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      setAllResults([])
    } finally {
      setLoading(false)
    }
  }

  // Recommended for you (docs/DISCOVER_RECOMMENDATION_MEMORY_V1.md §12) -
  // loads automatically on mount, and can be explicitly refreshed. The actual fetch/cache lives in
  // recommendationsCache.ts (module-level, outside this component) so AppShell.tsx can prefetch it the moment the
  // app opens, before the user ever visits Discover - by the time this component mounts, the batch is usually
  // already cached (or in flight, and this just joins that same promise instead of starting a second request).
  async function loadRecommendations(force = false) {
    setRecommendationsLoading(true)
    setError(null)
    setDiagnostics(null)
    setResultMode('recommended')
    setShowSearch(false)
    setPage(1)
    try {
      const { results, partial } = await loadRecommendationsCache(force)
      setAllResults(results)
      setRecommendationsPartial(partial)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      setAllResults([])
    } finally {
      setRecommendationsLoading(false)
    }
  }

  // Loads every track of a pasted Bandcamp album / EP / single link and shows
  // them as the current list (replacing whatever was shown). A failed load
  // keeps the current list and only reports the error.
  async function loadRelease() {
    const url = releaseUrlInput.trim()
    if (!url || releaseLoading) return
    setReleaseLoading(true)
    setReleaseError(null)
    try {
      const outcome = await provider.inspectRelease(url)
      if (!outcome.ok) {
        setReleaseError(RELEASE_ERROR_MESSAGE[outcome.error])
        return
      }
      setResultMode('release')
      setShowSearch(false)
      setPage(1)
      setError(null)
      setDiagnostics(null)
      setRecommendationsPartial(false)
      setReleaseInfo({ title: outcome.release.title, artist: outcome.release.artist })
      setAllResults(outcome.tracks)
    } catch (err) {
      setReleaseError(err instanceof Error ? err.message : String(err))
    } finally {
      setReleaseLoading(false)
    }
  }

  // Shows the batch already cached (no new request - possibly prefetched by AppShell.tsx before this component
  // even mounted), or awaits whatever fetch is already in flight, or starts the first one.
  function showRecommendations() {
    const cached = getCachedRecommendations()
    if (!cached) {
      void loadRecommendations()
      return
    }
    setResultMode('recommended')
    setShowSearch(false)
    setPage(1)
    setError(null)
    setDiagnostics(null)
    setAllResults(cached.results)
    setRecommendationsPartial(cached.partial)
  }

  useEffect(() => {
    showRecommendations()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Derived, never stored: the raw pool with Only Free/NYP $0 applied
  // (§9), then paginated into the current 16-card page (§2). Changing
  // filters/search resets `page` to 1 (done at the call sites above);
  // this derivation itself doesn't need to reset anything - it just
  // recomputes from current state on every render, same as any other
  // derived UI value in this component.
  const priceFiltered = allResults ? (nameYourPriceOnly ? allResults.filter((r) => r.pricing.status === 'FREE_NYP') : allResults) : null
  const pageWindow = priceFiltered ? paginate(priceFiltered, page, PAGE_SIZE) : null
  const totalPages = pageWindow?.totalPages ?? 1
  const currentPage = pageWindow?.currentPage ?? 1
  const visibleResults = pageWindow?.visible ?? null

  function setClassifyField(id: string, patch: Partial<ClassifyState>) {
    setClassify((prev) => ({ ...prev, [id]: { rating: prev[id]?.rating, color: prev[id]?.color, comment: prev[id]?.comment ?? '', ...patch } }))
  }

  function togglePreview(result: DiscoveryResult) {
    // Only one embed is ever mounted at a time, so only one can play -
    // switching results unmounts the previous iframe (which stops its audio).
    setPlayingId((prev) => (prev === result.id ? null : result.id))
  }

  function handleOpenInBandcamp(result: DiscoveryResult) {
    const { checkoutUrl } = provider.acquire(result)
    window.open(checkoutUrl, '_blank', 'noopener')
    setOpenedIds((prev) => new Set(prev).add(result.id))
  }

  async function refreshCollection() {
    if (!allResults) return
    setRefreshingCollection(true)
    const status = await collectionProvider.connect()
    setCollectionStatus(status)
    if (status === 'connected') {
      // Bounded, on-demand lookups (one search3 call per visible result,
      // capped) - not a background poll, only runs on this explicit click.
      const targets = allResults.slice(0, MAX_CONCURRENT_MATCH_LOOKUPS)
      const matches = await Promise.all(targets.map((r) => collectionProvider.findOwnedRelease({ artist: r.artist, title: r.title })))
      setOwnedInfo((prev) => {
        const next = { ...prev }
        targets.forEach((r, i) => {
          const match = matches[i]
          if (match) next[r.id] = match
        })
        return next
      })
    }
    setRefreshingCollection(false)
  }

  async function handleDownloadOfficial(result: DiscoveryResult) {
    const owned = ownedInfo[result.id]
    if (!owned || owned.status !== 'YES') return
    setDownloadState((prev) => ({ ...prev, [result.id]: 'downloading' }))
    setDownloadError((prev) => ({ ...prev, [result.id]: '' }))
    try {
      // Re-resolve the matched album via search3 if we don't have an id
      // cached (findOwnedRelease may have matched without one in edge
      // cases) - otherwise go straight to song listing.
      let albumId = owned.matchedAlbumId
      if (!albumId) {
        throw new Error(T.discover.discoverView.noSeQueAlbumDe)
      }
      const songs = await collectionProvider.getAlbumSongs(albumId)
      if (songs.length === 0) throw new Error(T.discover.discoverView.elAlbumNoTieneTemas)
      const paths: string[] = []
      for (const song of songs) {
        const outcome = await collectionProvider.downloadTrack(song)
        if (!outcome.ok || !outcome.audioPath) throw new Error(outcome.error || T.discover.discoverView.laDescargaFallo)
        paths.push(outcome.audioPath)
      }
      setDownloadedPaths((prev) => ({ ...prev, [result.id]: paths }))
      setDownloadState((prev) => ({ ...prev, [result.id]: 'done' }))
    } catch (err) {
      setDownloadError((prev) => ({ ...prev, [result.id]: err instanceof Error ? err.message : String(err) }))
      setDownloadState((prev) => ({ ...prev, [result.id]: 'error' }))
    }
  }

  async function handleImportFile(result: DiscoveryResult, file: File) {
    setImportState((prev) => ({ ...prev, [result.id]: 'importing' }))
    setImportError((prev) => ({ ...prev, [result.id]: '' }))
    try {
      const c = classify[result.id] ?? { comment: '' }
      const destination = destinationValue(c.destination ?? NO_DESTINATION)
      const res = await apiFetchJson('/api/bandcamp-proxy/import', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/octet-stream',
          'X-PHA-Filename': encodeURIComponent(file.name),
          'X-PHA-Title': encodeURIComponent(result.title),
          'X-PHA-Artist': encodeURIComponent(isMissingArtist(result.artist) ? '' : result.artist), // never the text "undefined"
          'X-PHA-Release': encodeURIComponent(result.release ?? ''),
          'X-PHA-Source-Url': encodeURIComponent(result.sourceUrl),
          'X-PHA-Pricing-Status': result.pricing.status,
          'X-PHA-Rating': encodeURIComponent(String(c.rating ?? '')),
          'X-PHA-Color': encodeURIComponent(c.color ?? ''),
          'X-PHA-Comment': encodeURIComponent(c.comment ?? ''),
          'X-PHA-Destination': encodeURIComponent(destination ?? ''),
        },
        rawBody: file,
      })
      const body = ImportResultSchema.parse(res.json ?? {})
      if (!res.ok) throw new Error(body.message || body.error || T.discover.discoverView.laImportacionFallo(res.status))
      const files = body.files
      const paths: string[] = files.map((f) => f.audioPath)
      setImportedPaths((prev) => ({ ...prev, [result.id]: paths }))
      setImportState((prev) => ({ ...prev, [result.id]: 'done' }))
      const title = paths.length > 1 ? `${result.title} (${paths.length} archivos)` : result.title
      // Only a clean single-file import with a real Registry entry is eligible for the automatic "Enviar a
      // Rekordbox" (AppShell.tsx) - a multi-file release has no one track to send, and a registry error (rare:
      // see registerOne's own try/except in bandcampProxyPlugin.ts) must never be silently auto-sent anyway.
      const onlyFileRegistry = files.length === 1 ? files[0]?.registry : undefined
      const registryTrackId = onlyFileRegistry?.registryTrackId
      onImported?.({ kind: 'success', artist: result.artist, title, registryTrackId })
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err)
      setImportError((prev) => ({ ...prev, [result.id]: message }))
      setImportState((prev) => ({ ...prev, [result.id]: 'error' }))
      onImported?.({ kind: 'error', artist: result.artist, title: result.title, message })
    }
  }

  async function handleInspect() {
    const url = bandcampUrlInput.trim()
    if (!url) return
    setInspecting(true)
    setInspectError(null)
    try {
      const outcome = await provider.inspectUrl(url)
      if (!outcome.ok) {
        setInspectError(INSPECT_ERROR_MESSAGE[outcome.error])
        return
      }
      setInspectedResults((prev) => [outcome.result, ...prev.filter((r) => r.id !== outcome.result.id)])
    } catch (err) {
      setInspectError(err instanceof Error ? err.message : String(err))
    } finally {
      setInspecting(false)
    }
  }

  // Shared by both the Search/Find-Free-Matches grid and the manually
  // inspected-URL section below - one card implementation, no parallel UI
  // logic for the two entry points.
  function renderCard(r: DiscoveryResult) {
    const c = classify[r.id] ?? { comment: '' }
    const isPlaying = playingId === r.id
    const priceLabel = formatPrice(r)
    return (
      <div key={r.id} style={{ background: colors.card, border: `1px solid ${streamPlayingId === r.id ? colors.accent : colors.cardBorder}`, borderRadius: 10, padding: 14, display: 'flex', flexDirection: 'column', gap: 10 }}>
        {isPlaying && r.previewEmbedUrl ? (
          <iframe title={`preview-${r.id}`} style={{ border: 0, width: '100%', height: 120, borderRadius: 4 }} src={r.previewEmbedUrl} seamless />
        ) : (
          <div style={{ display: 'flex', gap: 12 }}>
            <button
              onClick={() => (r.streamPath ? streamToggles.current[r.id]?.() : togglePreview(r))}
              disabled={!r.previewEmbedUrl && !r.streamPath}
              title={r.streamPath ? T.discover.discoverView.escucharPausar : r.previewEmbedUrl ? T.discover.discoverView.escucharReproductorOficialDeBandca : T.discover.discoverView.sinAudioParaEscuchar}
              style={{
                width: 64,
                height: 64,
                borderRadius: 6,
                background: colors.inputBg,
                border: `1px solid ${colors.inputBorder}`,
                flex: 'none',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                cursor: r.previewEmbedUrl || r.streamPath ? 'pointer' : 'not-allowed',
                backgroundImage: r.artworkUrl ? `url(${r.artworkUrl})` : undefined,
                backgroundSize: 'cover',
                backgroundPosition: 'center',
                position: 'relative',
              }}
            >
              <span style={{ background: 'rgba(0,0,0,0.55)', borderRadius: '50%', width: 28, height: 28, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                {streamPlayingId === r.id ? <Pause size={14} color="#fff" /> : <Play size={14} color="#fff" />}
              </span>
            </button>
            <div style={{ minWidth: 0, display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
              <div style={{ fontWeight: 700, fontSize: 13.5, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{r.title}</div>
              <div style={{ fontSize: 12, color: colors.textDim, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{r.artist}</div>
              <div style={{ fontSize: 10, color: colors.textFaint, marginTop: 2, textTransform: 'uppercase', letterSpacing: 0.3 }}>
                {T.discover.discoverView.bandcamp(r.genreText ? ` · ${r.genreText}` : '', r.locationText ? ` · ${r.locationText}` : '')}
              </div>
            </div>
          </div>
        )}

        {isPlaying && (
          <button onClick={() => togglePreview(r)} style={{ ...buttonPrimary, background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim, display: 'flex', alignItems: 'center', gap: 6, justifyContent: 'center' }}>
            <Square size={12} />{T.discover.discoverView.cortar}
          </button>
        )}

        {r.streamPath ? (
          <InlineAudioPlayer
            key={r.id}
            src={r.streamPath}
            waveformSrc={r.waveformPath}
            registerToggle={(fn) => {
              if (fn) streamToggles.current[r.id] = fn
              else delete streamToggles.current[r.id]
            }}
            onPlayingChange={(p) => setStreamPlayingId((prev) => (p ? r.id : prev === r.id ? null : prev))}
          />
        ) : (
          !r.previewEmbedUrl && <div style={{ fontSize: 10.5, color: colors.textFaint }}>{T.discover.discoverView.sinAudioPublicoParaEscuchar}</div>
        )}

        {r.tags.length > 0 && (
          <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }}>
            {[...new Set(r.tags)].map((tag) => ( /* Bandcamp pages can list a tag twice: one chip each, unique React keys */
              <span key={tag} style={tagStyle}>
                {tag}
              </span>
            ))}
          </div>
        )}

        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={pillStyle(PRICING_WASH[r.pricing.status], PRICING_COLOR[r.pricing.status])}>{PRICING_LABEL[r.pricing.status]}</span>
          {priceLabel && <span style={{ fontSize: 11, color: colors.textFaint, fontFamily: FONT_MONO }}>{priceLabel}</span>}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 10, borderTop: `1px solid ${colors.cardBorder}`, paddingTop: 10 }}>
          <div style={{ display: 'flex', gap: 1 }}>
            {[1, 2, 3, 4, 5].map((n) => (
              <button
                key={n}
                onClick={() => setClassifyField(r.id, { rating: n })}
                style={{ background: 'transparent', border: 'none', cursor: 'pointer', padding: 0, fontSize: 13, color: (c.rating ?? 0) >= n ? colors.warn : colors.inputBorder }}
              >
                ★
              </button>
            ))}
          </div>
          <div style={{ width: 1, height: 14, background: colors.cardBorder, flex: 'none' }} />
          <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
            {COLOR_OPTIONS.map((col) => (
              <button
                key={col}
                onClick={() => setClassifyField(r.id, { color: c.color === col ? null : col })}
                title={col}
                style={{
                  width: 13,
                  height: 13,
                  borderRadius: '50%',
                  background: COLOR_HEX[col],
                  border: c.color === col ? '1.5px solid #fff' : '1.5px solid transparent',
                  cursor: 'pointer',
                  padding: 0,
                }}
              />
            ))}
          </div>
        </div>

        <input
          placeholder={T.discover.discoverView.comentarioOpcional}
          value={c.comment}
          onChange={(e) => setClassifyField(r.id, { comment: e.target.value })}
          style={{ ...inputStyle, fontSize: 12, height: 32 }}
        />

        {ownedInfo[r.id] && (
          <div style={{ fontSize: 10, color: ownedInfo[r.id]?.status === 'YES' ? colors.good : ownedInfo[r.id]?.status === 'NO' ? colors.textFaint : colors.warn }}>
            {ownedInfo[r.id]?.status === 'YES' && T.discover.discoverView.yaLoTenesEnTu}
            {ownedInfo[r.id]?.status === 'NO' && T.discover.discoverView.noLoTenes}
            {ownedInfo[r.id]?.status === 'UNKNOWN' && T.discover.discoverView.noSeSiLoTenes}
          </div>
        )}
        {(() => {
          const owned = ownedInfo[r.id]
          const dlState = downloadState[r.id] ?? 'idle'

          if (owned?.status === 'YES') {
            if (dlState === 'done') {
              return (
                <div>
                  <div style={{ ...buttonPrimary, background: colors.goodSolid, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6, cursor: 'default' }}>
                    <Check size={13} />{T.discover.discoverView.descargado}{downloadedPaths[r.id]?.length ?? 0} {T.common.elegir.archivoArchivos((downloadedPaths[r.id]?.length ?? 0) === 1)})
                  </div>
                  <div style={{ fontSize: 10, color: colors.textFaint, marginTop: 4 }}>{T.discover.discoverView.listoParaPreparar}</div>
                </div>
              )
            }
            return (
              <div>
                <button
                  onClick={() => handleDownloadOfficial(r)}
                  disabled={dlState === 'downloading'}
                  style={{ ...(dlState === 'downloading' ? buttonDisabled : buttonPrimary), display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6, width: '100%' }}
                >
                  <Download size={13} />
                  {dlState === 'downloading' ? T.discover.discoverView.descargando : T.discover.discoverView.descargarDeTuColeccion}
                </button>
                {dlState === 'error' && <div style={{ fontSize: 10.5, color: colors.danger, marginTop: 4 }}>{downloadError[r.id]}</div>}
              </div>
            )
          }

          // 2026-10-07: "Import Downloaded File" is offered for EVERY release, not only FREE_NYP $0 - it never
          // downloads anything itself (always a manual file picker), so there is no extra risk in a paid release:
          // the user acquires it by hand on Bandcamp (name-your-price with a real minimum, or a fixed price) and
          // then hands PHA that file, exactly like the $0 case. Only the explanatory text on the "open" button
          // changes by pricing - FREE_NYP keeps the "(set $0)" hint, everything else just says "Open in Bandcamp".
          // The taste-memory signal is untouched: it is keyed off a successful import's ingest_method alone
          // (trackRegistryStore.ts), never off pricing.
          const impState = importState[r.id] ?? 'idle'
          if (impState === 'done') {
            return (
              <div>
                <div style={{ ...buttonPrimary, background: colors.goodSolid, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6, cursor: 'default' }}>
                  <Check size={13} />{T.discover.discoverView.importado}{importedPaths[r.id]?.length ?? 0} {T.common.elegir.archivoArchivos((importedPaths[r.id]?.length ?? 0) === 1)})
                </div>
                <div style={{ fontSize: 10, color: colors.textFaint, marginTop: 4 }}>{T.discover.discoverView.descargadoAManoDesdeBandcamp}</div>
                {importedPaths[r.id]?.map((p) => (
                  <div key={p} style={{ fontSize: 9.5, color: colors.textFaint, marginTop: 2, wordBreak: 'break-all' }}>{p}</div>
                ))}
              </div>
            )
          }
          const openLabel = openInBandcampLabel(r.pricing.status, openedIds.has(r.id))
          // 2026-10-07 (Discover "Fase 1" point 1): rating AND color are mandatory before importing - the backend
          // already refuses an import without both (defense in depth), but disabling it here is what actually
          // stops the user from trying and makes the reason visible instead of a failed request.
          const missingClassification = !c.rating || !c.color || !destinationValue(c.destination ?? NO_DESTINATION)
          const importDisabled = impState === 'importing' || missingClassification
          return (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              <DestinationPicker
                value={c.destination ?? NO_DESTINATION}
                onChange={(destination) => setClassifyField(r.id, { destination })}
                destinations={destinations}
              />
              <button
                onClick={() => handleOpenInBandcamp(r)}
                style={{ ...buttonPrimary, background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6 }}
              >
                <ExternalLink size={13} />
                {openLabel}
              </button>
              <label
                style={{
                  ...(importDisabled ? buttonDisabled : buttonPrimary),
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: 6,
                  cursor: importDisabled ? 'default' : 'pointer',
                }}
              >
                <Upload size={13} />
                {impState === 'importing' ? T.discover.discoverView.importando : T.discover.discoverView.importarElArchivoDescargado}
                <input
                  type="file"
                  // 2026-10-14: wav/aiff only (same IMPORTABLE_AUDIO_EXTS the server mirrors in
                  // bandcampProxyPlugin.ts) - a .zip used to be accepted here too (a multi-track-release
                  // extraction branch that was never actually exercised by a real import, per this round's own
                  // diagnostic) and so was every other common audio codec; both are gone now, not just narrowed.
                  accept=".wav,.aiff,.aif"
                  disabled={importDisabled}
                  style={{ display: 'none' }}
                  onChange={(e) => {
                    const file = e.target.files?.[0]
                    e.target.value = ''
                    if (file) void handleImportFile(r, file)
                  }}
                />
              </label>
              {missingClassification && impState !== 'importing' && (
                <div style={{ fontSize: 10.5, color: colors.warn }}>{T.library.destinationPicker.missingInDiscover}</div>
              )}
              {impState === 'importing' && <LoadingIndicator label={T.discover.discoverView.importando} />}
              {impState === 'error' && <LoadingErrorNotice message={importError[r.id] ?? T.discover.discoverView.errorDesconocido} />}
              {/* "No me interesa" (2026-10-14): muted on purpose, same visual weight as the Bandcamp link - this
                  is a rare, one-way-feeling action (reversible from "Descartados" below, but the card itself
                  disappears immediately), never styled like the primary Import button. */}
              <button
                onClick={() => void handleDiscard(r)}
                disabled={discardingIds.has(r.id)}
                style={{
                  ...buttonPrimary,
                  background: 'transparent',
                  border: `1px solid ${colors.inputBorder}`,
                  color: colors.textFaint,
                  fontSize: 11,
                  padding: '4px 10px',
                  cursor: discardingIds.has(r.id) ? 'default' : 'pointer',
                  opacity: discardingIds.has(r.id) ? 0.6 : 1,
                }}
              >
                {discardingIds.has(r.id) ? T.discover.discoverView.descartando : T.discover.discoverView.noMeInteresa}
              </button>
            </div>
          )
        })()}
      </div>
    )
  }

  return (
    <div style={pageContentStyle}>
      <SectionHeader
        title={T.discover.discoverView.descubrir}
        subtitle={T.discover.discoverView.buscarEnBandcampEscucharClasificar}
      />

      <div style={{ ...segmentedTrack, marginBottom: 16 }}>
        <button
          onClick={() => {
            if (resultMode !== 'recommended') showRecommendations()
            else setShowSearch(false)
          }}
          style={segmentedItem(!showSearch && resultMode !== 'release')}
        >
          {T.discover.discoverView.paraVos}
        </button>
        <button onClick={() => setShowSearch(true)} style={segmentedItem(showSearch)}>
          {T.discover.discoverView.buscar}
        </button>
      </div>

      {/* "Descartados" (2026-10-14): collapsed by default, same reasoning as Library's own "Filtros ▾" - a rarely-
          used list should never take up permanent space above the thing people actually came here for. */}
      {discardedList.length > 0 && (
        <div style={{ marginBottom: 10 }}>
          <button
            onClick={() => setDiscardedOpen((v) => !v)}
            style={{ ...buttonSecondary, fontSize: 11.5, padding: '4px 10px' }}
          >
            {T.discover.discoverView.descartados(discardedList.length, discardedOpen ? '▴' : '▾')}
          </button>
          {discardedOpen && (
            <div style={{ marginTop: 6, border: `1px solid ${colors.cardBorder}`, borderRadius: 10, padding: '6px 10px', maxHeight: 220, overflowY: 'auto' }}>
              {discardedList.map((d) => (
                <div key={d.url} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '5px 0', borderBottom: `1px solid ${colors.rowDivider}`, fontSize: 12 }}>
                  <div style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    <span style={{ fontWeight: 600 }}>{d.title}</span>
                    <span style={{ color: colors.textFaint }}> — {artistLabel(d.artist)}</span>
                  </div>
                  <button onClick={() => void handleUndiscard(d.url)} style={{ ...buttonSecondary, fontSize: 11, padding: '3px 8px' }}>
                    {T.discover.discoverView.deshacer}
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      <div style={{ display: 'flex', gap: 10, marginBottom: releaseError ? 6 : 10, flexWrap: 'wrap', alignItems: 'center' }}>
        <input
          placeholder={T.discover.discoverView.pegaUnLinkDeAlbum}
          value={releaseUrlInput}
          onChange={(e) => setReleaseUrlInput(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && loadRelease()}
          style={{ ...inputStyle, maxWidth: 460 }}
        />
        <button onClick={loadRelease} disabled={releaseLoading || !releaseUrlInput.trim()} style={releaseLoading || !releaseUrlInput.trim() ? buttonDisabled : buttonSecondary}>
          {releaseLoading ? T.discover.discoverView.cargando : T.discover.discoverView.cargarTemas}
        </button>
      </div>
      {releaseError && <div style={{ fontSize: 12, color: colors.danger, marginBottom: 10 }}>{releaseError}</div>}

      <div style={{ display: 'flex', gap: 10, marginBottom: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        {showSearch && (
          <>
            <select value={genre} onChange={(e) => setGenre(e.target.value)} style={{ ...inputStyle, maxWidth: 200, width: 'auto' }}>
              {GENRE_OPTIONS.map((g) => (
                <option key={g.value} value={g.value}>
                  {g.label}
                </option>
              ))}
            </select>
            <input
              placeholder={T.discover.discoverView.palabraClavePEjProgressive}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && runSearch()}
              style={{ ...inputStyle, maxWidth: 340 }}
            />
          </>
        )}
        <button
          onClick={() => {
            setNameYourPriceOnly((v) => !v)
            setPage(1) // toggling this filter changes the visible set - back to page 1 (§2)
          }}
          title={T.discover.discoverView.filtraAlInstanteLosResultados}
          style={{
            ...buttonSecondary,
            height: 36,
            background: nameYourPriceOnly ? colors.accentWash : colors.card,
            border: `1px solid ${nameYourPriceOnly ? colors.accent : colors.cardBorder}`,
            color: nameYourPriceOnly ? colors.text : colors.textDim,
            fontSize: 12,
            fontWeight: 700,
          }}
        >
          {T.discover.discoverView.soloGratisAVoluntad0}
        </button>
        {showSearch && (
          <button onClick={runSearch} disabled={loading} style={loading ? buttonDisabled : buttonPrimary}>
            {T.discover.discoverView.buscar}
          </button>
        )}
        {!showSearch && (
          <button
            onClick={() => void loadRecommendations(true)}
            disabled={recommendationsLoading}
            title={T.discover.discoverView.vuelveAArmarLasRecomendaciones}
            style={recommendationsLoading ? buttonDisabled : buttonSecondary}
          >
            {T.discover.discoverView.actualizarRecomendaciones}
          </button>
        )}
        {allResults && (
          <button
            onClick={refreshCollection}
            disabled={refreshingCollection}
            title={T.discover.discoverView.revisaCualesDeLosResultados}
            style={{ ...(refreshingCollection ? buttonDisabled : buttonSecondary), display: 'flex', alignItems: 'center', gap: 6 }}
          >
            <RefreshCw size={13} />
            {refreshingCollection ? T.discover.discoverView.revisando : T.discover.discoverView.revisarMiColeccionCualesYa}
          </button>
        )}
      </div>
      <details style={{ marginBottom: 16, maxWidth: 720 }}>
        <summary style={{ fontSize: 11, color: colors.textFaint, cursor: 'pointer' }}>{T.discover.discoverView.avanzadoMirarUnLinkPuntual}</summary>
        <div style={{ display: 'flex', gap: 8, marginTop: 8, marginBottom: 6, alignItems: 'center' }}>
          <input
            placeholder={T.discover.discoverView.linkDeBandcampPEj}
            value={bandcampUrlInput}
            onChange={(e) => setBandcampUrlInput(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleInspect()}
            style={{ ...inputStyle, flex: 1 }}
          />
          <button
            onClick={handleInspect}
            disabled={inspecting || !bandcampUrlInput.trim()}
            style={{ ...(inspecting || !bandcampUrlInput.trim() ? buttonDisabled : buttonPrimary), display: 'flex', alignItems: 'center', gap: 6 }}
          >
            <SearchIcon size={13} />
            {inspecting ? T.discover.discoverView.mirando : T.discover.discoverView.mirar}
          </button>
        </div>
        {inspectError && <div style={{ color: colors.danger, fontSize: 12.5, marginBottom: 12 }}>{inspectError}</div>}
        {inspectedResults.length > 0 && (
          <div style={{ marginTop: 12 }}>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(420px, 1fr))', gap: 12 }}>{inspectedResults.map(renderCard)}</div>
          </div>
        )}
      </details>

      {collectionStatus && (
        <div style={{ fontSize: 11, marginBottom: 20, color: collectionStatus === 'connected' ? colors.good : colors.warn }}>
          {collectionStatus === 'not_configured' && T.discover.discoverView.subsonicSinConfigurarLasInstruccio}
          {collectionStatus === 'auth_failed' && T.discover.discoverView.subsonicRechazoElAccesoRevisa}
          {collectionStatus === 'unavailable' && T.discover.discoverView.noSePuedeConectarCon}
          {collectionStatus === 'connected' && T.discover.discoverView.conectadoATuColeccionDe}
        </div>
      )}

      {loading && <SkeletonCards count={6} />}
      {recommendationsPartial && resultMode === 'recommended' && !recommendationsLoading && (
        <div style={{ fontSize: 12, color: colors.warn, background: colors.warnWash, border: `1px solid ${colors.warn}`, borderRadius: 8, padding: '10px 14px', marginBottom: 12 }}>
          {T.discover.discoverView.bandcampNoContestoAlgunosPedidos}
        </div>
      )}
      {recommendationsLoading && <SkeletonCards count={6} />}
      {error && <div style={{ color: colors.danger, fontSize: 13 }}>{error}</div>}

      {diagnostics && !loading && !recommendationsLoading && (
        <div style={{ marginBottom: 16 }}>
          {diagnostics.rateLimited && (
            <div style={{ fontSize: 12.5, fontWeight: 600, color: colors.warn, background: colors.warnWash, border: `1px solid ${colors.warn}`, borderRadius: 8, padding: '10px 14px', marginBottom: 6 }}>
              {T.discover.discoverView.bandcampFrenoElPedidoPor}
            </div>
          )}
          {!diagnostics.rateLimited && diagnostics.networkError && (
            <div style={{ fontSize: 12.5, fontWeight: 600, color: colors.danger, background: colors.dangerWash, border: `1px solid ${colors.danger}`, borderRadius: 8, padding: '10px 14px', marginBottom: 6 }}>
              {T.discover.discoverView.noSePudoConectarCon}
            </div>
          )}
          {!diagnostics.rateLimited && !diagnostics.networkError && diagnostics.schemaError && (
            <div style={{ fontSize: 12.5, fontWeight: 600, color: colors.danger, background: colors.dangerWash, border: `1px solid ${colors.danger}`, borderRadius: 8, padding: '10px 14px', marginBottom: 6 }}>
              {T.discover.discoverView.bandcampDevolvioAlgoInesperadoPara}
            </div>
          )}
          {!diagnostics.rateLimited && !diagnostics.networkError && !diagnostics.schemaError && allResults?.length === 0 && (
            <div style={{ fontSize: 12.5, color: colors.textDim, background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 8, padding: '10px 14px', marginBottom: 6 }}>
              {T.discover.discoverView.estaBusquedaNoEncontroNada}
            </div>
          )}
          <div style={{ fontSize: 10.5, color: colors.textFaint }}>
            {T.discover.discoverView.temasMirados}{diagnostics.searchedCandidates}{T.discover.discoverView.relevantes}{diagnostics.relevantFound}{T.discover.discoverView.gratisOAVoluntad}{diagnostics.freeNypFound}{T.discover.discoverView.frenadoPorBandcamp}{diagnostics.rateLimited ? T.discover.discoverView.si : 'no'}
            {diagnostics.stoppedReason && T.discover.discoverView.cortoPor(diagnostics.stoppedReason)}
          </div>
        </div>
      )}

      {visibleResults && !loading && !recommendationsLoading && (
        <div key={resultMode} className="pha-enter">
          <div style={{ fontSize: 11, fontWeight: 700, color: colors.textFaint, textTransform: 'uppercase', letterSpacing: 0.4, marginBottom: 8 }}>
            {resultMode === 'recommended' ? T.discover.discoverView.paraVos : resultMode === 'release' ? T.discover.discoverView.temas(releaseInfo?.title ?? T.discover.discoverView.lanzamiento, releaseInfo?.artist ?? '', allResults?.length ?? 0) : T.discover.discoverView.resultados}
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(420px, 1fr))', gap: 16 }}>
            {visibleResults.map(renderCard)}
            {visibleResults.length === 0 && <div style={{ color: colors.textFaint, fontSize: 13 }}>{T.discover.discoverView.sinResultados}</div>}
          </div>
          {priceFiltered && priceFiltered.length > 0 && (resultMode === 'search' || totalPages > 1) && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginTop: 16, justifyContent: 'center' }}>
              <button
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={currentPage === 1}
                style={currentPage === 1 ? buttonDisabled : buttonPrimary}
              >
                {T.discover.discoverView.anterior}
              </button>
              <span style={{ fontSize: 12, color: colors.textDim }}>
                {T.discover.discoverView.pagina(currentPage, totalPages, priceFiltered.length, priceFiltered.length === 1 ? 'resultado' : 'resultados')}
              </span>
              <button
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={currentPage === totalPages}
                style={currentPage === totalPages ? buttonDisabled : buttonPrimary}
              >
                {T.discover.discoverView.siguiente}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
