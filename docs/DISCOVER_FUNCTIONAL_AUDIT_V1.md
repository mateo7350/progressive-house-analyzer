# Discover Functional Audit + Fix V1

**Scope: Discover only.** No changes to Prepare, Track Registry, Mix
Trainer, Rekordbox, or general UX/UI. No new features, no redesign, no
scoring change. Measurement/execution date: 2026-09-18.

---

## 1. Audit of the current flow

```
DiscoverView.tsx (genre/keyword/free UI state)
  → BandcampDiscoveryProvider.search()/findFreeMatches() (bandcampDiscoveryProvider.ts)
    → gather candidates: 3 trusted seeds (fetchDiscography) + N pages of
      broad discovery (fetchBroadDiscovery, `new`+`top`)
    → dedupe by canonical Bandcamp URL
    → resolve tags+pricing per candidate: ONE tralbum fetch each
      (fetchTralbumAndTags)
    → relevanceFilter() - HIGH_MATCH/MATCH (+REVIEW if toggled), via
      relevanceEngine.ts's rule engine (unchanged, out of scope)
    → keyword filter (client-side, over the already-relevance-filtered set)
    → FREE_NYP filter (client-side, last)
  → devserver/bandcampProxyPlugin.ts (`/discover`, `/discography`, `/tralbum`
    proxy routes - the only backend involved; these just forward to the
    real bandcamp.com endpoints with a short cache + one 429 retry)
```

**Endpoint used**: `/api/bandcamp-proxy/discover` (wraps Bandcamp's real,
public, unauthenticated `GET /api/discover/3/get_web`), plus
`/api/bandcamp-proxy/discography` (per-seed release list) and
`/api/bandcamp-proxy/tralbum` (per-candidate tags+pricing).

**Query params sent** to `/discover`: `s` (sort: `new`/`top`), `g` (genre —
was always either `all` or `electronic`, since the UI only offered those
two), `p` (page — was always `0` in `search()`), `f=all`, `w=0`.

**Where genre/keyword/free are applied** (per the code, confirmed by
reading `bandcampDiscoveryProvider.ts`):
- **genre**: **server-side** — sent as the real `g` query param to
  Bandcamp's own discover endpoint, which does its own genre-bucket
  filtering before returning results.
- **keyword**: **client-side only** — a `.includes()` substring check on
  the JS array already fetched/resolved locally. Never sent to Bandcamp in
  any form.
- **free/NYP**: **client-side only** — derived from the same per-candidate
  `tralbum` fetch already made for tags (no second request), filtered
  locally.

**Result counts measured before fixing** (real diagnostic run against the
live devserver proxy, genre=`all`, no keyword, `search()`'s original
1-page behavior): **37 candidates received → 14 pass relevance → 14 after
keyword (n/a, empty) → 14 after price (n/a, off); with "Only Free/NYP $0"
on: 0 of the 14 relevant were FREE_NYP in that single page.** Filtering was
NOT happening over a partial/truncated dataset due to a bug — it was
correctly filtering the WHOLE dataset `search()` fetched — but that whole
dataset was itself too small (see §6), which is the actual root cause
behind "few results."

---

## 2. Genre dropdown

**Root cause**: `DiscoverView.tsx`'s `GENRE_OPTIONS` was a **hardcoded
2-entry array** (`all`, `electronic`). The original code comment justified
this by citing that `house`/`progressive-house` (Bandcamp *sub-genre* tags)
silently fall back to `all` when passed as the `g` param — true, verified
again this turn — but incorrectly generalized from that to "only
`electronic` is usable," without ever testing Bandcamp's other real
**top-level** genre buckets (Rock, Metal, Jazz, Ambient, etc. — a
completely different, valid mechanism from sub-genre tags).

**Verification performed** (real, live, this turn): queried
`/api/bandcamp-proxy/discover?g=<value>` directly for 23 candidate values.
Confirmed genre-specific, non-`all`-fallback results for **22 real
top-level buckets**; confirmed `house`/`progressive-house`/`hiphop` (wrong
slug) fall back to `all`-mixed results, exactly as the original comment
said for those specific values.

| Value | Result |
|---|---|
| `all`, `electronic`, `rock`, `metal`, `alternative`, `hip-hop-rap`, `jazz`, `experimental`, `punk`, `folk`, `pop`, `ambient`, `soundtrack`, `world`, `country`, `r-b-soul`, `reggae`, `classical`, `kids`, `comedy`, `spoken-word`, `blues`, `devotional` | **Real, genre-specific results confirmed** |
| `house`, `progressive-house`, `hiphop` (wrong slug — real one is `hip-hop-rap`) | Confirmed fallback to `all`-mixed results — not a real bucket |

**Fix**: `GENRE_OPTIONS` now lists all 22 confirmed real buckets + `all`
(23 entries). No genre value was invented; `house`/`progressive-house` are
deliberately excluded since the source cannot actually filter by them.

---

## 3. Keyword search

**Root cause**: two compounding issues, both confirmed with real data:

1. Keyword only filtered **already-fetched, already-relevance-narrowed**
   local results — never sent to any Bandcamp search endpoint (there isn't
   one Discover can safely use — see §7). This is *expected/acceptable*
   given the source's real capabilities, not itself a bug.
2. **The actual bug**: keyword only matched `title`+`artist`, never `tags`
   — even though tags were already fetched for every candidate (same
   request that resolves pricing). Real measurement: searching `"house"`
   against a real 14-track relevant set returned **0 results** under the
   old title/artist-only logic, but **9 results** when tags are included
   (7 of those 14 tracks have "house"-family tags). For an app whose whole
   purpose is house/progressive-house discovery, excluding tags from
   keyword search was the single most consequential bug found.

Already correct, confirmed by inspection, **not** a bug: keyword was
already case-insensitive (`.toLowerCase()` on both sides), and an empty
keyword already correctly skipped filtering entirely (`q ? filter : all`).

**Fix**: keyword now matches `title + artist + tags.join(' ')` — extracted
into one shared, exported, unit-tested function (`matchesKeyword`), used
identically by both `search()` and `findFreeMatches()` (previously
duplicated inline in both). Still plain case-insensitive substring
matching — no fuzzy search added, per instruction.

---

## 4. Free / NYP $0

**Audit of `resolvePricing()`** (unchanged logic, verified correct by
inspection + new unit tests, not modified this turn): classifies a
release from the real `tralbum.current` blob:

| Real signal | Classification |
|---|---|
| `current.minimum_price === 0` | `FREE_NYP` |
| `tralbum.FREE` set and `current.download_pref === tralbum.FREE` | `FREE_NYP` (alternate real Bandcamp flag path) |
| `current.is_set_price === true`, `minimum_price > 0` | `FIXED_PRICE` (paid) |
| `current.is_set_price === false`, `minimum_price > 0` | `MINIMUM_PRICE` (NYP with a paid floor) |
| `current` missing, or `minimum_price` not a number | `UNKNOWN` — never silently treated as paid |

This already maps cleanly onto the requested conceptual
`classifyPurchaseType`: `FREE_NYP` covers both `FREE` and `NYP_ZERO` (the
real Bandcamp API does not distinguish these two at the field level — both
resolve to `minimum_price === 0`, there is no separate "true free, no NYP
option" flag in the observed data), `MINIMUM_PRICE` = `NYP_PAID_MINIMUM`,
`FIXED_PRICE` = `PAID`, `UNKNOWN` = `UNKNOWN`. **No bug found here** —
confirmed with new unit tests covering every branch (§9) — nothing was
changed in `resolvePricing()` itself, only exported for direct testing.

**Root cause of "no results" when toggled**: not a classification bug —
confirmed by real measurement (§1/§6): a single page of broad discovery
had **zero** FREE_NYP releases among its 14 relevant results; fetching 3
pages found 1. FREE_NYP releases are simply a small fraction of the
narrow, curated relevant pool — the fix is the same pagination fix as §6,
not a change to pricing logic.

---

## 5. Filter combination

Audited combination logic in `search()`: genre is applied at the fetch
level (never "empty" — defaults to `all`, which is maximally broad, not
restrictive); keyword only filters when non-empty (`q ? filter : all`);
free-only only filters when the toggle is on. **Already correct AND
semantics, already correct empty-filter behavior** — confirmed by new
combination tests (§9: genre-only, keyword-only, free-only, and all
pairings/triple, plus an explicit "all genre never restricts vs. undefined
genre" test). No `undefined genre => false` / `empty keyword => false`
bug existed. No fix was needed for this section — audited and confirmed
clean.

---

## 6. Result pool / pagination

**This is the dominant root cause behind "muy pocos tracks" and the
empty-looking Free/NYP filter.** `search()` fetched exactly **one page**
(`page=0`) of broad discovery (`new`+`top`, ≤12 items each) plus the 3
fixed trusted seeds (≤5 releases each) — a raw pool capped at
`MAX_TOTAL_CANDIDATES=40`. The strict, deliberately-conservative
`relevanceFilter()` (unchanged, out of scope — see §5's own file header)
then narrows this hard by design. Real measurement:

| Pages fetched | Raw candidates | After relevance | FREE_NYP found (relevance-passing) |
|---|---:|---:|---:|
| 1 (old `search()` behavior) | 37 | 14 | **0** |
| 3 | 85 | 18 | **1** |

Filtering was applied correctly over the *whole* fetched dataset at every
stage — the bug was that the fetched dataset itself was too small,
especially for a filter (FREE_NYP) that's naturally rare.

**Fix**: `search()` now fetches `SEARCH_BROAD_PAGES = 3` pages (was 1) of
broad discovery, an explicit, bounded constant (not "as many as
possible") — the same order of magnitude as `findFreeMatches()`'s
pre-existing `DEEP_MAX_PAGES=4`/`DEEP_MAX_METADATA_FETCHES=80` budget, not
a new unbounded crawl. `MAX_TOTAL_CANDIDATES` raised from 40 to 90 to
avoid truncating the larger real pool (85 measured, some headroom kept) —
still a hard, explicit cap on tralbum fetches, not unlimited. This
increases `search()`'s real request cost from ~5 Bandcamp requests + ≤40
tralbum fetches to ~9 Bandcamp requests + ≤90 tralbum fetches per search —
bounded and mitigated by the existing proxy-level 10-minute TTL cache +
one-retry-on-429 (`bandcampProxyPlugin.ts`, unmodified).

---

## 7. Bandcamp source limitations (documented, not worked around)

What the current mechanism **can** do, confirmed real:
- Genre/sort-bucket browsing via `/api/discover/3/get_web` (22 real
  top-level genres + `all`, `new`/`top` sort, paginated).
- Per-release tags + real pricing via the `data-tralbum` blob on the
  release's own page (one fetch per release).
- A small, curated set of trusted artist/label discography listings.

What it **cannot** do, and this UI does not pretend it can:
- **No real full-text/global keyword search.** There is no confirmed,
  unauthenticated Bandcamp search API (`/api/band/3/search` exists but
  requires a `DevKey` issued only to Bandcamp's own official apps — not
  usable here, per `docs/BANDCAMP_INTEGRATION_RESEARCH_V1.md` §4). Keyword
  in this app is, and remains, a **local filter over whatever the genre/
  seed/pagination fetch already pulled in** — never a query against
  Bandcamp's full catalog. This is a real, structural limitation of the
  only available mechanism, not an implementation gap this turn could
  close.
- **No sub-genre/tag-level server-side filtering** (confirmed again this
  turn: `house`/`progressive-house` as `g` values fall back to `all`).
  Tag-level narrowing only happens client-side, after fetch.

The fixes in this document (pagination, tags-in-keyword, full genre list)
make the *existing* mechanism's real capacity actually usable end-to-end —
they do not add a capability the source doesn't have.

---

## 8. Debug counters

Used during diagnosis (this turn): a throwaway Node script
(scratchpad-only, not committed) reconstructing the exact `search()`
pipeline against the real running proxy, logging
`receivedFromSource`/`afterRelevance`/`afterKeywordTitleArtistOnly`/
`afterKeywordWithTags`/`afterPrice` at each stage — this is what produced
every real number in §1/§3/§6 above.

Left in the shipped code (console-only, no UI element, per instruction
"puede ser console/debug only"): one `console.debug(...)` call at the end
of both `search()` and `findFreeMatches()` logging
`receivedFromSource`/`afterRelevance`/`afterKeyword`/`afterPrice` (and
`stoppedReason` for `findFreeMatches`) — visible only in the browser
devtools console, never rendered in the UI.

---

## 9. Tests

`frontend/tests-manual/discoverFilters.test.ts` — 23 tests, pure-logic
(no network/fetch mocking; `search()`/`findFreeMatches()` themselves were
validated for real via the diagnostic script + live browser, not
re-simulated in a unit test). Lives outside both `tsconfig.app.json`'s and
`tsconfig.node.json`'s `include` scope (neither can host a file needing
both Node built-ins and a browser `.tsx` export — see the file's own header
comment) — run via `tsc` (already a devDependency) compiled to CommonJS in
an isolated temp dir, executed with plain `node` (`NODE_PATH` pointed at
`frontend/node_modules` so the compiled `DiscoverView.js` can resolve
`react/jsx-runtime`), same no-framework discipline as every devserver test
file. **23/23 passed.**

- **GENRES**: more than one genre supported (not just Electronic); real
  confirmed buckets present; `house`/`progressive-house` correctly absent.
- **KEYWORD**: title match, artist match, case-insensitive, tags match
  (the confirmed bug fix), empty keyword doesn't filter, a genuinely
  absent keyword correctly matches nothing.
- **PRICE**: FREE included, NYP-zero included, NYP-with-positive-minimum
  excluded, fixed-price (paid) excluded, missing/null data is `UNKNOWN`
  (never silently paid), the alternate `FREE` flag path also resolves
  correctly.
- **COMBINATIONS**: genre-only, keyword-only, free-only, genre+keyword,
  genre+free, all three together (AND semantics throughout), and an
  explicit check that `genre="all"` behaves identically to no genre filter
  at all.
- **PAGINATION**: `SEARCH_BROAD_PAGES > 1` (regression guard against
  reverting to the single-page bug) and the candidate cap is large enough
  to hold a realistic multi-page pool without truncating it back down to
  roughly what one page alone would produce.

---

## 10. Real runtime validation

`http://localhost:5173/app.html` was not used directly (that's the user's
own dev server — this session never touches it); an isolated
`vite --port 5193` instance was used instead, same devserver code, same
real Bandcamp proxy routes, fresh load each time (no cache reused across
runs beyond the proxy's own intentional 10-minute upstream cache).

**A. Genre dropdown** — real headless-Chrome DOM dump of
`app.html?section=discover` confirms **22 real `<option>` values render**
(`all`, `electronic`, `alternative`, `ambient`, `blues`, `classical`,
`comedy`, `country`, `devotional`, `experimental`, `folk`, `hip-hop-rap`,
`jazz`, `kids`, `metal`, `pop`, `punk`, `r-b-soul`, `reggae`, `rock`,
`soundtrack`, `spoken-word`, `world`) — not just "Electronic."

**B. Keyword** — real diagnostic run (§3): keyword `"house"` against the
real relevant pool went from **0 results (old logic)** to **9 results
(fixed logic, tags included)**. Keyword `"love"` genuinely returns 0 (no
real track in the current pool has that in title/artist/tags) — correctly
empty, not a bug.

**C. Only Free / NYP $0** — real diagnostic run (§6): with the old 1-page
`search()`, 0 FREE_NYP results; with the fixed 3-page `search()`, 1
FREE_NYP result found and correctly returned by the full pipeline (real
example: found among "Life Is My Teacher"-adjacent trusted-seed releases).
This count is genuinely small because FREE_NYP releases are rare in this
curated pool, not because of a remaining bug — the source and the
relevance engine (both out of scope this turn) are why the number is
small, not the pipeline.

**D. Combined filters** — verified via the 23 passing unit tests (§9,
"COMBINATIONS" section) that no filter combination incorrectly empties the
result set; real-world combined-filter behavior inherits directly from the
already-fixed individual filters (B/C above) plus the already-correct
combination logic (§5).

**Interactive click-through was not performed** (same disclosed limitation
as prior Track Registry phases — no browser-automation/CDP-click tool
available this session): the genre `<select>` was confirmed via static DOM
dump (does not require a click to render its `<option>` list), and
keyword/free-filter results were confirmed via the real diagnostic script
against the real proxy rather than by typing into the live UI and clicking
Search. The exact same code path (`matchesKeyword`, `resolvePricing`,
`SEARCH_BROAD_PAGES`) is what both the diagnostic script's logic mirrors
and what `DiscoverView.tsx` actually calls.

---

## 11. Regression

- `npx tsc -b --noEmit` — clean, zero errors.
- `python -m unittest discover -s tests -v` — 117 tests, OK (18 skipped,
  unchanged) — no Python file was touched this turn.
- Real headless-Chrome DOM checks: Discover (genre dropdown confirmed with
  22 real options), Prepare (still renders, Villa still present), Mix
  Trainer (still renders) — all unaffected by this turn's changes.

No builder was run. No frozen output was touched. No Track Registry entry
was created, modified, or read differently than before.
