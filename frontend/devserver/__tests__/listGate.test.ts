// Tests for src/prepare/listGate.ts: a track list read while something is being saved is not shown.
import assert from 'node:assert/strict'
import test from 'node:test'
import { listGate } from '../../src/prepare/listGate'

void test('a list is shown unless a save ran at any moment between asking for it and its arrival', () => {
  const gate = listGate()
  assert.ok(gate.asking()(), 'nothing being saved')

  const before = gate.asking()
  const done = gate.saving()
  assert.ok(!before(), 'asked before a save, arrives during it')
  const during = gate.asking()
  assert.ok(!during(), 'asked and arrives during a save')
  done()
  assert.ok(!before(), 'asked before a save, arrives after it')
  assert.ok(!during(), 'asked during a save, arrives after it')
  assert.ok(gate.asking()(), 'asked after the save')

  const first = gate.saving()
  const second = gate.saving()
  first()
  assert.ok(!gate.asking()(), 'another save is still running')
  second()
  assert.ok(gate.asking()())
})

void test('when two reads overlap only the last one asked counts, whichever arrives first', () => {
  const gate = listGate()
  const older = gate.latest()
  assert.ok(older(), 'nothing newer yet')
  const newer = gate.latest()
  assert.ok(!older(), 'the older read is ignored even if it arrives last')
  assert.ok(newer())
})
