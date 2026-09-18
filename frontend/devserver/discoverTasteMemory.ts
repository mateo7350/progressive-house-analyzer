// Discover Recommendation Memory V1 - pure taste-memory scoring logic
// (docs/DISCOVER_RECOMMENDATION_MEMORY_V1.md). No fetch, no fs - every
// function here is a pure function of its inputs, so it is directly
// unit-testable without a live Bandcamp fetch or a real Registry file.
//
// Validated (research/discover_recommendation_memory_v1/, two real runs
// against a real ~40-candidate enriched Bandcamp pool) before being ported
// here - see that directory's validate_scorer.mjs / validate_scorer_v2.mjs
// for the exact real data the constants below were checked against.
// Per the approved architecture: NO IDF, NO pool-relative rarity, NO
// MIN_RECOMMENDATION_SCORE, NO ML. Every score is explainable.

export interface TasteTrack {
  artist: string
  account: string
  tags: string[]
  /** 1.0 for a real downloaded track, <1.0 for a decaying starter-seed
   * entry - see computeStarterWeight(). */
  weight: number
}

export interface CandidateForScoring {
  artist: string
  account: string
  tags: string[]
  /** e.g. ["account:simonvuarambon", "broad:top:p0"] - which candidate-
   * generation paths surfaced this candidate. */
  discoveredBy: string[]
}

export interface ScoreBreakdown {
  tagSupport: number
  artistBonus: number
  publisherBonus: number
  multiPathBonus: number
  total: number
  matchedTags: Array<{ tag: string; weight: number }>
}

function norm(s: string): string {
  return (s || '').trim().toLowerCase()
}

// Small, explicit set - built from the geographic tags ACTUALLY observed
// in the real research pool (research/discover_recommendation_memory_v1),
// not a guessed universal gazetteer. Deliberately not exhaustive - per
// the approved instruction, this stays small; a taste track's own
// artist-name-tag pollution is caught structurally instead (below), not
// by growing this list.
const GEOGRAPHIC_TAGS = new Set([
  'united kingdom', 'germany', 'spain', 'argentina', 'buenos aires', 'london', 'córdoba',
  'antwerp', 'palma', 'rome', 'seattle', 'bologna', 'portugal', 'brazil', 'berlin', 'nyc',
  'manila', 'medellin', 'san pablo', 'edinburgh', 'utrecht', 'ibiza', 'reggio emilia', 'twilo',
])
const GENERIC_NONSTYLE_TAGS = new Set(['electronic'])

/** A tag counts toward taste/candidate matching only if it looks like a
 * real style descriptor - not "electronic" (proven non-discriminative),
 * not a known geographic tag, and not literally an artist's name (a
 * structural check against `knownArtistNames`, not a hardcoded list -
 * this is what catches label-roster tags like "john digweed" or "quivver"
 * without a hand-maintained taxonomy). */
export function isUsefulTasteTag(tag: string, knownArtistNames: ReadonlySet<string>): boolean {
  const t = norm(tag)
  if (!t) return false
  if (GENERIC_NONSTYLE_TAGS.has(t)) return false
  if (GEOGRAPHIC_TAGS.has(t)) return false
  if (knownArtistNames.has(t)) return false
  return true
}

/** Starter-seed cold-start decay: at 0 real downloads a starter track
 * counts as a full (weight 1.0) taste track; by STARTER_DECAY_FULL_AT
 * real downloads it counts for nothing and is no longer even fetched as
 * a candidate source (see the recommendations plugin). One explicit
 * constant, no ML weighting. */
export const STARTER_DECAY_FULL_AT = 8
export function computeStarterWeight(realDownloadCount: number): number {
  return Math.max(0, 1 - realDownloadCount / STARTER_DECAY_FULL_AT)
}

export function buildKnownArtistNames(tasteTracks: TasteTrack[]): Set<string> {
  return new Set(tasteTracks.map((t) => norm(t.artist)))
}

/** tasteTagWeight(tag) = weighted count of taste tracks containing tag /
 * total taste-track weight - no IDF, no pool-relative rarity. A taste
 * track contributes to this at all only if it has >=2 useful tags (a
 * track with 0-1 useful tags, e.g. one whose only real tag is a country
 * name, contributes NO tag-weight signal - this was the exact fix for
 * the real Bedrock-catalog-inflation failure found in validation). */
export function buildTasteTagWeights(tasteTracks: TasteTrack[], knownArtistNames: ReadonlySet<string>): Map<string, number> {
  const eligible = tasteTracks.filter((t) => t.tags.filter((tag) => isUsefulTasteTag(tag, knownArtistNames)).length >= 2)
  const totalWeight = eligible.reduce((sum, t) => sum + t.weight, 0)
  const weightedCounts = new Map<string, number>()
  if (totalWeight <= 0) return weightedCounts
  for (const t of eligible) {
    for (const tag of new Set(t.tags.filter((tag) => isUsefulTasteTag(tag, knownArtistNames)).map(norm))) {
      weightedCounts.set(tag, (weightedCounts.get(tag) || 0) + t.weight)
    }
  }
  const weights = new Map<string, number>()
  for (const [tag, w] of weightedCounts) weights.set(tag, w / totalWeight)
  return weights
}

const ARTIST_BONUS_PER_WEIGHT_UNIT = 1.0
const ARTIST_BONUS_CAP = 3.0
const PUBLISHER_BONUS_PER_WEIGHT_UNIT = 0.5
const PUBLISHER_BONUS_CAP = 2.0
const MULTI_PATH_BONUS_PER_EXTRA_PATH = 0.5

function weightSumFor(tasteTracks: TasteTrack[], predicate: (t: TasteTrack) => boolean): number {
  return tasteTracks.filter(predicate).reduce((sum, t) => sum + t.weight, 0)
}

/** score = tagSupport + artistRepeatBonus + publisherRepeatBonus +
 * multiPathBonus, computed ONLY for a candidate that already survived
 * relevanceEngine (that gate happens one layer up, in the recommendations
 * plugin - this function assumes it already passed). publisherBonus and
 * multiPathBonus require tagSupport > 0 (the second real fix from
 * validation - a candidate with zero real style overlap must not rank via
 * label/discovery-path alone). artistBonus is intentionally independent
 * of that gate. */
export function scoreCandidate(candidate: CandidateForScoring, tasteTracks: TasteTrack[], tagWeights: ReadonlyMap<string, number>, knownArtistNames: ReadonlySet<string>): ScoreBreakdown {
  const matchedTags: Array<{ tag: string; weight: number }> = []
  let tagSupport = 0
  for (const tag of new Set(candidate.tags.map(norm))) {
    if (!isUsefulTasteTag(tag, knownArtistNames)) continue
    const w = tagWeights.get(tag)
    if (w) {
      matchedTags.push({ tag, weight: w })
      tagSupport += w
    }
  }
  const hasTagEvidence = tagSupport > 0

  const artistWeight = weightSumFor(tasteTracks, (t) => norm(t.artist) === norm(candidate.artist))
  const artistBonus = Math.min(ARTIST_BONUS_CAP, artistWeight * ARTIST_BONUS_PER_WEIGHT_UNIT)

  const publisherWeight = weightSumFor(tasteTracks, (t) => t.account === candidate.account)
  const publisherBonus = hasTagEvidence ? Math.min(PUBLISHER_BONUS_CAP, publisherWeight * PUBLISHER_BONUS_PER_WEIGHT_UNIT) : 0

  const paths = new Set(candidate.discoveredBy)
  const multiPathBonus = hasTagEvidence ? Math.max(0, paths.size - 1) * MULTI_PATH_BONUS_PER_EXTRA_PATH : 0

  return { tagSupport, artistBonus, publisherBonus, multiPathBonus, total: tagSupport + artistBonus + publisherBonus + multiPathBonus, matchedTags }
}
