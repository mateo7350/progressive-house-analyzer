# Discover V2 — Functional Search Architecture

**Scope: Discover's search model only.** No changes to Prepare, Track
Registry (contracts or storage), Mix Trainer, Rekordbox, or the analysis
pipeline. No visual redesign beyond what the new controls/pagination
functionally require. Diagnosis + prototype run + implementation date:
2026-09-18.

**Superseded/updated by later work (same date, later in the same overall
effort) — see `docs/DISCOVER_RECOMMENDATION_MEMORY_V1.md`:**
- The "recommended-album" / "If you like X, you may also like" block
  discussed as a possible future signal in this document was **live
  audited and rejected**: it is Bandcamp's generic daily editorial
  rotation, not a real per-release similarity relation (confirmed via 3
  real release pages returning musically incoherent, mutually unrelated
  recommendation sets). No graph traversal was ever built on it.
- The Style Search UI described below (seed-URL input, "Try: Simon
  Vuarambon", "Find similar") has been **hidden from normal Discover UI**
  in favor of automatic Taste-Memory-based "Recommended for you"
  recommendations. The underlying `styleSearch()` method/module still
  exists and is still tested, just no longer surfaced in the normal
  product screen.
- Audio-embedding work (Discogs-EffNet) explored in a separate, later
  research track (`docs/STYLE_SIMILARITY_VALIDATION_V1.md`) is deferred
  and stays isolated/research-only — it is not part of any shipped
  Discover ranking.
- The only positive taste signal in the product today is a **successful
  Bandcamp import** (Track Registry `ingest_method === 'bandcamp_import'`)
  — see Discover Recommendation Memory V1 for the full, now-implemented
  ranking design.

---

## 1. Why V1's fix pass wasn't enough

The prior audit (`docs/DISCOVER_FUNCTIONAL_AUDIT_V1.md`) fixed real bugs
(genre options, multi-page fetch, keyword-vs-tags matching) but left the
underlying **search model** unchanged: literal keyword/tag substring
matching over a bounded pool, plus a separate "Find Free Matches" button
that was really just a second, deeper run of the same algorithm. That model
cannot answer "find music like Simon Vuarambon" — there is no keyword for
that. This phase redesigns the model itself.

## 2. Pagination

`PAGE_SIZE = 16` (4×4 grid), extracted into a pure helper
(`src/discover/pagination.ts::paginate()`), decoupled from the backend
pool: `search()`/`styleSearch()` still gather/rank an unbounded candidate
pool (currently up to `MAX_TOTAL_CANDIDATES=90` for direct search,
`STYLE_ENRICH_BUDGET=120` for style search); `DiscoverView.tsx` slices only
the current page client-side. Any filter change (new search, new style
search, toggling Free/NYP) resets `page` to 1. Boundary cases (0/1/16/17/
32/33 results) are unit-tested — see §14.

## 3. Bandcamp search capabilities (real, confirmed this session)

- `GET /api/discover/3/get_web?s=<sort>&g=<genre>&p=<page>&f=all&w=0` —
  public, keyless, confirmed live. `g` accepts **only** Bandcamp's ~22
  real top-level genre buckets (electronic, rock, metal, alternative,
  hip-hop-rap, jazz, experimental, punk, folk, pop, ambient, soundtrack,
  world, country, r-b-soul, reggae, classical, kids, comedy,
  spoken-word, blues, devotional, all). Any other value silently falls
  back to `all` — confirmed by live query, not assumed.
- `bandcamp.com/discover/<tag-slug>` pages carry a real `data-blob` with
  Bandcamp's full curated taxonomy (27 genres, 237 subgenres, custom
  tags) — but real subgenre vocabulary like "progressive house"/"deep
  house"/"organic house" **does not exist in that curated list at all**
  (only 24 subgenres exist under "electronic": house, electronica,
  downtempo, techno, electro, dubstep, beats, dance, idm, drum-bass,
  breaks, trance, glitch, chiptune, chillwave, dub, edm, instrumental,
  witch-house, garage, juke, footwork, vaporwave, synthwave). That
  vocabulary only exists as **freetext community tags on individual
  releases**.
- Attempted GET param guesses for subgenre/tag filtering (`t=`, `tag=`,
  `custom_tag=` with the resolved numeric tag id) were tried live and
  **confirmed not to work** (silently ignored). The real client-side
  filter mechanism for `/discover/<tag>` pages is XHR-hydrated and could
  not be captured without live browser DevTools — a genuine, stated
  limitation, not something worked around by guessing.
- Individual release ("tralbum") pages **do** expose real per-release
  freetext tags, via the same `/api/bandcamp-proxy/tralbum` proxy route
  already used for pricing. This is the only reliable source of
  progressive-house-level vocabulary, and is what both `search()` and
  `styleSearch()` are built on.
- "recommended-album" blocks on release pages were checked and are
  **generic Bandcamp editorial content** ("New & Notable" / "Bandcamp
  Weekly"), not per-release similarity — ruled out as a signal source.
- No confirmed keyless artist-name/full-text search API exists
  (`/api/band/3/search` requires a Bandcamp-issued `DevKey`, unchanged
  from the prior research doc). This is why Style Search requires a real
  Bandcamp URL as its seed, not a free-text artist name.

**Conclusion driving the design**: tag intelligence has to live in PHA's
own ranking layer over a broadly-fetched pool. Bandcamp cannot be asked
"give me progressive house" — it can only be asked for a genre bucket,
which PHA then re-ranks using real release tags.

## 4. Simon Vuarambon seed profile (real data)

His own Bandcamp `/music` page lists exactly 3 releases. Real tags (from
`tralbum`, lowercased):

| Release | Tags |
|---|---|
| Life Is My Teacher (Simon Vuarambon Remix) | deep house, electronic, house, progressive house, ambient, deep techno, melodic techno, buenos aires |
| Mars / DEC | deep house, electronic, house, ambient, deep techno, buenos aires |
| Morgana / Toscana / Kaskazi EP | deep house, electronic, house, melodic house & techno, ambient, deep techno, progressive, buenos aires |

Seed weights (`buildSeedProfile`, frequency across his 3 releases):
deep house=1, electronic=1, house=1, ambient=1, deep techno=1, buenos
aires=1, progressive house=0.33, melodic techno=0.33, melodic house &
techno=0.33, progressive=0.33. Every weight traces to a real release URL
in `sourceEvidence` — nothing invented.

## 5. Direct search (unchanged model, already fixed in V1)

`search(query, {tag, sort, includeReview})` — genre bucket sent to
Bandcamp, real per-release tags fetched for a multi-page pool
(`SEARCH_BROAD_PAGES=3`), `relevanceEngine.ts`'s fixed rule engine filters
to HIGH_MATCH/MATCH (+REVIEW if toggled), then `matchesKeyword()` matches
title/artist/tags. Free/NYP is **not** applied here (see §9). Validated
live this session: query `"deep"` / genre `electronic` → 85 candidates →
22 relevant → 8 keyword matches, including Simon's own 3 releases plus
genuinely deep-house-adjacent real tracks.

## 6. Style search (new — "find music like X")

`styleSearch(seedUrl, {tag, includeReview})` in
`src/discover/bandcampDiscoveryProvider.ts`:

1. Resolve the seed's own real releases (`fetchDiscography`, or treat
   `seedUrl` as a single release if it's already a valid release URL) and
   their real tags.
2. `buildSeedProfile('ARTIST', seedName, seedUrl, seedReleaseTags)` —
   pure, in `src/discover/styleSearch.ts` (§7).
3. Gather a candidate pool: the seed's own releases (`seed-artist`,
   excluded from final output — recommending an artist their own tracks
   back isn't discovery) + the existing trusted label seeds' discography
   (`seed-label:<url>`, capped at `STYLE_RELEASES_PER_LABEL_SEED=15`
   releases each) + `STYLE_BROAD_PAGES=3` pages of broad discovery in
   `filters.tag || 'electronic'`.
4. Enrich (fetch tags+pricing) up to `STYLE_ENRICH_BUDGET=120`
   candidates, concurrency-bounded — seed/label-ecosystem candidates are
   never truncated; only the broad-discovery overflow is capped.
5. Rank via `rankStylePool()` (§7), excluding the seed's own release URLs.
6. Return `{results, seedProfile: {seedName, seedType, topTags}, diagnostics}`.

**Known limitation found during live validation (§13)**: exclusion of the
seed's own tracks is done by URL, scoped to the seed-artist's own
discography page. A different release by the same artist reachable via a
*different* seed (e.g. found through a trusted label's discography) is
not excluded — in the live run, "Afrika / Meco / Oasis" by Simon
Vuarambon himself surfaced via `seed-label:moments4.bandcamp.com`. This
is arguably still valid (it's a real release not on his own page), but is
flagged here as a known edge case, not silently hidden.

## 7. Style ranking (`src/discover/styleSearch.ts`, pure, no fetch)

- `seedTagWeight(tag)` = fraction of the seed's own releases carrying
  that tag (0..1) — "how core is this tag to the seed."
- `poolIdf(tag)` = `log((poolSize+1)/documentFrequency)`, computed over
  the **current candidate pool**, not a fixed global vocabulary — a tag
  on almost every pool candidate (typically "electronic") is genuinely
  generic *for this particular search* and scores near zero; a tag on
  only a few candidates (e.g. "deep techno") scores high, without a
  hand-maintained tag-importance table.
- `score(candidate) = Σ seedWeight(tag) × poolIdf(tag)` over shared tags,
  plus a small `ecosystemBonus` (2 for the seed-artist's own ecosystem
  [pre-exclusion], 1 for a trusted-label seed) — being on the same label
  is itself a real signal, independent of tag overlap.
- Every score is explainable: `matchedTags` names each contributing tag
  and its exact contribution — never a black-box number.
- `MIN_STYLE_SCORE = 3.0` — **explicitly provisional**, tuned against one
  real prototype run (§13), not a derived constant. Flagged as an open
  question for revision once more real seeds have been validated the
  same way.
- No ML, no embeddings — deliberately, per the constraint that a
  metadata-explainable ranker had to be tried first.

## 8. Style ranking validation (real prototype, before wiring)

A throwaway prototype (`style_search_prototype2.mjs`, bounded to 120
enrichments, concurrency 10) run against real Simon Vuarambon data
produced pool=313 raw / 117 enriched. Qualitative read of the top 20:
ranks 1-3 were Simon's own releases (later excluded from output by
design), ranks 4-15 were genuinely plausible progressive/deep-house/
techno-adjacent real releases (score 2.07-6.17, including real
Moments-label releases), ranks 16-20 were weak (score ~1.99, matched
only on "electronic"+"ambient", included chiptune/footwork/minimal-techno
tracks that don't resemble the target style). This qualitative gap is
what justified `MIN_STYLE_SCORE`.

## 9. Free/NYP — consolidated into a plain client-side filter

Removed from `DiscoverySearchFilters` and from the provider interface
entirely. `DiscoverView.tsx` applies it directly to whichever pool is
currently displayed (`search()` or `styleSearch()` results):
`allResults.filter(r => r.pricing.status === 'FREE_NYP')`, composing with
either mode with no re-fetch. Confirmed live: toggling it against the
`styleSearch('simonvuarambon...')` run above (0 FREE_NYP in that real
snapshot — a real finding about current Bandcamp inventory, not a bug)
correctly narrowed to an empty, correctly-labeled result set.

## 10. Button decisions

| Button | Decision | Reasoning |
|---|---|---|
| **Find Free Matches** | **REMOVED**, replaced by Style Search UI (seed-URL input + "Find similar" + "Try: Simon Vuarambon") | It was really "run the same algorithm deeper hoping for a free hit" — a workaround for Free/NYP not being a composable filter. Now Free/NYP composes with any result set, and the actual gap it was patching (no similarity search) is filled by Style Search. |
| **Refresh Collection** | **KEEP, relabeled** "Refresh Collection (what do I already own?)" with a tooltip | Genuinely distinct: checks Subsonic-owned status of the currently shown results. No overlap with search itself. |
| **Show REVIEW** | **KEEP, relabeled** "Show borderline matches (REVIEW)" with a tooltip explaining what REVIEW means | The old label ("Show REVIEW") assumed the user already knew the internal relevance-status vocabulary. Behavior unchanged. |
| **Only free / NYP $0** | **KEEP**, now documented as instant/client-side in its tooltip | No longer triggers a fetch — see §9. |

## 11. Expected search pool

- Direct search: up to `MAX_TOTAL_CANDIDATES=90` raw candidates per query
  (3 broad pages + trusted seeds), independent of the 16-per-page UI cap.
- Style search: up to ~100-300 raw candidates gathered (seed + label
  ecosystems + 3 broad pages), enriched up to `STYLE_ENRICH_BUDGET=120`,
  then filtered by `MIN_STYLE_SCORE` — live run against Simon Vuarambon
  returned 9 candidates above threshold from a 105-candidate enriched
  pool (see §13's real numbers).

## 12. Caching

No new caching layer was added this phase. Both `search()` and
`styleSearch()` reuse the exact same proxy routes
(`/api/bandcamp-proxy/{discover,discography,tralbum}`) that
`devserver/bandcampProxyPlugin.ts` already caches (10-minute TTL,
one-retry-on-429) from the prior Discover work — style search's larger
pool does not need a separate ephemeral cache because it is bounded
(§6/§11) and hits the same already-cached proxy layer; repeat style
searches against the same seed within the TTL window reuse cached
discography/tralbum responses for free. `StyleSeedProfile` itself is
never persisted (not written to Track Registry or disk) — it is rebuilt
per search, in memory, from real fetched data each time.

## 13. Real end-to-end validation (isolated `vite --port 5192`, live data)

Ran the actual compiled `BandcampDiscoveryProvider` (not a mock) against
live Bandcamp data through the same devserver proxy the real app uses:

- `styleSearch('https://simonvuarambon.bandcamp.com/', {tag: 'electronic'})`:
  seed profile built from 3 real releases / 10 real tags; pool=102
  gathered, 105 enriched, 9 ranked above `MIN_STYLE_SCORE`. Top result:
  "DECIMA" by Nørbak (score 6.54, matched on deep techno+ambient+
  electronic) — genuinely techno/deep-house-adjacent. Full top-9 list
  qualitatively resembles the target style (deep house, dub techno,
  minimal house, deep techno) — no obviously unrelated genres leaked
  through.
- `search('deep', {tag: 'electronic'})`: 85 candidates → 22 relevant → 8
  keyword matches, correctly including Simon's own 3 real releases.
- Free/NYP composition confirmed against the style-search result set.

## 14. Tests

`frontend/tests-manual/styleSearchAndPagination.test.ts` (20 tests, pure,
no network — same manual `tsc`→CommonJS→`node` pattern as every other
test file in this repo, since there is no JS/TS test framework):
- Style search: seed-profile weight extraction (incl. normalization,
  empty-seed edge case), pool specificity (generic tag → near-zero,
  specific tag → high, absent tag → zero/no NaN), scoring +
  explainability (only shared tags counted, each explained), ecosystem
  bonus ordering (artist > label > none), full ranking (generic-tag-only
  candidates correctly excluded below `MIN_STYLE_SCORE`, a genuinely
  specific match survives, pure filler never ranks), sort order + input
  immutability.
- Pagination: 0/1/16/17/32/33-result boundary cases, out-of-range page
  clamping.

`frontend/tests-manual/discoverFilters.test.ts` (23 tests, pre-existing,
re-run this phase to confirm no regression from the `search()`/
`DiscoverySearchFilters` changes) — all still pass.

Full Python suite (`python -m unittest discover -s tests -v`): 117 tests,
0 failures (no Python files touched this phase, run purely as a
regression guard).

## 15. Files modified/added

- `src/discover/styleSearch.ts` — **new**, pure ranking module.
- `src/discover/pagination.ts` — **new**, pure pagination helper.
- `src/discover/discoveryProvider.ts` — `DiscoveryResult` gained
  `styleScore`/`styleMatchedTags`; `DiscoverySearchFilters` lost
  `nameYourPriceOnly`; `findFreeMatches` replaced by `styleSearch` in the
  `DiscoveryProvider` interface and `MockDiscoveryProvider`.
- `src/discover/bandcampDiscoveryProvider.ts` — `findFreeMatches()`
  replaced by `styleSearch()`; `search()` no longer applies Free/NYP.
- `src/discover/DiscoverView.tsx` — pagination state/controls, Style
  Search UI (seed URL input, Find similar, Try: Simon Vuarambon, seed
  profile display, per-card why-matched line), Free/NYP moved to a plain
  derived filter, Find Free Matches button removed, button labels/
  tooltips per §10.
- `frontend/tests-manual/styleSearchAndPagination.test.ts` — new tests.

## Confirm

- No changes to Prepare, Mix Trainer, Rekordbox, or Track Registry
  (schema, storage, or access-layer contracts).
- No changes to the analysis pipeline.
- No visual redesign beyond what the new controls (pagination, style
  search input, button relabeling) functionally required — same
  component structure, same theme tokens (`colors`, `buttonPrimary`,
  `inputStyle`), no new styling system.
