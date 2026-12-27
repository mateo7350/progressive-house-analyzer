// «Calzar el pivot» asks for the waveforms of the two drawn tracks only; the pool that can come up is unchanged.
import assert from 'node:assert/strict'
import test from 'node:test'
import { drawPlayableQuestion } from '../../src/mix-trainer/games/game2/pivotMatchEngine'
import type { PivotMatchQuestion } from '../../src/mix-trainer/shared/pivotMatchTypes'

const pivot = { quadratureIndex: 5, timeSeconds: 40, sourceKind: 'down' as const, sourceLabel: 'Down', sourceQuadratureIndex: 4 }
const question = (a: string, b: string): PivotMatchQuestion => ({
  trackAId: a, trackBId: b, pivotA: pivot, pivotB: pivot, idealLaunch: { quadratureIndex: 1, timeSeconds: 0 },
})
const all = ['a', 'b', 'c', 'd'].flatMap((x, _i, ids) => ids.filter((y) => y !== x).map((y) => question(x, y)))

void test('only the two tracks of the drawn question are asked for', async () => {
  const asked: string[] = []
  const drawn = await drawPlayableQuestion(all, null, async (id) => { asked.push(id); return `wave ${id}` })
  assert.ok(drawn)
  assert.deepEqual(asked.sort(), [drawn.question.trackAId, drawn.question.trackBId].sort())
  assert.deepEqual(drawn.waveforms, [`wave ${drawn.question.trackAId}`, `wave ${drawn.question.trackBId}`])
  assert.equal(drawn.questions, all)
})

void test('a track without a waveform never comes up, and every other question still can', async () => {
  const seen = new Set<string>()
  for (let i = 0; i < 300; i += 1) {
    const drawn = await drawPlayableQuestion(all, null, async (id) => (id === 'a' ? null : id))
    assert.ok(drawn)
    seen.add(`${drawn.question.trackAId}${drawn.question.trackBId}`)
  }
  assert.deepEqual([...seen].sort(), ['bc', 'bd', 'cb', 'cd', 'db', 'dc'])
})

void test('with no pair of waveforms there is no question', async () => {
  assert.equal(await drawPlayableQuestion(all, null, async (id) => (id === 'a' ? id : null)), null)
  assert.equal(await drawPlayableQuestion([], null, async (id) => id), null)
})
