// GAME 6: which colours mix - pure logic. Shows a base arc and the six arcs (the base included); the player marks the
// compatible ones. Which they are comes from the system's own wheel distance (arcWheel.generated.ts): itself and its
// two neighbours. Neutro and Voz are not part of this game.
import { ARCS, shuffled, type MixColor } from '../../shared/colorSystem'
import { ARC_WHEEL } from './arcWheel.generated'
import { T } from '../../../texts'

export interface Candidate {
  color: MixColor
  compatible: boolean
  /** Steps on the wheel from the base: 0 to 3. */
  steps: number
}

export interface CompatibilityQuestion {
  base: MixColor
  candidates: Candidate[] // the six arcs, shuffled order
}

export function generateQuestion(previous?: CompatibilityQuestion | null): CompatibilityQuestion {
  const pool = previous ? ARCS.filter((c) => c.name !== previous.base.name) : ARCS
  const base = pool[Math.floor(Math.random() * pool.length)] as MixColor
  const candidates = shuffled(ARCS).map((color) => ({
    color,
    compatible: ARC_WHEEL.compatible[base.name]!.includes(color.name),
    steps: ARC_WHEEL.steps[base.name]![color.name]!,
  }))
  return { base, candidates }
}

export function stepsLabel(steps: number): string {
  if (steps === 0) return T.mixTrainer.game6ColorCompatibilityEngine.mismoArco
  return steps === 1 ? T.mixTrainer.game6ColorCompatibilityEngine.vecino : T.mixTrainer.game6ColorCompatibilityEngine.aPasos(steps)
}

export function isCorrectPick(candidate: Candidate, marked: boolean): boolean {
  return marked === candidate.compatible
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
