import assert from 'node:assert/strict'
import test from 'node:test'
import {
  flattenTree, formatAdded, formatDuration, junction, loopsIds, matchesAdded, matchesQuery, nextSort, rowsFor, segmentsOf, sortRows, type TrackRow,
} from '../../src/library/playlistView'
import type { PlaylistView } from '../../src/api/reviewSchemas'
import type { PlaylistGroup, ReviewEntry } from '../../src/prepare/reviewLogic'

const track = (title: string, over: Partial<PlaylistView['tracks'][string]> = {}): PlaylistView['tracks'][string] => ({
  artist: 'A', title, bpm: 122, key: 'Am', rating: 3, color: 'green', durationSeconds: 100, path: `C:/m/${title}.wav`, cues: [], planned: null, ...over,
})
const view: PlaylistView = {
  tree: [
    { id: 'w', name: 'Warm', kind: 'playlist', parentId: 'f', contentIds: ['2', '1'] },
    { id: 'f', name: 'Todo', kind: 'folder', parentId: null, contentIds: [] },
    { id: 'n', name: 'Nuevos', kind: 'playlist', parentId: null, contentIds: [] },
  ],
  tracks: {
    '1': track('Uno', { bpm: 124, key: 'Em', cues: [{ ms: 50000, color: 'pink', comment: 'Voz' }, { ms: 0, color: 'red', comment: '' }], planned: [{ ms: 0, color: 'blue' }] }),
    '2': track('Dos', { bpm: null, key: null }),
  },
  legend: [], pads: [],
}
const entry = (over: Partial<ReviewEntry>) => ({ key: '1', contentId: '1', name: 'PHA — Uno', status: 'vigente', flags: [], hasGrid: true, eligible: true, wouldWrite: false, ...over }) as unknown as ReviewEntry
const rows = (e: ReviewEntry = entry({})) => rowsFor('rb:w', view, [e], [] as PlaylistGroup[], {})

void test('a Rekordbox playlist is listed whole, in its own order, also what PHA does not know', () => {
  const [dos, uno] = rows()
  assert.deepEqual([dos?.title, dos?.position, dos?.status.label], ['Dos', 1, 'No está en PHA'])
  assert.deepEqual([uno?.title, uno?.position, uno?.voice], ['Uno', 2, true])
  assert.equal(dos?.voice, null)
})

void test("the strip shows Rekordbox's cues, or PHA's while they are not written yet", () => {
  const written = rows()[1] as TrackRow
  assert.equal(written.pending, false)
  assert.deepEqual(written.segments, [{ startSeconds: 0, endSeconds: 50, color: 'red' }, { startSeconds: 50, endSeconds: 100, color: 'pink' }])
  const unwritten = rows(entry({ wouldWrite: true }))[1] as TrackRow
  assert.equal(unwritten.pending, true)
  assert.deepEqual(unwritten.segments, [{ startSeconds: 0, endSeconds: 100, color: 'blue' }])
  assert.deepEqual(segmentsOf([], 100), [])
})

void test('sorting is a copy; missing values go last either way; the third click restores the playlist order', () => {
  const list = rows()
  assert.deepEqual(sortRows(list, { column: 'bpm', descending: false }).map((r) => r.title), ['Uno', 'Dos'])
  assert.deepEqual(sortRows(list, { column: 'bpm', descending: true }).map((r) => r.title), ['Uno', 'Dos'])
  assert.deepEqual(sortRows(list, { column: 'title', descending: true }).map((r) => r.title), ['Uno', 'Dos'])
  assert.deepEqual(list.map((r) => r.title), ['Dos', 'Uno'])
  const first = nextSort(null, 'bpm')
  assert.deepEqual(first, { column: 'bpm', descending: false })
  assert.equal(nextSort(nextSort(first, 'bpm'), 'bpm'), null)
})

void test('between two tracks: only the data that meets there', () => {
  const [dos, uno] = rows() as [TrackRow, TrackRow]
  assert.deepEqual(junction(uno, dos), { bpmDiff: null, toneA: 'Em', toneB: null, lastColorA: 'pink', firstColorB: null })
  assert.equal(junction({ ...dos, bpm: 122 }, uno).bpmDiff, 2)
})

void test('«Loops» is its folder, what is inside and the playlists PHA made, by id or by name', () => {
  const tree = [
    { id: 'l', name: 'Loops', kind: 'folder' as const, parentId: null, contentIds: [] },
    { id: 'n', name: 'Naranja', kind: 'playlist' as const, parentId: 'l', contentIds: [] },
    { id: 'w', name: 'Warm', kind: 'playlist' as const, parentId: null, contentIds: [] },
  ]
  assert.deepEqual([...loopsIds({ tree })].sort(), ['l', 'n'])
  assert.deepEqual([...loopsIds({ tree, loopsFolderId: 'x', loopPlaylistIds: ['w'] })].sort(), ['l', 'n', 'w', 'x'])
  assert.equal(loopsIds(null).size, 0)
})

void test('tree, search and duration', () => {
  assert.deepEqual(flattenTree(view.tree).map((t) => [t.node.name, t.depth]), [['Todo', 0], ['Warm', 1], ['Nuevos', 0]])
  assert.equal(matchesQuery({ title: 'Uno', artist: 'Alfa' }, 'alf'), true)
  assert.equal(matchesQuery({ title: 'Uno', artist: null }, 'dos'), false)
  assert.equal(formatDuration(65), '1:05')
  assert.equal(formatDuration(3725), '1:02:05')
  assert.equal(formatDuration(null), '—')
})

void test('formatAdded: day/month/year, and a track with no date says so', () => {
  assert.equal(formatAdded('2026-10-25'), '25/10/2026')
  assert.equal(formatAdded(null), '—')
  assert.equal(formatAdded('not a date'), '—')
})

void test('matchesAdded: the filters of «Agregados», and a track with no date only passes «cualquier fecha»', () => {
  const today = '2026-12-22'
  assert.equal(matchesAdded(null, 'any', today), true)
  assert.equal(matchesAdded(null, 'last30', today), false)
  assert.equal(matchesAdded(null, 'older180', today), false)
  assert.equal(matchesAdded('2026-11-22', 'last30', today), true, '30 days ago is still inside')
  assert.equal(matchesAdded('2026-11-21', 'last30', today), false)
  assert.equal(matchesAdded('2026-09-23', 'last90', today), true, '90 days ago is still inside')
  assert.equal(matchesAdded('2026-09-22', 'last90', today), false)
  assert.equal(matchesAdded('2026-06-25', 'older180', today), false, '180 days ago is not older than 6 months yet')
  assert.equal(matchesAdded('2026-06-24', 'older180', today), true)
  assert.equal(matchesAdded('garbage', 'last30', today), false)
})

void test('nextSort on the date: newest first, then oldest first, then the playlist order', () => {
  const first = nextSort(null, 'added')
  assert.deepEqual(first, { column: 'added', descending: true })
  const second = nextSort(first, 'added')
  assert.deepEqual(second, { column: 'added', descending: false })
  assert.equal(nextSort(second, 'added'), null)
  assert.deepEqual(nextSort(null, 'bpm'), { column: 'bpm', descending: false }, 'the other columns still start ascending')
})

void test('sortRows by date puts the newest first and the tracks with no date last', () => {
  const dated = [
    { ...rows()[0]!, title: 'old', addedDate: '2025-10-13' },
    { ...rows()[0]!, title: 'none', addedDate: null },
    { ...rows()[0]!, title: 'new', addedDate: '2026-10-25' },
  ] as TrackRow[]
  assert.deepEqual(sortRows(dated, { column: 'added', descending: true }).map((r) => r.title), ['new', 'old', 'none'])
  assert.deepEqual(sortRows(dated, { column: 'added', descending: false }).map((r) => r.title), ['old', 'new', 'none'])
})
