// Tests for the mix-trainer color-practice games (5 and 6): the shared
// M/V/R color system plus each game's pure engine. Same manual runner
// convention as the other devserver tests:
//
//   npx tsc devserver/__tests__/mixTrainerColorGames.test.ts --outDir <tmpdir> --module commonjs \
//     --target es2020 --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/devserver/__tests__/mixTrainerColorGames.test.js
import assert from 'node:assert/strict'
import { ALL_LETTERS, COLORS, LETTER_HELP, LETTER_LABEL, compatibilityTier, letterCodeLabel, sharedLetterCount, type MvrLetter } from '../../src/mix-trainer/shared/colorSystem'
import { getTimerPreference, setTimerPreference, timerLabel, TIMER_OPTIONS } from '../../src/mix-trainer/shared/timerPreference'
import { getLivesPreference, setLivesPreference, livesLabel, LIVES_OPTIONS } from '../../src/mix-trainer/shared/livesPreference'
import { checkAnswer, generateQuestion as generateMeaningQuestion, resolveOutcome as resolveMeaningOutcome } from '../../src/mix-trainer/games/game5/colorMeaningEngine'
import { checkAnswers, generateQuestion as generateCompatQuestion, isCorrectPick, resolveOutcome as resolveCompatOutcome } from '../../src/mix-trainer/games/game6/colorCompatibilityEngine'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed++
  console.log(`ok - ${name}`)
}

// Minimal in-memory localStorage stand-in for the manual node runner (no DOM).
;(globalThis as unknown as { localStorage: unknown }).localStorage = (() => {
  let store: Record<string, string> = {}
  return {
    getItem: (k: string) => (k in store ? store[k] : null),
    setItem: (k: string, v: string) => { store[k] = v },
    removeItem: (k: string) => { delete store[k] },
    clear: () => { store = {} },
  }
})()

const green = COLORS.find((c) => c.name === 'GREEN')!
const red = COLORS.find((c) => c.name === 'RED')!
const yellow = COLORS.find((c) => c.name === 'YELLOW')!
const blue = COLORS.find((c) => c.name === 'BLUE')!
const purple = COLORS.find((c) => c.name === 'PURPLE')!

test('COLORS has exactly the 8 rekordbox colors, each with a distinct M/V/R letter set', () => {
  assert.equal(COLORS.length, 8)
  const codes = new Set(COLORS.map((c) => c.letters.slice().sort().join('')))
  assert.equal(codes.size, 8)
})

test('letterCodeLabel formats letters joined by "+", and shows a dash for no letters (GREEN)', () => {
  assert.equal(letterCodeLabel(green), '—')
  assert.equal(letterCodeLabel(blue), 'M+R')
  assert.equal(letterCodeLabel(red), 'M+V+R')
})

test('LETTER_LABEL has the full Spanish names for M/V/R (Melodía V1\'s scheme, not the older H/V/R)', () => {
  assert.equal(LETTER_LABEL.M, 'Melodía')
  assert.equal(LETTER_LABEL.V, 'Voz')
  assert.equal(LETTER_LABEL.R, 'Ritmo')
  assert.deepEqual(ALL_LETTERS, ['M', 'V', 'R'])
})

test('LETTER_HELP explains each letter in plain language - no model/threshold jargon', () => {
  for (const letter of ALL_LETTERS) assert.ok(LETTER_HELP[letter].length > 10)
  for (const jargon of ['SegNet', 'umbral', 'threshold', 'modelo', 'score']) {
    for (const letter of ALL_LETTERS) assert.ok(!LETTER_HELP[letter].toLowerCase().includes(jargon.toLowerCase()), `${letter}: "${jargon}"`)
  }
})

test('sharedLetterCount is the size of the letter intersection', () => {
  assert.equal(sharedLetterCount(green, red), 0)
  assert.equal(sharedLetterCount(yellow, blue), 1) // both have M
  assert.equal(sharedLetterCount(purple, red), 2) // V and R
  assert.equal(sharedLetterCount(red, red), 3)
})

test('compatibilityTier: 0 shared = compatible, 1 = atencion, 2+ = cargado', () => {
  assert.equal(compatibilityTier(green, red), 'compatible')
  assert.equal(compatibilityTier(yellow, blue), 'atencion')
  assert.equal(compatibilityTier(purple, red), 'cargado')
  assert.equal(compatibilityTier(red, red), 'cargado')
})

// --- Game 5: Color Meaning (multi-select, exact match) ---

test('game5 generateQuestion: never repeats the same color twice in a row', () => {
  let q = generateMeaningQuestion()
  for (let i = 0; i < 30; i++) {
    const next = generateMeaningQuestion(q)
    assert.notEqual(next.color.name, q.color.name)
    q = next
  }
})

test('game5 checkAnswer: correct only when marked is EXACTLY the color letters', () => {
  const q = { color: purple } // letters: V, R
  assert.equal(checkAnswer(q, new Set<MvrLetter>(['V', 'R'])), true)
  assert.equal(checkAnswer(q, new Set<MvrLetter>(['R', 'V'])), true) // order doesn't matter
})

test('game5 checkAnswer: a subset (missing a letter) is wrong, no partial credit', () => {
  const q = { color: purple } // V, R
  assert.equal(checkAnswer(q, new Set<MvrLetter>(['V'])), false)
  assert.equal(checkAnswer(q, new Set<MvrLetter>(['R'])), false)
  assert.equal(checkAnswer(q, new Set<MvrLetter>()), false)
})

test('game5 checkAnswer: a superset (one extra letter) is wrong', () => {
  const q = { color: purple } // V, R
  assert.equal(checkAnswer(q, new Set<MvrLetter>(['M', 'V', 'R'])), false)
})

test('game5 checkAnswer: GREEN (no letters) is correct only with nothing marked', () => {
  const q = { color: green }
  assert.equal(checkAnswer(q, new Set<MvrLetter>()), true)
  assert.equal(checkAnswer(q, new Set<MvrLetter>(['M'])), false)
})

test('game5 resolveOutcome: a timeout is always a failure regardless of what was marked', () => {
  const q = { color: purple }
  assert.equal(resolveMeaningOutcome(q, new Set<MvrLetter>(['V', 'R']), true), false)
  assert.equal(resolveMeaningOutcome(q, new Set<MvrLetter>(['V', 'R']), false), true)
})

test('game5 checkAnswer: regression check for EVERY one of the 8 colors, including ORANGE and PURPLE', () => {
  for (const color of COLORS) {
    const q = { color }
    assert.equal(checkAnswer(q, new Set(color.letters)), true, `${color.name} should accept its own exact letter set`)
    // any strict subset (drop one letter) must be wrong
    for (const dropped of color.letters) {
      const subset = new Set(color.letters.filter((l) => l !== dropped))
      assert.equal(checkAnswer(q, subset), false, `${color.name} minus "${dropped}" should be wrong`)
    }
  }
  // spelled out explicitly for the two colors that swapped vs the older H/V/R table (docs/MELODY_V1.md):
  // ORANGE = Melodía + Voz (M+V), PURPLE = Voz + Ritmo (V+R) - distinct from PINK (V only).
  const orange = COLORS.find((c) => c.name === 'ORANGE')!
  assert.deepEqual(orange.letters.slice().sort(), ['M', 'V'])
  assert.equal(checkAnswer({ color: orange }, new Set<MvrLetter>(['M', 'V'])), true)
  assert.equal(checkAnswer({ color: orange }, new Set<MvrLetter>(['V'])), false) // that's PINK's answer, not ORANGE's

  assert.deepEqual(purple.letters.slice().sort(), ['R', 'V'])
  assert.notEqual(purple.hex, COLORS.find((c) => c.name === 'PINK')!.hex)
  assert.equal(checkAnswer({ color: purple }, new Set<MvrLetter>(['V', 'R'])), true)
})

// --- Game 6: Color Compatibility (full 7-color list) ---

test('game6 generateQuestion: candidates are ALL 7 other colors, none equal to the base', () => {
  for (let i = 0; i < 20; i++) {
    const q = generateCompatQuestion()
    assert.equal(q.candidates.length, 7)
    const names = q.candidates.map((c) => c.color.name)
    assert.equal(new Set(names).size, 7)
    assert.ok(!names.includes(q.base.name))
  }
})

test('game6 generateQuestion: each candidate tier matches compatibilityTier(base, candidate)', () => {
  const q = generateCompatQuestion()
  for (const c of q.candidates) {
    assert.equal(c.tier, compatibilityTier(q.base, c.color))
  }
})

test('game6 isCorrectPick: correct exactly when marked matches tier === compatible', () => {
  const compatibleCandidate = { color: red, tier: 'compatible' as const }
  const chargedCandidate = { color: red, tier: 'cargado' as const }
  assert.equal(isCorrectPick(compatibleCandidate, true), true)
  assert.equal(isCorrectPick(compatibleCandidate, false), false)
  assert.equal(isCorrectPick(chargedCandidate, false), true)
  assert.equal(isCorrectPick(chargedCandidate, true), false)
})

test('game6 checkAnswers: true only when every one of the 7 candidates is marked correctly', () => {
  const q = generateCompatQuestion()
  const perfectMarks = new Set(q.candidates.filter((c) => c.tier === 'compatible').map((c) => c.color.name))
  assert.equal(checkAnswers(q, perfectMarks), true)

  const firstWrong = new Set(perfectMarks)
  const flip = q.candidates[0]
  if (firstWrong.has(flip!.color.name)) firstWrong.delete(flip!.color.name)
  else firstWrong.add(flip!.color.name)
  assert.equal(checkAnswers(q, firstWrong), false)
})

test('game6 resolveOutcome: a timeout is always a failure regardless of what was marked', () => {
  const q = generateCompatQuestion()
  const perfectMarks = new Set(q.candidates.filter((c) => c.tier === 'compatible').map((c) => c.color.name))
  assert.equal(resolveCompatOutcome(q, perfectMarks, true), false)
  assert.equal(resolveCompatOutcome(q, perfectMarks, false), true)
})

// --- Timer preference (shared by both games, one storage key each) ---

test('timerLabel formats seconds, and null as "Sin límite"', () => {
  assert.equal(timerLabel(5), '5s')
  assert.equal(timerLabel(null), 'Sin límite')
})

test('TIMER_OPTIONS offers 5s/10s/15s/Sin límite', () => {
  assert.deepEqual(TIMER_OPTIONS, [5, 10, 15, null])
})

test('getTimerPreference defaults to 10s when nothing is stored yet', () => {
  localStorage.clear()
  assert.equal(getTimerPreference('mixtrainer.test.timerSeconds'), 10)
})

test('setTimerPreference/getTimerPreference round-trips a numeric value', () => {
  const key = 'mixtrainer.test.timerSeconds.a'
  setTimerPreference(key, 15)
  assert.equal(getTimerPreference(key), 15)
})

test('setTimerPreference/getTimerPreference round-trips "Sin límite" (null)', () => {
  const key = 'mixtrainer.test.timerSeconds.b'
  setTimerPreference(key, null)
  assert.equal(getTimerPreference(key), null)
})

test('timer preferences for different games/keys do not leak into each other', () => {
  setTimerPreference('mixtrainer.colorMeaning.timerSeconds', 5)
  setTimerPreference('mixtrainer.colorCompatibility.timerSeconds', null)
  assert.equal(getTimerPreference('mixtrainer.colorMeaning.timerSeconds'), 5)
  assert.equal(getTimerPreference('mixtrainer.colorCompatibility.timerSeconds'), null)
})

// --- Lives preference (shared by both games, one storage key each) ---

test('livesLabel formats a number, and null as "Ilimitado"', () => {
  assert.equal(livesLabel(1), '1')
  assert.equal(livesLabel(null), 'Ilimitado')
})

test('LIVES_OPTIONS offers 1/3/5/Ilimitado', () => {
  assert.deepEqual(LIVES_OPTIONS, [1, 3, 5, null])
})

test('getLivesPreference defaults to 3 when nothing is stored yet', () => {
  localStorage.clear()
  assert.equal(getLivesPreference('mixtrainer.test.lives'), 3)
})

test('setLivesPreference/getLivesPreference round-trips a numeric value (1 life = lose on first miss)', () => {
  const key = 'mixtrainer.test.lives.a'
  setLivesPreference(key, 1)
  assert.equal(getLivesPreference(key), 1)
})

test('setLivesPreference/getLivesPreference round-trips "Ilimitado" (null - never game over)', () => {
  const key = 'mixtrainer.test.lives.b'
  setLivesPreference(key, null)
  assert.equal(getLivesPreference(key), null)
})

test('lives preferences for different games/keys do not leak into each other', () => {
  setLivesPreference('mixtrainer.colorMeaning.lives', 1)
  setLivesPreference('mixtrainer.colorCompatibility.lives', null)
  assert.equal(getLivesPreference('mixtrainer.colorMeaning.lives'), 1)
  assert.equal(getLivesPreference('mixtrainer.colorCompatibility.lives'), null)
})

console.log(`\n${passed} passed`)
