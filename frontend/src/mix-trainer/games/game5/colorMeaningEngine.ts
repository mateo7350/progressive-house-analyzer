// GAME 5: COLOR MEANING - pure logic. Shows a color swatch, player marks
// which full component labels (Melodía/Voz/Ritmo) make up that color.
// Exact-match only: no partial credit for a subset or a superset of the
// correct labels.
import { COLORS, type MvrLetter, type MixColor } from '../../shared/colorSystem'

export interface ColorMeaningQuestion {
  color: MixColor
}

export function generateQuestion(previous?: ColorMeaningQuestion | null): ColorMeaningQuestion {
  const pool = previous ? COLORS.filter((c) => c.name !== previous.color.name) : COLORS
  const color = pool[Math.floor(Math.random() * pool.length)] as MixColor
  return { color }
}

/** Correct only when `marked` is EXACTLY the color's letter set - marking a
 * strict subset or adding an extra letter is always wrong, never partial
 * credit. */
export function checkAnswer(question: ColorMeaningQuestion, marked: Set<MvrLetter>): boolean {
  const correct = question.color.letters
  if (marked.size !== correct.length) return false
  return correct.every((l) => marked.has(l))
}

/** A round that timed out is always a failure, regardless of whatever was
 * marked at that point - same as an explicitly wrong confirm. */
export function resolveOutcome(question: ColorMeaningQuestion, marked: Set<MvrLetter>, timedOut: boolean): boolean {
  if (timedOut) return false
  return checkAnswer(question, marked)
}
