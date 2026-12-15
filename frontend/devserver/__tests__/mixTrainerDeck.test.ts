// The games' CDJ deck carries only the track's real data (2026-12-14 bug: games 1-3 drew the demo deck's beat grid and
// coloured strip under real waveforms). Run by tools/run-tests.cjs.
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { realDeck } from '../../src/mix-trainer/shared/deckState'
import type { RealTrackWaveform } from '../../src/data/realWaveformData'

function test(name: string, fn: () => void) {
  fn()
  console.log(`ok - ${name}`)
}

const real = { meta: { title: 'T', artist: 'A', bpm: 122, key: 'Bm', durationSeconds: 480 } } as unknown as RealTrackWaveform

test('the deck shows the track\'s own beats and no invented strip', () => {
  const deck = realDeck(real, [0.2, 0.69, 1.18], 10)
  assert.deepEqual(deck.beatTimes, [0.2, 0.69, 1.18])
  assert.deepEqual(deck.phraseSegments, [])
  assert.deepEqual([deck.trackName, deck.bpm, deck.durationSeconds, deck.currentTime], ['T', 122, 480, 10])
})

test('no exported beat grid = no grid, never a made-up one', () => {
  assert.deepEqual(realDeck(real, undefined, 0).beatTimes, [])
  assert.deepEqual(realDeck(real, null, 0).beatTimes, [])
})

test('no game builds its deck from the demo tracks', () => {
  const games = join(process.cwd(), 'src', 'mix-trainer', 'games')
  for (const dir of readdirSync(games)) {
    for (const file of readdirSync(join(games, dir))) {
      assert.doesNotMatch(readFileSync(join(games, dir, file), 'utf-8'), /import \{[^}]*\b(makeDeckState|TRACKS)\b[^}]*\}/, `${dir}/${file}`)
    }
  }
})
