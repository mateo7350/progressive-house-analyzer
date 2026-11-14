// Tests for analysisQueueStore.ts (persistent ANALYZE queue, 2026-10-07). Same manual runner convention as the
// other devserver tests (plain node + assert):
//
//   npx tsc devserver/__tests__/analysisQueueStore.test.ts --ignoreConfig --outDir <tmpdir> --module commonjs \
//     --target es2022 --lib es2022 --esModuleInterop --skipLibCheck --types node
//   node <tmpdir>/devserver/__tests__/analysisQueueStore.test.js
//
// Point 4 ("TESTS AISLADOS"): every I/O test below uses its own fs.mkdtempSync() folder, cleaned up at the end -
// never data/.
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import {
  emptyQueue, addItems, nextRunnable, markRunning, markDone, markFailed, markInterrupted,
  pauseQueue, resumeQueue, retryItem, reconcileOnStartup, removeItem,
  loadQueueDoc, saveQueueDocAtomic, readLock, writeLockAtomic, removeLock, isPidAlive,
  type QueueDocument,
} from '../analysisQueueStore'

let passed = 0
async function test(name: string, fn: () => void | Promise<void>) {
  await fn()
  passed++
  console.log(`ok - ${name}`)
}

const norm = (p: string) => p.replace(/\\/g, '/').toLowerCase()
const fixedNow = () => '2026-10-07T00:00:00.000Z'

async function main() {
  // ---------------------------------------------------------------- pure logic
  await test('addItems appends with status queued and the given addedAt', () => {
    const doc = addItems(emptyQueue(), [{ id: 'a', audioPath: 'C:/x/One.wav', label: 'One' }], norm, fixedNow)
    assert.equal(doc.items.length, 1)
    assert.equal(doc.items[0]!.status, 'queued')
    assert.equal(doc.items[0]!.addedAt, fixedNow())
  })

  await test('addItems never duplicates a track already queued or running (req. 1 - two clicks, one entry)', () => {
    let doc = addItems(emptyQueue(), [{ id: 'a', audioPath: 'C:/x/One.wav', label: 'One' }], norm, fixedNow)
    doc = addItems(doc, [{ id: 'b', audioPath: 'C:\\x\\ONE.wav', label: 'One again' }], norm, fixedNow) // same path, different case/slashes
    assert.equal(doc.items.length, 1)
    assert.equal(doc.items[0]!.id, 'a')
  })

  await test('addItems DOES re-add a track whose previous entry is done or failed (a real retry/re-analyze)', () => {
    let doc = addItems(emptyQueue(), [{ id: 'a', audioPath: 'C:/x/One.wav', label: 'One' }], norm, fixedNow)
    doc = markDone(doc, 'a')
    doc = addItems(doc, [{ id: 'b', audioPath: 'C:/x/One.wav', label: 'One' }], norm, fixedNow)
    assert.equal(doc.items.length, 2)
  })

  await test('nextRunnable is null while paused, even with queued items', () => {
    const doc = addItems(emptyQueue(), [{ id: 'a', audioPath: 'C:/x/One.wav', label: 'One' }], norm, fixedNow)
    assert.equal(doc.paused, true) // emptyQueue() starts paused
    assert.equal(nextRunnable(doc), null)
  })

  await test('nextRunnable returns the first queued item once resumed, skips running/done/failed ones', () => {
    let doc = addItems(emptyQueue(), [
      { id: 'a', audioPath: 'C:/x/One.wav', label: 'One' },
      { id: 'b', audioPath: 'C:/x/Two.wav', label: 'Two' },
    ], norm, fixedNow)
    doc = resumeQueue(doc)
    doc = markRunning(doc, 'a')
    const next = nextRunnable(doc)
    assert.equal(next?.id, 'b')
  })

  await test('markFailed records the reason; the item can be retried alone without touching others', () => {
    let doc = addItems(emptyQueue(), [
      { id: 'a', audioPath: 'C:/x/One.wav', label: 'One' },
      { id: 'b', audioPath: 'C:/x/Two.wav', label: 'Two' },
    ], norm, fixedNow)
    doc = resumeQueue(doc)
    doc = markRunning(doc, 'a')
    doc = markFailed(doc, 'a', 'melody: worker subprocess timed out')
    assert.equal(doc.items[0]!.status, 'failed')
    assert.equal(doc.items[0]!.error, 'melody: worker subprocess timed out')
    assert.equal(doc.items[1]!.status, 'queued') // untouched
    doc = retryItem(doc, 'a')
    assert.equal(doc.items[0]!.status, 'queued')
    assert.equal(doc.items[0]!.error, null)
  })

  await test('markInterrupted (point 2: a cut track) goes back to queued, never failed', () => {
    let doc = addItems(emptyQueue(), [{ id: 'a', audioPath: 'C:/x/One.wav', label: 'One' }], norm, fixedNow)
    doc = markRunning(doc, 'a')
    doc = markInterrupted(doc, 'a', 'owner PID gone')
    assert.equal(doc.items[0]!.status, 'queued')
    assert.equal(doc.items[0]!.interruptedNote, 'owner PID gone')
  })

  await test('removeItem: removes a queued item (2026-10-08, "quitar un tema de la cola")', () => {
    const doc = addItems(emptyQueue(), [{ id: 'a', audioPath: 'C:/x/One.wav', label: 'One' }, { id: 'b', audioPath: 'C:/x/Two.wav', label: 'Two' }], norm, fixedNow)
    const { doc: next, removed } = removeItem(doc, 'a')
    assert.equal(removed, true)
    assert.equal(next.items.length, 1)
    assert.equal(next.items[0]!.id, 'b')
  })

  await test('removeItem: refuses to remove the currently running item - stop() is the only path that touches a real process', () => {
    let doc = addItems(emptyQueue(), [{ id: 'a', audioPath: 'C:/x/One.wav', label: 'One' }], norm, fixedNow)
    doc = markRunning(doc, 'a')
    const { doc: next, removed } = removeItem(doc, 'a')
    assert.equal(removed, false)
    assert.equal(next.items.length, 1) // unchanged
  })

  await test('removeItem: a done or failed item can still be removed (clearing history has no process to touch)', () => {
    let doc = addItems(emptyQueue(), [{ id: 'a', audioPath: 'C:/x/One.wav', label: 'One' }], norm, fixedNow)
    doc = markRunning(doc, 'a')
    doc = markDone(doc, 'a')
    const { doc: next, removed } = removeItem(doc, 'a')
    assert.equal(removed, true)
    assert.equal(next.items.length, 0)
  })

  await test('removeItem: a missing id is a no-op, not an error', () => {
    const doc = addItems(emptyQueue(), [{ id: 'a', audioPath: 'C:/x/One.wav', label: 'One' }], norm, fixedNow)
    const { doc: next, removed } = removeItem(doc, 'nope')
    assert.equal(removed, false)
    assert.equal(next.items.length, 1)
  })

  await test('reconcileOnStartup with no lock at all: just forces paused, nothing else changes', () => {
    let doc = addItems(emptyQueue(), [{ id: 'a', audioPath: 'C:/x/One.wav', label: 'One' }], norm, fixedNow)
    doc = resumeQueue(doc)
    const { doc: reconciled, releaseLock } = reconcileOnStartup(doc, null, () => true)
    assert.equal(reconciled.paused, true)
    assert.equal(releaseLock, false)
    assert.equal(reconciled.items[0]!.status, 'queued')
  })

  await test('reconcileOnStartup: lock owner still alive - leaves the lock and the running item alone (point 1)', () => {
    let doc = addItems(emptyQueue(), [{ id: 'a', audioPath: 'C:/x/One.wav', label: 'One' }], norm, fixedNow)
    doc = markRunning(doc, 'a')
    const { doc: reconciled, releaseLock } = reconcileOnStartup(doc, { pid: 999, itemId: 'a', acquiredAt: fixedNow() }, () => true)
    assert.equal(releaseLock, false)
    assert.equal(reconciled.items[0]!.status, 'running') // untouched - still genuinely owned
    assert.equal(reconciled.paused, true) // still always forced paused on reopen (req. 6)
  })

  await test('reconcileOnStartup: ORPHAN lock (owner PID dead) - releases it and requeues the interrupted item, never failed (req. 1\'s required test)', () => {
    let doc = addItems(emptyQueue(), [{ id: 'a', audioPath: 'C:/x/One.wav', label: 'One' }], norm, fixedNow)
    doc = resumeQueue(doc)
    doc = markRunning(doc, 'a')
    const { doc: reconciled, releaseLock } = reconcileOnStartup(doc, { pid: 999_999, itemId: 'a', acquiredAt: fixedNow() }, () => false)
    assert.equal(releaseLock, true)
    assert.equal(reconciled.items[0]!.status, 'queued')
    assert.equal(reconciled.items[0]!.error, null) // never "failed"
    assert.ok(reconciled.items[0]!.interruptedNote?.includes('999999'))
    assert.equal(reconciled.paused, true)
  })

  // ---------------------------------------------------------------- I/O wrappers (isolated tempdir - req. 4)
  let tmpDir: string
  await test('loadQueueDoc/saveQueueDocAtomic round-trip through a real temp file, never data/', () => {
    tmpDir = mkdtempSync(join(tmpdir(), 'pha-analysis-queue-test-'))
    const queuePath = join(tmpDir, 'analysis_queue.json')
    assert.deepEqual(loadQueueDoc(queuePath), emptyQueue()) // missing file - safe default
    const doc: QueueDocument = addItems(emptyQueue(), [{ id: 'a', audioPath: 'C:/x/One.wav', label: 'One' }], norm, fixedNow)
    saveQueueDocAtomic(queuePath, doc)
    assert.deepEqual(loadQueueDoc(queuePath), doc)
    rmSync(tmpDir, { recursive: true, force: true })
  })

  await test('loadQueueDoc treats a corrupt/truncated file as "no queue yet", never throws', () => {
    tmpDir = mkdtempSync(join(tmpdir(), 'pha-analysis-queue-test-'))
    const queuePath = join(tmpDir, 'analysis_queue.json')
    ;(require('node:fs') as typeof import('node:fs')).writeFileSync(queuePath, '{"schemaVersion": 1, "items": [truncated', 'utf-8')
    assert.deepEqual(loadQueueDoc(queuePath), emptyQueue())
    rmSync(tmpDir, { recursive: true, force: true })
  })

  await test('writeLockAtomic/readLock/removeLock round-trip through a real temp file', () => {
    tmpDir = mkdtempSync(join(tmpdir(), 'pha-analysis-queue-test-'))
    const lockPath = join(tmpDir, 'analysis_queue.lock.json')
    assert.equal(readLock(lockPath), null)
    writeLockAtomic(lockPath, { pid: process.pid, itemId: 'a', acquiredAt: fixedNow() })
    assert.deepEqual(readLock(lockPath), { pid: process.pid, itemId: 'a', acquiredAt: fixedNow() })
    removeLock(lockPath)
    assert.equal(readLock(lockPath), null)
    removeLock(lockPath) // removing an already-absent lock is a safe no-op
    rmSync(tmpDir, { recursive: true, force: true })
  })

  await test('isPidAlive: true for this very process, false for a PID that could not plausibly exist', () => {
    assert.equal(isPidAlive(process.pid), true)
    assert.equal(isPidAlive(999_999_999), false) // Windows PIDs never reach this range
  })

  await test('end-to-end orphan-lock scenario (req. 1\'s explicit test): a lock file left by a dead PID, on disk, recovered on "startup"', () => {
    tmpDir = mkdtempSync(join(tmpdir(), 'pha-analysis-queue-test-'))
    const queuePath = join(tmpDir, 'analysis_queue.json')
    const lockPath = join(tmpDir, 'analysis_queue.lock.json')

    // Simulates the crash: a queue with one item "running" and a lock pointing at a PID that no longer exists.
    let doc = addItems(emptyQueue(), [{ id: 'a', audioPath: 'C:/x/Secret Love (test fixture).wav', label: 'Secret Love' }], norm, fixedNow)
    doc = resumeQueue(doc)
    doc = markRunning(doc, 'a')
    saveQueueDocAtomic(queuePath, doc)
    writeLockAtomic(lockPath, { pid: 999_999_999, itemId: 'a', acquiredAt: fixedNow() })

    // "Startup": load both files fresh, reconcile, persist.
    const loadedDoc = loadQueueDoc(queuePath)
    const lock = readLock(lockPath)
    const { doc: reconciled, releaseLock } = reconcileOnStartup(loadedDoc, lock, isPidAlive)
    assert.equal(releaseLock, true)
    if (releaseLock) removeLock(lockPath)
    saveQueueDocAtomic(queuePath, reconciled)

    const final = loadQueueDoc(queuePath)
    assert.equal(final.paused, true) // waits for an explicit OK (req. 6), never resumes itself
    assert.equal(final.items[0]!.status, 'queued') // not failed
    assert.equal(readLock(lockPath), null) // orphan lock released

    rmSync(tmpDir, { recursive: true, force: true })
  })

  console.log(`\n${passed} tests passed`)
}

void main()
