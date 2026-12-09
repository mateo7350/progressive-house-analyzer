// Tests for src/app/trackLabel.ts: a missing artist is always «Sin artista», never "undefined" / an empty string / another tool's placeholder.
import assert from 'node:assert/strict'
import { artistLabel, isMissingArtist, normalizeTrackName, trackLabel } from '../../src/app/trackLabel'
import { cleanTag } from '../downloadFinalize'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed++
  console.log(`ok   ${name}`)
}

test('every way an artist can be missing shows «Sin artista»', () => {
  for (const v of [undefined, null, '', '   ', 'undefined', 'null', 'Unknown Artist', 'unknown artist', 'NaN', 42]) {
    assert.equal(isMissingArtist(v), true, String(v))
    assert.equal(artistLabel(v), 'Sin artista')
  }
  assert.equal(artistLabel('  Guy J '), 'Guy J')
  assert.equal(isMissingArtist('Undefined Soul'), false) // only the whole text counts
})

test('trackLabel is «Artista — Título», never "undefined — ..."', () => {
  assert.equal(trackLabel(undefined, 'Escape Velocity'), 'Sin artista — Escape Velocity')
  assert.equal(trackLabel('Guy J', 'Surreal'), 'Guy J — Surreal')
  assert.equal(trackLabel('Guy J', undefined), 'Guy J — Sin título')
  assert.ok(!trackLabel(undefined, undefined).includes('undefined'))
})

test('stored names ("Artist — Title") are re-labelled: empty, "undefined" and placeholder artists', () => {
  assert.equal(normalizeTrackName('undefined — Escape Velocity (Remix)'), 'Sin artista — Escape Velocity (Remix)')
  assert.equal(normalizeTrackName(' — Insanity'), 'Sin artista — Insanity')
  assert.equal(normalizeTrackName('— Insanity'), 'Sin artista — Insanity')
  assert.equal(normalizeTrackName('Unknown Artist — Escape Velocity'), 'Sin artista — Escape Velocity')
  assert.equal(normalizeTrackName('Guy Didden — Orange Clouds'), 'Guy Didden — Orange Clouds')
  assert.equal(normalizeTrackName('Just a file name'), 'Just a file name')
  assert.equal(normalizeTrackName('Artist — A — B'), 'Artist — A — B') // only the first separator splits
})

test('the server never lets what JavaScript makes of a missing value become a tag', () => {
  assert.equal(cleanTag('undefined'), '')
  assert.equal(cleanTag('null'), '')
  assert.equal(cleanTag(undefined), '')
  assert.equal(cleanTag('  Guy J '), 'Guy J')
})

console.log(`\n${passed} passed`)
