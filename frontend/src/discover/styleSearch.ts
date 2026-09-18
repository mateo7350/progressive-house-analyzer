// STYLE SEARCH V1 - explainable, metadata-based "find music like <seed>"
// ranking. No ML, no embeddings (docs/DISCOVER_V2_SEARCH_ARCHITECTURE.md
// §6 - deliberately not justified yet). Every function here is pure -
// no fetch, no Bandcamp-specific knowledge - so the ranking logic itself
// is unit-testable without network access. bandcampDiscoveryProvider.ts
// is the only caller, and is the only place that does real I/O
// (gathering the seed's releases and the candidate pool).
//
// Design (validated against a real prototype run against Simon Vuarambon's
// real Bandcamp data before this module was written - see the design doc):
// - seedTagWeight(tag) = how often that tag appears across the seed's OWN
//   releases (0..1) - "how core is this tag to the seed's identity."
// - poolIdf(tag) = log((poolSize+1) / documentFrequency) computed over the
//   CANDIDATE POOL itself, not a fixed global table - a tag present on
//   almost every pool candidate (typically "electronic") is genuinely
//   generic FOR THIS SEARCH and must not carry much weight; a tag present
//   on only a few candidates (e.g. "deep progressive house") is genuinely
//   discriminative for this particular search, without needing a
//   hand-maintained global vocabulary (contrast with relevanceEngine.ts's
//   fixed STRONG/WEAK tag lists, which this deliberately does not reuse -
//   that engine is for the fixed "is this progressive house at all"
//   product decision; this is a per-search, per-seed ranking).
// - score(candidate) = sum over tags in (candidate.tags ∩ seed.tags) of
//   seedTagWeight(tag) * poolIdf(tag), plus a small ecosystemBonus for
//   candidates discovered via a trusted label/artist seed (independent of
//   tag overlap - being ON the seed's own label is itself a real signal).
// - MIN_STYLE_SCORE excludes candidates whose only overlap is with
//   low-specificity tags (real example found in the validation prototype:
//   "electronic" + "ambient" alone produced score ~2.0 for tracks that were
//   NOT stylistically close to the seed - chiptune, footwork, minimal
//   techno). This threshold is a coarse, PROVISIONAL cut tuned against
//   that one real run, not a derived constant - flagged explicitly as an
//   open question in the design doc, subject to revision with more seed
//   examples, not a frozen protocol.

export interface WeightedTag {
  tag: string
  weight: number
}

export type StyleSeedType = 'ARTIST' | 'TRACK' | 'LABEL' | 'TAG'

export interface StyleSeedProfile {
  seedType: StyleSeedType
  seedName: string
  seedUrl?: string
  weightedTags: WeightedTag[]
  /** Real evidence this profile was built from - e.g. release URLs whose
   * tags were counted. Never invented tags; every weightedTag traces back
   * to at least one entry here. */
  sourceEvidence: string[]
}

export interface StyleCandidateInput {
  id: string
  tags: string[]
  /** e.g. "seed-artist" | "seed-label:<url>" | "electronic:new:p0" - the
   * same discoveredBy vocabulary bandcampDiscoveryProvider.ts already uses.
   * Only the "seed-artist"/"seed-label:" prefixes are given a bonus. */
  discoveredBy: string[]
}

export interface MatchedTagExplanation {
  tag: string
  seedWeight: number
  poolSpecificity: number
  contribution: number
}

export interface StyleScoreResult {
  score: number
  matchedTags: MatchedTagExplanation[]
  ecosystemBonus: number
}

/** Provisional, coarse cutoff - see this file's own header for why. Not a
 * frozen protocol; safe to retune once more real seeds have been validated
 * the same way Simon Vuarambon was (real prototype run, qualitative
 * inspection of top-20, not just "code returns N records"). */
export const MIN_STYLE_SCORE = 3.0

const ECOSYSTEM_ARTIST_BONUS = 2
const ECOSYSTEM_LABEL_BONUS = 1

function norm(tag: string): string {
  return tag.trim().toLowerCase()
}

/** Pure: builds a seed's tag-weight profile from its own releases' real
 * tags. weight = (how many of the seed's releases carry this tag) /
 * (total seed releases) - never invented, never externally sourced. */
export function buildSeedProfile(
  seedType: StyleSeedType,
  seedName: string,
  seedUrl: string | undefined,
  releases: Array<{ url: string; tags: string[] }>,
): StyleSeedProfile {
  const counts = new Map<string, number>()
  for (const r of releases) {
    for (const rawTag of new Set(r.tags.map(norm))) {
      counts.set(rawTag, (counts.get(rawTag) ?? 0) + 1)
    }
  }
  const weightedTags: WeightedTag[] = Array.from(counts.entries())
    .map(([tag, count]) => ({ tag, weight: releases.length > 0 ? count / releases.length : 0 }))
    .sort((a, b) => b.weight - a.weight)
  return {
    seedType,
    seedName,
    seedUrl,
    weightedTags,
    sourceEvidence: releases.map((r) => r.url),
  }
}

/** Pure: pool-relative inverse document frequency, per tag. Returns a
 * lookup function rather than a plain Map so callers can't accidentally
 * treat a missing key as 0 vs. "never seen" differently than intended. */
export function computePoolSpecificity(pool: StyleCandidateInput[]): (tag: string) => number {
  const docCount = new Map<string, number>()
  for (const c of pool) {
    for (const t of new Set(c.tags.map(norm))) docCount.set(t, (docCount.get(t) ?? 0) + 1)
  }
  const poolSize = pool.length
  return (tag: string) => {
    const df = docCount.get(norm(tag)) ?? 0
    if (df === 0) return 0
    return Math.log((poolSize + 1) / df)
  }
}

function ecosystemBonusFor(discoveredBy: string[]): number {
  if (discoveredBy.includes('seed-artist')) return ECOSYSTEM_ARTIST_BONUS
  if (discoveredBy.some((d) => d.startsWith('seed-label:'))) return ECOSYSTEM_LABEL_BONUS
  return 0
}

/** Pure: scores one candidate against a seed profile + pool specificity
 * function. Fully explainable - every point of the score traces to a named
 * tag (or the ecosystem bonus), never a black box. */
export function scoreCandidate(candidate: StyleCandidateInput, seedProfile: StyleSeedProfile, poolSpecificity: (tag: string) => number): StyleScoreResult {
  const seedWeightByTag = new Map(seedProfile.weightedTags.map((w) => [w.tag, w.weight]))
  const matchedTags: MatchedTagExplanation[] = []
  let tagScore = 0
  for (const rawTag of new Set(candidate.tags.map(norm))) {
    const seedWeight = seedWeightByTag.get(rawTag)
    if (!seedWeight) continue
    const specificity = poolSpecificity(rawTag)
    const contribution = seedWeight * specificity
    if (contribution > 0) {
      matchedTags.push({ tag: rawTag, seedWeight, poolSpecificity: specificity, contribution })
      tagScore += contribution
    }
  }
  matchedTags.sort((a, b) => b.contribution - a.contribution)
  const ecosystemBonus = ecosystemBonusFor(candidate.discoveredBy)
  return { score: tagScore + ecosystemBonus, matchedTags, ecosystemBonus }
}

/** Pure: ranks a whole pool, applying MIN_STYLE_SCORE, sorted descending.
 * Never mutates the input pool. */
export function rankStylePool<T extends StyleCandidateInput>(
  pool: T[],
  seedProfile: StyleSeedProfile,
  minScore: number = MIN_STYLE_SCORE,
): Array<T & StyleScoreResult> {
  const poolSpecificity = computePoolSpecificity(pool)
  return pool
    .map((c) => ({ ...c, ...scoreCandidate(c, seedProfile, poolSpecificity) }))
    .filter((c) => c.score >= minScore)
    .sort((a, b) => b.score - a.score)
}
