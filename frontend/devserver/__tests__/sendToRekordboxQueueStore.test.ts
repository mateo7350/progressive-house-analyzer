// Tests for sendToRekordboxQueueStore.ts (persistent "Enviar a Rekordbox" queue, 2026-10-14). Same manual runner
// convention as the other devserver tests (plain node + assert):
//
//   npx tsc devserver/__tests__/sendToRekordboxQueueStore.test.ts --ignoreConfig --outDir <tmpdir> --module commonjs \
//     --target es2022 --lib es2022 --esModuleInterop --skipLibCheck --types node
//   node <tmpdir>/__tests__/sendToRekordboxQueueStore.test.js
//
// Point 4 ("TESTS AISLADOS"): every I/O test below uses its own fs.mkdtempSync() folder, cleaned up at the end -
// never data/.
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import {
  emptySendQueue, addSendItems, nextRunnable, markRunning, markDone, markFailed, markBlockedRekordboxOpen,
  resumeQueue, retryItem, reconcileOnStartup, removeItem, withDestinations,
  loadQueueDoc, saveQueueDocAtomic, readLock, writeLockAtomic, removeLock, isPidAlive,
  type SendQueueDocument,
} from '../sendToRekordboxQueueStore'

let passed = 0
async function test(name: string, fn: () => void | Promise<void>) {
  await fn()
  passed++
  console.log(`ok - ${name}`)
}

const fixedNow = () => '2026-10-14T00:00:00.000Z'
const laterNow = () => '2026-10-14T00:01:00.000Z'

async function main() {
  // ---------------------------------------------------------------- pure logic
  await test('addSendItems appends with status queued and the given addedAt', () => {
    const doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    assert.equal(doc.items.length, 1)
    assert.equal(doc.items[0]!.status, 'queued')
    assert.equal(doc.items[0]!.addedAt, fixedNow())
  })

  await test('addSendItems never duplicates a registryTrackId already queued/running/blocked', () => {
    let doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    doc = addSendItems(doc, [{ id: 'b', registryTrackId: 'r1', label: 'One again' }], fixedNow)
    assert.equal(doc.items.length, 1)
    doc = markBlockedRekordboxOpen(doc, 'a', laterNow())
    doc = addSendItems(doc, [{ id: 'c', registryTrackId: 'r1', label: 'One, blocked' }], fixedNow)
    assert.equal(doc.items.length, 1) // still blocked, still counts as "pending" - never duplicated
  })

  await test('addSendItems DOES allow re-adding a done or failed registryTrackId (manual re-send)', () => {
    let doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    doc = markDone(doc, 'a', { contentId: '12345' })
    doc = addSendItems(doc, [{ id: 'b', registryTrackId: 'r1', label: 'One again' }], fixedNow)
    assert.equal(doc.items.length, 2)
  })

  await test('nextRunnable: null when paused, even with queued items', () => {
    const doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    assert.equal(nextRunnable(doc, fixedNow), null) // emptySendQueue() starts paused
  })

  await test('nextRunnable: the first queued item once resumed', () => {
    let doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    doc = resumeQueue(doc)
    assert.equal(nextRunnable(doc, fixedNow)?.id, 'a')
  })

  await test('nextRunnable: a blocked item is NOT picked before its own nextRetryAt', () => {
    let doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    doc = resumeQueue(doc)
    doc = markBlockedRekordboxOpen(doc, 'a', laterNow())
    assert.equal(nextRunnable(doc, fixedNow), null) // now < laterNow
    assert.equal(nextRunnable(doc, laterNow)?.id, 'a') // now >= its own retry time
  })

  await test('nextRunnable: a queued item always wins over a due blocked item (FIFO-ish, but queued never waits)', () => {
    let doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    doc = resumeQueue(doc)
    doc = markBlockedRekordboxOpen(doc, 'a', fixedNow())
    doc = addSendItems(doc, [{ id: 'b', registryTrackId: 'r2', label: 'Two' }], fixedNow)
    assert.equal(nextRunnable(doc, laterNow)?.id, 'b')
  })

  await test('markBlockedRekordboxOpen is never "failed" - req. 4: Rekordbox open is not a failure', () => {
    let doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    doc = markBlockedRekordboxOpen(doc, 'a', laterNow())
    assert.equal(doc.items[0]!.status, 'blocked_rekordbox_open')
    assert.notEqual(doc.items[0]!.status, 'failed')
  })

  await test('markDone stores contentId and clears any pending retry timer', () => {
    let doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    doc = markBlockedRekordboxOpen(doc, 'a', laterNow())
    doc = markDone(doc, 'a', { contentId: '998877', finishedAt: laterNow() })
    assert.equal(doc.items[0]!.status, 'done')
    assert.equal(doc.items[0]!.contentId, '998877')
    assert.equal(doc.items[0]!.nextRetryAt, null)
  })

  await test('markFailed records the error, distinct from blocked', () => {
    let doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    doc = markFailed(doc, 'a', 'sin rating válido')
    assert.equal(doc.items[0]!.status, 'failed')
    assert.equal(doc.items[0]!.error, 'sin rating válido')
  })

  await test('removeItem refuses a running item (no "stop" exists for this queue)', () => {
    let doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    doc = markRunning(doc, 'a')
    const { doc: after, removed } = removeItem(doc, 'a')
    assert.equal(removed, false)
    assert.equal(after.items.length, 1)
  })

  await test('removeItem ("Cancelar") succeeds for queued, blocked, done and failed items', () => {
    for (const setup of [
      (doc: SendQueueDocument) => doc, // queued
      (doc: SendQueueDocument) => markBlockedRekordboxOpen(doc, 'a', laterNow()),
      (doc: SendQueueDocument) => markDone(doc, 'a', { contentId: '1' }),
      (doc: SendQueueDocument) => markFailed(doc, 'a', 'x'),
    ]) {
      let doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
      doc = setup(doc)
      const { doc: after, removed } = removeItem(doc, 'a')
      assert.equal(removed, true)
      assert.equal(after.items.length, 0)
    }
  })

  await test('retryItem forces a failed item back to queued, clearing its error', () => {
    let doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    doc = markFailed(doc, 'a', 'sin playlist destino')
    doc = retryItem(doc, 'a')
    assert.equal(doc.items[0]!.status, 'queued')
    assert.equal(doc.items[0]!.error, null)
  })

  await test('reconcileOnStartup: what was waiting to be sent keeps going after a restart', () => {
    const doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    for (const waiting of [doc, markBlockedRekordboxOpen(doc, 'a', laterNow())]) {
      const { doc: next, releaseLock } = reconcileOnStartup(waiting, null, () => true)
      assert.equal(next.paused, false)
      assert.equal(releaseLock, false)
    }
  })

  await test('reconcileOnStartup: nothing waiting (sent or failed) -> starts paused', () => {
    let doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    doc = resumeQueue(markFailed(doc, 'a', 'x'))
    assert.equal(reconcileOnStartup(doc, null, () => true).doc.paused, true)
    assert.equal(reconcileOnStartup(emptySendQueue(), null, () => true).doc.paused, true)
  })

  await test('reconcileOnStartup: lock held by a still-alive PID -> leaves the running item alone', () => {
    let doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    doc = markRunning(doc, 'a')
    const lock = { pid: 4242, itemId: 'a', acquiredAt: fixedNow() }
    const { doc: next, releaseLock } = reconcileOnStartup(doc, lock, (pid) => pid === 4242)
    assert.equal(next.items[0]!.status, 'running')
    assert.equal(releaseLock, false)
  })

  await test('reconcileOnStartup: lock held by a dead PID -> the running item goes back to queued, never failed', () => {
    let doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    doc = markRunning(doc, 'a')
    const lock = { pid: 4242, itemId: 'a', acquiredAt: fixedNow() }
    const { doc: next, releaseLock } = reconcileOnStartup(doc, lock, () => false)
    assert.equal(next.items[0]!.status, 'queued')
    assert.equal(releaseLock, true)
  })

  await test('withDestinations: each item says where it goes, and a failed one whether its file is gone', () => {
    let doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }, { id: 'b', registryTrackId: 'r2', label: 'Two' }], fixedNow)
    doc = markFailed(doc, 'a', 'x')
    const view = withDestinations(doc, (id) => (id === 'r1' ? { playlist: 'Todo > Warm', audioPath: 'gone.wav' } : null), () => false)
    assert.deepEqual(view.items.map((i) => [i.playlist, i.fileMissing]), [['Todo > Warm', true], [null, false]])
  })

  // ---------------------------------------------------------------- I/O wrappers (isolated tempdir, never data/)
  const tmp = mkdtempSync(join(tmpdir(), 'pha-send-queue-store-'))
  const queuePath = join(tmp, 'send_to_rekordbox_queue.json')
  const lockPath = join(tmp, 'send_to_rekordbox_queue.lock.json')

  await test('loadQueueDoc returns an empty queue when the file does not exist yet', () => {
    assert.deepEqual(loadQueueDoc(queuePath), emptySendQueue())
  })

  await test('saveQueueDocAtomic + loadQueueDoc round-trip', () => {
    const doc = addSendItems(emptySendQueue(), [{ id: 'a', registryTrackId: 'r1', label: 'One' }], fixedNow)
    saveQueueDocAtomic(queuePath, doc)
    assert.deepEqual(loadQueueDoc(queuePath), doc)
  })

  await test('loadQueueDoc treats a corrupt file as an empty queue, never throws', () => {
    ;(require('node:fs') as typeof import('node:fs')).writeFileSync(queuePath, '{not json')
    assert.deepEqual(loadQueueDoc(queuePath), emptySendQueue())
  })

  await test('writeLockAtomic + readLock round-trip, removeLock clears it', () => {
    const lock = { pid: 1234, itemId: 'a', acquiredAt: fixedNow() }
    writeLockAtomic(lockPath, lock)
    assert.deepEqual(readLock(lockPath), lock)
    removeLock(lockPath)
    assert.equal(readLock(lockPath), null)
  })

  await test('isPidAlive is true for this very process, false for a PID that cannot exist', () => {
    assert.equal(isPidAlive(process.pid), true)
    assert.equal(isPidAlive(999999999), false)
  })

  rmSync(tmp, { recursive: true, force: true })

  console.log(`\n${passed} tests passed`)
}

void main()
