// DiscoveryProvider boundary (see docs/PRODUCT_ARCHITECTURE_V1.md §10,
// refined by docs/BANDCAMP_INTEGRATION_RESEARCH_V1.md §9). DiscoverView is
// written against this interface only - it never imports anything
// Bandcamp-specific. bandcampDiscoveryProvider.ts is the first real
// implementation; MockDiscoveryProvider below stays as an offline/no-network
// fallback with the same shape.
//
// V1 scope (confirmed): search() resolves pricing eagerly for the visible
// result set (no separate getPricing()/getRelease() round-trip per card -
// that's a valid simplification of the research doc's proposed contract for
// this slice, not a missing piece). acquire() NEVER performs a checkout -
// it only returns the real Bandcamp URL for the UI to open in a new tab;
// the user completes name-your-price/email/claim entirely by hand.

export type PricingStatus = 'FREE_NYP' | 'MINIMUM_PRICE' | 'FIXED_PRICE' | 'UNKNOWN'

export interface PricingInfo {
  status: PricingStatus
  minimumPrice?: number
  setPrice?: number
  currency?: string
}

export type RelevanceStatus = 'HIGH_MATCH' | 'MATCH' | 'REVIEW' | 'NO_MATCH'

export interface DiscoveryResult {
  id: string
  title: string
  artist: string
  release?: string
  source: string
  sourceUrl: string
  artworkUrl?: string
  /** Bandcamp's own broad top-level genre bucket (e.g. "electronic") - kept
   * deliberately separate from `tags`, which is release-specific and far
   * more precise (see relevanceEngine.ts). */
  genreText?: string
  locationText?: string
  /** Real, per-release tags read from the release's own public page -
   * never inferred from genreText. */
  tags: string[]
  pricing: PricingInfo
  /** Official embeddable player URL (e.g. Bandcamp's own EmbeddedPlayer
   * iframe) - never a raw audio file URL. Undefined if this provider has
   * no embeddable preview for this result. */
  previewEmbedUrl?: string
  /** Discover Recommendation Memory: stable server proxy path for in-app
   * audio preview - present only when a real public Bandcamp stream exists
   * (never a signed URL). Purchase-only releases leave it undefined. */
  streamPath?: string
  /** Which discovery source(s) surfaced this result, e.g.
   * ["artist:Simon Vuarambon", "electronic:new"] - a result found by
   * multiple sources keeps all of them after deduplication. */
  discoveredBy: string[]
  relevanceStatus: RelevanceStatus
  relevanceReasons: string[]
  /** Style Search only (styleSearch.ts) - undefined for plain search()
   * results. Explainable ranking score + which specific tags drove it -
   * never a black-box number. */
  styleScore?: number
  styleMatchedTags?: Array<{ tag: string; contribution: number }>
}

export type DiscoverySort = 'top' | 'new' | 'pic' | 'most'

export interface DiscoverySearchFilters {
  tag?: string
  sort?: DiscoverySort
  /** Default display policy (§9) is HIGH_MATCH + MATCH only; set true to
   * also include REVIEW. NO_MATCH is never returned by search(). */
  includeReview?: boolean
}

// Free/NYP is deliberately NOT a DiscoverySearchFilters field (Discover V2,
// docs/DISCOVER_V2_SEARCH_ARCHITECTURE.md §9) - it is a plain client-side
// filter DiscoverView applies to whichever result pool (search() or
// styleSearch()) is currently displayed, never a provider-level concern or
// a second parallel fetch/algorithm.

/** Distinguishes "genuinely no matches" from the failure modes that used to
 * collapse into an indistinguishable empty array (confirmed this session:
 * a live Bandcamp 429 during a real search produced the exact same `[]` a
 * true no-match search would). rateLimited/networkError/schemaError are not
 * mutually exclusive - a batched search can hit more than one across its
 * several upstream requests. */
export interface SearchDiagnostics {
  rateLimited: boolean
  networkError: boolean
  schemaError: boolean
  searchedCandidates: number
  relevantFound: number
  freeNypFound: number
  /** styleSearch() only - why it stopped gathering pool batches. */
  stoppedReason?: 'found_enough' | 'budget' | 'rate_limited' | 'exhausted'
}

export interface SearchOutcome {
  results: DiscoveryResult[]
  diagnostics: SearchDiagnostics
}

export interface StyleSearchDiagnostics extends SearchDiagnostics {
  /** How many of the seed's own releases were used to build the profile. */
  seedReleaseCount: number
  /** How many distinct real tags ended up in the seed's weighted profile. */
  seedTagCount: number
  /** Pool size actually enriched (tralbum-resolved) before ranking - see
   * docs/DISCOVER_V2_SEARCH_ARCHITECTURE.md §11/§12 for the bounded-budget
   * reasoning. */
  poolEnriched: number
  /** How many candidates cleared MIN_STYLE_SCORE (styleSearch.ts). */
  rankedAboveThreshold: number
}

export interface StyleSearchOutcome {
  results: DiscoveryResult[]
  seedProfile: { seedName: string; seedType: string; topTags: Array<{ tag: string; weight: number }> }
  diagnostics: StyleSearchDiagnostics
}

export type InspectError = 'invalid_url' | 'rate_limited' | 'network_error' | 'schema_error'

export type InspectOutcome = { ok: true; result: DiscoveryResult } | { ok: false; error: InspectError }

/** A whole album / EP / single loaded from one Bandcamp link: every track as
 * its own DiscoveryResult, from ONE upstream request (see
 * BandcampDiscoveryProvider.inspectRelease). `not_a_release` = the page
 * loaded but carries no track list (e.g. an artist page or a non-release
 * link). */
export type ReleaseError = InspectError | 'not_a_release'
export type ReleaseOutcome =
  | { ok: true; release: { title: string; artist: string; url: string }; tracks: DiscoveryResult[] }
  | { ok: false; error: ReleaseError }

export interface DiscoveryProvider {
  /** DIRECT SEARCH (docs/DISCOVER_V2_SEARCH_ARCHITECTURE.md §5A) - genre
   * bucket + real keyword/tag substring match over the fetched pool. Now
   * always fetches a bounded multi-page pool (not gated behind a separate
   * "deeper search" button) - Free/NYP is applied by the caller, never by
   * this method. */
  search(query: string, filters: DiscoverySearchFilters): Promise<SearchOutcome>
  /** STYLE SEARCH V1 (§5B/§6/§7) - "find music like <seed>". seedUrl is a
   * real Bandcamp artist/label band-page URL (or a specific track/album
   * URL, treated as a single-release seed) - never a free-text artist name,
   * since no keyless Bandcamp artist-search API is confirmed to exist (see
   * §3's research). Builds a StyleSeedProfile from the seed's own real
   * tags, gathers a candidate pool, and ranks it via styleSearch.ts's
   * explainable scorer - never ML/embeddings. Every result's
   * styleScore/styleMatchedTags are populated; relevanceStatus is still
   * computed (same buildResult() path as search()) but NOT used to filter
   * these results - style ranking is a separate, independent axis from the
   * fixed progressive-house relevance rule engine (see §6), so a track
   * relevanceEngine.ts would call NO_MATCH can still surface here if its
   * real tags genuinely overlap the seed's profile. */
  styleSearch(seedUrl: string, filters: DiscoverySearchFilters): Promise<StyleSearchOutcome>
  /** Manually-entered single-URL lookup ("ADD / INSPECT BANDCAMP URL").
   * Reuses the exact same fetch/parse/relevance/pricing path as
   * search()/findFreeMatches() - no parallel logic. Unlike search(), this
   * NEVER filters by relevance or pricing: the user asked for this specific
   * URL, so it comes back regardless of REVIEW/NO_MATCH/paid status - the
   * caller decides what to show, relevanceStatus/relevanceReasons are just
   * along for the ride, unmodified. */
  inspectUrl(url: string): Promise<InspectOutcome>
  /** Never performs a checkout/claim/purchase - only resolves the real URL
   * for the UI to open in a new tab so the user can complete it by hand. */
  acquire(result: DiscoveryResult): { checkoutUrl: string }
}

const MOCK_RESULTS: DiscoveryResult[] = [
  {
    id: 'd1',
    title: 'Deep Horizon',
    artist: 'Simon Vuarambon',
    release: 'Horizons EP',
    source: 'bandcamp (mock)',
    sourceUrl: 'https://simonvuarambon.bandcamp.com/',
    genreText: 'electronic',
    tags: ['deep house', 'progressive house'],
    pricing: { status: 'FREE_NYP', minimumPrice: 0 },
    discoveredBy: ['artist:Simon Vuarambon'],
    relevanceStatus: 'HIGH_MATCH',
    relevanceReasons: ['artist-seed:Simon Vuarambon', 'tag:progressive house'],
  },
  {
    id: 'd2',
    title: 'Night Current',
    artist: 'Nico Echaniz',
    source: 'bandcamp (mock)',
    sourceUrl: 'https://bandcamp.com/',
    genreText: 'electronic',
    tags: ['house'],
    pricing: { status: 'MINIMUM_PRICE', minimumPrice: 5, currency: 'USD' },
    discoveredBy: ['electronic:new'],
    relevanceStatus: 'NO_MATCH',
    relevanceReasons: ['weak-only:house', 'insufficient-without-seed-or-strong-tag'],
  },
]

/** Offline/no-network fallback with the same interface shape as the real
 * Bandcamp provider - useful for UI work without hitting the network. */
export class MockDiscoveryProvider implements DiscoveryProvider {
  async search(query: string, filters: DiscoverySearchFilters): Promise<SearchOutcome> {
    await new Promise((r) => setTimeout(r, 200))
    const q = query.trim().toLowerCase()
    const allowedStatuses: RelevanceStatus[] = filters.includeReview ? ['HIGH_MATCH', 'MATCH', 'REVIEW'] : ['HIGH_MATCH', 'MATCH']
    const relevant = MOCK_RESULTS.filter((r) => allowedStatuses.includes(r.relevanceStatus))
    const results = q ? relevant.filter((r) => `${r.title} ${r.artist} ${r.release ?? ''} ${r.tags.join(' ')}`.toLowerCase().includes(q)) : relevant
    return {
      results,
      diagnostics: {
        rateLimited: false,
        networkError: false,
        schemaError: false,
        searchedCandidates: MOCK_RESULTS.length,
        relevantFound: relevant.length,
        freeNypFound: relevant.filter((r) => r.pricing.status === 'FREE_NYP').length,
      },
    }
  }

  async styleSearch(seedUrl: string, _filters: DiscoverySearchFilters): Promise<StyleSearchOutcome> {
    await new Promise((r) => setTimeout(r, 200))
    const seed = MOCK_RESULTS.find((r) => r.sourceUrl === seedUrl)
    const results = MOCK_RESULTS.filter((r) => r.sourceUrl !== seedUrl).map((r) => ({ ...r, styleScore: 1, styleMatchedTags: [{ tag: r.tags[0] ?? '', contribution: 1 }] }))
    return {
      results,
      seedProfile: { seedName: seed?.artist ?? seedUrl, seedType: 'ARTIST', topTags: (seed?.tags ?? []).map((tag) => ({ tag, weight: 1 })) },
      diagnostics: {
        rateLimited: false,
        networkError: false,
        schemaError: false,
        searchedCandidates: MOCK_RESULTS.length,
        relevantFound: results.length,
        freeNypFound: results.filter((r) => r.pricing.status === 'FREE_NYP').length,
        seedReleaseCount: seed ? 1 : 0,
        seedTagCount: seed?.tags.length ?? 0,
        poolEnriched: MOCK_RESULTS.length,
        rankedAboveThreshold: results.length,
      },
    }
  }

  async inspectUrl(url: string): Promise<InspectOutcome> {
    const match = MOCK_RESULTS.find((r) => r.sourceUrl === url)
    if (!match) return { ok: false, error: 'invalid_url' }
    return { ok: true, result: match }
  }

  acquire(result: DiscoveryResult): { checkoutUrl: string } {
    return { checkoutUrl: result.sourceUrl }
  }
}
