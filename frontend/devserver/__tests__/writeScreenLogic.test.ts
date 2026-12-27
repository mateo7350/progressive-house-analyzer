// «Listos para escribir»: the strips, who is marked, what happens to the playlists and the lines under a track.
import assert from 'node:assert/strict'
import type { LoopWriteReport, WriteTrack } from '../../src/api/reviewSchemas'
import {
  arrivals, pendingRow,
  changeLines, frozenIds, initialMarked, labelPlaces, loopColour, onlyPlaylistRows, playlistLine, playlistsDue, segments, slidingSegments, whenWords, isNewCue, previewStrip } from '../../src/prepare/writeScreenLogic'

let passed = 0
function test(name: string, fn: () => void): void {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

const track = (contentId: string, over: Partial<WriteTrack> = {}): WriteTrack => ({
  key: `k${contentId}`, contentId, name: contentId, status: 'WOULD_WRITE', reasons: [], durationMs: 100_000, kind: 'new',
  today: { strip: [], sections: [] }, after: { strip: [{ ms: 0, color: 'green' }], sections: [] }, changes: [], sectionChanges: [], cueCount: 1, sectionCount: 0, ...over,
})

test('before Rekordbox is read a row is the saved plan; a track that arrives later goes at the end', () => {
  const row = pendingRow({ key: '7', contentId: '7', name: 'A', durationMs: 1000, planStrip: [{ ms: 0, color: 'blue' }] })
  assert.deepEqual([row.status, row.after.strip.length, row.durationMs], ['WOULD_WRITE', 1, 1000])
  assert.deepEqual(pendingRow({ key: '8', contentId: null, name: 'B', planStrip: null }).after.strip, [])
  const order: string[] = []
  assert.deepEqual(arrivals(order, ['b', 'a']), ['b', 'a'])
  assert.deepEqual(arrivals(order, ['a', 'c', 'b']), ['c'])
  assert.deepEqual(order, ['b', 'a', 'c'])
})

test('each cue paints until the next one, and the last one to the end of the track', () => {
  assert.deepEqual(segments([{ ms: 0, color: 'green' }, { ms: 25_000, color: 'blue' }], 100_000),
    [{ left: 0, width: 25, colour: 'green' }, { left: 25, width: 75, colour: 'blue' }])
  assert.deepEqual(segments([], 100_000), [])
})

test('every track that can be written comes marked, except the first time: one, preferably with the person\'s own cues', () => {
  const all = [track('1'), track('2'), track('3', { status: 'NOOP_ALREADY_CURRENT' })]
  const newMusic = () => true
  assert.deepEqual([...initialMarked(all, false, newMusic, () => 0)], ['k1', 'k2'])
  assert.deepEqual([...initialMarked(all, true, newMusic, (k) => (k === 'k2' ? 3 : 0))], ['k2'])
  assert.deepEqual([...initialMarked(all, true, newMusic, () => 0)], ['k1'])
})

test('the first time is about the new music only: not the current library, nor once some of the new music was written', () => {
  const all = [track('1'), track('2')]
  assert.deepEqual([...initialMarked(all, true, () => false, () => 0)], ['k1', 'k2'], 'the current library')
  assert.deepEqual([...initialMarked([track('1'), track('2', { kind: 'change' })], true, () => true, () => 0)], ['k1', 'k2'], 'one was written before')
  assert.deepEqual([...initialMarked(all, true, (k) => k === 'k2', () => 0)], ['k2'], 'the one marked is from the new music')
})

test('an unmarked track stays as it is in the playlists; one with nothing left to write behaves like any other', () => {
  const all = [track('1'), track('2'), track('3', { status: 'NOOP_ALREADY_CURRENT' }), track('4', { status: 'REVIEW_TOO_MANY_CUES' })]
  assert.deepEqual(frozenIds(all, new Set(['k1'])), ['2', '4'])
})

const playlist = (loop: number, status: string, addedIds: string[] = [], removedIds: string[] = []) =>
  ({ loop, name: `L${loop}`, status, added: addedIds.length, removed: removedIds.length, removedTitles: [], addedTitles: [], renamedFrom: null, addedIds, removedIds })
const report = (playlists: LoopWriteReport['playlists'], lists: Record<string, string[]>, others: LoopWriteReport['others'] = {}): LoopWriteReport =>
  ({ dryRun: true, folder: 'keep', playlists, lists, others, backup: null })

test('who enters, who leaves and where a track stays; a playlist changed by hand is left out of it', () => {
  const r = report([playlist(0, 'update', ['1'], []), playlist(3, 'update', [], ['1']), playlist(4, 'unchanged'), playlist(5, 'edited_by_hand')],
    { '0': ['1'], '3': [], '4': ['1'], '5': ['1'] })
  assert.deepEqual(playlistLine(r, '1'), { enters: [0], leaves: [3], stays: [4] })
  assert.deepEqual(playlistLine(r, '9'), { enters: [], leaves: [], stays: [] })
  assert.deepEqual([loopColour(0), loopColour(3), loopColour('sin_armonia')], ['orange', 'blue', 'green'])
})

test('there is something to write when a playlist changes, not for empty playlists or a folder alone', () => {
  assert.equal(playlistsDue(null), false)
  assert.equal(playlistsDue({ ...report([playlist(0, 'create')], {}), folder: 'create' }), false)
  assert.equal(playlistsDue(report([playlist(0, 'create', ['1'])], {})), true)
  assert.equal(playlistsDue(report([playlist(0, 'update', [], ['1'])], {})), true)
  assert.equal(playlistsDue(report([playlist(0, 'edited_by_hand')], {})), false)
})

test('a track that only moves in a playlist gets its own row; a row already on screen does not', () => {
  const other = { name: 'Otro', durationMs: 1000, strip: [] }
  const r = report([playlist(0, 'update', ['1', '2'])], {}, { '2': other, '3': other })
  assert.deepEqual(onlyPlaylistRows(r, new Set(['1'])).map((o) => o.contentId), ['2'])
})

test('only what changes, with times; comments in one line', () => {
  const x = track('1', {
    kind: 'change',
    changes: [{ kind: 'moved', ms: 141_000, toMs: 155_000 }, { kind: 'colour', ms: 217_000, from: 'blue', to: 'pink' }, { kind: 'comment', ms: 0, from: '', to: 'Am' }, { kind: 'comment', ms: 61_000, from: 'C', to: '' }],
    sectionChanges: [{ kind: 'moved', section: 'Main', ms: 141_000, toMs: 155_000 }],
  })
  assert.deepEqual(changeLines(x, 0), [
    { what: 'Se mueve un cue', how: '2:21 → 2:35' },
    { what: 'Cambia de color', how: '3:37, de azul a rosa' },
    { what: 'Comentarios', how: '0:00 sin comentario → Am · 1:01 C → sin comentario' },
    { what: 'Se mueve el Main', how: '2:21 → 2:35' },
  ])
  assert.deepEqual(changeLines(track('2', { cueCount: 7, sectionCount: 5 }), 1), [
    { what: 'Se agrega', how: '7 cues y 5 secciones' },
    { what: 'Hoy en Rekordbox', how: 'No tiene nada de PHA' },
    { what: 'Tus cues', how: '1 tuyo, no se toca' },
  ])
})

test('the pieces of «Va a quedar» start where the cues are today', () => {
  const x = track('1', {
    kind: 'change', durationMs: 100_000,
    today: { strip: [{ ms: 0, color: 'green' }, { ms: 40_000, color: 'blue' }], sections: [] },
    after: { strip: [{ ms: 0, color: 'green' }, { ms: 50_000, color: 'pink' }, { ms: 80_000, color: 'red' }], sections: [] },
    changes: [{ kind: 'moved', ms: 40_000, toMs: 50_000 }, { kind: 'colour', ms: 50_000, from: 'blue', to: 'pink' }, { kind: 'added', ms: 80_000 }],
  })
  const s = slidingSegments(x)
  assert.deepEqual(s[0]!.from, { left: 0, width: 40, colour: 'green' })
  assert.deepEqual({ left: s[1]!.from.left, colour: s[1]!.from.colour, to: s[1]!.left, now: s[1]!.colour }, { left: 40, colour: 'blue', to: 50, now: 'pink' })
  assert.equal(s[2]!.from.width, 0, 'a new cue grows from nothing')
})

test('when the last write was, in words', () => {
  const now = new Date(2026, 11, 25, 9, 0)
  assert.equal(whenWords(new Date(2026, 11, 25, 8, 5).toISOString(), now), 'Hoy a las 08:05')
  assert.equal(whenWords(new Date(2026, 11, 24, 18, 20).toISOString(), now), 'Ayer a las 18:20')
  assert.equal(whenWords(new Date(2026, 11, 12, 18, 20).toISOString(), now), '12/12 a las 18:20')
})

console.log(`${passed} passed`)

test('section names sit at their marks and never on each other, nor past the end', () => {
  const at = (names: Array<[string, number]>) => labelPlaces(names.map(([name, ms]) => ({ name, ms })), 100_000).map((l) => l.left)
  assert.deepEqual(at([['Intro', 0], ['Main', 30_000]]), [0, 30])
  assert.deepEqual(at([['Build Down', 88_000], ['Outro', 95_000]]), [83, 94])
  assert.deepEqual(at([['Intro', 0], ['Build Up', 1_000]]), [0, 6])
})

void test('a cue that only moved a few bars is the same cue; another colour or a far place is a new one', () => {
  const before = previewStrip([{ ms: 60000, color_label: 'AQUAMARINE' }, { ms: 10000, color_label: 'RED' }, { ms: null, color_label: 'BLUE' }])
  assert.deepEqual(before, [{ ms: 10000, color: 'red' }, { ms: 60000, color: 'aqua' }])
  assert.equal(isNewCue({ ms: 13800, color: 'red' }, before), false)
  assert.equal(isNewCue({ ms: 13800, color: 'pink' }, before), true)
  assert.equal(isNewCue({ ms: 30000, color: 'red' }, before), true)
})
