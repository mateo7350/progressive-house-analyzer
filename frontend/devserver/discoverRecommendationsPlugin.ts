// Discover Recommendation Memory V1 (docs/DISCOVER_RECOMMENDATION_MEMORY_V1.md).
// Dev-only Vite middleware exposing ONE route: GET /api/discover/recommendations.
// Everything (Track Registry read, taste-memory cache, candidate generation,
// relevanceEngine filtering, scoring) happens server-side - the browser only
// ever receives the final ranked list, never taste-memory details, scores,
// or provenance (same "sanitize at the source" discipline used throughout
// this project's research tooling).
//
// Reuses, rather than duplicates, the real fetch/parse/cache machinery
// already proven in bandcampProxyPlugin.ts (same upstream cache, same
// retry-on-429 behavior, same HTML extraction) and the real relevanceEngine
// rule vocabulary from the product's own Discover search path - nothing
// here is a second, different implementation of either.
import type { Middleware } from './middleware'
import { existsSync, readFileSync, writeFileSync, mkdirSync } from 'node:fs'
import { join, dirname } from 'node:path'
import {
  BANDCAMP_ORIGIN,
  USER_AGENT,
  TRACK_REGISTRY_PATH,
  fetchWithOneRetry,
  extractDataAttr,
  extractTags,
  extractDiscographyUrls,
  passRetryAfter,
  getCached,
  setCached,
} from './bandcampProxyPlugin'
import { readRegistry, listBandcampImportTasteEntries } from './trackRegistryStore'
import {
  type TasteTrack,
  type CandidateForScoring,
  computeStarterWeight,
  buildKnownArtistNames,
  buildTasteTagWeights,
  scoreCandidate,
} from './discoverTasteMemory'
import {
  MAX_TASTE_TRACKS,
  MAX_RELEASES_PER_ACCOUNT,
  BROAD_DISCOVERY_PAGES,
  ENRICH_BUDGET,
  ENRICH_CONCURRENCY,
  MAX_RECOMMENDATIONS,
  interleaveRoundRobin,
  RecentlyShown,
} from './discoverRecommendationLimits'
import { pickPublicStream, pickPublicStreamForTrack, buildStreamPath, buildWaveformPath, isAllowedBandcampReleaseUrl, isAllowedStreamHost } from './discoverStream'
import { load as loadDiscarded, loadDiscardedUrls, discard as discardRelease, undiscard as undiscardRelease } from './discoverDiscarded'
import { Readable } from 'node:stream'
import { computeRelevance, DEFAULT_TRUSTED_SEEDS } from '../src/discover/relevanceEngine'
import { resolvePricing } from '../src/discover/bandcampDiscoveryProvider'
import { REPO_ROOT, FRONTEND_DIR } from './paths'
import { findFfmpeg } from './rekordboxReviewPlugin'
import { waveformForRelease, decodePcmFromUrl } from './discoverWaveformCache'

const ROOT = REPO_ROOT
const TASTE_CACHE_PATH = join(ROOT, 'data', 'discover_taste_memory_cache.json')
const WAVEFORM_CACHE_DIR = join(FRONTEND_DIR, '.local', 'discover-preview-waveform-cache')

// Request budget / result size: see discoverRecommendationLimits.ts.
// Recommendations already shown in earlier refreshes (this dev-server run), so
// Refresh brings new tracks instead of the same top ones.
const recentlyShown = new RecentlyShown()

// ---- Starter profile (internal cold-start reference only - never shown
// literally in the UI). Real tags fetched live and validated this session
// (research/discover_recommendation_memory_v1/) - hardcoded here as the
// known-good "anchor" tracks so cold start doesn't need a live fetch of
// these exact releases on every request; the accounts' FULL discography is
// still fetched live for candidate generation while starterWeight > 0. ----
const STARTER_ACCOUNTS = ['simonvuarambon', 'guy-j', 'ezequielarias', 'antrim']
const STARTER_TASTE_TRACKS_BASE: Array<Omit<TasteTrack, 'weight'>> = [
  { artist: 'Simon Vuarambon', account: 'simonvuarambon', tags: ['deep house', 'electronic', 'house', 'ambient', 'deep techno', 'buenos aires'] },
  { artist: 'Simon Vuarambon', account: 'simonvuarambon', tags: ['deep house', 'electronic', 'house', 'melodic house & techno', 'ambient', 'deep techno', 'progressive', 'buenos aires'] },
  { artist: 'Miss Kittin', account: 'simonvuarambon', tags: ['deep house', 'electronic', 'house', 'progressive house', 'ambient', 'deep techno', 'melodic techno', 'buenos aires'] },
  { artist: 'Simon Vuarambon', account: 'moments4', tags: ['deep house', 'germany'] },
  { artist: 'Guy J', account: 'guy-j', tags: ['dance', 'electronic', 'antwerp'] },
  { artist: 'Guy J', account: 'bedrockrecords', tags: ['united kingdom'] },
  { artist: 'Ezequiel Arias', account: 'ezequielarias', tags: ['dance', 'deep house', 'electronic', 'house', 'progressive house', 'anjunadeep', 'breaks', 'melodic techno', 'progressive dance', 'argentina'] },
  { artist: 'Antrim', account: 'antrim', tags: ['deep house', 'electronic', 'progressive house', 'córdoba'] },
]

// ---- Taste-memory enrichment cache (rebuildable, non-authoritative -
// Track Registry + live Bandcamp remain the source of truth). ----
interface TasteCacheEntry { tags: string[]; account: string; cachedAt: string }
interface TasteCacheFile { schemaVersion: 'discover_taste_memory_cache_v1'; entries: Record<string, TasteCacheEntry> }

function loadTasteCache(): TasteCacheFile {
  if (!existsSync(TASTE_CACHE_PATH)) return { schemaVersion: 'discover_taste_memory_cache_v1', entries: {} }
  try {
    const parsed = JSON.parse(readFileSync(TASTE_CACHE_PATH, 'utf-8')) as Partial<TasteCacheFile> | null
    if (parsed && parsed.entries) return parsed as TasteCacheFile
  } catch {
    // corrupt/unreadable cache - rebuildable, so just start fresh rather than failing the request
  }
  return { schemaVersion: 'discover_taste_memory_cache_v1', entries: {} }
}

function saveTasteCache(cache: TasteCacheFile) {
  mkdirSync(dirname(TASTE_CACHE_PATH), { recursive: true })
  writeFileSync(TASTE_CACHE_PATH, JSON.stringify(cache, null, 2), 'utf-8')
}

function accountFromUrl(url: string): string {
  try {
    return new URL(url).hostname.split('.')[0] ?? ''
  } catch {
    return 'unknown'
  }
}

// Counts upstream Bandcamp requests that did not return 200 during the
// current build (429 rate limiting, 5xx, ...) - surfaced in diagnostics so a
// silently-shrunk list is distinguishable from a genuinely small one.
let upstreamFailures = 0
let rateLimited = 0
let retryAfterSeconds = 0

function noteFailure(res: Response): void {
  upstreamFailures += 1
  if (res.status !== 429) return
  rateLimited += 1
  const probe = { setHeader: (_: string, value: string) => { retryAfterSeconds = Math.max(retryAfterSeconds, Number(value) || 0) } }
  passRetryAfter(res, probe as unknown as import('node:http').ServerResponse)
}

// How far the builds under way have got, and whether «Parar» was pressed: a stopped build asks Bandcamp for nothing
// more and ranks what it already has.
interface Build { phase: 'pages' | 'releases'; done: number; total: number; stopped: boolean }
const builds = new Set<Build>()

async function fetchTralbumTagsArtist(url: string): Promise<{ tags: string[]; artist: string | null; tralbum: unknown } | null> {
  const cached = getCached(url)
  let body: string
  if (cached) {
    body = cached.body
  } else {
    const res = await fetchWithOneRetry(url, { headers: { 'User-Agent': USER_AGENT } })
    if (res.status !== 200) {
      noteFailure(res)
      return null
    }
    const html = await res.text()
    const tralbum = extractDataAttr(html, 'tralbum')
    const tags = extractTags(html)
    body = JSON.stringify({ tralbum, tags })
    setCached(url, { status: 200, body })
  }
  const parsed = JSON.parse(body) as { tralbum: { artist?: string } | null; tags: string[] }
  return { tags: parsed.tags, artist: parsed.tralbum?.artist ?? null, tralbum: parsed.tralbum }
}

async function fetchDiscography(accountSlug: string): Promise<string[]> {
  const musicUrl = `https://${accountSlug}.bandcamp.com/music`
  const cached = getCached(musicUrl)
  if (cached) {
    return (JSON.parse(cached.body) as { releaseUrls: string[] }).releaseUrls
  }
  const res = await fetchWithOneRetry(musicUrl, { headers: { 'User-Agent': USER_AGENT } })
  if (res.status !== 200) {
    noteFailure(res)
    return []
  }
  const html = await res.text()
  const releaseUrls = extractDiscographyUrls(html, `https://${accountSlug}.bandcamp.com`)
  setCached(musicUrl, { status: 200, body: JSON.stringify({ releaseUrls }) })
  return releaseUrls
}

async function fetchBroadPage(genre: string, sort: 'new' | 'top', page: number): Promise<Array<{ url: string; account: string }>> {
  const target = new URL('/api/discover/3/get_web', BANDCAMP_ORIGIN)
  target.searchParams.set('s', sort)
  target.searchParams.set('g', genre)
  target.searchParams.set('p', String(page))
  target.searchParams.set('f', 'all')
  target.searchParams.set('w', '0')
  const cacheKey = target.toString()
  let body: string
  const cached = getCached(cacheKey)
  if (cached) {
    body = cached.body
  } else {
    const res = await fetchWithOneRetry(target, { headers: { 'User-Agent': USER_AGENT } })
    if (res.status !== 200) {
      noteFailure(res)
      return []
    }
    body = await res.text()
    setCached(cacheKey, { status: 200, body })
  }
  const parsed = JSON.parse(body) as { items?: Array<{ url_hints?: { custom_domain?: string; subdomain?: string; item_type?: string; slug?: string } }> }
  const out: Array<{ url: string; account: string }> = []
  for (const item of parsed.items || []) {
    const h = item.url_hints
    const host = h?.custom_domain || (h?.subdomain ? `${h.subdomain}.bandcamp.com` : null)
    if (!host || !h?.slug) continue
    out.push({ url: `https://${host}/${h.item_type === 't' ? 'track' : 'album'}/${h.slug}`, account: h.subdomain || host })
  }
  return out
}

async function mapConcurrent<T, R>(items: T[], limit: number, fn: (item: T) => Promise<R>): Promise<R[]> {
  const results: R[] = new Array<R>(items.length)
  let i = 0
  async function worker() {
    while (i < items.length) {
      const idx = i++
      results[idx] = await fn(items[idx] as T)
    }
  }
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, worker))
  return results
}

interface RecommendationResult {
  id: string
  title: string
  artist: string
  sourceUrl: string
  tags: string[]
  pricing: ReturnType<typeof resolvePricing>
  discoveredBy: string[]
  /** Stable proxy path for in-app preview - present only when the release
   * has a real public stream (purchase-only releases omit it). Never a
   * signed Bandcamp URL. */
  streamPath?: string
  /** Stable proxy path for the mini preview-waveform sparkline (2026-10-15) - same presence rule as streamPath
   * (only when a real public stream exists). Never a signed Bandcamp URL. */
  waveformPath?: string
}

/** One recommendation build (called only through buildRecommendationsForCurrentTaste,
 * only when recommendations are explicitly loaded/refreshed - never on every
 * React render). Steps mirror docs/DISCOVER_RECOMMENDATION_MEMORY_V1.md §12;
 * scoring/relevance are unchanged, only the pool size and ordering are bounded
 * (see discoverRecommendationLimits.ts). */
async function buildOnce(excludeShown: boolean, build: Build): Promise<{ recommendations: RecommendationResult[]; diagnostics: Record<string, number> }> {
  upstreamFailures = 0
  rateLimited = 0
  retryAfterSeconds = 0
  // 1-3: load Registry taste entries, enrich/cache
  const doc = readRegistry(TRACK_REGISTRY_PATH)
  const realEntries = listBandcampImportTasteEntries(doc).slice(-MAX_TASTE_TRACKS)
  const cache = loadTasteCache()
  let cacheDirty = false

  const accountsKnown = new Set([...realEntries.map((e) => cache.entries[e.sourceUrl]?.account ?? accountFromUrl(e.sourceUrl)), ...(computeStarterWeight(realEntries.length) > 0 ? STARTER_ACCOUNTS : [])])
  Object.assign(build, { phase: 'pages', done: 0, total: realEntries.filter((e) => !cache.entries[e.sourceUrl]).length + accountsKnown.size + BROAD_DISCOVERY_PAGES * 2 })

  const realTasteTracks: TasteTrack[] = []
  for (const entry of realEntries) {
    let hit = cache.entries[entry.sourceUrl]
    if (!hit) {
      if (build.stopped) continue // never cached as «no tags»: it was not asked
      const fetched = await fetchTralbumTagsArtist(entry.sourceUrl)
      build.done += 1
      hit = { tags: fetched?.tags ?? [], account: accountFromUrl(entry.sourceUrl), cachedAt: new Date().toISOString() }
      cache.entries[entry.sourceUrl] = hit
      cacheDirty = true
    }
    realTasteTracks.push({ artist: entry.artist || 'Artista desconocido', account: hit.account, tags: hit.tags, weight: 1.0 })
  }
  if (cacheDirty) saveTasteCache(cache)

  // 4: starter profile decay
  const starterWeight = computeStarterWeight(realEntries.length)
  const starterTasteTracks: TasteTrack[] = starterWeight > 0 ? STARTER_TASTE_TRACKS_BASE.map((t) => ({ ...t, weight: starterWeight })) : []
  const tasteTracks = [...realTasteTracks, ...starterTasteTracks]
  const knownArtistNames = buildKnownArtistNames(tasteTracks)
  const tagWeights = buildTasteTagWeights(tasteTracks, knownArtistNames)

  const tasteUrls = new Set(realEntries.map((e) => e.sourceUrl))

  // 5: bounded candidate pool
  const accountsToFetch = new Set<string>([...realTasteTracks.map((t) => t.account), ...(starterWeight > 0 ? STARTER_ACCOUNTS : [])])
  const dedup = new Map<string, { url: string; account: string; discoveredByPaths: Set<string> }>()
  // One list per source (each followed account, each broad discover page), so
  // the small enrichment budget can be spread across all of them.
  const sourceLists: string[][] = []
  const addSource = (items: Array<{ url: string; account: string }>, path: string) => {
    const urls: string[] = []
    for (const item of items) {
      if (tasteUrls.has(item.url)) continue
      if (!dedup.has(item.url)) dedup.set(item.url, { url: item.url, account: item.account, discoveredByPaths: new Set([path]) })
      else dedup.get(item.url)!.discoveredByPaths.add(path)
      urls.push(item.url)
    }
    sourceLists.push(urls)
  }

  for (const account of accountsToFetch) {
    if (build.stopped) break
    const urls = (await fetchDiscography(account)).slice(0, MAX_RELEASES_PER_ACCOUNT)
    addSource(urls.map((url) => ({ url, account })), `account:${account}`)
    build.done += 1
  }
  for (let page = 0; page < BROAD_DISCOVERY_PAGES; page++) {
    for (const sort of ['new', 'top'] as const) {
      if (build.stopped) break
      addSource(await fetchBroadPage('electronic', sort, page), `broad:${sort}:p${page}`)
      build.done += 1
    }
  }

  const rawPool = interleaveRoundRobin(sourceLists, (u) => u).map((u) => dedup.get(u)!)
  // "No me interesa" (2026-10-14): same filtering point/pattern as excludeShown right below - exact-URL exclusion
  // only, never fed into tagWeights/scoreCandidate (that scoring is already validated against real data; this
  // round's own design explicitly ruled out influencing it). A discarded release simply never re-enters the pool.
  const discardedUrls = loadDiscardedUrls()
  const notDiscarded = rawPool.filter((c) => !discardedUrls.has(c.url))
  const freshPool = excludeShown ? notDiscarded.filter((c) => !recentlyShown.has(c.url)) : notDiscarded
  const toEnrich = freshPool.slice(0, ENRICH_BUDGET)

  // 6: enrich candidate tags/pricing
  Object.assign(build, { phase: 'releases', done: 0, total: toEnrich.length })
  const enriched = (
    await mapConcurrent(toEnrich, ENRICH_CONCURRENCY, async (c) => {
      if (build.stopped) return null
      const fetched = await fetchTralbumTagsArtist(c.url)
      build.done += 1
      if (!fetched) return null
      return {
        url: c.url,
        account: c.account,
        artist: fetched.artist || 'Artista desconocido',
        title: (fetched.tralbum as { current?: { title?: string } } | null)?.current?.title || '(untitled)',
        tags: fetched.tags,
        discoveredBy: [...c.discoveredByPaths],
        pricing: resolvePricing(fetched.tralbum as Parameters<typeof resolvePricing>[0]),
        streamPath: pickPublicStream(fetched.tralbum) ? buildStreamPath(c.url) : undefined,
        waveformPath: pickPublicStream(fetched.tralbum) ? buildWaveformPath(c.url) : undefined,
      }
    })
  ).filter((c): c is NonNullable<typeof c> => c !== null)

  // 7: relevanceEngine filter (real product rules, unchanged)
  const passedRelevance = enriched.filter((c) => {
    const relevance = computeRelevance({ artist: c.artist, tags: c.tags, discoveredBy: c.discoveredBy }, DEFAULT_TRUSTED_SEEDS)
    return relevance.status !== 'NO_MATCH'
  })

  // 8-9: tag support + secondary bonuses, dedup already done above
  const scored = passedRelevance
    .map((c) => {
      const candidateForScoring: CandidateForScoring = { artist: c.artist, account: c.account, tags: c.tags, discoveredBy: c.discoveredBy }
      const score = scoreCandidate(candidateForScoring, tasteTracks, tagWeights, knownArtistNames)
      return { ...c, score }
    })
    // 10: sort
    .sort((a, b) => b.score.total - a.score.total)

  const recommendations: RecommendationResult[] = scored.slice(0, MAX_RECOMMENDATIONS).map((c) => ({
    id: c.url,
    title: c.title,
    artist: c.artist,
    sourceUrl: c.url,
    tags: c.tags,
    pricing: c.pricing,
    discoveredBy: c.discoveredBy,
    streamPath: c.streamPath,
    waveformPath: c.waveformPath,
  }))

  return {
    recommendations,
    diagnostics: {
      realTasteTrackCount: realEntries.length,
      starterWeightPercent: Math.round(starterWeight * 100),
      rawCandidateCount: rawPool.length,
      enrichedCount: enriched.length,
      relevancePassedCount: passedRelevance.length,
      finalRecommendationCount: recommendations.length,
      upstreamFailures,
      rateLimited,
      retryAfterSeconds,
    },
  }
}

/** buildRecommendationsForCurrentTaste() - one page (MAX_RECOMMENDATIONS) of
 * fresh recommendations. Tracks shown by earlier refreshes are skipped; if that
 * leaves fewer than a full page and Bandcamp answered cleanly, the "already
 * shown" memory is cleared and the page is built again (mostly served from
 * the upstream cache), so Refresh always has something to show. */
async function buildRecommendationsForCurrentTaste(): Promise<{ recommendations: RecommendationResult[]; diagnostics: Record<string, number>; stopped: boolean }> {
  const build: Build = { phase: 'pages', done: 0, total: 0, stopped: false }
  builds.add(build)
  try {
    let result = await buildOnce(true, build)
    if (!build.stopped && result.recommendations.length < MAX_RECOMMENDATIONS && recentlyShown.size > 0 && result.diagnostics.upstreamFailures === 0) {
      recentlyShown.clear()
      result = await buildOnce(false, build)
    }
    if (!build.stopped) recentlyShown.add(result.recommendations.map((r) => r.sourceUrl)) // a stopped list may not be shown
    return { ...result, stopped: build.stopped }
  } finally {
    builds.delete(build)
  }
}

/** Resolves the current signed public stream URL for a release page at
 * request time. `forceFresh` bypasses the shared 10-minute cache so an
 * expired/rejected signed URL is re-derived from a fresh page fetch. Never
 * persisted anywhere. */
async function resolveStreamUrl(releaseUrl: string, forceFresh: boolean, trackNum?: number): Promise<string | null> {
  // `trackNum` (album pages): that track's own stream; without it, the
  // release's first public stream (single tracks, recommendation cards).
  const pick = (tralbum: unknown) => (trackNum ? pickPublicStreamForTrack(tralbum, trackNum) : pickPublicStream(tralbum))
  if (forceFresh) {
    const res = await fetchWithOneRetry(releaseUrl, { headers: { 'User-Agent': USER_AGENT } })
    if (res.status !== 200) return null
    const html = await res.text()
    const tralbum = extractDataAttr(html, 'tralbum')
    setCached(releaseUrl, { status: 200, body: JSON.stringify({ tralbum, tags: extractTags(html) }) })
    return pick(tralbum)?.url ?? null
  }
  const fetched = await fetchTralbumTagsArtist(releaseUrl)
  return fetched ? (pick(fetched.tralbum)?.url ?? null) : null
}

async function handleStreamAudio(req: import('node:http').IncomingMessage, res: import('node:http').ServerResponse, releaseUrl: string | null, trackParam: string | null = null) {
  const fail = (status: number, error: string) => {
    res.statusCode = status
    res.setHeader('Content-Type', 'application/json')
    res.end(JSON.stringify({ error }))
  }
  if (!releaseUrl || !isAllowedBandcampReleaseUrl(releaseUrl)) return fail(400, 'invalid_release_url')
  const trackNum = trackParam == null ? undefined : Number(trackParam)
  if (trackNum !== undefined && (!Number.isInteger(trackNum) || trackNum < 1)) return fail(400, 'invalid_track')
  try {
    let streamUrl = await resolveStreamUrl(releaseUrl, false, trackNum)
    if (!streamUrl) return fail(404, 'no_public_stream') // purchase-only / unresolvable: no fake audio
    const range = req.headers.range
    const open = (u: string) => fetch(u, { headers: { 'User-Agent': USER_AGENT, ...(range ? { Range: range } : {}) } })
    let upstream = await open(streamUrl)
    if (upstream.status === 403 || upstream.status === 410 || upstream.status === 404) {
      // Signed URL expired/rejected: re-resolve once from a fresh page fetch.
      streamUrl = await resolveStreamUrl(releaseUrl, true, trackNum)
      if (!streamUrl || !isAllowedStreamHost(streamUrl)) return fail(404, 'no_public_stream')
      upstream = await open(streamUrl)
    }
    if (!upstream.ok || !upstream.body) return fail(502, 'stream_unavailable')
    res.statusCode = upstream.status
    for (const h of ['content-type', 'content-length', 'content-range', 'accept-ranges']) {
      const v = upstream.headers.get(h)
      if (v) res.setHeader(h, v)
    }
    const stream = Readable.fromWeb(upstream.body as never)
    res.on('close', () => stream.destroy())
    stream.on('error', () => res.destroy())
    stream.pipe(res)
  } catch {
    if (!res.headersSent) fail(502, 'stream_fetch_failed')
    else res.destroy()
  }
}

/** GET /api/discover/preview-waveform?url=<releaseUrl>&track=N (2026-10-15): the mini waveform sparkline shown in
 * a Discover card. Same input contract/security posture as handleStreamAudio - ONLY a Bandcamp release URL is ever
 * accepted from the client (isAllowedBandcampReleaseUrl), never a raw stream URL; the signed bcbits.com URL is
 * resolved server-side (resolveStreamUrl) exactly like the audio-streaming route does, and is never sent to the
 * browser or persisted - only the small computed peaks are. No audio bytes are ever written to disk (see
 * discoverWaveformCache.ts's own header comment). */
async function handlePreviewWaveform(res: import('node:http').ServerResponse, releaseUrl: string | null, trackParam: string | null = null) {
  const fail = (status: number, error: string) => {
    res.statusCode = status
    res.setHeader('Content-Type', 'application/json')
    res.end(JSON.stringify({ ok: false, error }))
  }
  if (!releaseUrl || !isAllowedBandcampReleaseUrl(releaseUrl)) return fail(400, 'invalid_release_url')
  const trackNum = trackParam == null ? undefined : Number(trackParam)
  if (trackNum !== undefined && (!Number.isInteger(trackNum) || trackNum < 1)) return fail(400, 'invalid_track')
  const ffmpeg = await findFfmpeg()
  if (!ffmpeg) return fail(500, 'no_ffmpeg')
  try {
    const result = await waveformForRelease(
      WAVEFORM_CACHE_DIR,
      releaseUrl,
      trackNum,
      async () => {
        const fresh = await resolveStreamUrl(releaseUrl, false, trackNum)
        if (fresh && isAllowedStreamHost(fresh)) return fresh
        // No public stream yet resolvable from the (possibly stale) cached tralbum - one fresh-page retry, same
        // recovery the audio-streaming route does for an expired signed URL.
        const retried = await resolveStreamUrl(releaseUrl, true, trackNum)
        return retried && isAllowedStreamHost(retried) ? retried : null
      },
      (url) => decodePcmFromUrl(ffmpeg, url, USER_AGENT),
    )
    if (!result) return fail(404, 'no_public_stream')
    res.statusCode = 200
    res.setHeader('Content-Type', 'application/json')
    res.end(JSON.stringify({ ok: true, ...result }))
  } catch (err) {
    fail(502, `waveform_failed: ${String(err)}`)
  }
}

/** This plugin's request handler, independent of Vite: devserver/phaApi.ts chains it with the others, for the
 * Vite dev server and for PHA's own server alike. */
export function createDiscoverRecommendationsApi(): Middleware {
  return async (req, res, next) => {
    if (!req.url) return next()
    const reqUrl = new URL(req.url, 'http://localhost')
    if (reqUrl.pathname === '/api/discover/stream-audio' && req.method === 'GET') {
      return handleStreamAudio(req, res, reqUrl.searchParams.get('url'), reqUrl.searchParams.get('track'))
    }
    if (reqUrl.pathname === '/api/discover/preview-waveform' && req.method === 'GET') {
      return handlePreviewWaveform(res, reqUrl.searchParams.get('url'), reqUrl.searchParams.get('track'))
    }

    const sendJson = (status: number, body: unknown) => {
      res.statusCode = status
      res.setHeader('Content-Type', 'application/json')
      res.end(JSON.stringify(body))
    }
    const readJsonBody = async (): Promise<Record<string, unknown>> => {
      let raw = ''
      for await (const chunk of req) raw += chunk
      return raw ? (JSON.parse(raw) as Record<string, unknown>) : {}
    }

    // "No me interesa" (2026-10-14): GET lists the "Descartados" panel's own entries; POST adds one (the card's
    // own title/artist, so the list reads sensibly even without re-fetching recommendations); DELETE ("Deshacer")
    // removes one, a no-op (never an error) if it wasn't there. None of these three ever touch Rekordbox or the
    // recommendation scoring itself - see discoverDiscarded.ts's own header comment.
    if (reqUrl.pathname === '/api/discover/discarded' && req.method === 'GET') {
      const store = loadDiscarded()
      return sendJson(200, { discarded: Object.entries(store.discarded).map(([url, e]) => ({ url, ...e })) })
    }
    if (reqUrl.pathname === '/api/discover/discard' && req.method === 'POST') {
      let body: Record<string, unknown>
      try {
        body = await readJsonBody()
      } catch {
        return sendJson(400, { error: 'invalid_json_body' })
      }
      const url = String(body.url ?? '')
      if (!url) return sendJson(400, { error: 'missing_url' })
      discardRelease(url, String(body.title ?? ''), String(body.artist ?? ''))
      recentlyShown.add([url]) // a discarded card also stops being offered by the very next refresh's own de-dup
      return sendJson(200, { ok: true })
    }
    if (reqUrl.pathname === '/api/discover/undiscard' && req.method === 'DELETE') {
      let body: Record<string, unknown>
      try {
        body = await readJsonBody()
      } catch {
        return sendJson(400, { error: 'invalid_json_body' })
      }
      const url = String(body.url ?? '')
      if (!url) return sendJson(400, { error: 'missing_url' })
      undiscardRelease(url)
      return sendJson(200, { ok: true })
    }

    if (reqUrl.pathname === '/api/discover/recommendations/progress' && req.method === 'GET') {
      const build = [...builds].at(-1)
      return sendJson(200, build ? { running: true, phase: build.phase, done: build.done, total: build.total } : { running: false })
    }
    if (reqUrl.pathname === '/api/discover/recommendations/stop' && req.method === 'POST') {
      for (const build of builds) build.stopped = true
      return sendJson(200, { ok: true })
    }

    if (reqUrl.pathname !== '/api/discover/recommendations' || req.method !== 'GET') return next()
    try {
      const result = await buildRecommendationsForCurrentTaste()
      res.statusCode = 200
      res.setHeader('Content-Type', 'application/json')
      res.end(JSON.stringify(result))
    } catch (err) {
      res.statusCode = 500
      res.setHeader('Content-Type', 'application/json')
      res.end(JSON.stringify({ error: 'recommendations_failed', message: String(err) }))
    }
  }
}
