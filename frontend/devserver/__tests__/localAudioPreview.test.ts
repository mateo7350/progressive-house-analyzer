// Tests for localAudioPreview.ts's decodePcmFromStdin (2026-10-15 "waveform preview before importing" feature).
// Uses the REAL ffmpeg already on PATH (same as waveformCache.test.ts and discoverWaveformCache.test.ts would if
// they exercised ffmpeg directly) against a tiny synthetic WAV built in memory - no real audio file, no network,
// no disk write by this code path (the whole point of decodePcmFromStdin is that it never touches disk). Same
// manual runner convention:
//
//   npx tsc devserver/__tests__/localAudioPreview.test.ts --ignoreConfig --outDir <tmpdir> --module commonjs \
//     --target es2022 --lib es2022 --esModuleInterop --skipLibCheck --types node
//   node <tmpdir>/__tests__/localAudioPreview.test.js
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { Readable } from 'node:stream'
import { decodePcmFromStdin } from '../localAudioPreview'
import { pcm16LEToSamples } from '../waveformPeaks'
import { PREVIEW_SAMPLE_RATE } from '../discoverWaveformCache'

let passed = 0
async function test(name: string, fn: () => void | Promise<void>) {
  await fn()
  passed += 1
  console.log(`ok - ${name}`)
}

function findFfmpegSync(): string | null {
  try {
    const finder = process.platform === 'win32' ? 'where' : 'which'
    const out = execFileSync(finder, ['ffmpeg'], { encoding: 'utf-8' })
    return out.split(/\r?\n/)[0]!.trim() || null
  } catch {
    return null
  }
}

/** A minimal valid mono 16-bit PCM WAV, already at PREVIEW_SAMPLE_RATE so ffmpeg can pass it straight through with
 * no resampling - keeps the decoded samples an exact, predictable match to the input. */
function buildWav(samples: Int16Array, sampleRate: number): Buffer {
  const dataSize = samples.length * 2
  const buf = Buffer.alloc(44 + dataSize)
  buf.write('RIFF', 0, 'ascii')
  buf.writeUInt32LE(36 + dataSize, 4)
  buf.write('WAVE', 8, 'ascii')
  buf.write('fmt ', 12, 'ascii')
  buf.writeUInt32LE(16, 16) // fmt chunk size
  buf.writeUInt16LE(1, 20) // PCM
  buf.writeUInt16LE(1, 22) // mono
  buf.writeUInt32LE(sampleRate, 24)
  buf.writeUInt32LE(sampleRate * 2, 28) // byte rate (1 channel * 2 bytes)
  buf.writeUInt16LE(2, 32) // block align
  buf.writeUInt16LE(16, 34) // bits per sample
  buf.write('data', 36, 'ascii')
  buf.writeUInt32LE(dataSize, 40)
  for (let i = 0; i < samples.length; i++) buf.writeInt16LE(samples[i]!, 44 + i * 2)
  return buf
}

async function main() {
  const ffmpeg = findFfmpegSync()
  if (!ffmpeg) {
    console.log('SKIPPED - no ffmpeg on PATH (same prerequisite every other ffmpeg-backed test in this project has)')
    return
  }

  await test('decodePcmFromStdin decodes a real synthetic WAV piped via stdin - never writes to disk', async () => {
    const n = PREVIEW_SAMPLE_RATE // 1 second
    const input = new Int16Array(n)
    for (let i = 0; i < n; i++) input[i] = 10000 // constant, well inside 16-bit range
    const wav = buildWav(input, PREVIEW_SAMPLE_RATE)
    const fakeReq = Readable.from(wav) as unknown as import('node:http').IncomingMessage
    const pcm = await decodePcmFromStdin(ffmpeg, fakeReq)
    const samples = pcm16LEToSamples(pcm)
    assert.ok(samples.length > 0)
    // Same sample rate in and out (no resampling needed) -> count and values should match closely.
    assert.ok(Math.abs(samples.length - n) <= 4, `expected ~${n} samples, got ${samples.length}`)
    const mid = samples[Math.floor(samples.length / 2)]
    assert.ok(Math.abs(mid! - 10000) < 50, `expected ~10000, got ${mid}`)
  })

  await test('decodePcmFromStdin rejects (does not hang/crash) on bytes ffmpeg cannot decode as audio at all', async () => {
    const garbage = Buffer.from('this is not an audio file, just plain text padded out a bit to look file-sized'.repeat(20))
    const fakeReq = Readable.from(garbage) as unknown as import('node:http').IncomingMessage
    await assert.rejects(() => decodePcmFromStdin(ffmpeg, fakeReq))
  })

  console.log(`\n${passed} tests passed`)
}

void main()
