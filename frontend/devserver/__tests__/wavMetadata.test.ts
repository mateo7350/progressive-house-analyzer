// Tests for wavMetadata.ts + downloadFinalize.ts (Artist/Title written into
// downloaded WAVs). Same manual runner convention as the other devserver
// tests (plain node + assert, no framework):
//
//   npx tsc devserver/wavMetadata.ts devserver/downloadFinalize.ts devserver/__tests__/wavMetadata.test.ts \
//     --ignoreConfig --outDir <tmpdir> --module commonjs --target es2020 --esModuleInterop --skipLibCheck --types node
//   node <tmpdir>/__tests__/wavMetadata.test.js
//
// Fixtures are synthetic WAVs built in memory (deterministic pseudo-random PCM,
// so a single flipped audio bit would show). "The audio did not change" is
// checked on the bytes themselves: a hash of the PCM region, the untouched
// fmt chunk, and - for the append path - every original byte of the file.
// When Python is available, the standard library's `wave` module (an
// independent decoder) also re-reads the file and must report identical
// parameters and identical frames.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdtempSync, mkdirSync, readFileSync, writeFileSync, rmSync, existsSync } from 'node:fs'
import { spawnSync } from 'node:child_process'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { writeWavInfoTags, readWavInfo } from '../wavMetadata'
import { cleanTag, finalizeDownload, stripArtistPrefix, tagDownloadedFile, validateRatingAndColor } from '../downloadFinalize'
import { createPlaylist, readPlaylistEntries, playlistsDir } from '../downloadPlaylists'

let failures = 0
function test(name: string, fn: (dir: string) => void) {
  const dir = mkdtempSync(join(tmpdir(), 'pha-wav-'))
  try {
    fn(dir)
    console.log(`ok   ${name}`)
  } catch (err) {
    failures += 1
    console.error(`FAIL ${name}\n     ${(err as Error).stack}`)
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
}

// ---- WAV fixtures ----

interface WavSpec {
  channels: number
  sampleRate: number
  bits: number
  frames: number
  /** Chunks placed after `data` (e.g. an existing LIST/INFO). */
  trailing?: Buffer[]
  /** Skip the pad byte when the data chunk has an odd size. */
  omitDataPad?: boolean
}

function chunk(id: string, payload: Buffer, pad = true): Buffer {
  const header = Buffer.alloc(8)
  header.write(id, 0, 'latin1')
  header.writeUInt32LE(payload.length, 4)
  return Buffer.concat([header, payload, pad && payload.length & 1 ? Buffer.from([0]) : Buffer.alloc(0)])
}

function pcm(bytes: number, seed: number): Buffer {
  const buf = Buffer.alloc(bytes)
  let x = seed >>> 0
  for (let i = 0; i < bytes; i++) {
    x = (Math.imul(x, 1664525) + 1013904223) >>> 0
    buf[i] = x >>> 24
  }
  return buf
}

function buildWav(spec: WavSpec, seed = 12345): Buffer {
  const blockAlign = (spec.channels * spec.bits) / 8
  const fmt = Buffer.alloc(16)
  fmt.writeUInt16LE(1, 0)
  fmt.writeUInt16LE(spec.channels, 2)
  fmt.writeUInt32LE(spec.sampleRate, 4)
  fmt.writeUInt32LE(spec.sampleRate * blockAlign, 8)
  fmt.writeUInt16LE(blockAlign, 12)
  fmt.writeUInt16LE(spec.bits, 14)
  const data = pcm(spec.frames * blockAlign, seed)
  const body = Buffer.concat([
    Buffer.from('WAVE', 'latin1'),
    chunk('fmt ', fmt),
    chunk('data', data, !spec.omitDataPad),
    ...(spec.trailing ?? []),
  ])
  const header = Buffer.alloc(8)
  header.write('RIFF', 0, 'latin1')
  header.writeUInt32LE(body.length, 4)
  return Buffer.concat([header, body])
}

function infoList(fields: Array<[string, string]>): Buffer {
  const subs = fields.map(([id, v]) => chunk(id, Buffer.concat([Buffer.from(v, 'utf8'), Buffer.from([0])])))
  return chunk('LIST', Buffer.concat([Buffer.from('INFO', 'latin1'), ...subs]))
}

const CD_QUALITY: WavSpec = { channels: 2, sampleRate: 44100, bits: 16, frames: 44100 }

function writeFixture(dir: string, name: string, spec: WavSpec, seed?: number): string {
  const p = join(dir, name)
  writeFileSync(p, buildWav(spec, seed))
  return p
}

const sha = (b: Buffer) => createHash('sha256').update(b).digest('hex')

function pcmBytes(filePath: string): Buffer {
  const info = readWavInfo(filePath)
  return readFileSync(filePath).subarray(info.data.offset, info.data.offset + info.data.size)
}

// ---- 1. Artist and Title are written ----

test('1. a WAV gets Artist and Title as RIFF INFO (IART / INAM), incl. non-ASCII', (dir) => {
  const p = writeFixture(dir, 'x.wav', CD_QUALITY)
  assert.deepEqual(readWavInfo(p).info, {})
  const r = writeWavInfoTags(p, { artist: 'Ben Böhmer', title: 'Coastline (Ambient Mix) — Ω' })
  assert.equal(r.status, 'written')
  const info = readWavInfo(p).info
  assert.equal(info.IART, 'Ben Böhmer')
  assert.equal(info.INAM, 'Coastline (Ambient Mix) — Ω')
  assert.deepEqual(Object.keys(info).sort(), ['IART', 'INAM'])
})

// ---- 2. the audio was not re-encoded (byte level) ----

test('2. the PCM bytes, fmt chunk and every other original byte are identical', (dir) => {
  const p = writeFixture(dir, 'x.wav', CD_QUALITY)
  const before = readFileSync(p)
  const beforeInfo = readWavInfo(p)
  const r = writeWavInfoTags(p, { artist: 'Artist', title: 'Title' })
  assert.equal(r.status, 'written')
  assert.equal(r.status === 'written' && r.layout, 'appended')
  const after = readFileSync(p)

  // the sample data is byte-for-byte the same, at the same offset
  const afterInfo = readWavInfo(p)
  assert.equal(afterInfo.data.offset, beforeInfo.data.offset)
  assert.equal(afterInfo.data.size, beforeInfo.data.size)
  assert.equal(sha(pcmBytes(p)), sha(before.subarray(beforeInfo.data.offset, beforeInfo.data.offset + beforeInfo.data.size)))

  // the whole original file is a prefix of the new one, except the 4 RIFF-size bytes
  assert.ok(after.length > before.length)
  const maskedBefore = Buffer.from(before)
  const maskedAfterPrefix = Buffer.from(after.subarray(0, before.length))
  maskedBefore.fill(0, 4, 8)
  maskedAfterPrefix.fill(0, 4, 8)
  assert.ok(maskedBefore.equals(maskedAfterPrefix), 'original bytes changed')
  // and the RIFF size now describes the new file exactly
  assert.equal(after.readUInt32LE(4), after.length - 8)
})

test('2b. same guarantee when an INFO chunk already exists (rewrite path): PCM identical, old fields kept', (dir) => {
  const spec: WavSpec = { ...CD_QUALITY, trailing: [infoList([['ISFT', 'Some Encoder 1.0'], ['INAM', 'Old title'], ['ICMT', 'keep me']])] }
  const p = writeFixture(dir, 'x.wav', spec)
  const before = readFileSync(p)
  const beforeInfo = readWavInfo(p)
  const r = writeWavInfoTags(p, { artist: 'New Artist', title: 'New Title' })
  assert.equal(r.status === 'written' && r.layout, 'rewritten')
  const info = readWavInfo(p)
  assert.equal(info.info.INAM, 'New Title')
  assert.equal(info.info.IART, 'New Artist')
  assert.equal(info.info.ISFT, 'Some Encoder 1.0')
  assert.equal(info.info.ICMT, 'keep me')
  assert.equal(info.layout.chunks.filter((c) => c.id === 'LIST').length, 1)
  assert.equal(sha(pcmBytes(p)), sha(before.subarray(beforeInfo.data.offset, beforeInfo.data.offset + beforeInfo.data.size)))
  assert.deepEqual(info.format, beforeInfo.format)
  assert.equal(readFileSync(p).readUInt32LE(4), readFileSync(p).length - 8)
  assert.ok(!existsSync(`${p}.pha-tmp`))
})

// ---- 3. technical parameters are unchanged ----

const SPECS: Array<[string, WavSpec]> = [
  ['16-bit stereo 44.1k (Bandcamp)', CD_QUALITY],
  ['24-bit stereo 48k', { channels: 2, sampleRate: 48000, bits: 24, frames: 12345 }],
  ['24-bit mono 96k', { channels: 1, sampleRate: 96000, bits: 24, frames: 777 }],
  ['8-bit mono, odd-sized data chunk with its pad byte', { channels: 1, sampleRate: 22050, bits: 8, frames: 1001 }],
  ['8-bit mono, odd-sized data chunk WITHOUT a pad byte', { channels: 1, sampleRate: 22050, bits: 8, frames: 1001, omitDataPad: true }],
]
for (const [label, spec] of SPECS) {
  test(`3. technical parameters unchanged: ${label}`, (dir) => {
    const p = writeFixture(dir, 'x.wav', spec)
    const before = readWavInfo(p)
    const beforePcm = sha(pcmBytes(p))
    const r = writeWavInfoTags(p, { artist: 'A', title: 'T' })
    assert.equal(r.status, 'written')
    const after = readWavInfo(p)
    assert.deepEqual(after.format, before.format) // sample rate, bit depth, channels, block align, format tag
    assert.equal(after.format.sampleRate, spec.sampleRate)
    assert.equal(after.format.bitsPerSample, spec.bits)
    assert.equal(after.format.channels, spec.channels)
    assert.equal(after.data.size, before.data.size)
    assert.equal(after.data.size / after.format.blockAlign, spec.frames) // number of samples / duration
    assert.equal(sha(pcmBytes(p)), beforePcm)
    assert.equal(readFileSync(p).readUInt32LE(4), readFileSync(p).length - 8) // RIFF size consistent
    assert.equal(readWavInfo(p).layout.missingTailPad, false)
  })
}

// ---- 4. still a playable WAV: independent decoder ----

function pythonWave(filePath: string): { params: string; frames: string } | null {
  const script = [
    'import sys, wave, hashlib',
    'w = wave.open(sys.argv[1], "rb")',
    'print(w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes())',
    'print(hashlib.sha256(w.readframes(w.getnframes())).hexdigest())',
  ].join('\n')
  for (const exe of ['python', 'python3', 'py']) {
    const r = spawnSync(exe, ['-c', script, filePath], { encoding: 'utf-8' })
    if (r.status === 0 && r.stdout) {
      const [params = "", frames = ""] = r.stdout.trim().split(/\r?\n/)
      return { params, frames }
    }
  }
  return null
}

test("4. the tagged file still decodes: Python's wave module reads identical parameters and identical frames", (dir) => {
  for (const [label, spec] of SPECS) {
    const p = writeFixture(dir, `${label.replace(/[^a-z0-9]+/gi, '_')}.wav`, spec)
    const before = pythonWave(p)
    if (!before) {
      console.log('     (python not available - independent decode check skipped)')
      return
    }
    assert.equal(writeWavInfoTags(p, { artist: 'Ben Böhmer', title: 'Title' }).status, 'written')
    const after = pythonWave(p)
    assert.ok(after, `python could not read the tagged file (${label})`)
    assert.equal(after!.params, before.params, label) // channels, sample width, rate, frame count
    assert.equal(after!.frames, before.frames, label) // sha256 of every decoded frame
  }
})

// ---- 5. failures never break the download ----

test('5a. a corrupt / truncated WAV is reported as an error, never thrown, and left byte-identical', (dir) => {
  const good = buildWav(CD_QUALITY)
  const truncated = join(dir, 'truncated.wav')
  writeFileSync(truncated, good.subarray(0, good.length - 1000))
  const before = readFileSync(truncated)
  const r = writeWavInfoTags(truncated, { artist: 'A', title: 'T' })
  assert.equal(r.status, 'error')
  assert.ok(readFileSync(truncated).equals(before))

  const trailingJunk = join(dir, 'junk.wav')
  writeFileSync(trailingJunk, Buffer.concat([good, Buffer.from('junk')]))
  const beforeJunk = readFileSync(trailingJunk)
  assert.equal(writeWavInfoTags(trailingJunk, { artist: 'A', title: 'T' }).status, 'error')
  assert.ok(readFileSync(trailingJunk).equals(beforeJunk))
})

test('5b. non-WAV files (mp3/flac/RF64) are skipped and untouched; missing file is an error, not a throw', (dir) => {
  const mp3 = join(dir, 'x.mp3')
  writeFileSync(mp3, Buffer.concat([Buffer.from('ID3'), pcm(4000, 1)]))
  const beforeMp3 = readFileSync(mp3)
  const r = writeWavInfoTags(mp3, { artist: 'A', title: 'T' })
  assert.deepEqual(r, { status: 'skipped', reason: 'not_wav' })
  assert.ok(readFileSync(mp3).equals(beforeMp3))

  const rf64 = join(dir, 'x.rf64.wav')
  writeFileSync(rf64, Buffer.concat([Buffer.from('RF64'), Buffer.alloc(4), Buffer.from('WAVE'), pcm(100, 1)]))
  assert.deepEqual(writeWavInfoTags(rf64, { artist: 'A', title: 'T' }), { status: 'skipped', reason: 'unsupported_container' })

  assert.equal(writeWavInfoTags(join(dir, 'missing.wav'), { artist: 'A', title: 'T' }).status, 'error')
})

test('5c. if metadata fails, the file is kept and it is STILL added to the active playlist', (dir) => {
  createPlaylist(dir, 'PHA — Septiembre 2026')
  const library = join(dir, 'library')
  mkdirSync(library)
  const broken = join(library, 'Artist - Broken.wav')
  writeFileSync(broken, buildWav(CD_QUALITY).subarray(0, 500)) // truncated download
  const before = readFileSync(broken)

  const result = finalizeDownload(dir, broken, { artist: 'Artist', title: 'Broken' }, 'Artist - Broken')
  assert.equal(result.metadata.status, 'error') // clearly reported
  assert.equal(result.playlist.status, 'added') // playlist step not blocked
  assert.ok(existsSync(broken)) // file not deleted
  assert.ok(readFileSync(broken).equals(before)) // and not modified
  assert.deepEqual(readPlaylistEntries(join(playlistsDir(dir), 'PHA — Septiembre 2026.m3u8')), [broken])
})

test('5d. a good download goes metadata -> playlist: the playlist entry is the tagged file', (dir) => {
  createPlaylist(dir, 'PHA — Septiembre 2026')
  const library = join(dir, 'library')
  mkdirSync(library)
  const p = writeFixture(library, 'Artist - Track.wav', CD_QUALITY)
  const result = finalizeDownload(dir, p, { artist: 'Artist', title: 'Track' }, 'Artist - Track')
  assert.equal(result.metadata.status, 'written')
  assert.equal(result.playlist.status, 'added')
  assert.equal(readWavInfo(p).info.INAM, 'Track')
  assert.deepEqual(readPlaylistEntries(join(playlistsDir(dir), 'PHA — Septiembre 2026.m3u8')), [p])
})

test('5e. with no active playlist the file is still tagged', (dir) => {
  const p = writeFixture(dir, 'x.wav', CD_QUALITY)
  const result = finalizeDownload(dir, p, { artist: 'A', title: 'T' })
  assert.equal(result.metadata.status, 'written')
  assert.equal(result.playlist.status, 'no_active_playlist')
})

// ---- 6. Artist/Title come from the Bandcamp data, not the filename ----

test('6a. the tags are exactly the supplied Bandcamp values, whatever the filename says', (dir) => {
  const p = writeFixture(dir, 'Filename Artist - Filename Title.wav', CD_QUALITY)
  tagDownloadedFile(p, { artist: 'Bandcamp Artist', title: 'Bandcamp Title' })
  const info = readWavInfo(p).info
  assert.equal(info.IART, 'Bandcamp Artist')
  assert.equal(info.INAM, 'Bandcamp Title')
  assert.ok(!Object.values(info).some((v) => v.includes('Filename')))
})

test('6b. missing Bandcamp data writes nothing (no filename guessing, no placeholders)', (dir) => {
  const p = writeFixture(dir, 'Filename Artist - Filename Title.wav', CD_QUALITY)
  const before = readFileSync(p)
  assert.deepEqual(tagDownloadedFile(p, { artist: cleanTag(undefined), title: cleanTag('   ') }), { status: 'skipped', reason: 'no_tags' })
  assert.ok(readFileSync(p).equals(before))
  // only one of the two known: only that one is written
  tagDownloadedFile(p, { artist: 'Only Artist', title: '' })
  assert.deepEqual(readWavInfo(p).info, { IART: 'Only Artist' })
})

test('6c. cleanTag only accepts strings', () => {
  assert.equal(cleanTag('  Ivo Franza '), 'Ivo Franza')
  assert.equal(cleanTag(undefined), '')
  assert.equal(cleanTag(null), '')
  assert.equal(cleanTag(42), '')
  assert.equal(cleanTag({}), '')
})

test('6d. re-tagging replaces Artist/Title instead of duplicating them', (dir) => {
  const p = writeFixture(dir, 'x.wav', CD_QUALITY)
  const beforePcm = sha(pcmBytes(p))
  writeWavInfoTags(p, { artist: 'First', title: 'First' })
  writeWavInfoTags(p, { artist: 'Second', title: 'Second' })
  const info = readWavInfo(p)
  assert.equal(info.info.IART, 'Second')
  assert.equal(info.info.INAM, 'Second')
  assert.equal(info.layout.chunks.filter((c) => c.id === 'LIST').length, 1)
  assert.equal(sha(pcmBytes(p)), beforePcm)
})

// ---- 7. stripArtistPrefix (2026-10-07: the artist duplicated into the filename/title) ----

test('7a. a title that already starts with "<artist> - " loses exactly that prefix', () => {
  assert.equal(stripArtistPrefix('Agustin Buttini - Joggen', 'Agustin Buttini'), 'Joggen')
})

test('7b. a title with no artist prefix is untouched', () => {
  assert.equal(stripArtistPrefix('Joggen', 'Agustin Buttini'), 'Joggen')
})

test('7c. a " - " inside the title that is NOT the artist is left alone', () => {
  assert.equal(stripArtistPrefix('Joggen - Dub Mix', 'Agustin Buttini'), 'Joggen - Dub Mix')
})

test('7d. case-insensitive match', () => {
  assert.equal(stripArtistPrefix('agustin buttini - Joggen', 'Agustin Buttini'), 'Joggen')
})

test('7e. empty artist or title is returned unchanged', () => {
  assert.equal(stripArtistPrefix('Agustin Buttini - Joggen', ''), 'Agustin Buttini - Joggen')
  assert.equal(stripArtistPrefix('', 'Agustin Buttini'), '')
})

test('7f. only the first occurrence is stripped, never a title that is just the artist repeated', () => {
  assert.equal(stripArtistPrefix('Agustin Buttini - Agustin Buttini - Joggen', 'Agustin Buttini'), 'Agustin Buttini - Joggen')
})

// ---- 8. validateRatingAndColor (2026-10-07: Discover import now requires both) ----

test('8a. a valid rating (0-5) and a color pass', () => {
  for (const r of [0, 1, 2, 3, 4, 5]) {
    assert.deepEqual(validateRatingAndColor(String(r), 'green'), { ok: true, rating: r })
  }
})

test('8b. missing rating is rejected with rating_required', () => {
  assert.deepEqual(validateRatingAndColor('', 'green'), { ok: false, error: 'rating_required', message: 'Elegí un rating (0 a 5 estrellas) antes de importar.' })
})

test('8c. out-of-range or non-integer rating is rejected', () => {
  for (const bad of ['6', '-1', '2.5', 'abc']) {
    assert.equal(validateRatingAndColor(bad, 'green').ok, false)
  }
})

test('8d. missing color is rejected with color_required, even with a valid rating', () => {
  assert.deepEqual(validateRatingAndColor('3', ''), { ok: false, error: 'color_required', message: 'Elegí un color antes de importar.' })
})

if (failures > 0) {
  console.error(`\n${failures} test(s) failed`)
  process.exit(1)
}
console.log('\nall wavMetadata tests passed')
