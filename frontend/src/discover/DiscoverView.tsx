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
import { useEffect, useRef, useState } from 'react'
import { Play, Pause, Square, ExternalLink, Download, RefreshCw, Check, Upload, Search as SearchIcon } from 'lucide-react'
import { colors, inputStyle, buttonPrimary, buttonDisabled, pageContentStyle } from '../app/theme'
import SectionHeader from '../app/SectionHeader'
import { BandcampDiscoveryProvider } from './bandcampDiscoveryProvider'
import { BandcampSubsonicCollectionProvider, type CollectionStatus, type OwnedMatch } from './bandcampCollectionProvider'
import type { DiscoveryResult, InspectError, PricingStatus, SearchDiagnostics } from './discoveryProvider'
import type { RekordboxColor } from '../app/types/track'
import { paginate, PAGE_SIZE } from './pagination'
import InlineAudioPlayer from './InlineAudioPlayer'

// Discover Recommendation Memory V1 (docs/DISCOVER_RECOMMENDATION_MEMORY_V1.md)
// - the shape /api/discover/recommendations returns. Deliberately thinner
// than DiscoveryResult: no relevanceStatus/relevanceReasons/score are ever
// sent by the server for this route (sanitized at the source, same
// discipline as the research eval tool's blind mode) - ranking math never
// reaches the browser, so it can't leak into the UI even by accident.
interface RecommendationApiResult {
  id: string
  title: string
  artist: string
  sourceUrl: string
  tags: string[]
  pricing: DiscoveryResult['pricing']
  discoveredBy: string[]
  streamPath?: string
}
function toDiscoveryResult(r: RecommendationApiResult): DiscoveryResult {
  return {
    id: r.id,
    title: r.title,
    artist: r.artist,
    source: 'bandcamp',
    sourceUrl: r.sourceUrl,
    tags: r.tags,
    pricing: r.pricing,
    discoveredBy: r.discoveredBy,
    streamPath: r.streamPath,
    relevanceStatus: 'MATCH', // already passed relevanceEngine server-side; badge is not shown in normal UI
    relevanceReasons: [],
  }
}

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
export const GENRE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: 'all', label: 'All genres' },
  { value: 'electronic', label: 'Electronic' },
  { value: 'alternative', label: 'Alternative' },
  { value: 'ambient', label: 'Ambient' },
  { value: 'blues', label: 'Blues' },
  { value: 'classical', label: 'Classical' },
  { value: 'comedy', label: 'Comedy' },
  { value: 'country', label: 'Country' },
  { value: 'devotional', label: 'Devotional' },
  { value: 'experimental', label: 'Experimental' },
  { value: 'folk', label: 'Folk' },
  { value: 'hip-hop-rap', label: 'Hip-Hop/Rap' },
  { value: 'jazz', label: 'Jazz' },
  { value: 'kids', label: 'Kids' },
  { value: 'metal', label: 'Metal' },
  { value: 'pop', label: 'Pop' },
  { value: 'punk', label: 'Punk' },
  { value: 'r-b-soul', label: 'R&B/Soul' },
  { value: 'reggae', label: 'Reggae' },
  { value: 'rock', label: 'Rock' },
  { value: 'soundtrack', label: 'Soundtrack' },
  { value: 'spoken-word', label: 'Spoken Word' },
  { value: 'world', label: 'World' },
]

const PRICING_LABEL: Record<PricingStatus, string> = {
  FREE_NYP: 'FREE / NYP $0',
  MINIMUM_PRICE: 'NYP, min. price',
  FIXED_PRICE: 'Fixed price',
  UNKNOWN: 'Pricing unknown',
}
const PRICING_COLOR: Record<PricingStatus, string> = {
  FREE_NYP: colors.good,
  MINIMUM_PRICE: colors.warn,
  FIXED_PRICE: colors.textDim,
  UNKNOWN: colors.textFaint,
}

const INSPECT_ERROR_MESSAGE: Record<InspectError, string> = {
  invalid_url: 'Not a valid Bandcamp track/album URL (expected something like https://artist.bandcamp.com/track/... or /album/...).',
  rate_limited: 'BANDCAMP RATE LIMITED THIS REQUEST. Try again in a moment.',
  network_error: 'Network error reaching Bandcamp for this URL. Try again.',
  schema_error: 'Unexpected response from Bandcamp for this URL (schema changed or malformed).',
}

function formatPrice(r: DiscoveryResult): string | null {
  const { pricing } = r
  if (pricing.status === 'UNKNOWN') return null
  const currency = pricing.currency ?? 'USD'
  if (pricing.status === 'FREE_NYP') return 'from $0'
  if (pricing.minimumPrice != null) return `min ${currency} ${pricing.minimumPrice.toFixed(2)}`
  return null
}

interface ClassifyState {
  rating?: number
  color?: RekordboxColor
  comment: string
}


export default function DiscoverView() {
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
  const [resultMode, setResultMode] = useState<'search' | 'recommended'>('recommended')
  const [recommendationsLoading, setRecommendationsLoading] = useState(false)
  const [recommendationsPartial, setRecommendationsPartial] = useState(false)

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
  // loads automatically on mount, and can be explicitly refreshed. Never
  // re-fetched on every render - only on mount and on explicit refresh,
  // per that doc's "do not crawl on every React render" rule.
  async function loadRecommendations() {
    setRecommendationsLoading(true)
    setError(null)
    setDiagnostics(null)
    setResultMode('recommended')
    setPage(1)
    try {
      const res = await fetch('/api/discover/recommendations')
      const body = await res.json()
      if (!res.ok) throw new Error(body.error || `recommendations failed (${res.status})`)
      setAllResults((body.recommendations as RecommendationApiResult[]).map(toDiscoveryResult))
      setRecommendationsPartial((body.diagnostics?.upstreamFailures ?? 0) > 0)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      setAllResults([])
    } finally {
      setRecommendationsLoading(false)
    }
  }

  useEffect(() => {
    loadRecommendations()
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
          next[r.id] = matches[i]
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
        throw new Error('no matched album id - refresh collection again')
      }
      const songs = await collectionProvider.getAlbumSongs(albumId)
      if (songs.length === 0) throw new Error('album has no songs in Subsonic')
      const paths: string[] = []
      for (const song of songs) {
        const outcome = await collectionProvider.downloadTrack(song)
        if (!outcome.ok || !outcome.audioPath) throw new Error(outcome.error || 'download failed')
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
      const res = await fetch('/api/bandcamp-proxy/import', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/octet-stream',
          'X-PHA-Filename': encodeURIComponent(file.name),
          'X-PHA-Title': encodeURIComponent(result.title),
          'X-PHA-Artist': encodeURIComponent(result.artist),
          'X-PHA-Release': encodeURIComponent(result.release ?? ''),
          'X-PHA-Source-Url': encodeURIComponent(result.sourceUrl),
          'X-PHA-Pricing-Status': result.pricing.status,
          'X-PHA-Rating': encodeURIComponent(String(c.rating ?? '')),
          'X-PHA-Color': encodeURIComponent(c.color ?? ''),
          'X-PHA-Comment': encodeURIComponent(c.comment ?? ''),
        },
        body: file,
      })
      const body = await res.json()
      if (!res.ok) throw new Error(body.error || `import failed (${res.status})`)
      const paths: string[] = (body.files ?? []).map((f: { audioPath: string }) => f.audioPath)
      setImportedPaths((prev) => ({ ...prev, [result.id]: paths }))
      setImportState((prev) => ({ ...prev, [result.id]: 'done' }))
    } catch (err) {
      setImportError((prev) => ({ ...prev, [result.id]: err instanceof Error ? err.message : String(err) }))
      setImportState((prev) => ({ ...prev, [result.id]: 'error' }))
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
      <div key={r.id} style={{ background: colors.card, border: `1px solid ${colors.cardBorder}`, borderRadius: 6, padding: 12, display: 'flex', flexDirection: 'column', gap: 10 }}>
        {isPlaying && r.previewEmbedUrl ? (
          <iframe title={`preview-${r.id}`} style={{ border: 0, width: '100%', height: 120, borderRadius: 4 }} src={r.previewEmbedUrl} seamless />
        ) : (
          <div style={{ display: 'flex', gap: 12 }}>
            <button
              onClick={() => (r.streamPath ? streamToggles.current[r.id]?.() : togglePreview(r))}
              disabled={!r.previewEmbedUrl && !r.streamPath}
              title={r.streamPath ? 'Play / pause preview' : r.previewEmbedUrl ? 'Prelisten (official Bandcamp embed)' : 'No preview available'}
              style={{
                width: 64,
                height: 64,
                borderRadius: 4,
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
                bandcamp{r.genreText ? ` · ${r.genreText}` : ''}
                {r.locationText ? ` · ${r.locationText}` : ''}
              </div>
            </div>
          </div>
        )}

        {isPlaying && (
          <button onClick={() => togglePreview(r)} style={{ ...buttonPrimary, background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim, display: 'flex', alignItems: 'center', gap: 6, justifyContent: 'center' }}>
            <Square size={12} /> Stop preview
          </button>
        )}

        {r.streamPath ? (
          <InlineAudioPlayer
            key={r.id}
            src={r.streamPath}
            registerToggle={(fn) => {
              if (fn) streamToggles.current[r.id] = fn
              else delete streamToggles.current[r.id]
            }}
            onPlayingChange={(p) => setStreamPlayingId((prev) => (p ? r.id : prev === r.id ? null : prev))}
          />
        ) : (
          !r.previewEmbedUrl && <div style={{ fontSize: 10.5, color: colors.textFaint }}>No public preview available</div>
        )}

        {r.tags.length > 0 && (
          <div style={{ fontSize: 10.5, color: colors.textDim }}>tags: {r.tags.join(', ')}</div>
        )}

        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{ fontSize: 10.5, fontWeight: 700, color: PRICING_COLOR[r.pricing.status], border: `1px solid ${PRICING_COLOR[r.pricing.status]}`, borderRadius: 3, padding: '2px 6px' }}>
            {PRICING_LABEL[r.pricing.status]}
          </span>
          {priceLabel && <span style={{ fontSize: 11, color: colors.textFaint }}>{priceLabel}</span>}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 10, borderTop: `1px solid ${colors.cardBorder}`, paddingTop: 10 }}>
          <div style={{ display: 'flex', gap: 1 }}>
            {[1, 2, 3, 4, 5].map((n) => (
              <button
                key={n}
                onClick={() => setClassifyField(r.id, { rating: n })}
                style={{ background: 'transparent', border: 'none', cursor: 'pointer', padding: 0, fontSize: 13, color: (c.rating ?? 0) >= n ? '#ff8c1a' : colors.inputBorder }}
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
          placeholder="Comment (optional)"
          value={c.comment}
          onChange={(e) => setClassifyField(r.id, { comment: e.target.value })}
          style={{ ...inputStyle, fontSize: 11.5, padding: '6px 9px' }}
        />

        {ownedInfo[r.id] && (
          <div style={{ fontSize: 10, color: ownedInfo[r.id].status === 'YES' ? colors.good : ownedInfo[r.id].status === 'NO' ? colors.textFaint : colors.warn }}>
            {ownedInfo[r.id].status === 'YES' && '✓ ACQUIRED (in your collection)'}
            {ownedInfo[r.id].status === 'NO' && 'NOT ACQUIRED'}
            {ownedInfo[r.id].status === 'UNKNOWN' && 'OWNERSHIP UNKNOWN'}
          </div>
        )}
        {(() => {
          const owned = ownedInfo[r.id]
          const dlState = downloadState[r.id] ?? 'idle'

          if (owned?.status === 'YES') {
            if (dlState === 'done') {
              return (
                <div>
                  <div style={{ ...buttonPrimary, background: colors.good, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6, cursor: 'default' }}>
                    <Check size={13} /> Downloaded ({downloadedPaths[r.id]?.length ?? 0} file{(downloadedPaths[r.id]?.length ?? 0) === 1 ? '' : 's'})
                  </div>
                  <div style={{ fontSize: 10, color: colors.textFaint, marginTop: 4 }}>workflowStatus: ready_for_prepare</div>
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
                  {dlState === 'downloading' ? 'Downloading…' : 'Download Official'}
                </button>
                {dlState === 'error' && <div style={{ fontSize: 10.5, color: colors.danger, marginTop: 4 }}>{downloadError[r.id]}</div>}
              </div>
            )
          }

          // FREE_NYP $0: never lands in Bandcamp Collection (confirmed
          // - typing "0" is not a checkout Subsonic can see), so
          // there's no automatic download path here. Not an error -
          // this is the expected, documented dual-flow branch: open
          // Bandcamp to download by hand, then hand PHA that file.
          if (r.pricing.status === 'FREE_NYP') {
            const impState = importState[r.id] ?? 'idle'
            if (impState === 'done') {
              return (
                <div>
                  <div style={{ ...buttonPrimary, background: colors.good, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6, cursor: 'default' }}>
                    <Check size={13} /> Imported ({importedPaths[r.id]?.length ?? 0} file{(importedPaths[r.id]?.length ?? 0) === 1 ? '' : 's'})
                  </div>
                  <div style={{ fontSize: 10, color: colors.textFaint, marginTop: 4 }}>acquisition: MANUAL_BANDCAMP_DOWNLOAD · workflowStatus: READY_FOR_PREPARE</div>
                  {importedPaths[r.id]?.map((p) => (
                    <div key={p} style={{ fontSize: 9.5, color: colors.textFaint, marginTop: 2, wordBreak: 'break-all' }}>{p}</div>
                  ))}
                </div>
              )
            }
            return (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                <button
                  onClick={() => handleOpenInBandcamp(r)}
                  style={{ ...buttonPrimary, background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6 }}
                >
                  <ExternalLink size={13} />
                  {openedIds.has(r.id) ? 'Opened in Bandcamp ↗ (open again)' : 'Download manually on Bandcamp (set $0)'}
                </button>
                <label
                  style={{
                    ...(impState === 'importing' ? buttonDisabled : buttonPrimary),
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: 6,
                    cursor: impState === 'importing' ? 'default' : 'pointer',
                  }}
                >
                  <Upload size={13} />
                  {impState === 'importing' ? 'Importing…' : 'Import Downloaded File'}
                  <input
                    type="file"
                    accept=".mp3,.wav,.flac,.aac,.m4a,.ogg,.oga,.aiff,.aif,.alac,.wma,.zip,audio/*,application/zip"
                    disabled={impState === 'importing'}
                    style={{ display: 'none' }}
                    onChange={(e) => {
                      const file = e.target.files?.[0]
                      e.target.value = ''
                      if (file) handleImportFile(r, file)
                    }}
                  />
                </label>
                {impState === 'error' && <div style={{ fontSize: 10.5, color: colors.danger }}>{importError[r.id]}</div>}
              </div>
            )
          }

          return (
            <button onClick={() => handleOpenInBandcamp(r)} style={{ ...buttonPrimary, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6 }}>
              <ExternalLink size={13} />
              {openedIds.has(r.id) ? 'Opened in Bandcamp ↗ (open again)' : 'Open in Bandcamp'}
            </button>
          )
        })()}
      </div>
    )
  }

  return (
    <div style={pageContentStyle}>
      <SectionHeader
        title="Discover"
        subtitle="Bandcamp discovery → prelisten → classify → open in Bandcamp to acquire manually · nothing is checked out or downloaded automatically"
      />

      <div style={{ display: 'flex', gap: 8, marginBottom: 8, flexWrap: 'wrap', alignItems: 'center' }}>
        <select value={genre} onChange={(e) => setGenre(e.target.value)} style={{ ...inputStyle, maxWidth: 260, width: 'auto' }}>
          {GENRE_OPTIONS.map((g) => (
            <option key={g.value} value={g.value}>
              {g.label}
            </option>
          ))}
        </select>
        <input
          placeholder="Keyword filter (e.g. progressive, deep, organic)"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && runSearch()}
          style={{ ...inputStyle, maxWidth: 280 }}
        />
        <button
          onClick={() => {
            setNameYourPriceOnly((v) => !v)
            setPage(1) // toggling this filter changes the visible set - back to page 1 (§2)
          }}
          title="Instant filter on the results already shown below - does not re-search Bandcamp."
          style={{
            background: nameYourPriceOnly ? 'rgba(59,127,217,0.14)' : 'transparent',
            border: `1px solid ${nameYourPriceOnly ? colors.accent : colors.inputBorder}`,
            color: nameYourPriceOnly ? colors.text : colors.textDim,
            fontSize: 11.5,
            fontWeight: 600,
            padding: '9px 13px',
            borderRadius: 4,
            cursor: 'pointer',
          }}
        >
          Only free / NYP $0
        </button>
        <button onClick={runSearch} disabled={loading} style={loading ? buttonDisabled : buttonPrimary}>
          Search
        </button>
        <button
          onClick={loadRecommendations}
          disabled={recommendationsLoading}
          title="Rebuilds your Recommended-for-you feed from your downloaded tracks (and a small starter profile while you have few)."
          style={{ ...(recommendationsLoading ? buttonDisabled : buttonPrimary), background: 'transparent', border: `1px solid ${colors.inputBorder}`, color: colors.textDim }}
        >
          {resultMode === 'recommended' ? 'Refresh recommendations' : 'Recommended for you'}
        </button>
        {allResults && (
          <button
            onClick={refreshCollection}
            disabled={refreshingCollection}
            title="Checks which of the results currently shown below you already own in your Bandcamp collection (via Subsonic) - does not discover anything new."
            style={{ ...(refreshingCollection ? buttonDisabled : buttonPrimary), display: 'flex', alignItems: 'center', gap: 6, background: refreshingCollection ? undefined : colors.good }}
          >
            <RefreshCw size={13} />
            {refreshingCollection ? 'Refreshing…' : 'Refresh Collection (what do I already own?)'}
          </button>
        )}
      </div>
      <details style={{ marginBottom: 16, maxWidth: 720 }}>
        <summary style={{ fontSize: 11, color: colors.textFaint, cursor: 'pointer' }}>Advanced: inspect a specific Bandcamp URL</summary>
        <div style={{ display: 'flex', gap: 8, marginTop: 8, marginBottom: 6, alignItems: 'center' }}>
          <input
            placeholder="Bandcamp URL (e.g. https://artist.bandcamp.com/track/...)"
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
            {inspecting ? 'Inspecting…' : 'Inspect'}
          </button>
        </div>
        {inspectError && <div style={{ color: colors.danger, fontSize: 12.5, marginBottom: 12 }}>{inspectError}</div>}
        {inspectedResults.length > 0 && (
          <div style={{ marginTop: 12 }}>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))', gap: 12 }}>{inspectedResults.map(renderCard)}</div>
          </div>
        )}
      </details>

      {collectionStatus && (
        <div style={{ fontSize: 11, marginBottom: 20, color: collectionStatus === 'connected' ? colors.good : colors.warn }}>
          {collectionStatus === 'not_configured' && 'Subsonic not configured — see Settings for setup instructions.'}
          {collectionStatus === 'auth_failed' && 'Subsonic authentication failed — check the credentials in frontend/.env.local.'}
          {collectionStatus === 'unavailable' && 'Bandcamp Subsonic is unreachable right now.'}
          {collectionStatus === 'connected' && 'Connected to your Bandcamp collection via Subsonic.'}
        </div>
      )}

      {loading && <div style={{ color: colors.textDim, fontSize: 13 }}>Searching Bandcamp...</div>}
      {recommendationsPartial && resultMode === 'recommended' && !recommendationsLoading && (
        <div style={{ fontSize: 11.5, color: colors.warn, marginBottom: 8 }}>
          Bandcamp did not answer some requests (likely rate limiting), so this list may be partial - try Refresh recommendations in a minute.
        </div>
      )}
      {recommendationsLoading && <div style={{ color: colors.textDim, fontSize: 13 }}>Finding recommendations from your taste...</div>}
      {error && <div style={{ color: colors.danger, fontSize: 13 }}>{error}</div>}

      {diagnostics && !loading && !recommendationsLoading && (
        <div style={{ marginBottom: 16 }}>
          {diagnostics.rateLimited && (
            <div style={{ fontSize: 12.5, fontWeight: 600, color: colors.warn, border: `1px solid ${colors.warn}`, borderRadius: 4, padding: '8px 12px', marginBottom: 6 }}>
              BANDCAMP RATE LIMITED THIS REQUEST. Try again in a moment.
            </div>
          )}
          {!diagnostics.rateLimited && diagnostics.networkError && (
            <div style={{ fontSize: 12.5, fontWeight: 600, color: colors.danger, border: `1px solid ${colors.danger}`, borderRadius: 4, padding: '8px 12px', marginBottom: 6 }}>
              NETWORK ERROR reaching Bandcamp for some candidates. Results below may be incomplete - try again.
            </div>
          )}
          {!diagnostics.rateLimited && !diagnostics.networkError && diagnostics.schemaError && (
            <div style={{ fontSize: 12.5, fontWeight: 600, color: colors.danger, border: `1px solid ${colors.danger}`, borderRadius: 4, padding: '8px 12px', marginBottom: 6 }}>
              UNEXPECTED RESPONSE from Bandcamp for some candidates (schema changed or malformed). Results below may be incomplete.
            </div>
          )}
          {!diagnostics.rateLimited && !diagnostics.networkError && !diagnostics.schemaError && allResults?.length === 0 && (
            <div style={{ fontSize: 12.5, color: colors.textFaint, border: `1px solid ${colors.cardBorder}`, borderRadius: 4, padding: '8px 12px', marginBottom: 6 }}>
              No matching results this search - not an error, just nothing relevant (and priced as requested) right now.
            </div>
          )}
          <div style={{ fontSize: 10.5, color: colors.textFaint }}>
            searched candidates: {diagnostics.searchedCandidates} · relevant found: {diagnostics.relevantFound} · FREE_NYP found: {diagnostics.freeNypFound} · rate limited: {diagnostics.rateLimited ? 'YES' : 'NO'}
            {diagnostics.stoppedReason && ` · stopped: ${diagnostics.stoppedReason}`}
          </div>
        </div>
      )}

      {visibleResults && !loading && !recommendationsLoading && (
        <div>
          <div style={{ fontSize: 11, fontWeight: 700, color: colors.textFaint, textTransform: 'uppercase', letterSpacing: 0.4, marginBottom: 8 }}>
            {resultMode === 'recommended' ? 'Recommended for you' : 'Search results'}
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))', gap: 12 }}>
            {visibleResults.map(renderCard)}
            {visibleResults.length === 0 && <div style={{ color: colors.textFaint, fontSize: 13 }}>No results.</div>}
          </div>
          {priceFiltered && priceFiltered.length > 0 && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginTop: 16, justifyContent: 'center' }}>
              <button
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={currentPage === 1}
                style={currentPage === 1 ? buttonDisabled : buttonPrimary}
              >
                Previous
              </button>
              <span style={{ fontSize: 12, color: colors.textDim }}>
                Page {currentPage} / {totalPages} ({priceFiltered.length} result{priceFiltered.length === 1 ? '' : 's'})
              </span>
              <button
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={currentPage === totalPages}
                style={currentPage === totalPages ? buttonDisabled : buttonPrimary}
              >
                Next
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
