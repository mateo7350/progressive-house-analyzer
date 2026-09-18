// Pure tests for Discover Recommendation Memory V1's scoring logic
// (docs/DISCOVER_RECOMMENDATION_MEMORY_V1.md). No fetch, no fs - matches
// the discoverTasteMemory.ts module's own purity. Run via:
//
//   npx tsc devserver/discoverTasteMemory.ts devserver/__tests__/discoverTasteMemory.test.ts \
//     --outDir <tmpdir> --module commonjs --target es2020 --esModuleInterop --skipLibCheck
//   node <tmpdir>/__tests__/discoverTasteMemory.test.js
import assert from 'node:assert/strict'
import {
  isUsefulTasteTag,
  computeStarterWeight,
  STARTER_DECAY_FULL_AT,
  buildKnownArtistNames,
  buildTasteTagWeights,
  scoreCandidate,
  type TasteTrack,
  type CandidateForScoring,
} from '../discoverTasteMemory'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

const KNOWN_ARTISTS = new Set(['simon vuarambon', 'guy j'])

// ---- useful-tag rule ----
test('isUsefulTasteTag rejects "electronic"', () => {
  assert.equal(isUsefulTasteTag('electronic', KNOWN_ARTISTS), false)
})
test('isUsefulTasteTag rejects a known geographic tag', () => {
  assert.equal(isUsefulTasteTag('united kingdom', KNOWN_ARTISTS), false)
  assert.equal(isUsefulTasteTag('germany', KNOWN_ARTISTS), false)
})
test('isUsefulTasteTag rejects a tag that is literally a known artist name (structural check)', () => {
  assert.equal(isUsefulTasteTag('Simon Vuarambon', KNOWN_ARTISTS), false)
  assert.equal(isUsefulTasteTag('guy j', KNOWN_ARTISTS), false)
})
test('isUsefulTasteTag accepts a genuine real style tag', () => {
  assert.equal(isUsefulTasteTag('deep house', KNOWN_ARTISTS), true)
  assert.equal(isUsefulTasteTag('progressive house', KNOWN_ARTISTS), true)
})

// ---- starter decay ----
test('starter profile is full weight at 0 real downloads', () => {
  assert.equal(computeStarterWeight(0), 1)
})
test('starter profile decays linearly with real downloads', () => {
  assert.equal(computeStarterWeight(4), 0.5)
  assert.ok(computeStarterWeight(2) > computeStarterWeight(4))
})
test('starter profile is exactly zero at and beyond the decay threshold', () => {
  assert.equal(computeStarterWeight(STARTER_DECAY_FULL_AT), 0)
  assert.equal(computeStarterWeight(STARTER_DECAY_FULL_AT + 5), 0)
})

// ---- taste-memory tag weight ----
function track(artist: string, account: string, tags: string[], weight = 1): TasteTrack {
  return { artist, account, tags, weight }
}

test('a sparse taste track (fewer than 2 useful tags) contributes no tag-weight signal', () => {
  const tracks = [track('Guy J', 'bedrockrecords', ['united kingdom'])] // 0 useful tags after suppression
  const weights = buildTasteTagWeights(tracks, buildKnownArtistNames(tracks))
  assert.equal(weights.size, 0)
})
test('a taste track with exactly 2 useful tags DOES contribute', () => {
  const tracks = [track('X', 'acct', ['deep house', 'progressive house'])]
  const weights = buildTasteTagWeights(tracks, buildKnownArtistNames(tracks))
  assert.equal(weights.get('deep house'), 1)
  assert.equal(weights.get('progressive house'), 1)
})
test('a repeated useful tag across multiple taste tracks raises its weight', () => {
  const tracks = [
    track('A', 'a1', ['deep house', 'house']),
    track('B', 'b1', ['deep house', 'ambient']),
    track('C', 'c1', ['techno', 'ambient']),
  ]
  const weights = buildTasteTagWeights(tracks, buildKnownArtistNames(tracks))
  assert.ok((weights.get('deep house') ?? 0) > (weights.get('techno') ?? 0), 'deep house (2/3 tracks) must outweigh techno (1/3 tracks)')
  assert.ok(Math.abs((weights.get('deep house') ?? 0) - 2 / 3) < 1e-9)
})
test('taste tag weight has NO rarity/IDF term - a tag on every taste track still gets weight 1, not suppressed for being common', () => {
  const tracks = [track('A', 'a1', ['deep house', 'house']), track('B', 'b1', ['deep house', 'ambient'])]
  const weights = buildTasteTagWeights(tracks, buildKnownArtistNames(tracks))
  assert.equal(weights.get('deep house'), 1) // on both tracks, weight = 1, not down-weighted for being common
})
test('starter-weighted (fractional) taste tracks contribute proportionally', () => {
  const tracks = [track('A', 'a1', ['deep house', 'house'], 0.5), track('B', 'b1', ['deep house', 'ambient'], 0.5)]
  const weights = buildTasteTagWeights(tracks, buildKnownArtistNames(tracks))
  assert.equal(weights.get('deep house'), 1) // still on 100% of weighted taste-track mass
})

// ---- candidate scoring ----
function candidate(artist: string, account: string, tags: string[], discoveredBy: string[]): CandidateForScoring {
  return { artist, account, tags, discoveredBy }
}

test('tagSupport is the sum of tasteTagWeight over shared useful tags only', () => {
  const tracks = [track('Seed', 'seedacct', ['deep house', 'progressive house'])]
  const weights = buildTasteTagWeights(tracks, buildKnownArtistNames(tracks))
  const c = candidate('New Artist', 'newacct', ['deep house', 'progressive house', 'unrelated-tag'], ['broad:new:p0'])
  const s = scoreCandidate(c, tracks, weights, buildKnownArtistNames(tracks))
  assert.ok(Math.abs(s.tagSupport - 2) < 1e-9) // both real weight-1 tags matched, unrelated-tag ignored
  assert.equal(s.matchedTags.length, 2)
})
test('publisherRepeatBonus requires tagSupport > 0 (the real Bedrock-catalog-inflation fix)', () => {
  const tracks = [track('Seed Artist', 'sparseacct', ['united kingdom'])] // sparse - contributes no tag weight
  const weights = buildTasteTagWeights(tracks, buildKnownArtistNames(tracks))
  const c = candidate('Other Artist', 'sparseacct', ['united kingdom'], ['account:sparseacct'])
  const s = scoreCandidate(c, tracks, weights, buildKnownArtistNames(tracks))
  assert.equal(s.tagSupport, 0)
  assert.equal(s.publisherBonus, 0, 'publisher bonus must not fire with zero real tag evidence')
  assert.equal(s.total, 0)
})
test('multiPathBonus requires tagSupport > 0', () => {
  const tracks = [track('Seed Artist', 'sparseacct', ['united kingdom'])]
  const weights = buildTasteTagWeights(tracks, buildKnownArtistNames(tracks))
  const c = candidate('Other Artist', 'sparseacct', ['united kingdom'], ['account:sparseacct', 'broad:new:p0'])
  const s = scoreCandidate(c, tracks, weights, buildKnownArtistNames(tracks))
  assert.equal(s.multiPathBonus, 0)
})
test('publisherRepeatBonus and multiPathBonus DO apply once tagSupport > 0', () => {
  const tracks = [track('Seed', 'acct1', ['deep house', 'progressive house'])]
  const weights = buildTasteTagWeights(tracks, buildKnownArtistNames(tracks))
  const c = candidate('Other', 'acct1', ['deep house'], ['account:acct1', 'broad:new:p0'])
  const s = scoreCandidate(c, tracks, weights, buildKnownArtistNames(tracks))
  assert.ok(s.publisherBonus > 0)
  assert.ok(s.multiPathBonus > 0)
})
test('artistRepeatBonus is independent of the tagSupport gate', () => {
  const tracks = [track('Sparse Artist', 'acct', ['united kingdom'])]
  const weights = buildTasteTagWeights(tracks, buildKnownArtistNames(tracks))
  const c = candidate('Sparse Artist', 'other-acct', [], ['account:other-acct'])
  const s = scoreCandidate(c, tracks, weights, buildKnownArtistNames(tracks))
  assert.equal(s.tagSupport, 0)
  assert.ok(s.artistBonus > 0, 'artist bonus must apply even with zero tag evidence')
})
test('a candidate found via multiple real paths ranks above an otherwise-identical single-path candidate', () => {
  const tracks = [track('Seed', 'acct1', ['deep house', 'progressive house'])]
  const weights = buildTasteTagWeights(tracks, buildKnownArtistNames(tracks))
  const single = candidate('X', 'x-acct', ['deep house'], ['broad:new:p0'])
  const multi = candidate('Y', 'y-acct', ['deep house'], ['broad:new:p0', 'broad:top:p0'])
  const sSingle = scoreCandidate(single, tracks, weights, buildKnownArtistNames(tracks))
  const sMulti = scoreCandidate(multi, tracks, weights, buildKnownArtistNames(tracks))
  assert.ok(sMulti.total > sSingle.total)
})
test('a candidate reachable from multiple taste-memory-connected accounts ranks above a hop-only candidate with no real tag evidence', () => {
  const tracks = [track('Seed', 'acct1', ['deep house', 'progressive house']), track('Seed2', 'acct2', ['deep house', 'house'])]
  const weights = buildTasteTagWeights(tracks, buildKnownArtistNames(tracks))
  const strong = candidate('Strong', 'acct1', ['deep house', 'progressive house'], ['account:acct1'])
  const weak = candidate('Weak', 'unrelated-acct', ['unrelated-tag'], ['broad:new:p0'])
  const sStrong = scoreCandidate(strong, tracks, weights, buildKnownArtistNames(tracks))
  const sWeak = scoreCandidate(weak, tracks, weights, buildKnownArtistNames(tracks))
  assert.ok(sStrong.total > sWeak.total)
})

console.log(`\n${passed} passed, 0 failed`)
