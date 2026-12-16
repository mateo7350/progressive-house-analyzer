// Tests for waveformPeaks.ts (raw PCM bytes -> samples). Same manual runner
// convention as the other devserver tests:
//
//   npx tsc devserver/__tests__/waveformPeaks.test.ts --outDir <tmpdir> --module commonjs --target es2022 \
//     --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/__tests__/waveformPeaks.test.js
import assert from 'node:assert/strict'
import { pcm16LEToSamples } from '../waveformPeaks'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed++
  console.log(`ok - ${name}`)
}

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
