// Tests for waveformPeaks.ts (real-waveform bucketing for "Para revisar"'s timeline). Same manual runner
// convention as the other devserver tests:
//
//   npx tsc devserver/__tests__/waveformPeaks.test.ts --outDir <tmpdir> --module commonjs --target es2022 \
//     --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/__tests__/waveformPeaks.test.js
import assert from 'node:assert/strict'
import { computeWaveformPeaks, pcm16LEToSamples, PEAKS_PER_SECOND } from '../waveformPeaks'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed++
  console.log(`ok - ${name}`)
}

test('computeWaveformPeaks buckets samples into [min, max] pairs, one per sampleRate/peaksPerSecond samples', () => {
  // sampleRate=10, peaksPerSecond=5 -> 2 samples per bucket
  const samples = [0, 32767, -32768, 100, 16384, -16384]
  const peaks = computeWaveformPeaks(samples, 10, 5)
  assert.deepEqual(peaks, [[0, 1], [-1, 0.0031], [-0.5, 0.5]])
})

test('computeWaveformPeaks keeps a short final bucket instead of dropping it', () => {
  const samples = [0, 0, 32767] // sampleRate=10, peaksPerSecond=5 -> bucket size 2 -> buckets [0,0] and [32767] (short)
  const peaks = computeWaveformPeaks(samples, 10, 5)
  assert.equal(peaks.length, 2)
  assert.deepEqual(peaks[0], [0, 0])
  assert.deepEqual(peaks[1], [1, 1])
})

test('computeWaveformPeaks returns [] for empty input, a non-positive sample rate, or non-positive peaksPerSecond', () => {
  assert.deepEqual(computeWaveformPeaks([], 8000, PEAKS_PER_SECOND), [])
  assert.deepEqual(computeWaveformPeaks([1, 2, 3], 0, PEAKS_PER_SECOND), [])
  assert.deepEqual(computeWaveformPeaks([1, 2, 3], 8000, 0), [])
})

test('computeWaveformPeaks values are always within -1..1, even at the extremes of a 16-bit sample', () => {
  const peaks = computeWaveformPeaks([32767, -32768], 8000, 8000) // 1 sample per bucket
  for (const [mn, mx] of peaks) {
    assert.ok(mn >= -1 && mn <= 1)
    assert.ok(mx >= -1 && mx <= 1)
  }
  assert.deepEqual(peaks, [[1, 1], [-1, -1]])
})

test('computeWaveformPeaks: silence (all zeros) buckets to [0, 0]', () => {
  assert.deepEqual(computeWaveformPeaks([0, 0, 0, 0], 8000, 4000), [[0, 0], [0, 0]])
})

test('pcm16LEToSamples reads little-endian 16-bit samples from a raw byte buffer', () => {
  // 0x0000 = 0, 0x7fff = 32767, 0x8000 = -32768 (two's complement), little-endian byte order
  const buf = Uint8Array.from([0x00, 0x00, 0xff, 0x7f, 0x00, 0x80])
  const samples = pcm16LEToSamples(buf)
  assert.deepEqual(Array.from(samples), [0, 32767, -32768])
})

test('pcm16LEToSamples ignores a trailing odd byte instead of throwing', () => {
  const buf = Uint8Array.from([0x00, 0x00, 0xff]) // one full sample + one stray byte
  const samples = pcm16LEToSamples(buf)
  assert.deepEqual(Array.from(samples), [0])
})

console.log(`\n${passed} tests passed`)
