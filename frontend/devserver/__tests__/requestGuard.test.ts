// Tests for requestGuard.ts: what a real browser sends for the app's own requests passes; what another web page
// (or a DNS-rebinding site) would send is refused with 403 before any API runs. Fake requests only.
//
//   npx tsc devserver/__tests__/requestGuard.test.ts --outDir <tmpdir> --rootDir . --module commonjs --target es2020 \
//     --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/devserver/__tests__/requestGuard.test.js
// A test that starts createPhaApi() must never touch the REAL data/*.json queue files: point them at a temp folder (found 2026-12-09:
// every `npm run check` rewrote the real analysis_queue.json / send_to_rekordbox_queue.json).
import { mkdtempSync as __mkdtemp } from 'node:fs'
import { tmpdir as __tmpdir } from 'node:os'
import { join as __join } from 'node:path'
process.env.PHA_QUEUE_DIR = __mkdtemp(__join(__tmpdir(), 'pha-queue-test-'))
import assert from 'node:assert/strict'
import type { IncomingMessage, ServerResponse } from 'node:http'
import { checkLocalRequest, createRequestGuard, FORBIDDEN_MESSAGE_ES } from '../requestGuard'
import { createPhaApi } from '../phaApi'

let passed = 0
function test(name: string, fn: () => void | Promise<void>) {
  return Promise.resolve(fn()).then(() => { passed++; console.log(`ok - ${name}`) })
}

const PORT = 5173
function req(headers: Record<string, string>, url = '/api/rekordbox-review/decision', method = 'POST'): IncomingMessage {
  return { url, method, headers, socket: { localPort: PORT } } as unknown as IncomingMessage
}
const H = `localhost:${PORT}`

async function main() {
  await test('the app\'s own requests pass (what Edge/Chrome/Firefox send for a same-origin page)', () => {
    const own: Record<string, string>[] = [
      { host: H, 'sec-fetch-site': 'same-origin' }, // GET fetch, <audio src>, <img>
      { host: H, 'sec-fetch-site': 'same-origin', origin: `http://${H}` }, // POST fetch
      { host: `127.0.0.1:${PORT}`, 'sec-fetch-site': 'same-origin', origin: `http://127.0.0.1:${PORT}` },
      { host: `[::1]:${PORT}`, 'sec-fetch-site': 'same-origin', origin: `http://[::1]:${PORT}` },
      { host: H, 'sec-fetch-site': 'none' }, // typed URL / bookmark
      { host: H }, // a local program (tests, scripts): no browser headers at all
      { host: 'LOCALHOST:5173', 'sec-fetch-site': 'same-origin', origin: 'http://LocalHost:5173' },
    ]
    for (const h of own) assert.deepEqual(checkLocalRequest(req(h)), { ok: true }, JSON.stringify(h))
  })

  await test('other web pages are refused, even when they only read', () => {
    const foreign: [Record<string, string>, RegExp][] = [
      [{ host: H, 'sec-fetch-site': 'cross-site', origin: 'https://evil.example' }, /Sec-Fetch-Site: cross-site/],
      [{ host: H, 'sec-fetch-site': 'cross-site' }, /cross-site/], // <img>/<audio>/form from another site, no Origin
      [{ host: H, 'sec-fetch-site': 'same-site', origin: 'http://localhost:5174' }, /same-site/], // another localhost app
      [{ host: H, origin: 'https://evil.example' }, /Origin: https:\/\/evil.example/], // old browser without Sec-Fetch-*
      [{ host: H, origin: 'null' }, /Origin: null/], // sandboxed iframe / file://
      [{ host: H, origin: 'http://localhost:5174' }, /Origin/], // same host, other port
      [{ host: 'evil.example:5173', 'sec-fetch-site': 'same-origin' }, /Host no local/], // DNS rebinding
      [{ host: `localhost:5174` }, /Host no local/], // wrong port
      [{}, /Host no local/],
    ]
    for (const [h, why] of foreign) {
      const v = checkLocalRequest(req(h))
      assert.equal(v.ok, false, JSON.stringify(h))
      assert.match((v as { reason: string }).reason, why)
    }
  })

  await test('the guard answers 403 with a clear message, logs one line, and never touches non-/api paths', () => {
    const logs: string[] = []
    const guard = createRequestGuard((m) => logs.push(m))
    let status = 0
    let body = ''
    const res = { set statusCode(s: number) { status = s }, setHeader() {}, end: (b: string) => { body = b } } as unknown as ServerResponse
    let passedOn = 0
    void guard(req({ host: H, 'sec-fetch-site': 'cross-site', origin: 'https://evil.example' }, '/api/rekordbox-review/write?x=1'), res, () => passedOn++)
    assert.equal(status, 403)
    assert.deepEqual(JSON.parse(body), { ok: false, error: 'FORBIDDEN_ORIGIN', message: FORBIDDEN_MESSAGE_ES })
    assert.deepEqual(logs, ['[pha-api] rechazado POST /api/rekordbox-review/write: Sec-Fetch-Site: cross-site'])
    void guard(req({ host: 'evil.example:5173' }, '/app.html', 'GET'), res, () => passedOn++)
    void guard(req({ host: H, 'sec-fetch-site': 'same-origin' }, '/api/tracks', 'GET'), res, () => passedOn++)
    assert.equal(passedOn, 2)
  })

  await test('mounted first in createPhaApi: a foreign write never reaches any API', async () => {
    const api = createPhaApi({ pythonWorkers: 'off' })
    let status = 0
    let reached = false
    const res = { set statusCode(s: number) { status = s }, setHeader() {}, end() {} } as unknown as ServerResponse
    for (const url of ['/api/rekordbox-review/write', '/api/rekordbox-review/decision', '/api/rekordbox-review/delete', '/api/bandcamp-proxy/subsonic/download',
      '/api/library-backfill/start', '/api/tracks/rekordbox-sync', '/api/pha-analysis/queue/add', '/api/bandcamp-proxy/import']) {
      status = 0
      await api.handle(req({ host: H, 'sec-fetch-site': 'cross-site', origin: 'https://evil.example' }, url), res, () => { reached = true })
      assert.equal(status, 403, url)
    }
    assert.equal(reached, false)
    await api.close()
  })

  console.log(`\n${passed} passed`)
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
