// Tests for waveformCache.ts (disk cache for real-waveform peaks). Uses a real temp directory and real files (mtime
// matters to the cache key) but a FAKE decodePcm - no ffmpeg needed. Same manual runner convention:
//
//   npx tsc devserver/__tests__/waveformCache.test.ts --outDir <tmpdir> --module commonjs --target es2022 \
//     --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/__tests__/waveformCache.test.js
import assert from 'node:assert/strict'
import { mkdtempSync, writeFileSync, existsSync, readdirSync, utimesSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { waveformFor } from '../waveformCache'

let passed = 0
async function test(name: string, fn: () => void | Promise<void>) {
  await fn()
  passed++
  console.log(`ok - ${name}`)
}

/** A tiny valid 16-bit PCM buffer: two samples. */
function fakePcm(): Buffer {
  const b = Buffer.alloc(4)
  b.writeInt16LE(32767, 0)
  b.writeInt16LE(-32768, 2)
  return b
}

async function main() {
  await test('waveformFor decodes once, writes a cache file, and returns real peaks/duration', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'wf-'))
    const audio = join(dir, 'track.wav')
    writeFileSync(audio, 'not real audio - decodePcm is faked')
    const cacheDir = join(dir, 'cache')
    let calls = 0
    const result = await waveformFor(cacheDir, audio, async () => {
      calls++
      return fakePcm()
    })
    assert.equal(calls, 1)
    assert.deepEqual(result.peaks, [[-1, 1]])
    assert.equal(result.durationMs, Math.round((2 / 8000) * 1000)) // 2 fake samples at the 8kHz decode rate
    assert.equal(existsSync(cacheDir), true)
    assert.equal(readdirSync(cacheDir).length, 1) // one cache file for this (path, mtime)
  })

  await test('waveformFor is a cache hit on a second call for the same (unchanged) file - decodePcm not called again', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'wf-'))
    const audio = join(dir, 'track.wav')
    writeFileSync(audio, 'x')
    const cacheDir = join(dir, 'cache')
    let calls = 0
    const decode = async () => {
      calls++
      return fakePcm()
    }
    const first = await waveformFor(cacheDir, audio, decode)
    const second = await waveformFor(cacheDir, audio, decode)
    assert.equal(calls, 1) // second call was a cache hit
    assert.deepEqual(second, first)
  })

  await test('waveformFor recomputes when the file changes (different mtime) - a stale cache is never served', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'wf-'))
    const audio = join(dir, 'track.wav')
    writeFileSync(audio, 'x')
    const cacheDir = join(dir, 'cache')
    let calls = 0
    await waveformFor(cacheDir, audio, async () => {
      calls++
      return fakePcm()
    })
    const future = new Date(Date.now() + 60_000)
    utimesSync(audio, future, future) // simulate the file being re-exported/re-encoded later
    await waveformFor(cacheDir, audio, async () => {
      calls++
      return fakePcm()
    })
    assert.equal(calls, 2)
    assert.equal(readdirSync(cacheDir).length, 2) // old and new cache entries both kept, keyed by mtime
  })

  await test('waveformFor recovers from a corrupt cache file instead of throwing', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'wf-'))
    const audio = join(dir, 'track.wav')
    writeFileSync(audio, 'x')
    const cacheDir = join(dir, 'cache')
    await waveformFor(cacheDir, audio, async () => fakePcm()) // populate the cache once
    const file = join(cacheDir, readdirSync(cacheDir)[0]!)
    writeFileSync(file, '{not valid json')
    let calls = 0
    const result = await waveformFor(cacheDir, audio, async () => {
      calls++
      return fakePcm()
    })
    assert.equal(calls, 1) // recomputed instead of crashing on the corrupt file
    assert.deepEqual(result.peaks, [[-1, 1]])
  })

  console.log(`\n${passed} tests passed`)
}

void main()
