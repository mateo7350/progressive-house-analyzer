// «Nueva playlist»: the name rule, the folders and the picked tracks.
import assert from 'node:assert/strict'
import { folderOptions, nameProblem, pickable, toggleTrack } from '../../src/library/newPlaylistLogic'

let passed = 0
function test(name: string, fn: () => void): void {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

const tree = [
  { id: 'f1', name: 'Todo', kind: 'folder', parentId: null },
  { id: 'p1', name: 'Warm', kind: 'playlist', parentId: 'f1' },
  { id: 'f2', name: 'Viejas', kind: 'folder', parentId: 'f1' },
  { id: 'p2', name: 'Suelta', kind: 'playlist', parentId: null },
  { id: 's1', name: 'Inteligente', kind: 'smart', parentId: null },
]

test('folders: the root first, then only folders, nested ones one level deeper', () => {
  assert.deepEqual(folderOptions(tree, 'Raíz'), [
    { id: null, label: 'Raíz', depth: 0 }, { id: 'f1', label: 'Todo', depth: 1 }, { id: 'f2', label: 'Viejas', depth: 2 },
  ])
})

test('name: empty, invalid (">" or too long) and repeated in the same folder only', () => {
  assert.equal(nameProblem('   ', null, tree), 'empty')
  assert.equal(nameProblem('a > b', null, tree), 'invalid')
  assert.equal(nameProblem('x'.repeat(121), null, tree), 'invalid')
  assert.equal(nameProblem(' Suelta ', null, tree), 'repeated')
  assert.equal(nameProblem('Suelta', 'f1', tree), null, 'the same name in another folder is fine')
  assert.equal(nameProblem('Warm', 'f1', tree), 'repeated')
  assert.equal(nameProblem('Nueva', null, tree), null)
})

test('toggleTrack: ticked at the end, un-ticked from where it is', () => {
  assert.deepEqual(toggleTrack(toggleTrack(toggleTrack([], 'b'), 'a'), 'c'), ['b', 'a', 'c'])
  assert.deepEqual(toggleTrack(['b', 'a', 'c'], 'a'), ['b', 'c'])
})

test('pickable: filtered by artist or title, sorted by artist then title', () => {
  const tracks = { 1: { title: 'Zeta', artist: 'Bea' }, 2: { title: 'Alfa', artist: 'Bea' }, 3: { title: 'Mu', artist: 'Ana' } }
  assert.deepEqual(pickable(tracks, '').map((t) => t.id), ['3', '2', '1'])
  assert.deepEqual(pickable(tracks, ' bea al').map((t) => t.id), ['2'], 'artist and title are searched together')
  assert.deepEqual(pickable(tracks, 'alfa').map((t) => t.id), ['2'])
  assert.deepEqual(pickable(tracks, 'ANA').map((t) => t.id), ['3'])
})

console.log(`${passed} tests passed`)
