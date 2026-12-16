import assert from 'node:assert/strict'
import { confirmLeaveMarks, setUnsavedMarks } from '../../src/prepare/unsavedMarks'

const asked: string[] = []
let answer = false
Object.assign(globalThis, { window: { confirm: (text: string) => { asked.push(text); return answer } } })

assert.equal(confirmLeaveMarks(), true, 'nothing marked: nothing to ask')
assert.equal(asked.length, 0)
setUnsavedMarks(true)
assert.equal(confirmLeaveMarks(), false, '«Cancelar» stays')
assert.equal(confirmLeaveMarks(), false, 'and it asks again on the next try')
answer = true
assert.equal(confirmLeaveMarks(), true)
assert.equal(confirmLeaveMarks(), true, 'once accepted the marks are gone: not asked twice')
assert.equal(asked.length, 3)
assert.match(asked[0]!, /sin guardar/)
console.log('unsavedMarks.test: OK')
