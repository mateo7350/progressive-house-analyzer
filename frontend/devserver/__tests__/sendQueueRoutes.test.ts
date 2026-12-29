// The buttons of the «Enviar a Rekordbox» bar reach the queue. Its «remove» shares its last word with a track's own,
// and was once refused because of it. The queue is a stand-in: nothing is read from or written to disk.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { Readable } from 'node:stream'
import type { IncomingMessage, ServerResponse } from 'node:http'
import { createTrackRegistryProxyApi } from '../trackRegistryProxyPlugin'

void test('«Cerrar» and «Cancelar» take the item off the queue, and a track still asks for its confirmation', async () => {
  const removed: string[] = []
  const queue = {
    remove: (id: string) => { removed.push(id); return { doc: { paused: false, items: [] }, removed: true } },
    retry: (id: string) => ({ paused: false, items: [], retried: id }),
  }
  const { handle } = createTrackRegistryProxyApi(queue as never, {} as never)
  const post = (url: string, body: unknown): Promise<{ status: number; body: Record<string, unknown> }> => new Promise((done, fail) => {
    const req = Object.assign(Readable.from([Buffer.from(JSON.stringify(body))]), { method: 'POST', url, headers: {} }) as unknown as IncomingMessage
    const res = { statusCode: 200, setHeader: () => {}, end: (text: string) => done({ status: res.statusCode, body: JSON.parse(text) as Record<string, unknown> }) }
    void handle(req, res as unknown as ServerResponse, () => fail(new Error(`no route for ${url}`)))
  })

  const out = await post('/api/tracks/send-queue/remove', { id: 'a' })
  assert.deepEqual([out.status, out.body.removed, removed], [200, true, ['a']])
  assert.equal((await post('/api/tracks/send-queue/retry', { id: 'a' })).status, 200)

  const track = await post('/api/tracks/some-track/remove', {})
  assert.deepEqual([track.status, track.body.error, removed], [400, 'confirm_required', ['a']])
})
