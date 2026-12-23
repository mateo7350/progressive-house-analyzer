// Tests for src/prepare/questionQueue.ts: the voice cards of ONE track, and the grouping of adjacent stretches.
import assert from 'node:assert/strict'
import { buildQueue, groupId } from '../../src/prepare/questionQueue'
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
  const q = buildQueue([voz(0, 16), voz(16, 32), voz(32, 48)])
  assert.equal(q.length, 1)
  assert.equal(q[0]!.questions.length, 3)
  assert.equal(q[0]!.startSeconds, 0)
  assert.equal(q[0]!.endSeconds, 48)
  assert.equal(q[0]!.id, groupId(voz(0, 16)))
})

test('"Uno por uno" splits a group back into its stretches', () => {
  const first = voz(0, 16)
  const q = buildQueue([first, voz(16, 32), voz(32, 48)], new Set([groupId(first)]))
  assert.deepEqual(q.map((i) => i.questions.length), [1, 1, 1])
})

test('stretches that are not adjacent, or not in the same state, are never grouped', () => {
  assert.equal(buildQueue([voz(0, 16), voz(40, 56)]).length, 2)
  assert.equal(buildQueue([voz(0, 16, 0), voz(16, 32, 1)]).length, 2)
})

test('cards come in time order, whatever their kind', () => {
  const q = buildQueue([other('frase', 90), voz(10, 26), other('compas', 50)])
  assert.deepEqual(q.map((i) => i.kind), ['voz', 'compas', 'frase'])
})

test('a voice run that is interrupted by another kind in time is still grouped by adjacency only', () => {
  const q = buildQueue([voz(0, 16), other('compas', 8), voz(16, 32)])
  assert.equal(q.filter((i) => i.kind === 'voz').reduce((a, i) => a + i.questions.length, 0), 2)
})

console.log(`${passed} passed`)
