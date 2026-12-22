// «Sacar track»: where each track is, which calls take it out, and when the button may be pressed.
import assert from 'node:assert/strict'
import {
  DEFAULT_REMOVE_DIALOG_STATE, canConfirmRemove, classify, outcomeText, planRemoval,
  type RemoveRow,
} from '../../src/prepare/removeTrackLogic'

let passed = 0
function test(name: string, fn: () => void): void {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

const preview = { ok: true as const, key: '1', contentId: '1', title: 'X', path: 'p', playlists: [], cueCount: 0, cascadeCounts: {}, hasDecision: false, hasVocalAnswers: false, inTrackRegistry: true, rekordboxOpen: false }
const notInRb = { ok: false as const, key: 'k', error: 'NOT_IN_REKORDBOX' }

const inRekordbox = classify({ id: '1', label: 'En RB', key: '1', registryTrackId: 'r1' }, preview, { ok: true, stillInRekordbox: true })
const unanalyzed = classify({ id: 'u', label: 'Sin analizar', registryTrackId: 'r2' }, undefined, { ok: true, stillInRekordbox: true })
const outside = classify({ id: 'o', label: 'Importado', key: 'k', registryTrackId: 'r3' }, notInRb, { ok: true, stillInRekordbox: false })
const ghost = classify({ id: 'g', label: 'Fantasma', key: 'g' }, { ...notInRb, key: 'g' }, undefined)

test('classify: each track is placed where it is', () => {
  assert.deepEqual([inRekordbox.where, unanalyzed.where, outside.where, ghost.where], ['rekordbox', 'rekordbox_unanalyzed', 'outside', 'outside'])
  assert.ok([inRekordbox, unanalyzed, outside, ghost].every((r) => !r.blocked))
})

test('classify: what cannot be read is left out, never guessed', () => {
  const failed: RemoveRow[] = [
    classify({ id: 'a', label: 'a', key: 'a' }, { ok: false, key: 'a', error: 'UNKNOWN_TRACK', message: 'no' }, undefined),
    classify({ id: 'b', label: 'b', registryTrackId: 'rb' }, undefined, { ok: false, message: 'no está' }),
    classify({ id: 'c', label: 'c' }, undefined, undefined),
  ]
  assert.ok(failed.every((r) => r.blocked))
  assert.deepEqual(planRemoval(failed, true), { deleteKeys: [], hideKeys: [], forgetKeys: [], registry: [] })
})

test('plan: without «también de Rekordbox» a track there is only hidden - nothing of it is moved or deleted', () => {
  const plan = planRemoval([inRekordbox], false)
  assert.deepEqual([plan.deleteKeys, plan.hideKeys, plan.forgetKeys, plan.registry], [[], ['1'], [], []])
})

test('plan: with it, the track is deleted from Rekordbox', () => {
  const plan = planRemoval([inRekordbox], true)
  assert.deepEqual([plan.deleteKeys, plan.hideKeys, plan.registry], [['1'], [], []])
})

test('plan: tracks that are not analyzed or not in Rekordbox never reach a Rekordbox delete', () => {
  const plan = planRemoval([unanalyzed, outside, ghost], true)
  assert.deepEqual(plan.deleteKeys, [])
  assert.deepEqual(plan.forgetKeys, ['k', 'g'])
  assert.deepEqual(plan.registry.map((r) => r.registryTrackId), ['r2', 'r3'])
})

test('the question defaults to "solo de PHA"', () => {
  assert.equal(DEFAULT_REMOVE_DIALOG_STATE.alsoRekordbox, false)
  assert.equal(outcomeText(inRekordbox, false).includes('quedan como están'), true)
  assert.equal(outcomeText(inRekordbox, true).includes('Se borra de Rekordbox'), true)
})

test('confirm: needs the checkbox; deleting needs Rekordbox closed; several deletes need the typed phrase', () => {
  const ack = { ...DEFAULT_REMOVE_DIALOG_STATE, acknowledged: true }
  assert.equal(canConfirmRemove([inRekordbox], false, DEFAULT_REMOVE_DIALOG_STATE), false)
  assert.equal(canConfirmRemove([inRekordbox], true, ack), true) // only hiding: Rekordbox may stay open
  assert.equal(canConfirmRemove([inRekordbox], true, { ...ack, alsoRekordbox: true }), false)
  assert.equal(canConfirmRemove([inRekordbox], false, { ...ack, alsoRekordbox: true }), true)
  const two = [inRekordbox, { ...inRekordbox, target: { ...inRekordbox.target, id: '2', key: '2' } }]
  assert.equal(canConfirmRemove(two, false, { ...ack, alsoRekordbox: true }), false)
  assert.equal(canConfirmRemove(two, false, { ...ack, alsoRekordbox: true, typed: 'BORRAR 2' }), true)
})

console.log(`\n${passed} tests passed`)
