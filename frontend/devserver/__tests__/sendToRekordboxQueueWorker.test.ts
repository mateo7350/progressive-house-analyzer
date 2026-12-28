// What the "Enviar a Rekordbox" worker records for each answer of the sender. A node script stands in for
// send_to_rekordbox_v1.py: no database is opened.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { SendToRekordboxQueueWorker } from '../sendToRekordboxQueueWorker'

// the behaviour is picked by the track id
const FAKE = `
const id = process.argv[process.argv.indexOf('--registry-track-ids') + 1]
require('node:fs').appendFileSync(__filename + '.calls', process.argv.slice(2).join(' ') + '\\n')
if (id === 'ok') console.log(JSON.stringify({ passed: true, readback_after_commit: [{ content_id: 123 }] }))
else if (id === 'mismatch') console.log(JSON.stringify({ passed: false }))
else { process.stderr.write(id === 'open' ? 'SendError: BLOCKED_REKORDBOX_OPEN: cerralo\\n' : 'SendError: el archivo no existe\\n'); process.exit(1) }
`

void test('sent, rejected, blocked by an open Rekordbox and failed are recorded as such', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'pha-send-worker-'))
  const script = join(dir, 'fake_send.cjs')
  writeFileSync(script, FAKE)
  const worker = new SendToRekordboxQueueWorker({ queuePath: join(dir, 'queue.json'), lockPath: join(dir, 'lock.json'), pythonPath: process.execPath, sendScript: script, retryBlockedMs: 3_600_000 })
  try {
    assert.equal(worker.start().paused, true)
    worker.enqueue(['ok', 'mismatch', 'open', 'missing'].map((id) => ({ registryTrackId: id, label: id })))
    const item = (id: string) => worker.status().items.find((i) => i.registryTrackId === id)!
    const limit = Date.now() + 60_000
    while (worker.status().items.some((i) => i.status === 'queued' || i.status === 'running')) {
      if (Date.now() > limit) throw new Error('timed out')
      await new Promise((r) => setTimeout(r, 100))
    }

    assert.equal(item('ok').status, 'done')
    assert.equal(item('ok').contentId, '123')
    assert.equal(item('mismatch').status, 'failed')
    assert.match(item('mismatch').error!, /verificación posterior/)
    assert.equal(item('open').status, 'blocked_rekordbox_open')
    assert.ok(item('open').nextRetryAt, 'it will try again on its own')
    assert.equal(item('missing').status, 'failed')
    assert.equal(item('missing').error, 'SendError: el archivo no existe')
    assert.ok(readFileSync(script + '.calls', 'utf-8').split('\n').filter(Boolean).every((line) => line.endsWith('--apply')))

    assert.equal(worker.retry(item('missing').id).items.find((i) => i.registryTrackId === 'missing')!.status, 'queued')
    assert.equal(worker.remove(item('mismatch').id).removed, true)
  } finally {
    worker.stopTicking()
    rmSync(dir, { recursive: true, force: true })
  }
})

void test('a track still waiting when PHA was closed is sent after opening it again, without importing anything else', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'pha-send-worker-'))
  const script = join(dir, 'fake_send.cjs')
  writeFileSync(script, FAKE)
  const queuePath = join(dir, 'queue.json')
  writeFileSync(queuePath, JSON.stringify({ version: 1, paused: false, items: [{ id: 'a', registryTrackId: 'ok', label: 'ok', status: 'blocked_rekordbox_open', error: null, nextRetryAt: '2000-01-01T00:00:00.000Z', contentId: null, finishedAt: null, registryUpdateWarning: null }] }))
  const worker = new SendToRekordboxQueueWorker({ queuePath, lockPath: join(dir, 'lock.json'), pythonPath: process.execPath, sendScript: script })
  try {
    worker.start()
    const limit = Date.now() + 60_000
    while (worker.status().items[0]!.status !== 'done') {
      if (Date.now() > limit) throw new Error('timed out')
      await new Promise((r) => setTimeout(r, 100))
    }
  } finally {
    worker.stopTicking()
    rmSync(dir, { recursive: true, force: true })
  }
})
