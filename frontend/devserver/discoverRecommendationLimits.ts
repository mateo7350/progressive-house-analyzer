// "Recommended for you" - request budget and result size (Discover).
//
// One refresh = one small batch: a single page of MAX_RECOMMENDATIONS tracks,
// enough to listen through and decide on before pressing Refresh again (which
// is the next request). Ranking/relevance/taste-memory math is NOT in here and
// is unchanged - this file only bounds how much work one refresh may do, and
// keeps successive refreshes from returning the same tracks.
//
// Before: 60 results, 3 broad pages, 120 enrichments at concurrency 10
// (100+ Bandcamp requests per refresh, which Bandcamp answers with 429).

export const MAX_TASTE_TRACKS = 50 // most recent real Bandcamp imports considered
export const MAX_RELEASES_PER_ACCOUNT = 15 // candidates taken from one account's discography (1 request per account)
export const BROAD_DISCOVERY_PAGES = 1 // broad "electronic" discover pages per sort (new + top = 2 requests)
export const ENRICH_BUDGET = 24 // max release pages fetched to enrich candidates in one refresh
export const ENRICH_CONCURRENCY = 4 // parallel release-page requests
export const MAX_RECOMMENDATIONS = 8 // one page

/** Round-robin merge: first item of every list, then the second of every
 * list, ... Keeps a small enrichment budget spread across all sources (each
 * followed account and the broad discover pages) instead of being spent
 * entirely on whichever source happens to come first. Duplicates (by `key`)
 * keep their first, i.e. earliest-round, position. */
export function interleaveRoundRobin<T>(lists: T[][], key: (item: T) => string): T[] {
  const out: T[] = []
  const seen = new Set<string>()
  const longest = Math.max(0, ...lists.map((l) => l.length))
  for (let i = 0; i < longest; i++) {
    for (const list of lists) {
      if (i >= list.length) continue
      const item = list[i] as T
      const k = key(item)
      if (seen.has(k)) continue
      seen.add(k)
      out.push(item)
    }
  }
  return out
}

/** Remembers which recommendations were already shown, so pressing Refresh
 * brings the NEXT tracks instead of the same top ones. Oldest entries fall
 * out once `capacity` is exceeded. In-memory only (resets with the dev
 * server); not a persisted store and never a source of truth. */
export class RecentlyShown {
  private urls: string[] = []
  private set = new Set<string>()
  constructor(private capacity = 200) {}

  has(url: string): boolean {
    return this.set.has(url)
  }
  get size(): number {
    return this.set.size
  }
  add(urls: string[]): void {
    for (const u of urls) {
      if (this.set.has(u)) continue
      this.set.add(u)
      this.urls.push(u)
    }
    while (this.urls.length > this.capacity) this.set.delete(this.urls.shift()!)
  }
  clear(): void {
    this.urls = []
    this.set.clear()
  }
}

/** Upper bound of Bandcamp requests one refresh can start (before the single
 * 429 retry each request may get): one discography page per account, the
 * broad discover pages (new + top), and the release pages enriched. The taste
 * enrichment of NEW Registry imports is extra but cached after its first run. */
export function maxRequestsPerRefresh(accountCount: number): number {
  return accountCount + 2 * BROAD_DISCOVERY_PAGES + ENRICH_BUDGET
}
