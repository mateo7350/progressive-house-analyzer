// Tests for src/prepare/questionQueue.ts: the queue of ONE track (one card at a time), the grouping of adjacent voice stretches and the progress text.
import assert from 'node:assert/strict'
import { buildQueue, clampIndex, groupId, overallProgress, progressText } from '../../src/prepare/questionQueue'
import type { DudaQuestion } from '../../src/prepare/reviewLogic'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed++
  console.log(`ok - ${name}`)
}

const voz = (start: number, end: number, currentVocal: number | null = 0): DudaQuestion => ({
  id: `voz:1:${start}`, kind: 'voz', contentId: '1', seconds: start, endSeconds: end, currentVocal, bar: 1, pulse: 1, barLabel: 'Compás 1', message: 'm', closeLabel: 'Que decida PHA',
})
const other = (kind: DudaQuestion['kind'], at: number): DudaQuestion => ({ id: `${kind}:1`, kind, contentId: '1', seconds: at, bar: 1, pulse: 1, barLabel: 'Compás 1', message: 'm', closeLabel: null })

test('adjacent voice stretches in the same state are ONE card that answers all of them', () => {
  const q = buildQueue([voz(0, 16), voz(16, 32), voz(32, 48)], false)
  assert.equal(q.length, 1)
  assert.equal(q[0]!.questions.length, 3)
  assert.equal(q[0]!.startSeconds, 0)
  assert.equal(q[0]!.endSeconds, 48)
  assert.equal(q[0]!.id, groupId(voz(0, 16)))
})

test('"Uno por uno" splits a group back into its stretches', () => {
  const first = voz(0, 16)
  const q = buildQueue([first, voz(16, 32), voz(32, 48)], false, new Set([groupId(first)]))
  assert.deepEqual(q.map((i) => i.questions.length), [1, 1, 1])
})

test('stretches that are not adjacent, or not in the same state, are never grouped', () => {
  assert.equal(buildQueue([voz(0, 16), voz(40, 56)], false).length, 2)
  assert.equal(buildQueue([voz(0, 16, 0), voz(16, 32, 1)], false).length, 2)
})

test('cards come in time order, whatever their kind; the over-limit question goes last (it has no place in time)', () => {
  const q = buildQueue([other('frase', 90), voz(10, 26), other('compas', 50)], true)
  assert.deepEqual(q.map((i) => i.kind), ['voz', 'compas', 'frase', 'over_limit'])
  assert.deepEqual(q[3]!.questions, [])
})

test('a voice run that is interrupted by another kind in time is still grouped by adjacency only', () => {
  const q = buildQueue([voz(0, 16), other('compas', 8), voz(16, 32)], false)
  assert.equal(q.filter((i) => i.kind === 'voz').reduce((a, i) => a + i.questions.length, 0), 2)
})

test('clampIndex: after an answer the same position is shown, or the last card; 0 for an empty queue', () => {
  assert.equal(clampIndex(2, 3), 2)
  assert.equal(clampIndex(5, 3), 2)
  assert.equal(clampIndex(0, 0), 0)
  assert.equal(clampIndex(-1, 3), 0)
})

test('progress: "Pregunta 1 de 3 de este track · 12 de 34" - the total of the session never shrinks as answers come in', () => {
  assert.deepEqual(overallProgress(34, 23), { k: 12, n: 34 })
  assert.equal(progressText(0, 3, 34, 23), 'Pregunta 1 de 3 de este track · 12 de 34')
  assert.deepEqual(overallProgress(10, 12), { k: 1, n: 12 }) // new questions appeared: the total grows, never "13 de 12"
})

console.log(`${passed} passed`)
