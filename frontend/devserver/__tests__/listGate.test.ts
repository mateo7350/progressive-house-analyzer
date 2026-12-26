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
  gate.shown()
  const older = gate.latest()
  assert.ok(older(), 'nothing newer yet')
  const newer = gate.latest()
  assert.ok(!older(), 'the older read is ignored even if it arrives last')
  assert.ok(newer())
})

void test('with nothing on screen yet, the first read to arrive is shown without waiting for a newer one', () => {
  const gate = listGate()
  const first = gate.latest()
  const second = gate.latest()
  assert.ok(first(), 'opening the app asks twice: the first answer is not thrown away')
  gate.shown()
  assert.ok(second(), 'and the newer one still counts')
  assert.ok(!first(), 'once something is shown, an older read no longer does')
})
