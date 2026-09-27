// Tests for audioPlayerLogic.ts (the scrubbable seek bar: drag/click position <-> currentTime, mm:ss formatting).
// Same manual runner convention as the other devserver tests:
//
//   npx tsc devserver/__tests__/audioPlayerLogic.test.ts --outDir <tmpdir> --module commonjs --target es2022 \
//     --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/__tests__/audioPlayerLogic.test.js
import assert from 'node:assert/strict'
import { SEEK_BAR_MAX, formatTime, isValidDuration, seekBarToTime, seekBarValue } from '../../src/prepare/audioPlayerLogic'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed++
  console.log(`ok - ${name}`)
}

test('formatTime: mm:ss, clamped to 0 for negative/NaN/undefined-ish input', () => {
  assert.equal(formatTime(0), '0:00')
  assert.equal(formatTime(65), '1:05')
  assert.equal(formatTime(600), '10:00')
  assert.equal(formatTime(59.9), '0:59') // floors, never rounds up to 1:00
  assert.equal(formatTime(-5), '0:00')
  assert.equal(formatTime(NaN), '0:00')
  assert.equal(formatTime(Infinity), '0:00')
})

test('seekBarValue: maps current/duration onto 0..SEEK_BAR_MAX, clamped, 0 while duration is unknown', () => {
  assert.equal(seekBarValue(0, 100), 0)
  assert.equal(seekBarValue(50, 100), SEEK_BAR_MAX / 2)
  assert.equal(seekBarValue(100, 100), SEEK_BAR_MAX)
  assert.equal(seekBarValue(150, 100), SEEK_BAR_MAX) // clamped, never overshoots the bar
  assert.equal(seekBarValue(10, 0), 0) // duration not loaded yet
  assert.equal(seekBarValue(10, -1), 0)
})

test('seekBarToTime: the inverse of seekBarValue - dragging to a bar position jumps to that time', () => {
  assert.equal(seekBarToTime(0, 100), 0)
  assert.equal(seekBarToTime(SEEK_BAR_MAX / 2, 100), 50)
  assert.equal(seekBarToTime(SEEK_BAR_MAX, 100), 100)
  assert.equal(seekBarToTime(SEEK_BAR_MAX, 0), 0) // no duration yet -> nowhere to seek
  assert.equal(seekBarToTime(-50, 100), 0) // out-of-range drag values are clamped
  assert.equal(seekBarToTime(SEEK_BAR_MAX + 500, 100), 100)
})

test('seekBarValue and seekBarToTime round-trip for arbitrary positions (free scrubbing, not just linear play)', () => {
  for (const [current, duration] of [[3.2, 21.868], [0, 45], [44.9, 45], [12, 12]] as const) {
    const value = seekBarValue(current, duration)
    const back = seekBarToTime(value, duration)
    assert.ok(Math.abs(back - current) < duration / SEEK_BAR_MAX + 1e-6, `${current}/${duration} -> ${value} -> ${back}`)
  }
})

// Regression: a piped/streamed ffmpeg mp3 clip has no reliable duration in its container, so the browser's
// <audio>.duration after `loadedmetadata` can be Infinity (not just 0/NaN) - "duration > 0" alone treats Infinity
// as usable and breaks the bar (frozen near 0, dragging jumps to Infinity). isValidDuration() is the single guard
// seekBarValue/seekBarToTime rely on; this pins its exact behaviour.
test('isValidDuration rejects Infinity, NaN, 0 and negatives; accepts any finite positive number', () => {
  assert.equal(isValidDuration(Infinity), false)
  assert.equal(isValidDuration(-Infinity), false)
  assert.equal(isValidDuration(NaN), false)
  assert.equal(isValidDuration(0), false)
  assert.equal(isValidDuration(-5), false)
  assert.equal(isValidDuration(21.868), true)
})

test('an Infinity duration disables the bar exactly like 0 - never lets it drift or accept a drag', () => {
  assert.equal(seekBarValue(7, Infinity), 0)
  assert.equal(seekBarValue(7, 0), 0)
  assert.equal(seekBarToTime(SEEK_BAR_MAX, Infinity), 0)
  assert.equal(formatTime(Infinity), '0:00')
  assert.equal(formatTime(NaN), '0:00')
})

console.log(`\n${passed} tests passed`)
