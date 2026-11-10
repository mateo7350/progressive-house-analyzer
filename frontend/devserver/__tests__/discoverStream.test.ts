// Tests for Discover's in-app preview stream resolution (discoverStream.ts).
// Pure - no network, no fs writes. Run via:
//   npx tsc devserver/discoverStream.ts devserver/__tests__/discoverStream.test.ts \
//     --outDir <tmp> --module commonjs --target es2020 --esModuleInterop --skipLibCheck --ignoreConfig --types node --typeRoots node_modules/@types
//   node <tmp>/__tests__/discoverStream.test.js   (run from frontend/ so source-scan paths resolve)
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { pickPublicStream, buildStreamPath, buildWaveformPath, isAllowedBandcampReleaseUrl, isAllowedStreamHost } from '../discoverStream'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

const SIGNED = 'https://t4.bcbits.com/stream/abc123/mp3-128/971921155?p=0&ts=1789820855&t=deadbeef&token=1789820855_cafe'

test('a release with a public mp3-128 stream is playable (first streamable track)', () => {
  const s = pickPublicStream({ trackinfo: [{ title: 'Mars', file: { 'mp3-128': SIGNED } }] })
  assert.ok(s)
  assert.equal(s!.title, 'Mars')
  assert.equal(s!.url, SIGNED)
})

test('the first track WITH a stream is chosen when earlier tracks are purchase-only', () => {
  const s = pickPublicStream({ trackinfo: [{ title: 'Locked', file: null }, { title: 'Open', file: { 'mp3-128': SIGNED } }] })
  assert.equal(s?.title, 'Open')
})

test('a purchase-only release (file: null on every track) yields no stream - no fake player', () => {
  assert.equal(pickPublicStream({ trackinfo: [{ title: 'Everyday', file: null }, { title: 'Other', file: null }] }), null)
})

test('missing / malformed tralbum resolves gracefully to null, never throws', () => {
  assert.equal(pickPublicStream(null), null)
  assert.equal(pickPublicStream({}), null)
  assert.equal(pickPublicStream({ trackinfo: 'nope' }), null)
  assert.equal(pickPublicStream({ trackinfo: [null, {}, { file: {} }] }), null)
})

test('a stream URL not on Bandcamp\'s CDN is rejected (never proxy an arbitrary host)', () => {
  assert.equal(pickPublicStream({ trackinfo: [{ title: 'X', file: { 'mp3-128': 'https://evil.example.com/a.mp3' } }] }), null)
  assert.equal(isAllowedStreamHost('http://t4.bcbits.com/x'), false) // not https
  assert.equal(isAllowedStreamHost('https://t4.bcbits.com/x'), true)
  assert.equal(isAllowedStreamHost('https://bcbits.com.evil.com/x'), false)
})

test('only https bandcamp release pages are accepted by the proxy', () => {
  assert.equal(isAllowedBandcampReleaseUrl('https://simonvuarambon.bandcamp.com/album/mars-dec'), true)
  assert.equal(isAllowedBandcampReleaseUrl('http://simonvuarambon.bandcamp.com/album/x'), false)
  assert.equal(isAllowedBandcampReleaseUrl('https://example.com/album/x'), false)
  assert.equal(isAllowedBandcampReleaseUrl('https://evilbandcamp.com/x'), false)
  assert.equal(isAllowedBandcampReleaseUrl('not a url'), false)
})

test('the client-facing stream path carries the release URL only - never the signed URL or token', () => {
  const p = buildStreamPath('https://simonvuarambon.bandcamp.com/album/mars-dec')
  assert.ok(p.startsWith('/api/discover/stream-audio?url='))
  assert.ok(!p.includes('bcbits'))
  assert.ok(!p.includes('token'))
  assert.ok(!p.includes('ts='))
})

test('the waveform path carries the release URL only - never the signed URL or token, same contract as buildStreamPath', () => {
  const p = buildWaveformPath('https://simonvuarambon.bandcamp.com/album/mars-dec')
  assert.ok(p.startsWith('/api/discover/preview-waveform?url='))
  assert.ok(!p.includes('bcbits'))
  assert.ok(!p.includes('token'))
})

test('buildWaveformPath carries a track number the same way buildStreamPath does', () => {
  const release = 'https://simonvuarambon.bandcamp.com/album/mars-dec'
  assert.equal(buildWaveformPath(release), `/api/discover/preview-waveform?url=${encodeURIComponent(release)}`)
  assert.equal(buildWaveformPath(release, 3), `/api/discover/preview-waveform?url=${encodeURIComponent(release)}&track=3`)
})

test('stream resolution never mutates the Track Registry (source scan of the plugin)', () => {
  const src = readFileSync(join(process.cwd(), 'devserver', 'discoverRecommendationsPlugin.ts'), 'utf-8')
  assert.ok(!/writeRegistry|registerImportedTrack|attachAnalysisRun/.test(src), 'plugin must have no Registry write path')
  const stream = readFileSync(join(process.cwd(), 'devserver', 'discoverStream.ts'), 'utf-8')
  assert.ok(!/writeFileSync|writeRegistry/.test(stream))
})

test('recommendation ranking is independent of streams (scoring module never references stream fields)', () => {
  const scoring = readFileSync(join(process.cwd(), 'devserver', 'discoverTasteMemory.ts'), 'utf-8')
  assert.ok(!/streamPath|pickPublicStream|discoverStream/.test(scoring))
})

console.log(`\n${passed} passed, 0 failed`)
