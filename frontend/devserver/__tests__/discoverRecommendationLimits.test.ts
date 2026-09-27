// Tests for discoverRecommendationLimits.ts ("Recommended for you" = one page
// of 8 per refresh, small request budget, no repeats between refreshes). Same
// manual runner as the other devserver tests:
//
//   npx tsc devserver/discoverRecommendationLimits.ts devserver/__tests__/discoverRecommendationLimits.test.ts \
//     --ignoreConfig --outDir <tmpdir> --module commonjs --target es2020 --esModuleInterop --skipLibCheck --types node
//   node <tmpdir>/__tests__/discoverRecommendationLimits.test.js
import assert from 'node:assert/strict'
import {
  MAX_RECOMMENDATIONS,
  ENRICH_BUDGET,
  ENRICH_CONCURRENCY,
  BROAD_DISCOVERY_PAGES,
  interleaveRoundRobin,
  RecentlyShown,
  maxRequestsPerRefresh,
} from '../discoverRecommendationLimits'

let failures = 0
function test(name: string, fn: () => void) {
  try {
    fn()
    console.log(`ok   ${name}`)
  } catch (err) {
    failures += 1
    console.error(`FAIL ${name}\n     ${(err as Error).stack}`)
  }
}

test('one refresh returns a single page of 8', () => {
  assert.equal(MAX_RECOMMENDATIONS, 8)
})

test('a refresh is bounded to a small number of Bandcamp requests (was 100+)', () => {
  assert.ok(ENRICH_BUDGET >= MAX_RECOMMENDATIONS, 'budget must still be able to produce a full page')
  assert.ok(ENRICH_CONCURRENCY <= 4)
  assert.equal(BROAD_DISCOVERY_PAGES, 1)
  // 4 starter accounts + 1 followed account
  assert.ok(maxRequestsPerRefresh(5) <= 35, String(maxRequestsPerRefresh(5)))
  assert.ok(maxRequestsPerRefresh(5) < 130 / 3)
})

test('interleaveRoundRobin spreads the budget across every source', () => {
  const merged = interleaveRoundRobin([['a1', 'a2', 'a3', 'a4'], ['b1', 'b2'], ['c1', 'c2', 'c3']], (x) => x)
  assert.deepEqual(merged, ['a1', 'b1', 'c1', 'a2', 'b2', 'c2', 'a3', 'c3', 'a4'])
  // a small budget still touches every source
  assert.deepEqual(merged.slice(0, 3), ['a1', 'b1', 'c1'])
})

test('interleaveRoundRobin keeps the earliest position of a duplicate and handles empties', () => {
  assert.deepEqual(interleaveRoundRobin([['x', 'y'], ['y', 'z']], (v) => v), ['x', 'y', 'z'])
  assert.deepEqual(interleaveRoundRobin([], (v: string) => v), [])
  assert.deepEqual(interleaveRoundRobin([[], ['only']], (v) => v), ['only'])
})

test('RecentlyShown remembers shown urls so the next refresh can skip them', () => {
  const shown = new RecentlyShown()
  assert.equal(shown.has('u1'), false)
  shown.add(['u1', 'u2'])
  assert.equal(shown.has('u1'), true)
  assert.equal(shown.has('u3'), false)
  shown.add(['u2', 'u3']) // re-adding is harmless
  assert.equal(shown.size, 3)
  shown.clear()
  assert.equal(shown.size, 0)
  assert.equal(shown.has('u1'), false)
})

test('RecentlyShown is bounded: the oldest entries fall out first', () => {
  const shown = new RecentlyShown(3)
  shown.add(['a', 'b', 'c'])
  shown.add(['d'])
  assert.equal(shown.size, 3)
  assert.equal(shown.has('a'), false)
  assert.equal(shown.has('b'), true)
  assert.equal(shown.has('d'), true)
})

test('successive pages never repeat until the pool runs out (simulated refreshes)', () => {
  // 30 candidates, budget-limited fetch of the first ENRICH_BUDGET fresh ones,
  // page of MAX_RECOMMENDATIONS taken from what was fetched.
  const pool = Array.from({ length: 30 }, (_, i) => `t${i}`)
  const shown = new RecentlyShown()
  const seen: string[] = []
  for (let refresh = 0; refresh < 3; refresh++) {
    const fresh = pool.filter((u) => !shown.has(u)).slice(0, ENRICH_BUDGET)
    const page = fresh.slice(0, MAX_RECOMMENDATIONS)
    assert.equal(page.length, MAX_RECOMMENDATIONS)
    assert.ok(page.every((u) => !seen.includes(u)), `refresh ${refresh} repeated a track`)
    seen.push(...page)
    shown.add(page)
  }
  assert.equal(new Set(seen).size, 24)
})

if (failures > 0) {
  console.error(`\n${failures} test(s) failed`)
  process.exit(1)
}
console.log('\nall discoverRecommendationLimits tests passed')
