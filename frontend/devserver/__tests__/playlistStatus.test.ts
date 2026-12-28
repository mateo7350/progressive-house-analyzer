// The line under a playlist: up to date, being sent, waiting or failed. Never «up to date» about what was not checked.
import assert from 'node:assert/strict'
import { playlistPath, playlistStatus, type SendItem } from '../../src/library/playlistStatus'
import type { TrackSummary } from '../../src/api/phaSchemas'

let passed = 0
function test(name: string, fn: () => void): void {
  fn()
  passed += 1
  console.log(`ok - ${name}`)
}

const item = (id: string, status: SendItem['status'], more: Partial<SendItem> = {}): SendItem =>
  ({ id, registryTrackId: `r-${id}`, label: id.toUpperCase(), status, playlist: 'Todo > Warm', ...more })
const track = (registryTrackId: string, more: Partial<TrackSummary> = {}) =>
  ({ registryTrackId, playlistName: 'Todo > Warm', rekordboxStatus: 'imported', isForgotten: false, ...more }) as TrackSummary
const normal = (queue: SendItem[] | null, tracks: TrackSummary[] | null = []) =>
  playlistStatus({ path: 'Todo > Warm', queue, tracks })

test('the path is the one the destination was saved with', () => {
  assert.equal(playlistPath([{ id: 'f', name: 'Todo', parentId: null }, { id: 'p', name: 'Warm', parentId: 'f' }], 'p'), 'Todo > Warm')
})

test('says nothing until the queue and the tracks have arrived', () => {
  assert.equal(normal(null), null)
  assert.equal(normal([], null), null)
})

test('nothing waiting for it: up to date, whatever waits for other playlists', () => {
  assert.equal(normal([item('a', 'failed', { playlist: 'Nuevos' }), item('b', 'done')])?.kind, 'ok')
})

test('being sent counts the ones already sent', () => {
  const s = normal([item('a', 'done'), item('b', 'running'), item('c', 'queued')])
  assert.equal(s?.kind, 'sync')
  assert.equal(s?.detail, 'mandando 2 de 3 tracks nuevos')
})

test('waiting for Rekordbox to close', () => {
  const s = normal([item('a', 'blocked_rekordbox_open'), item('b', 'queued')])
  assert.equal(s?.kind, 'pending')
  assert.equal(s?.detail, '2 tracks nuevos esperan que cierres Rekordbox. Se mandan solos.')
  assert.deepEqual(s?.retryIds, [])
})

test('a failed one says which, why and offers to try again', () => {
  const gone = normal([item('a', 'failed', { fileMissing: true }), item('b', 'running')])
  assert.equal(gone?.kind, 'error')
  assert.match(gone!.detail, /«A»: no encuentro el archivo/)
  assert.deepEqual(gone?.retryIds, ['a'])
  const other = normal([item('a', 'failed', { error: 'send_to_rekordbox_v1.SendError: ya existe en Rekordbox' }), item('b', 'failed')])
  assert.equal(other?.detail, 'No se pudo mandar «A»: ya existe en Rekordbox Y 1 más.')
  assert.deepEqual(other?.retryIds, ['a', 'b'])
})

test('imported for it and no longer in the queue (cancelled): still waiting, not up to date', () => {
  const s = normal([], [track('r1'), track('r2', { rekordboxStatus: 'analyzed' }), track('r3', { isForgotten: true }), track('r4', { playlistName: 'Nuevos' })])
  assert.equal(s?.kind, 'pending')
  assert.match(s!.detail, /^1 track importado/)
})

test('while PHA writes into Rekordbox it is never up to date, whatever else is known', () => {
  for (const queue of [[], null]) {
    assert.equal(playlistStatus({ path: 'Todo > Warm', queue, tracks: [], writing: true, failed: 'no' })?.kind, 'sync')
  }
})

test('a change that was not made is its error, until the next write', () => {
  const s = playlistStatus({ path: 'Todo > Warm', queue: [], tracks: [], failed: 'No se pudo cambiar. Cerrá Rekordbox.' })
  assert.deepEqual([s?.kind, s?.detail, s?.retryIds], ['error', 'No se pudo cambiar. Cerrá Rekordbox.', []])
})

console.log(`\n${passed} passed`)
