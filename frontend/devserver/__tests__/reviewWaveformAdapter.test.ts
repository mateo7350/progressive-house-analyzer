// Tests for src/prepare/reviewWaveformAdapter.ts (adapts REAL Rekordbox 3-band waveform data - PWV6/PWV7 via
// pyrekordbox - plus the (optional, currently unused) mono ffmpeg envelope into the RealTrackWaveform shape
// dj-ui/CDJWaveform.tsx + CDJOverview.tsx already know how to draw). Same manual runner convention:
//
//   npx tsc devserver/__tests__/reviewWaveformAdapter.test.ts --outDir <tmpdir> --module commonjs --target es2022 \
//     --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/__tests__/reviewWaveformAdapter.test.js
import assert from 'node:assert/strict'
import { silentWaveformSource, toRealTrackWaveform } from '../../src/prepare/reviewWaveformAdapter'
import type { ThreeBandWaveform, WaveformPeaks } from '../../src/prepare/reviewLogic'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed++
  console.log(`ok - ${name}`)
}

function threeBand(over: Partial<ThreeBandWaveform> = {}): ThreeBandWaveform {
  return {
    available: true, resolutionHz: 150, durationSeconds: 12,
    detail: { low: [10, 20, 0], mid: [5, 5, 5], high: [0, 255, 1] },
    preview: { low: [10, 20, 0], mid: [5, 5, 5], high: [0, 255, 1] },
    ...over,
  }
}

test('silentWaveformSource always samples 0 - CDJWaveform/CDJOverview only use it while `real` is still loading', () => {
  const s = silentWaveformSource(180)
  assert.equal(s.durationSeconds, 180)
  assert.equal(s.sample('low', 'up', 10), 0)
  assert.equal(s.sample('high', 'down', 0), 0)
})

test('toRealTrackWaveform carries the given track identity/name and the real threeBand duration', () => {
  const real = toRealTrackWaveform('key-1', 'Escape Velocity', threeBand({ durationSeconds: 231.5 }))
  assert.equal(real.trackId, 'key-1')
  assert.equal(real.meta.title, 'Escape Velocity')
  assert.equal(real.meta.durationSeconds, 231.5)
  assert.equal(real.provenance.contentId, 'key-1')
})

test('toRealTrackWaveform copies real PWV7 low/mid/high AS-IS (already 0..255 raw) into threeBandDetail - no scaling, no fabrication', () => {
  const tb = threeBand({ resolutionHz: 147.2, detail: { low: [10, 20, 0], mid: [5, 5, 5], high: [0, 255, 1] } })
  const real = toRealTrackWaveform('k', 't', tb)
  assert.equal(real.threeBandDetail.n, 3)
  assert.equal(real.threeBandDetail.resolutionHz, 147.2)
  assert.deepEqual(Array.from(real.threeBandDetail.low), [10, 20, 0])
  assert.deepEqual(Array.from(real.threeBandDetail.mid), [5, 5, 5])
  assert.deepEqual(Array.from(real.threeBandDetail.high), [0, 255, 1])
})

test('toRealTrackWaveform copies real PWV6 low/mid/high AS-IS into threeBandPreview, independent of detail\'s own length/resolution', () => {
  const tb = threeBand({
    detail: { low: [1, 2, 3, 4], mid: [0, 0, 0, 0], high: [0, 0, 0, 0] },
    preview: { low: [9, 8], mid: [7, 6], high: [5, 4] }, // PWV6 is a fixed 1200-bucket preview, a different n than PWV7 detail
  })
  const real = toRealTrackWaveform('k', 't', tb)
  assert.equal(real.threeBandDetail.n, 4)
  assert.equal(real.threeBandPreview.n, 2)
  assert.deepEqual(Array.from(real.threeBandPreview.low), [9, 8])
  assert.deepEqual(Array.from(real.threeBandPreview.high), [5, 4])
})

test('toRealTrackWaveform: threeBand null (still loading) gives valid, tiny placeholder 3-band arrays - never a crash, never a fabricated band', () => {
  const real = toRealTrackWaveform('k', 't', null)
  assert.equal(real.threeBandDetail.n, 1)
  assert.equal(real.threeBandDetail.low[0], 0)
  assert.equal(real.threeBandPreview.n, 1)
  assert.equal(real.meta.durationSeconds, 0)
})

test('toRealTrackWaveform: threeBand.available === false (Rekordbox has no color analysis for this track yet) also gives placeholders, not fabricated bands', () => {
  const real = toRealTrackWaveform('k', 't', threeBand({ available: false, detail: { low: [], mid: [], high: [] }, preview: { low: [], mid: [], high: [] } }))
  assert.equal(real.threeBandDetail.n, 1)
  assert.equal(real.threeBandDetail.low[0], 0)
})

test('toRealTrackWaveform never crashes on an empty (but available:true) detail/preview - falls back to placeholders instead of a 0-length array', () => {
  const real = toRealTrackWaveform('k', 't', threeBand({ detail: { low: [], mid: [], high: [] } }))
  assert.equal(real.threeBandDetail.n, 1) // avoids a divide-by-zero if ever read as n===0
})

// ---- the optional mono envelope (blueDetail/overviewPreview) - kept working, currently unused --------------------
test('toRealTrackWaveform builds blueDetail/overviewPreview from the mono envelope when given', () => {
  const w: WaveformPeaks = { peaksPerSecond: 20, durationMs: 1000, peaks: [[-1, 1], [-0.5, 0.5], [0, 0]] }
  const real = toRealTrackWaveform('k', 't', threeBand(), w)
  assert.equal(real.blueDetail.n, 3)
  assert.equal(real.blueDetail.resolutionHz, 20)
  assert.equal(real.blueDetail.heightRaw[0], 31) // full-scale amplitude -> max height
  assert.equal(real.blueDetail.heightRaw[1], 15.5) // half amplitude -> half height
  assert.equal(real.overviewPreview.n, 3)
  assert.equal(real.overviewPreview.frontHeightRaw[0], 127)
})

test('toRealTrackWaveform gives valid placeholder blueDetail/overviewPreview when no mono envelope is given at all', () => {
  const real = toRealTrackWaveform('k', 't', threeBand())
  assert.equal(real.blueDetail.n, 1)
  assert.equal(real.overviewPreview.n, 1)
})

test('toRealTrackWaveform\'s rgbDetail is always a tiny, well-typed placeholder - unread by CDJWaveform/CDJOverview in either mode this app uses', () => {
  const real = toRealTrackWaveform('k', 't', threeBand())
  assert.ok(real.rgbDetail.height.length > 0)
})

console.log(`\n${passed} tests passed`)
