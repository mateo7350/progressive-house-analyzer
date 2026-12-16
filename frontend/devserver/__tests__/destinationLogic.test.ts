// The destination chosen at import time and the "Sin playlist" list: nothing is chosen on its own.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { destinationValue, NO_DESTINATION, splitDestinations } from '../../src/library/destinationLogic'
import { pathsInPlaylists, railWithLoose } from '../../src/library/libraryPlaylists'
import { withoutPlaylist } from '../../src/library/libraryUnanalyzedLogic'
import type { PlaylistView } from '../../src/api/reviewSchemas'
import { normalizePath } from '../../src/prepare/reviewLogic'

void test('destinationValue: incomplete choices give nothing, complete ones the value the server takes', () => {
  const draft = (over: Partial<typeof NO_DESTINATION>) => destinationValue({ ...NO_DESTINATION, ...over })
  assert.equal(draft({}), null)
  assert.equal(draft({ choice: 'later' }), 'later')
  assert.equal(draft({ choice: 'playlist:Todo > Warm' }), 'playlist:Todo > Warm')
  assert.equal(draft({ choice: 'new' }), null)
  assert.equal(draft({ choice: 'new', newName: ' Sets ' }), 'playlist:Sets')
  assert.equal(draft({ choice: 'new', newName: 'Sets', newFolder: 'Todo' }), 'playlist:Todo > Sets')
  assert.equal(draft({ choice: 'new', newName: 'a > b' }), null)
})

void test('splitDestinations: the four phases first in their order, wherever they live', () => {
  const list = ['Nuevos', 'Todo > Peak', 'Warm', 'Todo > Closing sets'].map((path) => ({ path }))
  const { phases, others } = splitDestinations(list)
  assert.deepEqual(phases.map((p) => p.path), ['Warm', 'Todo > Peak'])
  assert.deepEqual(others.map((p) => p.path), ['Nuevos', 'Todo > Closing sets'])
})

void test('«Sin playlist» counts the imports with no destination and in no playlist of Rekordbox', () => {
  const view = { tree: [{ id: 'w', name: 'Warm', kind: 'playlist', parentId: null, contentIds: ['1'] }], tracks: { '1': { path: 'C:/m/en-warm.wav' } } } as unknown as PlaylistView
  const track = (name: string, playlistName: string | null) => ({ registryTrackId: name, audioPath: `C:\\m\\${name}.wav`, rekordboxStatus: 'imported', playlistName })
  const loose = withoutPlaylist([track('suelto', null), track('con-destino', 'Warm'), track('en-warm', null)], pathsInPlaylists(view), normalizePath)
  assert.deepEqual(loose.map((t) => t.registryTrackId), ['suelto'])
  assert.deepEqual(railWithLoose([], 1).map((r) => [r.id, r.label, r.count]), [['none', 'Sin playlist', 1]])
  assert.deepEqual(railWithLoose([{ id: 'none', label: 'Sin playlist', folder: '', count: 2 }], 1).map((r) => r.count), [3])
  assert.deepEqual(railWithLoose([], 0), [])
})
