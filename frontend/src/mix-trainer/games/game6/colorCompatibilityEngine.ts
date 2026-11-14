// GAME 6: COLOR COMPATIBILITY - pure logic. Shows a base color plus the
// full remaining color list (all 8 minus the base - never a random
// subset), player marks which candidates are "compatible" (no shared H/V/R
// letters with the base). See shared/colorSystem.ts for the tier rule
// (0 shared = compatible, 1 = atención, 2+ = muy cargado).
import { COLORS, type CompatTier, type MixColor, compatibilityTier, shuffled } from '../../shared/colorSystem'

export interface Candidate {
  color: MixColor
  tier: CompatTier
}

export interface CompatibilityQuestion {
  base: MixColor
  candidates: Candidate[] // all 7 non-base colors, shuffled order
}

export function generateQuestion(previous?: CompatibilityQuestion | null): CompatibilityQuestion {
  const pool = previous ? COLORS.filter((c) => c.name !== previous.base.name) : COLORS
  const base = pool[Math.floor(Math.random() * pool.length)] as MixColor
  const candidates = shuffled(COLORS.filter((c) => c.name !== base.name)).map((color) => ({
    color,
    tier: compatibilityTier(base, color),
  }))
  return { base, candidates }
}

/** A candidate is "compatible" in the binary sense used to grade this game
 * only when its tier is exactly 'compatible' (0 shared letters). 'atencion'
 * and 'cargado' both count as "not compatible" for the pick/no-pick
 * decision - the finer distinction is shown as feedback text after answering,
 * not asked as part of the input. */
export function isCorrectPick(candidate: Candidate, marked: boolean): boolean {
  const shouldBeCompatible = candidate.tier === 'compatible'
  return marked === shouldBeCompatible
}

export function checkAnswers(question: CompatibilityQuestion, markedNames: Set<string>): boolean {
  return question.candidates.every((c) => isCorrectPick(c, markedNames.has(c.color.name)))
}

/** A round that timed out is always a failure, regardless of whatever was
 * marked at that point - same as an explicitly wrong confirm. */
export function resolveOutcome(question: CompatibilityQuestion, markedNames: Set<string>, timedOut: boolean): boolean {
  if (timedOut) return false
  return checkAnswers(question, markedNames)
}
