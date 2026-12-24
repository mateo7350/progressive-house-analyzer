// «Playlists de loops»: what the screen sends back to the write, and how it words what will happen.
import assert from 'node:assert/strict'
import type { LoopPlaylistsState, LoopWriteReport } from '../../src/api/reviewSchemas'
import { changedPlaylists, expectedLists, hasChanges, rowKind, sameChanges, trackLabel, writeLine } from '../../src/library/loopPlaylistsLogic'

let passed = 0
function test(name: string, fn: () => void): void {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

const entry = (contentId: string, pinned = false) => ({ contentId, ownQuadratures: 1, totalQuadratures: 2, pinned, warning: null, held: null })
const playlist = (loop: number | 'sin_armonia', ids: string[], willBeCreated: boolean) => ({
  loop, name: String(loop), entries: ids.map((i) => entry(i)), excluded: [], pendingSections: 0, written: false, outdated: null, willBeCreated,
})
const state = (playlists: LoopPlaylistsState['playlists']): LoopPlaylistsState => ({ playlists, folderWritten: false, writtenAt: null, outdated: true, notJudged: [], buildError: null })

test('expected lists: only the playlists the write keeps, by their key, in the order shown', () => {
  const s = state([playlist(0, ['b', 'a'], true), playlist(1, [], true), playlist('sin_armonia', [], false)])
  assert.deepEqual(expectedLists(s), { '0': ['b', 'a'], '1': [] })
})

test('a track is read as «Artista — Título», the bare id when Rekordbox does not know it', () => {
  const tracks = { '1': { artist: 'A', title: 'T' }, '2': { artist: '', title: 'Solo título' }, '3': { artist: ' ', title: '' } } as never
  assert.equal(trackLabel('1', tracks), 'A — T')
  assert.equal(trackLabel('2', tracks), 'Solo título')
  assert.equal(trackLabel('3', tracks), 'Sin título')
  assert.equal(trackLabel('9', tracks), '9')
})

const item = (status: string, added = 0, removed = 0): LoopWriteReport['playlists'][number] => ({ loop: 0, name: 'Naranja', status, added, removed, removedTitles: [], addedTitles: [], renamedFrom: null })

test('each outcome has its own line, and a hand edit or a hand delete says it will not be touched', () => {
  assert.match(writeLine(item('create', 3)), /se crea con 3 tracks/)
  assert.match(writeLine(item('create', 1)), /1 track\./)
  assert.match(writeLine(item('update', 2, 1)), /entran 2 y salen 1/)
  assert.match(writeLine(item('unchanged')), /sin cambios/)
  assert.match(writeLine(item('edited_by_hand')), /a mano.*no se toca/)
  assert.match(writeLine(item('deleted_by_hand')), /no se vuelve a crear/)
})

test('a playlist that only changes its name still has something to write, and says what it was called', () => {
  const renamed = { ...item('unchanged'), renamedFrom: 'Naranja · 9–10' }
  assert.match(writeLine(renamed), /sin cambios\. Se renombra «Naranja · 9–10» a «Naranja»/)
  assert.equal(hasChanges({ dryRun: true, folder: 'keep', playlists: [renamed], backup: null }), true)
})

test('there is something to write when a folder or a playlist is created, or a playlist changes', () => {
  assert.equal(hasChanges({ dryRun: true, folder: 'create', playlists: [], backup: null }), true)
  assert.equal(hasChanges({ dryRun: true, folder: 'keep', playlists: [item('unchanged'), item('edited_by_hand')], backup: null }), false)
  assert.equal(hasChanges({ dryRun: true, folder: 'keep', playlists: [item('update', 1, 0)], backup: null }), true)
})

test('a write is the one that was shown only if the same tracks enter and leave the same playlists', () => {
  const report = (playlists: LoopWriteReport['playlists']): LoopWriteReport => ({ dryRun: true, folder: 'keep', playlists, backup: null })
  const update = { ...item('update', 1, 1), addedTitles: ['Nuevo'], removedTitles: ['Viejo'] }
  assert.deepEqual(changedPlaylists(report([item('unchanged'), update, item('edited_by_hand')])).map((p) => p.status), ['update', 'edited_by_hand'])
  assert.equal(sameChanges(report([update, item('unchanged')]), report([{ ...update }])), true)
  assert.equal(sameChanges(report([{ ...update, addedTitles: ['Otro'] }]), report([update])), false, 'the same counts, another track')
  assert.equal(sameChanges(report([]), report([update])), false)
})

test('the button a row offers depends on what the person already decided', () => {
  assert.equal(rowKind(entry('a'), null), 'natural')
  assert.equal(rowKind(entry('a', true), null), 'pinned')
  assert.equal(rowKind(null, { reason: 'manual' }), 'excluded-by-hand')
  assert.equal(rowKind(null, { reason: 'afuera' }), 'excluded-by-rule')
})

console.log(`${passed} passed`)
