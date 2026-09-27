# Discover Recommendation Memory V1

**Status: IMPLEMENTED.** No audio embeddings, no ML, no negative learning.
The only positive taste signal is a successful Bandcamp import. Ranking is
a transparent, explainable formula validated against real Bandcamp data
across three iterations before being wired into product code.

## Core rule

`source.ingest_method === 'bandcamp_import'` on a Track Registry entry IS
the positive taste signal — nothing more, nothing less. R4 already sets
this only after the audio file and its sidecar are both successfully
written to disk (`bandcampProxyPlugin.ts`'s `registerOne()`); a failed
import never creates a Registry entry at all, so there is nothing extra to
detect for "failure." No likes, no stars, no reject button, no manual
reference button exist anywhere in this system. If the user never
downloads a recommended track, nothing is inferred — absence of a
download is simply absence of a positive signal, never treated as
dislike.

## 1. Recommended-album graph — rejected by real audit

Bandcamp's "If you like X, you may also like" block (`recs-section
bc-recs`, `recommended-album footer-cc/footer-nn/footer-bcw`) was live-
audited this session. It is real and stable per page, but re-fetching it
across three different real release pages (Simon Vuarambon, Guy J,
Antrim) showed each returns a completely different, musically incoherent
set (trance, drum & bass, hip-hop-adjacent tracks) — it is Bandcamp's
generic daily editorial rotation with the page's own title interpolated
into a templated heading, not a real similarity relation. **No hop
traversal is built on it.** See git history / this doc's prior revisions
for the full audit trail (3 pages compared, re-fetch stability confirmed,
zero genuine relation found).

## 2. Audio embeddings — deferred, research-only

Discogs-EffNet was validated in an isolated WSL environment
(`docs/STYLE_SIMILARITY_VALIDATION_V1.md`, `research/style_similarity_validation_v1/`)
but that work is explicitly **not** part of this implementation and stays
isolated/archived. V1 recommendations use zero ML — a metadata-only,
explainable formula only.

## 3. Taste Memory

Derived, not duplicated, from Track Registry:

```ts
// frontend/devserver/trackRegistryStore.ts
listBandcampImportTasteEntries(doc) // filters ingest_method === 'bandcamp_import'
```

Registry remains the source of truth for `registryTrackId`, `sourceUrl`,
`artist`, `title`, `registeredAt`. Discover enriches this (real tags +
the Bandcamp account/subdomain the track came from) into a separate,
rebuildable, non-authoritative cache: `data/discover_taste_memory_cache.json`
(schema `discover_taste_memory_cache_v1`, keyed by `sourceUrl`). Track
Registry's own schema was not touched.

## 4. Useful-tag rule

`isUsefulTasteTag(tag, knownArtistNames)` (`frontend/devserver/discoverTasteMemory.ts`)
rejects: `"electronic"`, a small explicit geographic-tag set built from
tags actually observed in real research data (not a gazetteer), and any
tag that is literally a known artist's name (structural check against
real artist names on hand — this is what catches label-roster tags like
"john digweed"/"quivver" without a hand-maintained taxonomy). A taste
track with fewer than 2 useful tags contributes **no tag-weight signal**
— this is the exact, validated fix for a real failure found in testing:
Guy J's "On The Go" (hosted on Bedrock) has only `["united kingdom"]` as
its real Bandcamp tags, and without this rule that one geographic tag
inflated Bedrock's entire catalog via the publisher bonus alone. It may
still contribute artist/account evidence.

## 5. Candidate generation

Only verified real sources, dedup by canonical Bandcamp URL:
1. Discography of Bandcamp accounts represented in taste memory
   (`fetchDiscography`-equivalent, reusing the same extraction/cache
   machinery as `bandcampProxyPlugin.ts`).
2. Bandcamp's broad `electronic:new/top` discover feed (bounded pages).
3. Starter-profile accounts' discography, only while starter weight > 0.

**Not used**: the recommended-album block, recursive graph crawling, fan-
collector crawling, audio embeddings.

Bounded limits (`discoverRecommendationsPlugin.ts`): `MAX_TASTE_TRACKS=50`,
`MAX_RELEASES_PER_ACCOUNT=15`, `BROAD_DISCOVERY_PAGES=3`,
`ENRICH_BUDGET=120`, `ENRICH_CONCURRENCY=10`, `MAX_RECOMMENDATIONS=60`
(the UI paginates 16/page from that). Reuses `bandcampProxyPlugin.ts`'s
existing 10-minute upstream cache (same `getCached`/`setCached`,
`fetchWithOneRetry`) — no separate crawling infrastructure.

## 6. Starter profile (cold start)

Internal-only references — Simon Vuarambon, Guy J, Ezequiel Arias, Antrim
— never shown literally in normal UI. Weight:

```
starterWeight = max(0, 1 - realDownloadCount / 8)
```

At 0 real Bandcamp imports, starter tracks count as full (weight 1.0)
taste-memory entries; by 8 real imports they contribute nothing **and are
no longer even fetched** as a candidate source (`STARTER_DECAY_FULL_AT`
in `discoverTasteMemory.ts`).

## 7. Ranking

After `relevanceEngine.ts` (real product rules, unchanged, imported
directly — not duplicated) removes `NO_MATCH` candidates:

```
score = tagSupport + artistRepeatBonus + publisherRepeatBonus + multiPathBonus
tagSupport = Σ tasteTagWeight(tag) for shared useful tags
tasteTagWeight(tag) = weighted taste-track count with tag / total taste-track weight
```

No IDF, no pool-relative rarity, no `MIN_RECOMMENDATION_SCORE` — exactly
as validated. **`publisherRepeatBonus` and `multiPathBonus` require
`tagSupport > 0`**; `artistRepeatBonus` is independent of that gate. Every
constant (`ARTIST_BONUS_PER_WEIGHT_UNIT=1.0` capped at 3.0,
`PUBLISHER_BONUS_PER_WEIGHT_UNIT=0.5` capped at 2.0,
`MULTI_PATH_BONUS_PER_EXTRA_PATH=0.5`) was carried over unchanged from the
three-iteration validation in `research/discover_recommendation_memory_v1/`
— none were tuned during implementation.

## 8. Free/NYP

Unchanged: a plain client-side filter in `DiscoverView.tsx` over whichever
pool is displayed (search results or recommendations) — never a separate
algorithm or fetch.

## 9. `buildRecommendationsForCurrentTaste()`

`frontend/devserver/discoverRecommendationsPlugin.ts`, exposed as `GET
/api/discover/recommendations`. Runs the 11 documented steps (load taste
entries → enrich/cache → starter decay → candidate pool → enrich →
relevanceEngine filter → tag support → secondary bonuses → dedup → sort →
return) entirely server-side. Triggered only when the Discover screen
loads or the user clicks "Refresh recommendations" — never on every React
render. The API response is sanitized at the source: only
`id/title/artist/sourceUrl/tags/pricing/discoveredBy` are sent — no
score, no relevance status, no provenance ever reaches the browser (same
discipline as the research eval tool's blind mode).

## 10. UI simplification

**Removed/hidden from normal Discover**: the style-search seed-URL input,
"Try: Simon Vuarambon", "Find similar", "Show borderline matches
(REVIEW)" toggle, the relevance-status badge and style-score line on
cards. "Inspect a specific Bandcamp URL" was moved behind a collapsed
`<details>` "Advanced" disclosure rather than deleted.

**Remaining primary controls**: one search field, genre dropdown, Only
free/NYP $0 filter, Search / Recommended-for-you toggle buttons, Refresh
Collection, 16-card pagination (Previous / Page X of N / Next, unchanged
`pagination.ts`).

Search and Recommended-for-you share the exact same result-list, filter,
and pagination pipeline (`allResults`/`resultMode` state) — the user never
has to understand the underlying distinction technically; "Recommended
for you" simply loads automatically on mount and Search replaces it when
used.

## Limitations

- Only 1 real Bandcamp-imported track exists in the live Registry today
  (Villa La Angostura, from R2) — real validation this session ran at
  starter weight 88%, not yet at low starter influence. The decay curve
  is exercised in unit tests (`discoverTasteMemory.test.ts`) but not yet
  observed end-to-end with 8+ real imports.
- The geographic-tag suppression list is small and explicit by design; a
  genuinely new geographic tag not yet seen in real data would not be
  caught until observed and added.
- `data/discover_taste_memory_cache.json` never expires entries — correct
  for tags (they don't change), but means a stale `account` value would
  persist until the cache is manually cleared. Not a problem observed in
  practice yet.


## Amendment - one page of 8 per refresh (2026-09-20, design-v1)

"Recommended for you" is now one small batch per explicit refresh, not a
60-result feed. Limits live in `frontend/devserver/discoverRecommendationLimits.ts`
(they supersede the numbers above):
`MAX_RECOMMENDATIONS=8`, `BROAD_DISCOVERY_PAGES=1`, `ENRICH_BUDGET=24`,
`ENRICH_CONCURRENCY=4` (`MAX_RELEASES_PER_ACCOUNT=15` is unchanged - it only
caps candidates taken from one already-fetched discography page).

- Candidates are interleaved round-robin across sources (each followed account,
  each broad page) so the small enrichment budget covers all of them.
- Tracks shown by earlier refreshes (this dev-server run) are skipped, so
  Refresh brings new tracks; when that leaves < 8 and Bandcamp answered
  cleanly, the memory is cleared and the page rebuilt.
- Relevance rules, scoring, taste memory and the Registry are unchanged.
- The UI keeps the last batch while the page is open: returning to Discover
  does not fetch again; only Refresh does. A throttled (partial) batch is not
  kept.


## Amendment - load an album/EP from a link (2026-09-20, design-v1)

Discover has a "Paste a Bandcamp album / EP link" field + "Load tracks". It
replaces the current list with one card per track of that release:

- ONE upstream request (the release page, through the existing tralbum proxy
  and its 10-minute cache) instead of the ~30 a recommendations refresh needs.
  `BandcampDiscoveryProvider.inspectRelease()` / `buildReleaseTracks()`.
- Title/artist are the track's own; tags, price, artwork and relevance are the
  release's (Bandcamp prices the release). `sourceUrl` stays the release URL,
  so Open in Bandcamp, download and import behave as for any other card.
- In-app preview per track: `/api/discover/stream-audio?url=<release>&track=<n>`
  (new optional `track` param; without it the route behaves as before). Served
  from the same cached page, so listening costs no extra Bandcamp requests. A
  track without a public stream has no preview - never another track's audio.
- Artist / label pages and non-Bandcamp links are rejected with a clear
  message; a failed load keeps the current list.
