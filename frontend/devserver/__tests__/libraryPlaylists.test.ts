import assert from 'node:assert/strict'
import test from 'node:test'
import { libraryStatus, railItems, tracksOf, unknownInPlaylist } from '../../src/library/libraryPlaylists'
import type { PlaylistGroup, ReviewEntry } from '../../src/prepare/reviewLogic'

const group = (over: Partial<PlaylistGroup>): PlaylistGroup => ({ id: 'rb:1', name: 'Todo > Warm', kind: 'rekordbox', label: 'Todo > Warm', active: false, total: 2, ...over })
const tracks = [{ key: 'a', groups: ['rb:1'] }, { key: 'b', groups: ['rb:1'] }, { key: 'c', groups: ['none'] }]

void test('railItems: a Rekordbox playlist shows its name under its folder', () => {
  const rail = railItems([group({}), group({ id: 'none', name: 'Sin playlist', kind: 'none', label: 'Sin playlist', total: 1 })])
  assert.deepEqual(rail.map((r) => [r.label, r.folder, r.count]), [['Warm', 'Todo', 2], ['Sin playlist', '', 1]])
})

void test('tracksOf: the playlist order wins over the list order; groups without one filter the list', () => {
  const groups = [group({ keys: ['b', 'a'], rekordboxTotal: 3 }), group({ id: 'none', name: 'Sin playlist', kind: 'none' })]
  assert.deepEqual(tracksOf(tracks, groups, 'rb:1').map((t) => t.key), ['b', 'a'])
  assert.deepEqual(tracksOf(tracks, groups, 'none').map((t) => t.key), ['c'])
  assert.equal(tracksOf(tracks, groups, null).length, 3)
  assert.equal(unknownInPlaylist(groups, 'rb:1'), 1)
  assert.equal(unknownInPlaylist(groups, null), 0)
})

void test('libraryStatus: the same answer the zones of Preparar give', () => {
  const entry = { contentId: '1', status: 'vigente', flags: [], hasGrid: true, eligible: true, wouldWrite: true } as unknown as ReviewEntry
  assert.equal(libraryStatus(entry, {}).label, 'Listo para escribir')
  assert.equal(libraryStatus({ ...entry, wouldWrite: false }, {}).label, 'Al día en Rekordbox')
  assert.equal(libraryStatus({ ...entry, planMissing: true }, {}).tone, 'danger')
})
