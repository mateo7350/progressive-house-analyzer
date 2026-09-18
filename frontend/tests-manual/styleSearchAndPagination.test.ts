// Discover V2 tests (docs/DISCOVER_V2_SEARCH_ARCHITECTURE.md). Lives at
// frontend/tests-manual/ for the same reason discoverFilters.test.ts does -
// see that file's header comment for the full explanation of why this
// can't live inside either tsconfig project's `include` scope.
//
// No JS/TS test framework in this repo - run via:
//   npx tsc ../src/discover/styleSearch.ts ../src/discover/pagination.ts \
//     styleSearchAndPagination.test.ts --outDir <tmpdir> --module commonjs \
//     --target es2020 --esModuleInterop --skipLibCheck --ignoreConfig \
//     --types node --typeRoots <frontend>/node_modules/@types
//   node <tmpdir>/styleSearchAndPagination.test.js
//
// Pure-logic tests only - both styleSearch.ts and pagination.ts are pure
// (no fetch/network), by design, specifically so this file can test the
// ranking/pagination math directly without mocking Bandcamp.
import assert from 'node:assert/strict'
import { buildSeedProfile, computePoolSpecificity, scoreCandidate, rankStylePool, MIN_STYLE_SCORE, type StyleCandidateInput } from '../src/discover/styleSearch'
import { paginate, PAGE_SIZE } from '../src/discover/pagination'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

// ---- STYLE SEARCH: seed profile extraction ----

test('seed profile weight = fraction of seed releases carrying that tag', () => {
  const profile = buildSeedProfile('ARTIST', 'Simon Vuarambon', 'https://simonvuarambon.bandcamp.com/', [
    { url: 'r1', tags: ['deep house', 'electronic', 'progressive house'] },
    { url: 'r2', tags: ['deep house', 'electronic'] },
    { url: 'r3', tags: ['deep house', 'electronic', 'ambient'] },
  ])
  const byTag = new Map(profile.weightedTags.map((w) => [w.tag, w.weight]))
  assert.equal(byTag.get('deep house'), 1) // on all 3 releases
  assert.equal(byTag.get('electronic'), 1)
  assert.ok(Math.abs((byTag.get('progressive house') ?? 0) - 1 / 3) < 1e-9) // on 1 of 3
  assert.deepEqual(profile.sourceEvidence, ['r1', 'r2', 'r3'])
})

test('seed profile is case/whitespace-normalized, never invents tags', () => {
  const profile = buildSeedProfile('ARTIST', 'X', undefined, [{ url: 'r1', tags: [' Deep House ', 'DEEP HOUSE'] }])
  assert.equal(profile.weightedTags.length, 1)
  assert.equal(profile.weightedTags[0].tag, 'deep house')
})

test('an empty seed (no releases) yields an empty profile, not a crash', () => {
  const profile = buildSeedProfile('ARTIST', 'X', undefined, [])
  assert.deepEqual(profile.weightedTags, [])
})

// ---- STYLE SEARCH: pool specificity (generic vs specific tag weighting) ----

test('a tag on almost every pool candidate gets near-zero specificity', () => {
  const pool: StyleCandidateInput[] = Array.from({ length: 20 }, (_, i) => ({ id: `c${i}`, tags: ['electronic'], discoveredBy: [] }))
  const idf = computePoolSpecificity(pool)
  assert.ok(idf('electronic') < 0.1, `expected near-zero, got ${idf('electronic')}`)
})

test('a tag on only a few pool candidates gets high specificity', () => {
  const pool: StyleCandidateInput[] = [
    { id: 'c0', tags: ['deep progressive house'], discoveredBy: [] },
    ...Array.from({ length: 19 }, (_, i) => ({ id: `c${i + 1}`, tags: ['electronic'], discoveredBy: [] })),
  ]
  const idf = computePoolSpecificity(pool)
  assert.ok(idf('deep progressive house') > idf('electronic'), 'specific tag must score higher than generic tag')
  assert.ok(idf('deep progressive house') > 2, `expected clearly >0, got ${idf('deep progressive house')}`)
})

test('a tag absent from the pool has zero specificity (never NaN/Infinity)', () => {
  const pool: StyleCandidateInput[] = [{ id: 'c0', tags: ['house'], discoveredBy: [] }]
  const idf = computePoolSpecificity(pool)
  assert.equal(idf('techno'), 0)
})

// ---- STYLE SEARCH: scoring + explainability ----

test('scoreCandidate only counts tags shared with the seed, each one explained', () => {
  const seed = buildSeedProfile('ARTIST', 'X', undefined, [{ url: 'r1', tags: ['deep house', 'electronic'] }])
  const pool: StyleCandidateInput[] = [
    { id: 'a', tags: ['deep house', 'unrelated-tag'], discoveredBy: [] },
    { id: 'b', tags: ['deep house', 'electronic'], discoveredBy: [] },
  ]
  const idf = computePoolSpecificity(pool)
  const result = scoreCandidate(pool[0], seed, idf)
  assert.equal(result.matchedTags.length, 1) // 'unrelated-tag' never scored - not in seed profile
  assert.equal(result.matchedTags[0].tag, 'deep house')
  assert.ok(result.score > 0)
})

test('ecosystem bonus applies for seed-artist and seed-label discoveries, not broad discovery', () => {
  const seed = buildSeedProfile('ARTIST', 'X', undefined, [{ url: 'r1', tags: ['deep house'] }])
  const pool: StyleCandidateInput[] = [{ id: 'a', tags: [], discoveredBy: ['seed-artist'] }]
  const idf = computePoolSpecificity(pool)
  const artistBonus = scoreCandidate({ id: 'a', tags: [], discoveredBy: ['seed-artist'] }, seed, idf).ecosystemBonus
  const labelBonus = scoreCandidate({ id: 'b', tags: [], discoveredBy: ['seed-label:https://x.bandcamp.com/'] }, seed, idf).ecosystemBonus
  const noneBonus = scoreCandidate({ id: 'c', tags: [], discoveredBy: ['electronic:new:p0'] }, seed, idf).ecosystemBonus
  assert.ok(artistBonus > labelBonus)
  assert.ok(labelBonus > noneBonus)
  assert.equal(noneBonus, 0)
})

// ---- STYLE SEARCH: full ranking (the real bug this design fixed - weak
// generic-only matches like "electronic"+"ambient" polluting the top-N) ----

test('rankStylePool excludes candidates whose only overlap is generic tags (below MIN_STYLE_SCORE)', () => {
  const seed = buildSeedProfile('ARTIST', 'Simon', undefined, [
    { url: 'r1', tags: ['deep house', 'electronic', 'progressive house', 'ambient'] },
    { url: 'r2', tags: ['deep house', 'electronic', 'ambient'] },
  ])
  const pool: StyleCandidateInput[] = [
    { id: 'strong', tags: ['deep house', 'progressive house', 'electronic'], discoveredBy: [] },
    { id: 'weak', tags: ['electronic', 'ambient'], discoveredBy: [] }, // generic-only, like the real prototype's rank 16-20
    // 'ambient' must also be common across the pool (not just on 'weak')
    // for poolIdf to correctly treat it as generic here, same as
    // 'electronic' - otherwise a tag that happens to appear on only one
    // candidate would look pool-specific by accident, not because it's
    // genuinely rare for this search.
    ...Array.from({ length: 30 }, (_, i) => ({ id: `filler${i}`, tags: i % 2 === 0 ? ['electronic'] : ['electronic', 'ambient'], discoveredBy: [] })),
  ]
  const ranked = rankStylePool(pool, seed)
  const ids = ranked.map((r) => r.id)
  assert.ok(ids.includes('strong'), 'a genuinely specific-tag match must survive the threshold')
  assert.ok(!ids.includes('weak'), 'a generic-tag-only match must be excluded below MIN_STYLE_SCORE')
  assert.ok(!ids.some((id) => id.startsWith('filler')), 'pure filler (single generic tag) must never rank')
})

test('rankStylePool sorts descending by score and never mutates the input pool', () => {
  const seed = buildSeedProfile('ARTIST', 'Simon', undefined, [{ url: 'r1', tags: ['deep house', 'progressive house'] }])
  const pool: StyleCandidateInput[] = [
    { id: 'weaker', tags: ['deep house'], discoveredBy: [] },
    { id: 'stronger', tags: ['deep house', 'progressive house'], discoveredBy: ['seed-label:https://x.bandcamp.com/'] },
  ]
  const poolCopy = JSON.parse(JSON.stringify(pool))
  const ranked = rankStylePool(pool, seed, 0)
  assert.deepEqual(pool, poolCopy) // input untouched
  assert.equal(ranked[0].id, 'stronger')
  assert.ok(ranked[0].score >= ranked[1].score)
})

test('a candidate with zero shared tags scores exactly 0 (no accidental positive score)', () => {
  const seed = buildSeedProfile('ARTIST', 'Simon', undefined, [{ url: 'r1', tags: ['deep house'] }])
  const pool: StyleCandidateInput[] = [{ id: 'no-overlap', tags: ['drum and bass'], discoveredBy: [] }]
  const idf = computePoolSpecificity(pool)
  const result = scoreCandidate(pool[0], seed, idf)
  assert.equal(result.score, 0)
  assert.deepEqual(result.matchedTags, [])
})

test('rankStylePool with a strictly-positive minScore excludes zero-overlap candidates', () => {
  const seed = buildSeedProfile('ARTIST', 'Simon', undefined, [{ url: 'r1', tags: ['deep house'] }])
  const pool: StyleCandidateInput[] = [{ id: 'no-overlap', tags: ['drum and bass'], discoveredBy: [] }]
  const ranked = rankStylePool(pool, seed, 0.01)
  assert.equal(ranked.length, 0)
})

test('MIN_STYLE_SCORE is a real positive provisional threshold, not accidentally 0', () => {
  assert.ok(MIN_STYLE_SCORE > 0)
})

// ---- PAGINATION: boundary cases ----

test('0 results -> 1 page, page 1, empty visible list', () => {
  const w = paginate([] as number[], 1)
  assert.equal(w.totalPages, 1)
  assert.equal(w.currentPage, 1)
  assert.deepEqual(w.visible, [])
})

test('1 result -> 1 page', () => {
  const w = paginate([1], 1)
  assert.equal(w.totalPages, 1)
  assert.equal(w.visible.length, 1)
})

test('exactly PAGE_SIZE (16) results -> exactly 1 page, all visible', () => {
  const items = Array.from({ length: PAGE_SIZE }, (_, i) => i)
  const w = paginate(items, 1)
  assert.equal(w.totalPages, 1)
  assert.equal(w.visible.length, PAGE_SIZE)
})

test('PAGE_SIZE + 1 (17) results -> 2 pages, page 1 has 16, page 2 has 1', () => {
  const items = Array.from({ length: PAGE_SIZE + 1 }, (_, i) => i)
  const p1 = paginate(items, 1)
  const p2 = paginate(items, 2)
  assert.equal(p1.totalPages, 2)
  assert.equal(p1.visible.length, PAGE_SIZE)
  assert.equal(p2.visible.length, 1)
  assert.equal(p2.visible[0], PAGE_SIZE) // the 17th item (index 16)
})

test('32 results -> exactly 2 full pages, nothing on a hypothetical page 3', () => {
  const items = Array.from({ length: 32 }, (_, i) => i)
  const w = paginate(items, 1)
  assert.equal(w.totalPages, 2)
  assert.equal(paginate(items, 2).visible.length, PAGE_SIZE)
})

test('33 results -> 3 pages, page 3 has exactly 1 item', () => {
  const items = Array.from({ length: 33 }, (_, i) => i)
  const w = paginate(items, 1)
  assert.equal(w.totalPages, 3)
  assert.equal(paginate(items, 3).visible.length, 1)
})

test('an out-of-range page number is clamped into [1, totalPages], never crashes', () => {
  const items = Array.from({ length: 17 }, (_, i) => i)
  assert.equal(paginate(items, 0).currentPage, 1)
  assert.equal(paginate(items, -5).currentPage, 1)
  assert.equal(paginate(items, 999).currentPage, 2)
})

console.log(`\n${passed} passed, 0 failed`)
