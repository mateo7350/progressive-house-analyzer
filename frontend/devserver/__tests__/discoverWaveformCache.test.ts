// Tests for discoverWaveformCache.ts (disk cache for Discover preview-waveform RMS envelopes, keyed by
// releaseUrl+track, never by the signed stream URL; RMS + per-track scaling replaced the original true-peak/fixed
// 0..1 version on 2026-10-15 after a real-data diagnosis - see that file's header comment). Uses a real temp
// directory but a FAKE resolveUrl/decode - no ffmpeg, no network. Same manual runner convention as
// waveformCache.test.ts:
//
//   npx tsc devserver/__tests__/discoverWaveformCache.test.ts --ignoreConfig --outDir <tmpdir> --module commonjs \
//     --target es2022 --lib es2022 --esModuleInterop --skipLibCheck --types node
//   node <tmpdir>/__tests__/discoverWaveformCache.test.js
import assert from 'node:assert/strict'
import { mkdtempSync, existsSync, readdirSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import {
  waveformForRelease,
  rmsEnvelope,
  normalizeToOwnRange,
  MAX_CACHE_ENTRIES,
  PREVIEW_SAMPLE_RATE,
  PREVIEW_PEAKS_PER_SECOND,
} from '../discoverWaveformCache'

let passed = 0
async function test(name: string, fn: () => void | Promise<void>) {
  await fn()
  passed += 1
  console.log(`ok - ${name}`)
}

const BUCKET_SAMPLES = Math.round(PREVIEW_SAMPLE_RATE / PREVIEW_PEAKS_PER_SECOND)

/** A 16-bit PCM buffer of ``n`` samples, all at ``value`` - enough to fill at least one RMS bucket (BUCKET_SAMPLES)
 * at the real PREVIEW_SAMPLE_RATE/PREVIEW_PEAKS_PER_SECOND, unlike a 2-sample buffer which now rounds down to zero
 * buckets. */
function fakePcm(n: number = BUCKET_SAMPLES, value = 32767): Buffer {
  const b = Buffer.alloc(n * 2)
  for (let i = 0; i < n; i++) b.writeInt16LE(value, i * 2)
  return b
}

async function main() {
  await test('rmsEnvelope: one bucket of full-scale samples reads close to 1.0, not a [min,max] pair', () => {
    const samples = new Int16Array(BUCKET_SAMPLES).fill(32767)
    const env = rmsEnvelope(samples, PREVIEW_SAMPLE_RATE, PREVIEW_PEAKS_PER_SECOND)
    assert.equal(env.length, 1)
    assert.ok(Math.abs(env[0]! - 1) < 0.001, `expected ~1.0, got ${env[0]}`)
  })

  await test('rmsEnvelope: a quiet bucket reads much lower than a loud one (energy, not just peak)', () => {
    const quiet = new Int16Array(BUCKET_SAMPLES)
    for (let i = 0; i < quiet.length; i++) quiet[i] = i % 100 === 0 ? 32767 : 0 // one loud sample per 100, mostly silence
    const loud = new Int16Array(BUCKET_SAMPLES).fill(20000)
    const envQuiet = rmsEnvelope(quiet, PREVIEW_SAMPLE_RATE, PREVIEW_PEAKS_PER_SECOND)
    const envLoud = rmsEnvelope(loud, PREVIEW_SAMPLE_RATE, PREVIEW_PEAKS_PER_SECOND)
    // A true-sample-PEAK metric would call these equally "loud" (both touch a high sample value) - RMS must not.
    assert.ok(envQuiet[0]! < envLoud[0]! * 0.2, `expected quiet (${envQuiet[0]}) << loud (${envLoud[0]})`)
  })

  await test('normalizeToOwnRange: the p90 bucket maps to ~1.0, quieter buckets scale proportionally', () => {
    const values = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0] // p90 (index 9 of 10) = 1.0
    const norm = normalizeToOwnRange(values, 90)
    assert.ok(Math.abs(norm[9]! - 1) < 0.001)
    assert.ok(Math.abs(norm[0]! - 0.1) < 0.001) // 0.1 / 1.0
  })

  await test('normalizeToOwnRange: values above the reference percentile exceed 1 (real accents read as taller, not clipped)', () => {
    const values = [...new Array<number>(19).fill(0.1), 2.0] // 19 low values + one real spike - p90 index lands inside the lows
    const norm = normalizeToOwnRange(values, 90)
    assert.ok(norm[19]! > 1.5, `expected the real accent to read well above 1, got ${norm[19]}`)
  })

  await test('normalizeToOwnRange: pure silence never divides by ~0 into NaN/Infinity', () => {
    const norm = normalizeToOwnRange(new Array(10).fill(0))
    assert.ok(norm.every((v) => v === 0))
  })

  await test('waveformForRelease resolves once, decodes once, writes a cache file, and returns a real RMS envelope/duration', async () => {
    const cacheDir = join(mkdtempSync(join(tmpdir(), 'dwf-')), 'cache')
    let resolves = 0
    let decodes = 0
    const result = await waveformForRelease(
      cacheDir,
      'https://artist.bandcamp.com/track/one',
      undefined,
      async () => {
        resolves++
        return 'https://t4.bcbits.com/stream/signed-once'
      },
      async () => {
        decodes++
        return fakePcm()
      },
    )
    assert.equal(resolves, 1)
    assert.equal(decodes, 1)
    assert.equal(result?.envelope.length, 1)
    assert.ok(Math.abs((result?.envelope[0] ?? 0) - 1) < 0.001)
    assert.equal(existsSync(cacheDir), true)
    assert.equal(readdirSync(cacheDir).length, 1)
  })

  await test('a second request for the SAME (releaseUrl, track) is a cache hit - never re-resolves or re-decodes', async () => {
    const cacheDir = join(mkdtempSync(join(tmpdir(), 'dwf-')), 'cache')
    let resolves = 0
    let decodes = 0
    const resolveUrl = async () => {
      resolves++
      return 'https://t4.bcbits.com/stream/first-signature'
    }
    const decode = async () => {
      decodes++
      return fakePcm()
    }
    const first = await waveformForRelease(cacheDir, 'https://artist.bandcamp.com/track/one', undefined, resolveUrl, decode)
    // A re-resolution would normally hand back a DIFFERENT signed URL (time-based signature) - the point of this
    // test is that the cache hit never even calls resolveUrl a second time to find that out.
    const second = await waveformForRelease(cacheDir, 'https://artist.bandcamp.com/track/one', undefined, resolveUrl, decode)
    assert.equal(resolves, 1)
    assert.equal(decodes, 1)
    assert.deepEqual(second, first)
  })

  await test('different track numbers of the SAME release are cached separately', async () => {
    const cacheDir = join(mkdtempSync(join(tmpdir(), 'dwf-')), 'cache')
    const release = 'https://artist.bandcamp.com/album/one'
    let decodes = 0
    const decode = async () => {
      decodes++
      return fakePcm()
    }
    await waveformForRelease(cacheDir, release, 1, async () => 'https://t4.bcbits.com/stream/t1', decode)
    await waveformForRelease(cacheDir, release, 2, async () => 'https://t4.bcbits.com/stream/t2', decode)
    assert.equal(decodes, 2)
    assert.equal(readdirSync(cacheDir).length, 2)
  })

  await test('no public stream (resolveUrl returns null) gives null, never a fabricated empty waveform, and writes nothing', async () => {
    const cacheDir = join(mkdtempSync(join(tmpdir(), 'dwf-')), 'cache')
    let decodes = 0
    const result = await waveformForRelease(
      cacheDir,
      'https://artist.bandcamp.com/track/purchase-only',
      undefined,
      async () => null,
      async () => {
        decodes++
        return fakePcm()
      },
    )
    assert.equal(result, null)
    assert.equal(decodes, 0)
    assert.equal(existsSync(cacheDir), false) // never even created for a track with nothing to cache
  })

  await test('a corrupt cache file is recovered from (re-resolves/re-decodes) instead of throwing', async () => {
    const cacheDir = join(mkdtempSync(join(tmpdir(), 'dwf-')), 'cache')
    await waveformForRelease(cacheDir, 'https://artist.bandcamp.com/track/one', undefined, async () => 'https://t4.bcbits.com/stream/x', async () => fakePcm())
    const file = join(cacheDir, readdirSync(cacheDir)[0]!)
    writeFileSync(file, '{not valid json')
    let decodes = 0
    const result = await waveformForRelease(cacheDir, 'https://artist.bandcamp.com/track/one', undefined, async () => 'https://t4.bcbits.com/stream/x', async () => {
      decodes++
      return fakePcm()
    })
    assert.equal(decodes, 1)
    assert.equal(result?.envelope.length, 1)
  })

  await test('the cache directory never grows past MAX_CACHE_ENTRIES - oldest entries are evicted first', async () => {
    const cacheDir = join(mkdtempSync(join(tmpdir(), 'dwf-')), 'cache')
    const total = MAX_CACHE_ENTRIES + 5
    for (let i = 0; i < total; i++) {
      await waveformForRelease(cacheDir, `https://artist.bandcamp.com/track/${i}`, undefined, async () => `https://t4.bcbits.com/stream/${i}`, async () => fakePcm())
    }
    const names = readdirSync(cacheDir)
    assert.equal(names.length, MAX_CACHE_ENTRIES)
  })

  await test('no mp3/audio bytes are ever written to the cache directory - only small JSON envelope files', async () => {
    const cacheDir = join(mkdtempSync(join(tmpdir(), 'dwf-')), 'cache')
    await waveformForRelease(cacheDir, 'https://artist.bandcamp.com/track/one', undefined, async () => 'https://t4.bcbits.com/stream/x', async () => fakePcm())
    for (const name of readdirSync(cacheDir)) {
      assert.ok(name.endsWith('.json'), `unexpected non-JSON cache file: ${name}`)
    }
  })

  console.log(`\n${passed} tests passed`)
}

void main()
