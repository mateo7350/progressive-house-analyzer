// Tests for playlistLogic.ts (playlist tabs shared by "Para revisar" and "Vocales": grouping, persisted filter,
// active-download-playlist-first resolution). Same manual runner convention as the other devserver tests:
//
//   npx tsc devserver/__tests__/playlistLogic.test.ts --outDir <tmpdir> --module commonjs --target es2022 \
//     --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/__tests__/playlistLogic.test.js
import assert from 'node:assert/strict'
import { ALL_GROUP, filterByGroup, groupLabel, loadPersistedPlaylistFilter, resolveInitialGroup, savePersistedPlaylistFilter } from '../../src/prepare/playlistLogic'
import type { PlaylistGroup } from '../../src/prepare/reviewLogic'

let passed = 0
function test(name: string, fn: () => void) {
  fn()
  passed++
  console.log(`ok - ${name}`)
}

// A minimal localStorage stand-in (this file runs under plain node, not a browser).
class FakeStorage {
  private map = new Map<string, string>()
  getItem(k: string) {
    return this.map.has(k) ? this.map.get(k)! : null
  }
  setItem(k: string, v: string) {
    this.map.set(k, v)
  }
  removeItem(k: string) {
    this.map.delete(k)
  }
}
;(globalThis as unknown as { localStorage: FakeStorage }).localStorage = new FakeStorage()

function group(over: Partial<PlaylistGroup> = {}): PlaylistGroup {
  return { id: 'rb:1', name: 'Peak', kind: 'rekordbox', label: 'Peak', active: false, total: 3, ...over }
}

test('filterByGroup: ALL_GROUP returns everything; a group id filters by membership', () => {
  const items = [{ groups: ['a'] }, { groups: ['a', 'b'] }, { groups: ['none'] }]
  assert.equal(filterByGroup(items, ALL_GROUP).length, 3)
  assert.equal(filterByGroup(items, 'a').length, 2)
  assert.equal(filterByGroup(items, 'b').length, 1)
  assert.equal(filterByGroup(items, 'none').length, 1)
})

test('filterByGroup treats a missing groups field as ["none"]', () => {
  assert.equal(filterByGroup([{}], 'none').length, 1)
  assert.equal(filterByGroup([{}], ALL_GROUP).length, 1)
})

test('resolveInitialGroup: persisted tab wins when it still exists', () => {
  const groups = [group({ id: 'rb:1' }), group({ id: 'rb:2' })]
  assert.equal(resolveInitialGroup(groups, 'rb:2'), 'rb:2')
})

test('resolveInitialGroup: a persisted tab that no longer exists falls back to the active playlist', () => {
  const groups = [group({ id: 'rb:1' }), group({ id: 'rb:2', active: true })]
  assert.equal(resolveInitialGroup(groups, 'rb:9'), 'rb:2')
})

test('resolveInitialGroup: no persisted tab and no active playlist -> "Todas"', () => {
  assert.equal(resolveInitialGroup([group({ active: false })], null), ALL_GROUP)
})

test('resolveInitialGroup: ALL_GROUP can itself be the persisted choice', () => {
  assert.equal(resolveInitialGroup([group({ active: true })], ALL_GROUP), ALL_GROUP)
})

test('groupLabel: "Sin playlist" uses its plain name; others use the full label (folder path / unimported tag)', () => {
  assert.equal(groupLabel(group({ kind: 'none', name: 'Sin playlist', label: 'Sin playlist' })), 'Sin playlist')
  assert.equal(groupLabel(group({ kind: 'rekordbox', name: 'Close', label: 'Marcados > Close' })), 'Marcados > Close')
  assert.equal(groupLabel(group({ kind: 'm3u8', name: 'Progressive', label: 'Progressive · Sin importar a Rekordbox' })), 'Progressive · Sin importar a Rekordbox')
})

test('persisted filter survives a save/load roundtrip and clears on null', () => {
  savePersistedPlaylistFilter('rb:7')
  assert.equal(loadPersistedPlaylistFilter(), 'rb:7')
  savePersistedPlaylistFilter(null)
  assert.equal(loadPersistedPlaylistFilter(), null)
})

console.log(`\n${passed} tests passed`)
