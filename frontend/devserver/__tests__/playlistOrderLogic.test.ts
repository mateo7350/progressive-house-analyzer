// «Cambiar el orden» of a playlist: the draft and what it says about itself.
import assert from 'node:assert/strict'
import { hasRepeats, isDirty, move, moveTo, movedCount, putBack, removedIds, startDraft, take } from '../../src/library/playlistOrderLogic'

let passed = 0
function test(name: string, fn: () => void): void {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

test('a new draft is the order Rekordbox has, with nothing changed', () => {
  const d = startDraft(['a', 'b', 'c'])
  assert.deepEqual(d.order, ['a', 'b', 'c'])
  assert.equal(isDirty(d), false)
  assert.equal(movedCount(d), 0)
})

test('move swaps with the neighbour and stops at both ends', () => {
  const d = startDraft(['a', 'b', 'c'])
  assert.deepEqual(move(d, 2, -1).order, ['a', 'c', 'b'])
  assert.deepEqual(move(d, 0, -1).order, ['a', 'b', 'c'])
  assert.deepEqual(move(d, 2, 1).order, ['a', 'b', 'c'])
  assert.equal(d.order.join(), 'a,b,c', 'the draft it was given is never changed')
})

test('dragging takes a track to another place and the ones between make room', () => {
  const d = startDraft(['a', 'b', 'c', 'd'])
  assert.deepEqual(moveTo(d, 0, 2).order, ['b', 'c', 'a', 'd'])
  assert.deepEqual(moveTo(d, 3, 1).order, ['a', 'd', 'b', 'c'])
  assert.deepEqual(moveTo(d, 1, 1).order, d.order)
  assert.deepEqual(moveTo(d, 1, 9).order, d.order)
})

test('moving a track and moving it back is no change', () => {
  const d = move(move(startDraft(['a', 'b', 'c']), 1, 1), 2, -1)
  assert.equal(isDirty(d), false)
})

test('take removes one track; putBack returns it where it was', () => {
  const d = take(startDraft(['a', 'b', 'c', 'd']), 1)
  assert.deepEqual(d.order, ['a', 'c', 'd'])
  assert.deepEqual(removedIds(d), ['b'])
  assert.equal(isDirty(d), true)
  assert.deepEqual(putBack(d, 'b').order, ['a', 'b', 'c', 'd'])
  assert.equal(isDirty(putBack(d, 'b')), false)
})

test('putBack of the first track goes first; of a track already in, or unknown, does nothing', () => {
  const d = take(startDraft(['a', 'b', 'c']), 0)
  assert.deepEqual(putBack(d, 'a').order, ['a', 'b', 'c'])
  assert.deepEqual(putBack(d, 'b'), d)
  assert.deepEqual(putBack(d, 'zzz'), d)
})

test('putBack after the neighbour that is still there, even when that one moved', () => {
  let d = startDraft(['a', 'b', 'c'])
  d = take(d, 1)
  d = move(d, 0, 1)
  assert.deepEqual(d.order, ['c', 'a'])
  assert.deepEqual(putBack(d, 'b').order, ['c', 'a', 'b'])
})

test('movedCount is the fewest tracks that had to move: not every row that slid', () => {
  assert.equal(movedCount(move(startDraft(['a', 'b', 'c']), 0, 1)), 1)
  const five = startDraft(['a', 'b', 'c', 'd', 'e'])
  assert.equal(movedCount(moveTo(five, 4, 0)), 1)
  assert.equal(movedCount(moveTo(five, 0, 4)), 1)
  assert.equal(movedCount(moveTo(moveTo(five, 4, 0), 4, 1)), 2)
  assert.equal(movedCount(take(startDraft(['a', 'b', 'c']), 0)), 0)
  assert.equal(movedCount(startDraft(['a', 'b'])), 0)
})

test('hasRepeats: the same track twice cannot be edited', () => {
  assert.equal(hasRepeats(['a', 'b', 'a']), true)
  assert.equal(hasRepeats(['a', 'b']), false)
})

console.log(`${passed} tests passed`)
