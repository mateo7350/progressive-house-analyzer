// GAME 5: what a colour means - pure logic. Shows a colour swatch; the player picks the ONE meaning it has
// (an option is identified by the colour it belongs to).
import { COLORS, type MixColor } from '../../shared/colorSystem'

export interface ColorMeaningQuestion {
  color: MixColor
}

export function generateQuestion(previous?: ColorMeaningQuestion | null): ColorMeaningQuestion {
  const pool = previous ? COLORS.filter((c) => c.name !== previous.color.name) : COLORS
  const color = pool[Math.floor(Math.random() * pool.length)] as MixColor
  return { color }
}

export function checkAnswer(question: ColorMeaningQuestion, marked: string | null): boolean {
  return marked === question.color.name
}

/** A round that timed out is always a failure, regardless of whatever was
 * marked at that point - same as an explicitly wrong confirm. */
export function resolveOutcome(question: ColorMeaningQuestion, marked: string | null, timedOut: boolean): boolean {
  if (timedOut) return false
  return checkAnswer(question, marked)
}
