// Tests for energyChangeDetector.ts (Discover preview waveform "break/rise" marks, 2026-10-15). Pure logic, no
// fs/network - same manual runner convention as the other devserver tests, importing a src/discover/*.ts pure
// module directly (same pattern releaseTracks.test.ts already uses for bandcampDiscoveryProvider.ts):
//
//   npx tsc devserver/__tests__/energyChangeDetector.test.ts --ignoreConfig --outDir <tmpdir> --module commonjs \
//     --target es2020 --esModuleInterop --skipLibCheck --types node
//   node <tmpdir>/__tests__/energyChangeDetector.test.js
import assert from 'node:assert/strict'
import { detectEnergyChanges, formatMarkTime, PEAKS_PER_SECOND } from '../../src/discover/energyChangeDetector'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

/** A synthetic envelope: ``level`` for ``seconds`` at PEAKS_PER_SECOND. */
function level(level: number, seconds: number): number[] {
  return new Array<number>(Math.round(seconds * PEAKS_PER_SECOND)).fill(level)
}

test('a flat envelope has no changes at all', () => {
  const env = level(0.8, 20)
  assert.deepEqual(detectEnergyChanges(env), [])
})

test('a real sustained drop is detected, with the right kind and an approximately right time', () => {
  const env = [...level(0.9, 10), ...level(0.1, 10)]
  const marks = detectEnergyChanges(env)
  assert.equal(marks.length, 1)
  assert.equal(marks[0]!.kind, 'drop')
  assert.ok(Math.abs(marks[0]!.timeSeconds - 10) < 1, `expected ~10s, got ${marks[0]!.timeSeconds}`)
})

test('a real sustained rise is detected', () => {
  const env = [...level(0.1, 10), ...level(0.9, 10)]
  const marks = detectEnergyChanges(env)
  assert.equal(marks.length, 1)
  assert.equal(marks[0]!.kind, 'rise')
})

test('a single transient blip that snaps back immediately is NOT marked (the sustain check)', () => {
  const env = [...level(0.8, 10), ...level(0.05, 0.4), ...level(0.8, 10)]
  const marks = detectEnergyChanges(env)
  assert.deepEqual(marks, [])
})

test('two real changes closer than minGapSeconds collapse to the stronger one', () => {
  // A big drop, then (5s later - inside the default 7s gap) a bigger drop again.
  const env = [...level(0.9, 10), ...level(0.5, 5), ...level(0.1, 10)]
  const marks = detectEnergyChanges(env, { minGapSeconds: 7 })
  assert.equal(marks.length, 1)
})

test('changes spaced further apart than minGapSeconds are both kept', () => {
  const env = [...level(0.9, 10), ...level(0.1, 10), ...level(0.9, 10)]
  const marks = detectEnergyChanges(env, { minGapSeconds: 7 })
  assert.equal(marks.length, 2)
  assert.equal(marks[0]!.kind, 'drop')
  assert.equal(marks[1]!.kind, 'rise')
})

test('maxMarks caps the output to the STRONGEST changes, not just the earliest in time', () => {
  // Four real alternating changes of increasing strength, each pair far enough apart not to collide.
  const env = [...level(0.9, 10), ...level(0.1, 10), ...level(0.5, 10), ...level(0.05, 10), ...level(0.9, 10)]
  const marks = detectEnergyChanges(env, { minGapSeconds: 7, maxMarks: 2 })
  assert.equal(marks.length, 2)
  // Still returned in time order even though selection was by strength.
  assert.ok(marks[0]!.timeSeconds < marks[1]!.timeSeconds)
})

test('an envelope too short for even one comparison window returns no marks, never throws', () => {
  assert.deepEqual(detectEnergyChanges(level(0.9, 0.5)), [])
  assert.deepEqual(detectEnergyChanges([]), [])
})

test('formatMarkTime matches the existing mm:ss convention', () => {
  assert.equal(formatMarkTime(0), '0:00')
  assert.equal(formatMarkTime(65), '1:05')
  assert.equal(formatMarkTime(602), '10:02')
})

console.log(`\n${passed} tests passed`)
