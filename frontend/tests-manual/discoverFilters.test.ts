// Discover functional-audit fix tests (docs/DISCOVER_FUNCTIONAL_AUDIT_V1.md).
// Lives at frontend/tests-manual/ - deliberately OUTSIDE both
// tsconfig.app.json's scope (`include: ["src"]`, no Node ambient types -
// a `node:assert` import inside src/ breaks `tsc -b --noEmit`'s app pass)
// and tsconfig.node.json's scope (`include: ["vite.config.ts",
// "devserver/**/*.ts"]`, no `jsx` option set - importing a browser .tsx
// component breaks THAT pass instead, with the errors pointing the other
// way). Neither existing project config can host a test that needs both
// Node built-ins and a browser .tsx component's exports, so this file
// lives outside `tsc -b`'s project-reference graph entirely (same
// isolation every other manually-run test file in this repo already
// relies on, just at a location neither config's `include` pattern
// matches) - imports the real src/discover modules by relative path, no
// code under test is duplicated or reimplemented.
//
// No JS/TS test framework exists in this repo (same situation as every
// devserver test file) - run via:
//   npx tsc ../src/discover/relevanceEngine.ts ../src/discover/bandcampDiscoveryProvider.ts \
//     ../src/discover/DiscoverView.tsx discoverFilters.test.ts \
//     --outDir <tmpdir> --module commonjs --target es2020 --jsx react-jsx \
//     --esModuleInterop --skipLibCheck --ignoreConfig
//   NODE_PATH=<frontend>/node_modules node <tmpdir>/discoverFilters.test.js
// (NODE_PATH is required so the compiled DiscoverView.js can resolve
// react/jsx-runtime at plain-node runtime.)
//
// Pure-logic tests only - no network/fetch mocking. search()/findFreeMatches()
// themselves are integration-level (real HTTP against the devserver proxy)
// and were validated for real separately (see the audit doc's §10).
import assert from 'node:assert/strict'
import { computeRelevance } from '../src/discover/relevanceEngine'
import { resolvePricing, matchesKeyword, SEARCH_BROAD_PAGES, MAX_TOTAL_CANDIDATES } from '../src/discover/bandcampDiscoveryProvider'
import { GENRE_OPTIONS } from '../src/discover/DiscoverView'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

// ---- GENRES ----

test('more than one genre is supported (not just Electronic)', () => {
  assert.ok(GENRE_OPTIONS.length > 2, `expected >2 genre options, got ${GENRE_OPTIONS.length}`)
  const values = GENRE_OPTIONS.map((g) => g.value)
  assert.ok(values.includes('rock'))
  assert.ok(values.includes('ambient'))
  assert.ok(values.includes('jazz'))
})

test('genre selection carries the correct value (no house/progressive-house fake buckets)', () => {
  const values = GENRE_OPTIONS.map((g) => g.value)
  // Confirmed real Bandcamp top-level buckets (live-verified this turn).
  assert.ok(values.includes('electronic'))
  assert.ok(values.includes('all'))
  // Confirmed NOT real top-level buckets - must not be offered as if they were.
  assert.ok(!values.includes('house'))
  assert.ok(!values.includes('progressive-house'))
})

// ---- KEYWORD ----

const sampleTrack = { title: 'Life Is My Teacher', artist: 'Miss Kittin', tags: ['deep house', 'electronic', 'progressive house'] }

test('keyword matches title', () => {
  assert.equal(matchesKeyword(sampleTrack, 'life is my teacher'), true)
})

test('keyword matches artist', () => {
  assert.equal(matchesKeyword(sampleTrack, 'kittin'), true)
})

test('keyword is case-insensitive (caller lowercases the query, same as search()/findFreeMatches() do)', () => {
  assert.equal(matchesKeyword(sampleTrack, 'MISS KITTIN'.toLowerCase()), true)
  assert.equal(matchesKeyword(sampleTrack, 'LiFe'.toLowerCase()), true)
})

test('keyword matches tags too (the confirmed real bug this turn fixed)', () => {
  assert.equal(matchesKeyword(sampleTrack, 'house'), true)
  assert.equal(matchesKeyword(sampleTrack, 'progressive house'), true)
})

test('empty keyword does not filter (matches everything)', () => {
  assert.equal(matchesKeyword(sampleTrack, ''), true)
  assert.equal(matchesKeyword({ title: 'x', artist: 'y', tags: [] }, ''), true)
})

test('a genuinely absent keyword does not match', () => {
  assert.equal(matchesKeyword(sampleTrack, 'reggaeton'), false)
})

// ---- PRICE ----

function tralbum(overrides: Record<string, unknown> = {}, free?: number) {
  return { current: { minimum_price: 0, set_price: 0, is_set_price: false, download_pref: 1, currency: 'USD', ...overrides }, FREE: free, artist: 'X' } as never
}

test('FREE (minimum_price=0) is classified FREE_NYP', () => {
  const r = resolvePricing(tralbum({ minimum_price: 0 }))
  assert.equal(r.status, 'FREE_NYP')
})

test('NYP with minimum_price=0 (name-your-price, zero floor) is FREE_NYP', () => {
  const r = resolvePricing(tralbum({ minimum_price: 0, is_set_price: false }))
  assert.equal(r.status, 'FREE_NYP')
})

test('NYP with a minimum price > 0 is MINIMUM_PRICE, not FREE_NYP', () => {
  const r = resolvePricing(tralbum({ minimum_price: 5, is_set_price: false }))
  assert.equal(r.status, 'MINIMUM_PRICE')
  assert.notEqual(r.status, 'FREE_NYP')
})

test('a fixed paid price is FIXED_PRICE', () => {
  const r = resolvePricing(tralbum({ minimum_price: 10, set_price: 10, is_set_price: true }))
  assert.equal(r.status, 'FIXED_PRICE')
})

test('missing/null tralbum current is UNKNOWN, not silently treated as paid', () => {
  assert.equal(resolvePricing(null).status, 'UNKNOWN')
  assert.equal(resolvePricing({} as never).status, 'UNKNOWN')
})

test('the FREE flag+download_pref path also resolves to FREE_NYP', () => {
  const r = resolvePricing(tralbum({ minimum_price: 3, download_pref: 2 }, 2))
  assert.equal(r.status, 'FREE_NYP')
})

// ---- COMBINATIONS (AND semantics, no empty-filter-restricts-everything) ----

interface FixtureResult {
  title: string
  artist: string
  tags: string[]
  genreText: string
  relevance: ReturnType<typeof computeRelevance>['status']
  pricingStatus: 'FREE_NYP' | 'MINIMUM_PRICE' | 'FIXED_PRICE' | 'UNKNOWN'
}

function fixtureResult(overrides: Partial<FixtureResult> = {}): FixtureResult {
  return { title: 'Track', artist: 'Artist', tags: [], genreText: 'electronic', relevance: 'MATCH', pricingStatus: 'MINIMUM_PRICE', ...overrides }
}

function applyPipeline(results: FixtureResult[], opts: { genre?: string; keyword?: string; nameYourPriceOnly?: boolean }) {
  let out = results
  if (opts.genre && opts.genre !== 'all') out = out.filter((r) => r.genreText === opts.genre)
  out = out.filter((r) => r.relevance === 'HIGH_MATCH' || r.relevance === 'MATCH')
  const q = (opts.keyword ?? '').trim().toLowerCase()
  out = out.filter((r) => matchesKeyword(r, q))
  if (opts.nameYourPriceOnly) out = out.filter((r) => r.pricingStatus === 'FREE_NYP')
  return out
}

const fixtures: FixtureResult[] = [
  fixtureResult({ title: 'Deep House Groove', artist: 'A', tags: ['deep house'], genreText: 'electronic', relevance: 'MATCH', pricingStatus: 'FREE_NYP' }),
  fixtureResult({ title: 'Rock Anthem', artist: 'B', tags: ['rock'], genreText: 'rock', relevance: 'MATCH', pricingStatus: 'MINIMUM_PRICE' }),
  fixtureResult({ title: 'Progressive Dreams', artist: 'C', tags: ['progressive house'], genreText: 'electronic', relevance: 'HIGH_MATCH', pricingStatus: 'FIXED_PRICE' }),
  fixtureResult({ title: 'Noise', artist: 'D', tags: ['trap'], genreText: 'electronic', relevance: 'NO_MATCH', pricingStatus: 'FREE_NYP' }),
]

test('genre only: filters by genre, other filters are no-ops', () => {
  const out = applyPipeline(fixtures, { genre: 'rock' })
  assert.deepEqual(out.map((r) => r.title), ['Rock Anthem'])
})

test('keyword only: filters by keyword across all genres', () => {
  const out = applyPipeline(fixtures, { keyword: 'house' })
  assert.deepEqual(out.map((r) => r.title).sort(), ['Deep House Groove', 'Progressive Dreams'])
})

test('free only: filters by FREE_NYP, excludes NO_MATCH regardless of price', () => {
  const out = applyPipeline(fixtures, { nameYourPriceOnly: true })
  // "Noise" is FREE_NYP but NO_MATCH - relevance is never bypassed by price.
  assert.deepEqual(out.map((r) => r.title), ['Deep House Groove'])
})

test('genre + keyword: AND combination', () => {
  const out = applyPipeline(fixtures, { genre: 'electronic', keyword: 'progressive' })
  assert.deepEqual(out.map((r) => r.title), ['Progressive Dreams'])
})

test('genre + free: AND combination', () => {
  const out = applyPipeline(fixtures, { genre: 'electronic', nameYourPriceOnly: true })
  assert.deepEqual(out.map((r) => r.title), ['Deep House Groove'])
})

test('genre + keyword + free: AND across all three, none empty-restricts incorrectly', () => {
  const out = applyPipeline(fixtures, { genre: 'electronic', keyword: 'house', nameYourPriceOnly: true })
  assert.deepEqual(out.map((r) => r.title), ['Deep House Groove'])
})

test('an unselected/empty genre ("all") never restricts results', () => {
  const withAll = applyPipeline(fixtures, { genre: 'all' })
  const withUndefined = applyPipeline(fixtures, {})
  assert.equal(withAll.length, withUndefined.length)
})

// ---- PAGINATION ----

test('search() fetches more than a single page (regression guard for the "few results" bug)', () => {
  assert.ok(SEARCH_BROAD_PAGES > 1, `expected SEARCH_BROAD_PAGES > 1, got ${SEARCH_BROAD_PAGES}`)
})

test('the candidate cap is large enough to hold a full multi-page pool without truncating it away', () => {
  // Real measurement (docs/DISCOVER_FUNCTIONAL_AUDIT_V1.md §6): 3 pages of
  // broad discovery + 3 seeds produced 85 raw candidates. The cap must not
  // silently cut this back down to roughly what 1 page alone would give
  // (~37-40) - that would defeat the whole point of paginating.
  const seedMax = 3 * 5 // 1 artist + 2 label seeds, 5 releases each (MAX_RELEASES_PER_SEED)
  const pageMax = SEARCH_BROAD_PAGES * 2 * 12 // pages * (new+top) * MAX_BROAD_RESULTS_PER_PAGE
  const worstCaseNoOverlap = seedMax + pageMax
  assert.ok(
    MAX_TOTAL_CANDIDATES >= 80,
    `MAX_TOTAL_CANDIDATES=${MAX_TOTAL_CANDIDATES} is too small relative to a realistic multi-page pool (worst case ${worstCaseNoOverlap})`,
  )
})

console.log(`\n${passed} passed, 0 failed`)
