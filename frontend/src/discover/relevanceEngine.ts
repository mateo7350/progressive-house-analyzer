// RELEVANCE V1 - a transparent, conservative RULE ENGINE. No numeric
// weights, no ML. Every decision is explainable via `relevanceReasons`.
// Confirmed positive/negative tag vocabulary comes directly from the real
// sample gathered in this session's Discovery Relevance research (Simon
// Vuarambon's own releases, Bedrock/Moments label releases, and broad
// electronic:new/top noise) - nothing here is guessed.
import { T } from '../texts'
type RelevanceStatus = 'HIGH_MATCH' | 'MATCH' | 'REVIEW' | 'NO_MATCH'

// STRONG POSITIVE: confirmed present on Simon Vuarambon's own releases
// ("Life is My Teacher" had progressive house + melodic techno; "Morgana/
// Toscana/Kaskazi EP" had melodic house & techno + progressive).
const STRONG_POSITIVE_TAGS = [T.discover.relevanceEngine.progressiveHouse, T.discover.relevanceEngine.deepHouse, 'progressive', T.discover.relevanceEngine.melodicHouseTechno]

// WEAK POSITIVE: real, but confirmed NOT sufficient alone (the LIROYANA EP
// sample had "house" alongside dubstep/dubtechno/experimental - clearly not
// our target sound despite the "house" tag).
const WEAK_POSITIVE_TAGS = ['house', T.discover.relevanceEngine.melodicTechno]

// NEGATIVE: confirmed noise from the "Trap Edit Pack" sample.
const NEGATIVE_TAGS = [T.discover.relevanceEngine.trapMusic, 'hip-hop', 'rap', 'merengue', 'ukg', T.discover.relevanceEngine.bassMusic]

// CONDITIONAL NEGATIVE: only counts against a release when there is no
// house/progressive signal at all alongside it (confirmed from the Bonobo
// "Distance in Static" sample: ambient electronic/downtempo/chill out with
// nothing else).
const CONDITIONAL_NEGATIVE_TAGS = [T.discover.relevanceEngine.ambientElectronic, 'downtempo', T.discover.relevanceEngine.chillOut]

// AMBIGUOUS: seen in real samples (Framewerk's "progressive breaks"), but
// deliberately not scored either way yet - not enough evidence.
const AMBIGUOUS_TAGS = [T.discover.relevanceEngine.progressiveBreaks, 'breakbeat', 'breaks']

// Techno tags are deliberately NOT in NEGATIVE_TAGS (confirmed: "do not
// mark techno/deep techno as absolute negatives") - they only matter as
// part of the label-seed "techno-only" conflict check below.
const TECHNO_TAGS = ['techno', T.discover.relevanceEngine.deepTechno]

export interface TrustedSeeds {
  artists: string[] // exact-match, case-insensitive
  labels: string[] // matched via discoveredBy, e.g. "label:Bedrock"
}

export const DEFAULT_TRUSTED_SEEDS: TrustedSeeds = {
  artists: [T.discover.relevanceEngine.simonVuarambon],
  labels: [T.discover.relevanceEngine.bedrock, T.discover.relevanceEngine.moments],
}

export interface RelevanceInput {
  artist: string
  tags: string[]
  discoveredBy: string[]
}

export interface RelevanceResult {
  status: RelevanceStatus
  reasons: string[]
}

function norm(s: string): string {
  return s.trim().toLowerCase()
}

function matchesAny(tags: string[], vocabulary: string[]): string[] {
  const normTags = tags.map(norm)
  return vocabulary.filter((v) => normTags.includes(v))
}

function findLabelSeedMatch(discoveredBy: string[], labels: string[]): string | null {
  for (const label of labels) {
    if (discoveredBy.includes(`label:${label}`)) return label
  }
  return null
}

function findArtistSeedMatch(artist: string, discoveredBy: string[], artists: string[]): string | null {
  const artistNorm = norm(artist)
  for (const seed of artists) {
    if (norm(seed) === artistNorm) return seed
    if (discoveredBy.includes(`artist:${seed}`)) return seed
  }
  return null
}

/** Pure, deterministic, explainable relevance classification. No score, no
 * weights - a small decision tree over confirmed tag vocabulary plus
 * trusted-seed membership. See docs/BANDCAMP_DISCOVERY_RELEVANCE... research
 * for the evidence behind every rule below. */
export function computeRelevance(input: RelevanceInput, seeds: TrustedSeeds = DEFAULT_TRUSTED_SEEDS): RelevanceResult {
  const strongPositive = matchesAny(input.tags, STRONG_POSITIVE_TAGS)
  const weakPositive = matchesAny(input.tags, WEAK_POSITIVE_TAGS)
  const negative = matchesAny(input.tags, NEGATIVE_TAGS)
  const conditionalNegative = matchesAny(input.tags, CONDITIONAL_NEGATIVE_TAGS)
  const techno = matchesAny(input.tags, TECHNO_TAGS)
  const hasAnyHouseSignal = strongPositive.length > 0 || weakPositive.length > 0

  const artistSeed = findArtistSeedMatch(input.artist, input.discoveredBy, seeds.artists)
  const labelSeed = findLabelSeedMatch(input.discoveredBy, seeds.labels)

  const tagReasons = [...strongPositive, ...weakPositive].map((t) => T.discover.relevanceEngine.tag(t))

  // RULE A - trusted artist seed: never auto-excluded (confirmed rule).
  if (artistSeed) {
    return { status: 'HIGH_MATCH', reasons: [`artist-seed:${artistSeed}`, ...tagReasons] }
  }

  // RULE B - trusted label seed: MATCH by default, HIGH_MATCH if it also
  // carries a strong positive tag, REVIEW if there's a real conflict
  // (explicit negative tags, or a "techno-only" signal with zero
  // house/progressive tags at all) rather than excluding it outright.
  if (labelSeed) {
    const technoOnlyConflict = techno.length > 0 && !hasAnyHouseSignal
    if (negative.length > 0) {
      return { status: 'REVIEW', reasons: [`label-seed:${labelSeed}`, ...negative.map((t) => T.discover.relevanceEngine.conflict(t))] }
    }
    if (technoOnlyConflict) {
      return { status: 'REVIEW', reasons: [`label-seed:${labelSeed}`, 'conflict:techno-only'] }
    }
    if (input.tags.length === 0) {
      return { status: 'REVIEW', reasons: [`label-seed:${labelSeed}`, 'incomplete-metadata'] }
    }
    if (strongPositive.length > 0) {
      return { status: 'HIGH_MATCH', reasons: [`label-seed:${labelSeed}`, ...tagReasons] }
    }
    return { status: 'MATCH', reasons: [`label-seed:${labelSeed}`, ...tagReasons] }
  }

  // Broad discovery (no trusted seed) - conservative by design.
  // RULE C: a strong positive tag alone is sufficient.
  if (strongPositive.length > 0) {
    return { status: 'MATCH', reasons: tagReasons }
  }

  // RULE 6 (negative veto): explicit negative tags with no strong positive
  // to protect it -> excluded.
  if (negative.length > 0) {
    return { status: 'NO_MATCH', reasons: negative.map((t) => T.discover.relevanceEngine.negative(t)) }
  }

  // Conditional negative (ambient/downtempo/chillout) with no house signal
  // at all -> excluded.
  if (conditionalNegative.length > 0 && !hasAnyHouseSignal) {
    return { status: 'NO_MATCH', reasons: conditionalNegative.map((t) => T.discover.relevanceEngine.negative(t)) }
  }

  // RULE D is explicitly deferred (needs more evidence) - a weak positive
  // alone is NOT enough for broad discovery (confirmed example: tag="house"
  // alone must not pass).
  if (weakPositive.length > 0) {
    return { status: 'NO_MATCH', reasons: [...weakPositive.map((t) => `weak-only:${t}`), 'insufficient-without-seed-or-strong-tag'] }
  }

  const ambiguous = matchesAny(input.tags, AMBIGUOUS_TAGS)
  if (ambiguous.length > 0) {
    return { status: 'NO_MATCH', reasons: [...ambiguous.map((t) => T.discover.relevanceEngine.ambiguous(t)), 'not-yet-scored'] }
  }

  return { status: 'NO_MATCH', reasons: input.tags.length === 0 ? ['no-tags-available'] : ['no-positive-signal'] }
}
