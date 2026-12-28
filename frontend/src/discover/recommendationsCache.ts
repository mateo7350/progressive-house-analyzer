// Shared cache for /api/discover/recommendations - so the "Recommended for you" batch can start loading the
// moment the app opens (AppShell.tsx prefetches it once, before the user ever clicks Discover), and so revisiting
// Discover later never re-fetches, only an explicit Refresh does. A plain module-level cache (not React state):
// DiscoverView itself still fully unmounts/remounts when you navigate away and back (same as every other section,
// no router - see AppShell.tsx), so anything that needs to survive that has to live outside the component, the
// same way this file's `cached`/`inFlight` already did before this was pulled out as its own module.
import type { DiscoveryResult, SearchProgress } from './discoveryProvider'
import { apiFetchJson, apiTry } from '../api/client'
import { DiscardResultSchema, RecommendationsErrorSchema, RecommendationsProgressSchema, RecommendationsSchema, type RecommendationApiResult } from '../api/discoverSchemas'
import { T } from '../texts'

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
    waveformPath: r.waveformPath,
    relevanceStatus: 'MATCH', // already passed relevanceEngine server-side; badge is not shown in normal UI
    relevanceReasons: [],
  }
}

export interface RecommendationsBatch {
  results: DiscoveryResult[]
  partial: boolean
  /** When this list was put together. */
  at: number
  /** Bandcamp asked to slow down (and for how long, when it said so). */
  rateLimited: boolean
  retryAfterSeconds?: number | undefined
  /** «Parar» was pressed: what there is is what had been looked at until then. */
  stopped: boolean
}

let cached: RecommendationsBatch | null = null
let inFlight: Promise<RecommendationsBatch> | null = null

async function fetchRecommendations(): Promise<RecommendationsBatch> {
  const res = await apiFetchJson('/api/discover/recommendations')
  if (!res.ok) throw new Error(RecommendationsErrorSchema.safeParse(res.json).data?.error || T.discover.recommendationsCache.noSePudieronCargarLas(res.status))
  const body = RecommendationsSchema.parse(res.json)
  const results = body.recommendations.map(toDiscoveryResult)
  const partial = (body.diagnostics?.upstreamFailures ?? 0) > 0
  return {
    results, partial, at: Date.now(), stopped: body.stopped === true,
    rateLimited: (body.diagnostics?.rateLimited ?? 0) > 0, retryAfterSeconds: body.diagnostics?.retryAfterSeconds || undefined,
  }
}

/** How far the server has got putting the list together; null when nothing is under way or it does not answer. */
export async function recommendationsProgress(): Promise<SearchProgress | null> {
  const r = await apiTry('/api/discover/recommendations/progress', RecommendationsProgressSchema)
  if (!r.ok || !r.data.running || !r.data.phase || !r.data.total) return null
  return { phase: r.data.phase, done: r.data.done ?? 0, total: r.data.total }
}

/** «Parar»: the server asks Bandcamp for nothing more. */
export function stopRecommendations(): void {
  void apiTry('/api/discover/recommendations/stop', DiscardResultSchema, { method: 'POST', body: {} })
}

/** The last successfully-cached batch, if any - null before the first load finishes (or after a partial/throttled
 * one, which is deliberately not worth caching: the next visit should be free to try again, not stuck showing a
 * half-empty list forever). */
export function getCachedRecommendations(): RecommendationsBatch | null {
  return cached
}

/** Returns the cached batch immediately if there is one; otherwise starts (or joins an already-running) fetch.
 * `force` bypasses the cache for an explicit "Refresh recommendations" click - it always starts a fresh request,
 * even if one is already in flight or a batch is already cached. */
export function loadRecommendations(force = false): Promise<RecommendationsBatch> {
  if (!force && cached) return Promise.resolve(cached)
  if (!force && inFlight) return inFlight
  const p = fetchRecommendations()
    .then((batch) => {
      cached = batch.partial || batch.stopped ? null : batch
      return batch
    })
    .finally(() => {
      if (inFlight === p) inFlight = null
    })
  inFlight = p
  return p
}

/** Fire-and-forget: called once from AppShell.tsx on app mount, so the batch is already cached (or in flight) by
 * the time the user actually opens Discover - DiscoverView's own load then just joins/reads this instead of
 * starting a second, redundant request. Errors are swallowed here; DiscoverView surfaces them itself when it
 * awaits the same loadRecommendations() call and gets the rejection. */
export function prefetchRecommendations() {
  void loadRecommendations().catch(() => {})
}
