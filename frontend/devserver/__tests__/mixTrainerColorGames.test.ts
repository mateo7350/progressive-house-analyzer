// Tests for the mix-trainer color-practice games (5 and 6): the shared
// colour list plus each game's pure engine. Same manual runner
// convention as the other devserver tests:
//
//   npx tsc devserver/__tests__/mixTrainerColorGames.test.ts --outDir <tmpdir> --module commonjs \
//     --target es2020 --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/devserver/__tests__/mixTrainerColorGames.test.js
import assert from 'node:assert/strict'
import { ARCS, COLORS, meaningLabel } from '../../src/mix-trainer/shared/colorSystem'
import { getTimerPreference, setTimerPreference, timerLabel, TIMER_OPTIONS } from '../../src/mix-trainer/shared/timerPreference'
import { getLivesPreference, setLivesPreference, livesLabel, LIVES_OPTIONS } from '../../src/mix-trainer/shared/livesPreference'
import { checkAnswer, generateQuestion as generateMeaningQuestion, resolveOutcome as resolveMeaningOutcome } from '../../src/mix-trainer/games/game5/colorMeaningEngine'
import { checkAnswers, generateQuestion as generateCompatQuestion, isCorrectPick, resolveOutcome as resolveCompatOutcome, stepsLabel } from '../../src/mix-trainer/games/game6/colorCompatibilityEngine'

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

const byName = (name: string) => COLORS.find((c) => c.name === name)!

test('eight colours: six arcs, Neutro and Voz, each with its own meaning', () => {
  assert.equal(COLORS.length, 8)
  assert.equal(ARCS.length, 6)
  assert.equal(new Set(COLORS.map(meaningLabel)).size, 8)
  assert.equal(meaningLabel(byName('GREEN')), 'Neutro')
  assert.equal(meaningLabel(byName('PINK')), 'Voz')
  assert.equal(meaningLabel(byName('ORANGE')), 'G/D · Em/Bm')
})

test('an answer button never names the colour it stands for', () => {
  for (const c of COLORS) assert.ok(!meaningLabel(c).toLowerCase().includes(c.title.toLowerCase()), c.name)
})

// --- Game 5: what a colour means (one choice) ---

test('game5 generateQuestion: never repeats the same colour twice in a row', () => {
  let q = generateMeaningQuestion()
  for (let i = 0; i < 30; i++) {
    const next = generateMeaningQuestion(q)
    assert.notEqual(next.color.name, q.color.name)
    q = next
  }
})

test('game5 checkAnswer: only its own meaning is right, for each of the eight', () => {
  for (const color of COLORS) {
    for (const other of COLORS) assert.equal(checkAnswer({ color }, other.name), color === other)
    assert.equal(checkAnswer({ color }, null), false)
  }
})

test('game5 resolveOutcome: a timeout is always a failure', () => {
  const q = { color: byName('PURPLE') }
  assert.equal(resolveMeaningOutcome(q, 'PURPLE', true), false)
  assert.equal(resolveMeaningOutcome(q, 'PURPLE', false), true)
})

// --- Game 6: which arcs mix ---

test('game6: the six arcs are offered, the base included, and three are compatible: itself and its neighbours', () => {
  const wheel = ARCS.map((c) => c.name)
  for (let i = 0; i < 60; i++) {
    const q = generateCompatQuestion()
    assert.equal(q.candidates.length, 6)
    assert.equal(new Set(q.candidates.map((c) => c.color.name)).size, 6)
    const at = wheel.indexOf(q.base.name)
    const expected = [wheel[(at + 5) % 6], wheel[at], wheel[(at + 1) % 6]].sort()
    assert.deepEqual(q.candidates.filter((c) => c.compatible).map((c) => c.color.name).sort(), expected)
    assert.equal(q.candidates.find((c) => c.color.name === q.base.name)!.steps, 0)
  }
})

test('game6: Neutro and Voz never appear', () => {
  for (let i = 0; i < 40; i++) {
    const q = generateCompatQuestion()
    for (const name of [q.base.name, ...q.candidates.map((c) => c.color.name)]) assert.ok(name !== 'GREEN' && name !== 'PINK')
  }
})

test('game6 generateQuestion: never the same base twice in a row', () => {
  let q = generateCompatQuestion()
  for (let i = 0; i < 30; i++) {
    const next = generateCompatQuestion(q)
    assert.notEqual(next.base.name, q.base.name)
    q = next
  }
})

test('game6 stepsLabel', () => {
  assert.deepEqual([0, 1, 2, 3].map(stepsLabel), ['mismo arco', 'vecino', 'a 2 pasos', 'a 3 pasos'])
})

test('game6 isCorrectPick / checkAnswers: every one of the six has to be right', () => {
  const q = generateCompatQuestion()
  for (const c of q.candidates) assert.equal(isCorrectPick(c, c.compatible), true)
  const perfect = new Set(q.candidates.filter((c) => c.compatible).map((c) => c.color.name))
  assert.equal(checkAnswers(q, perfect), true)
  for (const c of q.candidates) {
    const flipped = new Set(perfect)
    if (flipped.has(c.color.name)) flipped.delete(c.color.name)
    else flipped.add(c.color.name)
    assert.equal(checkAnswers(q, flipped), false, c.color.name)
  }
})

test('game6 resolveOutcome: a timeout is always a failure', () => {
  const q = generateCompatQuestion()
  const perfect = new Set(q.candidates.filter((c) => c.compatible).map((c) => c.color.name))
  assert.equal(resolveCompatOutcome(q, perfect, true), false)
  assert.equal(resolveCompatOutcome(q, perfect, false), true)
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
