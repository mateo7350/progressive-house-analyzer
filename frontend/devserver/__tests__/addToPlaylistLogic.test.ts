// «Agregar a una playlist»: the playlists that can receive tracks, and what can still be added.
import assert from 'node:assert/strict'
import { addable, playlistTargets } from '../../src/library/addToPlaylistLogic'

let passed = 0
function test(name: string, fn: () => void): void {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

const tree = [
  { id: 'f1', name: 'Todo', kind: 'folder', parentId: null, contentIds: [] },
  { id: 'p1', name: 'Warm', kind: 'playlist', parentId: 'f1', contentIds: ['1', '2'] },
  { id: 'f2', name: 'Viejas', kind: 'folder', parentId: 'f1', contentIds: [] },
  { id: 'p2', name: 'Suelta', kind: 'playlist', parentId: null, contentIds: [] },
  { id: 'p3', name: 'Honda', kind: 'playlist', parentId: 'f2', contentIds: ['9'] },
  { id: 's1', name: 'Inteligente', kind: 'smart', parentId: null, contentIds: [] },
]

test('targets: only normal playlists, named with their folders, in Rekordbox order', () => {
  assert.deepEqual(playlistTargets(tree).map((t) => [t.id, t.label]), [
    ['p1', 'Todo › Warm'], ['p3', 'Todo › Viejas › Honda'], ['p2', 'Suelta'],
  ])
})

test('addable: what the playlist already has is left out, the order of the rest is kept', () => {
  const warm = playlistTargets(tree)[0]
  assert.deepEqual(addable(['5', '1', '7', '2'], warm), ['5', '7'])
  assert.deepEqual(addable(['5'], undefined), ['5'])
  assert.deepEqual(addable([], warm), [])
})

console.log(`${passed} tests passed`)
