import assert from 'node:assert/strict'
import test from 'node:test'
import {
  flattenTree, formatDuration, junction, matchesQuery, nextSort, phasePlaylists, rowsFor, segmentsOf, sortRows, type TrackRow,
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

void test('tree, phases, search and duration', () => {
  assert.deepEqual(flattenTree(view.tree).map((t) => [t.node.name, t.depth]), [['Todo', 0], ['Warm', 1], ['Nuevos', 0]])
  assert.deepEqual(phasePlaylists(view).map((p) => [p.phase, p.node?.id ?? null]), [['Warm', 'w'], ['Groove', null], ['Peak', null], ['Closing', null]])
  assert.equal(matchesQuery({ title: 'Uno', artist: 'Alfa' }, 'alf'), true)
  assert.equal(matchesQuery({ title: 'Uno', artist: null }, 'dos'), false)
  assert.equal(formatDuration(65), '1:05')
  assert.equal(formatDuration(3725), '1:02:05')
  assert.equal(formatDuration(null), '—')
})
