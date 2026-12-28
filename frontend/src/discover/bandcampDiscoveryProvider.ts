// Real DiscoveryProvider implementation for Bandcamp - the only file in
// the app that knows Bandcamp's response shapes. DiscoverView.tsx never
// imports this directly; it only knows DiscoveryProvider (discoveryProvider.ts).
//
// Everything here talks to the LOCAL dev proxy (/api/bandcamp-proxy/*,
// devserver/bandcampProxyPlugin.ts), never to bandcamp.com directly -
// browser CORS blocks that (confirmed - see the proxy plugin's own
// docstring and docs/BANDCAMP_INTEGRATION_RESEARCH_V1.md §9/§11).
//
// RELEVANCE V1 (confirmed, UNCHANGED this turn): candidates are gathered
// from trusted artist/label seeds + broad electronic:new/electronic:top,
// deduplicated by canonical Bandcamp URL, then classified by the pure rule
// engine in relevanceEngine.ts (no ML, no numeric weights). Pricing is
// resolved from the SAME page fetch already needed for tags - never a
// second request per candidate. The FREE/NYP filter is applied strictly
// AFTER relevance filtering (free does not make something relevant) - this
// order is identical in both search() and findFreeMatches() below.
//
// RATE LIMIT / ERROR HANDLING (added this turn): confirmed live that a
// Bandcamp 429 during a real search produced the exact same `[]` a true
// no-match search would - indistinguishable to the user. Every upstream
// fetch now returns a discriminated FetchOutcome (ok / rate_limited /
// network_error / schema_error) instead of silently collapsing failures to
// an empty array, and those are aggregated into SearchDiagnostics so
// DiscoverView can show the right message instead of a bare "No results".
// The proxy (bandcampProxyPlugin.ts) already does one bounded retry + a
// short TTL cache per upstream URL - this file does not retry on its own,
// to avoid doubling up the request budget.
import type { DiscoveryProvider, DiscoveryResult, DiscoverySearchFilters, InspectOutcome, ReleaseOutcome, PricingInfo, RelevanceStatus, SearchDiagnostics, SearchOutcome, SearchWatch, StyleSearchDiagnostics, StyleSearchOutcome } from './discoveryProvider'
import { computeRelevance, DEFAULT_TRUSTED_SEEDS } from './relevanceEngine'
import { buildSeedProfile, rankStylePool, type StyleCandidateInput } from './styleSearch'
import { ApiError, apiFetchJson } from '../api/client'
import { T } from '../texts'

// Confirmed, human-approved seed URLs (docs/BANDCAMP_INTEGRATION_RESEARCH_V1.md
// + this session's Discovery Relevance research) - not an invented list.
const ARTIST_SEEDS: Array<{ name: string; bandUrl: string }> = [{ name: T.discover.bandcampDiscoveryProvider.simonVuarambon, bandUrl: 'https://simonvuarambon.bandcamp.com/' }]
const LABEL_SEEDS: Array<{ name: string; bandUrl: string }> = [
  { name: T.discover.bandcampDiscoveryProvider.bedrock, bandUrl: 'https://bedrockrecords.bandcamp.com/' },
  { name: T.discover.bandcampDiscoveryProvider.moments, bandUrl: 'https://moments4.bandcamp.com/' },
]
const MAX_RELEASES_PER_SEED = 5 // conservative, not exhaustive crawling - normal (fast) search
const MAX_BROAD_RESULTS_PER_PAGE = 12
// SEARCH_BROAD_PAGES/MAX_TOTAL_CANDIDATES (raised this turn, see
// docs/DISCOVER_FUNCTIONAL_AUDIT_V1.md §6): a real diagnostic run measured
// page=0 alone returning 37 raw candidates with ZERO FREE_NYP among the 14
// relevant results, while 3 pages returned 85 candidates / 18 relevant / 1
// FREE_NYP - i.e. a single page was simply too small a pool for the
// FREE/NYP filter (and, less severely, keyword) to ever find anything
// against. 3 pages is an explicit, bounded choice (not "as many as
// possible") - same order of magnitude as findFreeMatches()'s own
// DEEP_MAX_PAGES=4/DEEP_MAX_METADATA_FETCHES=80 budget below, not a new
// unbounded crawl.
const SEARCH_BROAD_PAGES = 3
const MAX_TOTAL_CANDIDATES = 90 // hard cap on tag/pricing lookups per normal search()

// STYLE SEARCH budget (docs/DISCOVER_V2_SEARCH_ARCHITECTURE.md §11/§12).
// Values are conservative, not arbitrary: a real prototype run against
// Simon Vuarambon (seed profile: 3 own releases + 2 label seeds + 3 pages
// of electronic:new/top) produced a raw pool of 313 candidates. Fully
// concurrent enrichment (same Promise.all pattern search() already uses)
// of all of them would mean 300+ simultaneous tralbum fetches through the
// local proxy - STYLE_ENRICH_BUDGET caps this explicitly, prioritizing
// seed/label-ecosystem candidates first (never truncated) and filling the
// remainder of the budget from broad discovery.
const STYLE_RELEASES_PER_LABEL_SEED = 15
const STYLE_BROAD_PAGES = 3 // discover pages 0..2, both `new` and `top`
const STYLE_ENRICH_BUDGET = 120 // hard cap on tralbum fetches for one styleSearch() run

interface BandcampUrlHints {
  subdomain?: string | null
  custom_domain?: string | null
  slug?: string | null
  item_type?: string | null
}

interface BandcampDiscoverItem {
  id: number
  type?: string
  primary_text?: string
  secondary_text?: string
  genre_text?: string
  location_text?: string
  art_id?: number
  url_hints?: BandcampUrlHints
  featured_track?: { id?: number }
}

interface Candidate {
  sourceUrl: string
  discoveredBy: Set<string>
  // Present when the candidate came from broad discovery (already has
  // title/artist/artwork/genre without a second fetch).
  seed?: BandcampDiscoverItem
}

// Same rule the proxy's tralbum route already enforces server-side
// (`pageUrl.includes('.bandcamp.com')`) - reused here client-side so an
// obviously-invalid URL can be rejected before even hitting the proxy,
// plus a path check since "ADD / INSPECT BANDCAMP URL" is specifically for
// a single track/album page, not an arbitrary band homepage.
function isValidBandcampReleaseUrl(url: string): boolean {
  let u: URL
  try {
    u = new URL(url)
  } catch {
    return false
  }
  if (!u.hostname.includes('.bandcamp.com')) return false
  return /^\/(track|album)\//.test(u.pathname)
}

function buildReleaseUrl(item: BandcampDiscoverItem): string | null {
  const hints = item.url_hints
  if (!hints) return null
  const host = hints.custom_domain || (hints.subdomain ? `${hints.subdomain}.bandcamp.com` : null)
  if (!host || !hints.slug) return null
  const kind = hints.item_type === 't' ? 'track' : 'album'
  return T.discover.bandcampDiscoveryProvider.https(host, kind, hints.slug)
}

function buildArtworkUrl(artId?: number | null): string | undefined {
  if (!artId) return undefined
  return T.discover.bandcampDiscoveryProvider.httpsF4BcbitsComImg(artId)
}

function buildPreviewEmbedUrl(trackId?: number | null, albumId?: number | null): string | undefined {
  const base = 'https://bandcamp.com/EmbeddedPlayer'
  if (trackId) return `${base}/track=${trackId}/size=large/bgcol=181a1f/linkcol=63b2ff/tracklist=false/artwork=small/transparent=true/`
  if (albumId) return `${base}/album=${albumId}/size=large/bgcol=181a1f/linkcol=63b2ff/tracklist=false/artwork=small/transparent=true/`
  return undefined
}

interface TralbumCurrent {
  title?: string
  minimum_price?: number
  set_price?: number
  is_set_price?: boolean | null
  download_pref?: number
  currency?: string
  id?: number
  type?: string
}

interface TralbumBlob {
  current?: TralbumCurrent
  FREE?: number
  artist?: string
  art_id?: number
  id?: number
  item_type?: string
  trackinfo?: Array<{ id?: number; track_num?: number | null; title?: string; artist?: string | null; file?: Record<string, string> | null }>
}

// UNCHANGED - identical pricing logic to before this turn. Exported for
// direct unit testing (docs/DISCOVER_FUNCTIONAL_AUDIT_V1.md §4/§9).
export function resolvePricing(tralbum: TralbumBlob | null): PricingInfo {
  const current = tralbum?.current
  if (!current || typeof current.minimum_price !== 'number') return { status: 'UNKNOWN' }
  const { minimum_price: minimumPrice, set_price: setPrice, is_set_price: isSetPrice, download_pref: downloadPref, currency } = current
  if (minimumPrice === 0 || (tralbum?.FREE != null && downloadPref === tralbum.FREE)) {
    return { status: 'FREE_NYP', minimumPrice: 0, setPrice, currency }
  }
  if (isSetPrice) return { status: 'FIXED_PRICE', minimumPrice, setPrice, currency }
  return { status: 'MINIMUM_PRICE', minimumPrice, setPrice, currency }
}

// ---- Error-classifying fetch layer (new this turn) ----

type FetchFailure = { ok: false; kind: 'rate_limited' | 'network_error' | 'schema_error' | 'http_error'; retryAfter?: number }
type FetchOutcome<T> = { ok: true; data: T } | FetchFailure

async function fetchJson<T>(url: string, validate: (payload: unknown) => T | null, signal?: AbortSignal): Promise<FetchOutcome<T>> {
  let res: { status: number; ok: boolean; json: unknown; retryAfter?: number }
  try {
    res = await apiFetchJson(url, signal ? { signal } : {})
  } catch (err) {
    return { ok: false, kind: err instanceof ApiError && err.kind === 'json' ? 'schema_error' : 'network_error' }
  }
  if (res.status === 429) return { ok: false, kind: 'rate_limited', ...(res.retryAfter ? { retryAfter: res.retryAfter } : {}) }
  if (!res.ok) return { ok: false, kind: 'http_error' }
  const data = validate(res.json)
  if (data === null) return { ok: false, kind: 'schema_error' }
  return { ok: true, data }
}

function fetchBroadDiscovery(genre: string, sort: 'new' | 'top', page: number, signal?: AbortSignal): Promise<FetchOutcome<BandcampDiscoverItem[]>> {
  const params = new URLSearchParams({ s: sort, g: genre || 'all', p: String(page), f: 'all', w: '0' })
  return fetchJson(`/api/bandcamp-proxy/discover?${params.toString()}`, (payload) => {
    const items = (payload as { items?: unknown } | null)?.items
    return Array.isArray(items) ? (items.slice(0, MAX_BROAD_RESULTS_PER_PAGE) as BandcampDiscoverItem[]) : null
  }, signal)
}

function fetchDiscography(bandUrl: string, signal?: AbortSignal): Promise<FetchOutcome<string[]>> {
  return fetchJson(`/api/bandcamp-proxy/discography?bandUrl=${encodeURIComponent(bandUrl)}`, (payload) => {
    const urls = (payload as { releaseUrls?: unknown } | null)?.releaseUrls
    return Array.isArray(urls) ? (urls as string[]) : null
  }, signal)
}

function fetchTralbumAndTags(releaseUrl: string, signal?: AbortSignal): Promise<FetchOutcome<{ tralbum: TralbumBlob | null; tags: string[] }>> {
  return fetchJson(`/api/bandcamp-proxy/tralbum?url=${encodeURIComponent(releaseUrl)}`, (payload) => {
    if (typeof payload !== 'object' || payload === null) return null
    const p = payload as { tralbum?: TralbumBlob | null; tags?: unknown }
    return { tralbum: p.tralbum ?? null, tags: Array.isArray(p.tags) ? (p.tags as string[]) : [] }
  }, signal)
}

interface ErrorFlags {
  rateLimited: boolean
  networkError: boolean
  schemaError: boolean
  retryAfter?: number
}

function noteOutcome(flags: ErrorFlags, outcome: FetchFailure) {
  if (outcome.retryAfter) flags.retryAfter = Math.max(flags.retryAfter ?? 0, outcome.retryAfter)
  if (outcome.kind === 'rate_limited') flags.rateLimited = true
  else if (outcome.kind === 'network_error') flags.networkError = true
  else if (outcome.kind === 'schema_error') flags.schemaError = true
  // 'http_error' (e.g. a one-off 502 from the proxy's own fetch failing) is
  // deliberately not surfaced as a distinct user-facing category - it's rare
  // enough to fold into "network_error" wording without adding a 5th state.
}

type Tick = <T>(value: T) => T
const noTick: Tick = (value) => value

async function fetchSeedCandidates(releasesPerSeed: number, signal?: AbortSignal, tick: Tick = noTick): Promise<{ candidates: Candidate[] } & ErrorFlags> {
  const flags: ErrorFlags = { rateLimited: false, networkError: false, schemaError: false }
  const results = await Promise.all([...ARTIST_SEEDS, ...LABEL_SEEDS].map((s) => fetchDiscography(s.bandUrl, signal).then(tick)))
  const candidates: Candidate[] = []
  results.forEach((r, i) => {
    if (!r.ok) {
      noteOutcome(flags, r)
      return
    }
    const label = i < ARTIST_SEEDS.length ? T.discover.bandcampDiscoveryProvider.artist2(ARTIST_SEEDS[i]?.name) : T.discover.bandcampDiscoveryProvider.label(LABEL_SEEDS[i - ARTIST_SEEDS.length]?.name)
    r.data.slice(0, releasesPerSeed).forEach((url) => candidates.push({ sourceUrl: url, discoveredBy: new Set([label]) }))
  })
  return { candidates, ...flags }
}

async function fetchBroadPageCandidates(genre: string, page: number, signal?: AbortSignal, tick: Tick = noTick): Promise<{ candidates: Candidate[] } & ErrorFlags> {
  const flags: ErrorFlags = { rateLimited: false, networkError: false, schemaError: false }
  const [newR, topR] = await Promise.all([fetchBroadDiscovery(genre, 'new', page, signal).then(tick), fetchBroadDiscovery(genre, 'top', page, signal).then(tick)])
  const candidates: Candidate[] = []
  for (const [r, sort] of [
    [newR, 'new'],
    [topR, 'top'],
  ] as const) {
    if (!r.ok) {
      noteOutcome(flags, r)
      continue
    }
    for (const item of r.data) {
      const url = buildReleaseUrl(item)
      if (url) candidates.push({ sourceUrl: url, discoveredBy: new Set([`${genre}:${sort}:p${page}`]), seed: item })
    }
  }
  return { candidates, ...flags }
}

function mergeDedup(target: Map<string, Candidate>, incoming: Candidate[]) {
  for (const c of incoming) {
    const existing = target.get(c.sourceUrl)
    if (existing) c.discoveredBy.forEach((l) => existing.discoveredBy.add(l))
    else target.set(c.sourceUrl, c)
  }
}

// UNCHANGED build logic (title/artist/artwork/preview/relevance/pricing) -
// only extracted out of the old inline .map() so both search() and
// findFreeMatches() share exactly one implementation.
function buildResult(candidate: Candidate, tralbum: TralbumBlob | null, tags: string[]): DiscoveryResult {
  const seed = candidate.seed
  const title = seed?.primary_text || tralbum?.current?.title || T.discover.bandcampDiscoveryProvider.sinTitulo
  const artist = seed?.secondary_text || tralbum?.artist || T.discover.bandcampDiscoveryProvider.artistaDesconocido
  const artworkUrl = buildArtworkUrl(seed?.art_id ?? tralbum?.art_id)
  const genreText = seed?.genre_text
  const trackId = seed?.type === 't' ? seed.id : (seed?.featured_track?.id ?? (tralbum?.item_type === 'track' ? tralbum?.id : tralbum?.trackinfo?.[0]?.id))
  const albumId = seed?.type === 'a' ? seed.id : tralbum?.item_type === 'album' ? tralbum?.id : undefined
  const discoveredBy = Array.from(candidate.discoveredBy)
  const relevance = computeRelevance({ artist, tags, discoveredBy }, DEFAULT_TRUSTED_SEEDS)

  return {
    id: candidate.sourceUrl,
    title,
    artist,
    source: 'bandcamp',
    sourceUrl: candidate.sourceUrl,
    artworkUrl,
    genreText,
    locationText: seed?.location_text,
    tags,
    pricing: resolvePricing(tralbum),
    previewEmbedUrl: buildPreviewEmbedUrl(trackId, albumId),
    discoveredBy,
    relevanceStatus: relevance.status,
    relevanceReasons: relevance.reasons,
  } satisfies DiscoveryResult
}

/** An album / EP / single page as one card per track (Discover "load from
 * link"). Everything comes from the ONE tralbum blob already fetched for the
 * release page - no request per track:
 *  - title/artist: the track's own (artist falls back to the release artist);
 *  - tags, pricing, artwork, relevance: the release's (Bandcamp prices the
 *    release; individual tracks are not priced separately in this data);
 *  - sourceUrl: the release URL, so "Open in Bandcamp" / download / import
 *    keep working exactly as for any other card;
 *  - preview: the track's own public stream through the existing stream
 *    proxy (`&track=<track_num>`), only when that track really has one -
 *    otherwise no preview (never another track's audio). */
export function buildReleaseTracks(releaseUrl: string, tralbum: TralbumBlob | null, tags: string[]): DiscoveryResult[] {
  const trackinfo = tralbum?.trackinfo
  if (!Array.isArray(trackinfo) || trackinfo.length === 0) return []
  const base = buildResult({ sourceUrl: releaseUrl, discoveredBy: new Set(['manual:release']) }, tralbum, tags)
  const releaseTitle = tralbum?.current?.title
  return trackinfo.map((t, i) => {
    const trackNum = typeof t.track_num === 'number' ? t.track_num : i + 1
    const hasStream = typeof t.file?.['mp3-128'] === 'string'
    return {
      ...base,
      id: `${releaseUrl}#track-${trackNum}`,
      title: t.title || T.discover.bandcampDiscoveryProvider.sinTitulo,
      artist: t.artist || base.artist,
      release: releaseTitle,
      // The release-level embed would play the whole album from track 1:
      // never offered per track. A track without a public stream has no preview.
      previewEmbedUrl: undefined,
      streamPath: hasStream ? `/api/discover/stream-audio?url=${encodeURIComponent(releaseUrl)}&track=${trackNum}` : undefined,
      waveformPath: hasStream ? `/api/discover/preview-waveform?url=${encodeURIComponent(releaseUrl)}&track=${trackNum}` : undefined,
    }
  })
}

/** `onBuilt` gets, after each answer, everything built so far in the candidates' own order. */
async function resolveAndBuild(candidateList: Candidate[], signal?: AbortSignal, onBuilt?: (built: DiscoveryResult[], done: number) => void): Promise<{ built: DiscoveryResult[] } & ErrorFlags> {
  const flags: ErrorFlags = { rateLimited: false, networkError: false, schemaError: false }
  const slots = new Array<DiscoveryResult | undefined>(candidateList.length)
  const sofar = (): DiscoveryResult[] => slots.filter((r): r is DiscoveryResult => r !== undefined)
  let done = 0
  await Promise.all(
    candidateList.map(async (c, i) => {
      const outcome = await fetchTralbumAndTags(c.sourceUrl, signal)
      if (signal?.aborted) return // stopped: what had not answered yet is not a result
      if (!outcome.ok) noteOutcome(flags, outcome)
      slots[i] = buildResult(c, outcome.ok ? outcome.data.tralbum : null, outcome.ok ? outcome.data.tags : [])
      onBuilt?.(sofar(), ++done)
    }),
  )
  return { built: sofar(), ...flags }
}

function relevanceFilter(results: DiscoveryResult[], includeReview: boolean | undefined): DiscoveryResult[] {
  const allowed: RelevanceStatus[] = includeReview ? ['HIGH_MATCH', 'MATCH', 'REVIEW'] : ['HIGH_MATCH', 'MATCH']
  return results.filter((r) => allowed.includes(r.relevanceStatus))
}

// Fixed this turn (docs/DISCOVER_FUNCTIONAL_AUDIT_V1.md §3/§9): keyword now
// matches title, artist, AND tags - matching only title/artist meant an
// obviously-relevant keyword like "house" returned 0 results even when
// several already-relevant tracks had it as a real tag. Plain
// case-insensitive substring match (already was case-insensitive via
// .toLowerCase() before this fix; no fuzzy matching added). An empty/
// whitespace-only query never filters (returns true for everything) -
// callers should still trim+check emptiness themselves before deciding
// whether to call this, matching the existing `q ? filter : all` pattern.
function matchesKeyword(r: { title: string; artist: string; tags: string[] }, normalizedQuery: string): boolean {
  if (!normalizedQuery) return true
  return `${r.title} ${r.artist} ${r.tags.join(' ')}`.toLowerCase().includes(normalizedQuery)
}

export class BandcampDiscoveryProvider implements DiscoveryProvider {
  async search(query: string, filters: DiscoverySearchFilters, watch: SearchWatch = {}): Promise<SearchOutcome> {
    const genre = filters.tag || 'all'
    const { signal, onProgress, onFound } = watch

    const lists = SEARCH_BROAD_PAGES * 2 + ARTIST_SEEDS.length + LABEL_SEEDS.length
    let listed = 0
    const report = (phase: 'pages' | 'releases', done: number, total: number): void => { if (!signal?.aborted) onProgress?.({ phase, done, total }) }
    const tick: Tick = (value) => { report('pages', ++listed, lists); return value }
    report('pages', 0, lists)

    // 1. Gather candidates from seeds + SEARCH_BROAD_PAGES pages of broad
    // discovery (raised from 1 page this turn - see SEARCH_BROAD_PAGES's
    // own comment for the real measurement behind this).
    const pageResults = await Promise.all(
      Array.from({ length: SEARCH_BROAD_PAGES }, (_, page) => fetchBroadPageCandidates(genre, page, signal, tick)),
    )
    const seedR = await fetchSeedCandidates(MAX_RELEASES_PER_SEED, signal, tick)
    const dedup = new Map<string, Candidate>()
    mergeDedup(dedup, seedR.candidates)
    for (const pageR of pageResults) mergeDedup(dedup, pageR.candidates)
    const candidateList = Array.from(dedup.values()).slice(0, MAX_TOTAL_CANDIDATES)

    // 2. Resolve tags + pricing for every candidate from ONE fetch each.
    const q = query.trim().toLowerCase()
    const matching = (all: DiscoveryResult[]): DiscoveryResult[] => relevanceFilter(all, filters.includeReview).filter((r) => matchesKeyword(r, q))
    report('releases', 0, candidateList.length)
    const { built, ...metaFlags } = await resolveAndBuild(candidateList, signal, (sofar, done) => {
      report('releases', done, candidateList.length)
      onFound?.(matching(sofar))
    })

    // 3. Relevance filter FIRST (§10 step 4, unchanged), then free-text
    // query. Free/NYP is NOT applied here (Discover V2, §9) - it is a
    // plain client-side filter DiscoverView applies to whichever pool is
    // currently displayed, so toggling it never needs a re-fetch.
    const relevant = relevanceFilter(built, filters.includeReview)
    const results = relevant.filter((r) => matchesKeyword(r, q))

    const pagesRateLimited = pageResults.some((p) => p.rateLimited)
    const pagesNetworkError = pageResults.some((p) => p.networkError)
    const pagesSchemaError = pageResults.some((p) => p.schemaError)
    const diagnostics: SearchDiagnostics = {
      rateLimited: seedR.rateLimited || pagesRateLimited || metaFlags.rateLimited,
      networkError: seedR.networkError || pagesNetworkError || metaFlags.networkError,
      schemaError: seedR.schemaError || pagesSchemaError || metaFlags.schemaError,
      searchedCandidates: candidateList.length,
      relevantFound: relevant.length,
      freeNypFound: relevant.filter((r) => r.pricing.status === 'FREE_NYP').length,
      retryAfterSeconds: Math.max(seedR.retryAfter ?? 0, metaFlags.retryAfter ?? 0, ...pageResults.map((p) => p.retryAfter ?? 0)) || undefined,
    }
    // Temporary dev-only diagnostic (docs/DISCOVER_FUNCTIONAL_AUDIT_V1.md §8)
    // - console only, no UI element, safe to leave for future debugging.
    // eslint-disable-next-line no-console
    console.debug(T.discover.bandcampDiscoveryProvider.discoverSearchReceivedfromsourceDA, candidateList.length, relevant.length, results.length)
    return { results, diagnostics }
  }

  // STYLE SEARCH V1 (docs/DISCOVER_V2_SEARCH_ARCHITECTURE.md §5B/§6/§7,
  // validated against a real prototype run before this was written - §13).
  // seedUrl must be a real Bandcamp band/label page (or a specific release,
  // treated as a single-release seed) - never a free-text name (§3: no
  // keyless Bandcamp artist-search API is confirmed to exist).
  async styleSearch(seedUrl: string, filters: DiscoverySearchFilters): Promise<StyleSearchOutcome> {
    const trimmedSeedUrl = seedUrl.trim()
    const flags: ErrorFlags = { rateLimited: false, networkError: false, schemaError: false }

    // 1. Resolve the seed's own real releases + real tags.
    let seedReleaseUrls: string[]
    if (isValidBandcampReleaseUrl(trimmedSeedUrl)) {
      seedReleaseUrls = [trimmedSeedUrl] // single track/album seed
    } else {
      const discogR = await fetchDiscography(trimmedSeedUrl)
      if (!discogR.ok) noteOutcome(flags, discogR)
      seedReleaseUrls = discogR.ok ? discogR.data : []
    }
    const seedReleaseTags = await Promise.all(
      seedReleaseUrls.map(async (url) => {
        const outcome = await fetchTralbumAndTags(url)
        if (!outcome.ok) {
          noteOutcome(flags, outcome)
          return { url, tags: [] as string[] }
        }
        return { url, tags: outcome.data.tags }
      }),
    )
    const seedName = trimmedSeedUrl.replace(/^https?:\/\//, '').replace(/\/$/, '')
    const seedProfile = buildSeedProfile('ARTIST', seedName, trimmedSeedUrl, seedReleaseTags)

    // 2. Gather a candidate pool: the seed's own releases (excluded from
    // final results below - recommending the seed's own tracks back isn't
    // discovery) + known label-ecosystem seeds (only meaningful for the
    // pre-configured trusted seeds; harmless no-op for an arbitrary seed) +
    // STYLE_BROAD_PAGES pages of broad electronic discovery.
    const dedup = new Map<string, Candidate>()
    seedReleaseUrls.forEach((u) => dedup.set(u, { sourceUrl: u, discoveredBy: new Set(['seed-artist']) }))
    for (const label of LABEL_SEEDS) {
      const labelR = await fetchDiscography(label.bandUrl)
      if (!labelR.ok) {
        noteOutcome(flags, labelR)
        continue
      }
      labelR.data.slice(0, STYLE_RELEASES_PER_LABEL_SEED).forEach((u) => {
        if (!dedup.has(u)) dedup.set(u, { sourceUrl: u, discoveredBy: new Set([`seed-label:${label.bandUrl}`]) })
      })
    }
    const genre = filters.tag || 'electronic'
    for (let page = 0; page < STYLE_BROAD_PAGES; page++) {
      const pageR = await fetchBroadPageCandidates(genre, page)
      flags.rateLimited ||= pageR.rateLimited
      flags.networkError ||= pageR.networkError
      flags.schemaError ||= pageR.schemaError
      mergeDedup(dedup, pageR.candidates)
    }
    const fullPool = Array.from(dedup.values())

    // 3. Enrich a bounded, priority-ordered subset (seed/label-ecosystem
    // candidates first, never truncated) - see STYLE_ENRICH_BUDGET's own
    // comment for why this cap exists.
    const priority = fullPool.filter((c) => Array.from(c.discoveredBy).some((d) => d === 'seed-artist' || d.startsWith('seed-label:')))
    const rest = fullPool.filter((c) => !priority.includes(c))
    const toEnrich = [...priority, ...rest].slice(0, STYLE_ENRICH_BUDGET)
    const { built, ...metaFlags } = await resolveAndBuild(toEnrich)
    flags.rateLimited ||= metaFlags.rateLimited
    flags.networkError ||= metaFlags.networkError
    flags.schemaError ||= metaFlags.schemaError

    // Exclude the seed's own releases from the ranked output.
    const candidatePool = built.filter((r) => !seedReleaseUrls.includes(r.sourceUrl))

    // 4. Rank (styleSearch.ts - pure, explainable, no ML). No separate
    // keyword refinement here - styleSearch's whole point is finding
    // stylistically similar music that does NOT need to contain the seed's
    // name/words (§5B); a keyword field would contradict that.
    const ranked = rankStylePool<StyleCandidateInput & DiscoveryResult>(candidatePool as Array<StyleCandidateInput & DiscoveryResult>, seedProfile)
    const results: DiscoveryResult[] = ranked.map((r) => ({
      ...r,
      styleScore: r.score,
      styleMatchedTags: r.matchedTags.map((m) => ({ tag: m.tag, contribution: m.contribution })),
    }))

    const diagnostics: StyleSearchDiagnostics = {
      rateLimited: flags.rateLimited,
      networkError: flags.networkError,
      schemaError: flags.schemaError,
      searchedCandidates: candidatePool.length,
      relevantFound: ranked.length,
      freeNypFound: results.filter((r) => r.pricing.status === 'FREE_NYP').length,
      seedReleaseCount: seedReleaseUrls.length,
      seedTagCount: seedProfile.weightedTags.length,
      poolEnriched: built.length,
      rankedAboveThreshold: ranked.length,
    }
    // eslint-disable-next-line no-console
    console.debug(T.discover.bandcampDiscoveryProvider.discoverStylesearchPoolDEnriched, fullPool.length, built.length, ranked.length, results.length)
    return {
      results,
      seedProfile: { seedName: seedProfile.seedName, seedType: seedProfile.seedType, topTags: seedProfile.weightedTags.slice(0, 10) },
      diagnostics,
    }
  }

  // "ADD / INSPECT BANDCAMP URL" - reuses fetchTralbumAndTags (same proxy
  // route, same server-side cache/retry/rate-limit handling) and buildResult
  // (same title/artist/artwork/preview/relevance/pricing logic) as
  // search()/findFreeMatches() above - no parallel fetch/parse/relevance
  // path. Deliberately does NOT apply the relevance or pricing filters that
  // search() does - the user asked for this exact URL, so it's returned
  // regardless of REVIEW/NO_MATCH/paid status, with its real relevance
  // status/reasons attached for the caller to display.
  async inspectUrl(url: string): Promise<InspectOutcome> {
    const trimmed = url.trim()
    if (!isValidBandcampReleaseUrl(trimmed)) return { ok: false, error: 'invalid_url' }
    const outcome = await fetchTralbumAndTags(trimmed)
    if (!outcome.ok) {
      const error = outcome.kind === 'rate_limited' ? 'rate_limited' : outcome.kind === 'network_error' ? 'network_error' : 'schema_error'
      return { ok: false, error }
    }
    const candidate = { sourceUrl: trimmed, discoveredBy: new Set(['manual:inspect']) }
    const result = buildResult(candidate, outcome.data.tralbum, outcome.data.tags)
    return { ok: true, result }
  }

  // LOAD FROM LINK: an album / EP / single URL -> every track as a card. ONE
  // request (the release's own page, served from the proxy's 10-minute cache
  // if it was seen recently); the tracks' previews reuse that same cached
  // page, so listening costs no further Bandcamp requests either.
  async inspectRelease(url: string): Promise<ReleaseOutcome> {
    const trimmed = url.trim()
    if (!isValidBandcampReleaseUrl(trimmed)) return { ok: false, error: 'invalid_url' }
    const outcome = await fetchTralbumAndTags(trimmed)
    if (!outcome.ok) {
      const error = outcome.kind === 'rate_limited' ? 'rate_limited' : outcome.kind === 'network_error' ? 'network_error' : 'schema_error'
      return { ok: false, error }
    }
    const tracks = buildReleaseTracks(trimmed, outcome.data.tralbum, outcome.data.tags)
    if (tracks.length === 0) return { ok: false, error: 'not_a_release' }
    const { tralbum } = outcome.data
    return { ok: true, release: { title: tralbum?.current?.title || T.discover.bandcampDiscoveryProvider.sinTitulo, artist: tralbum?.artist || tracks[0]?.artist || '', url: trimmed }, tracks }
  }

  acquire(result: DiscoveryResult): { checkoutUrl: string } {
    // Never performs checkout/claim/login itself - only returns the real
    // Bandcamp URL. The user completes name-your-price/email/claim by hand
    // in the tab this opens (docs/BANDCAMP_INTEGRATION_RESEARCH_V1.md §7B/§8).
    return { checkoutUrl: result.sourceUrl }
  }
}
