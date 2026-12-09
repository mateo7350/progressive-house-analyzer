// Tests for phaApi.ts (the six APIs as one request handler). Fake requests/responses only; the routes exercised
// answer without touching data/, master.db or the network. Same manual runner convention (run from frontend/):
//
//   npx tsc devserver/__tests__/phaApi.test.ts --outDir <tmpdir> --rootDir . --module commonjs --target es2020 \
//     --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/devserver/__tests__/phaApi.test.js
// A test that starts createPhaApi() must never touch the REAL data/*.json queue files: point them at a temp folder (found 2026-12-09:
// every `npm run check` rewrote the real analysis_queue.json / send_to_rekordbox_queue.json).
import { mkdtempSync as __mkdtemp } from 'node:fs'
import { tmpdir as __tmpdir } from 'node:os'
import { join as __join } from 'node:path'
process.env.PHA_QUEUE_DIR = __mkdtemp(__join(__tmpdir(), 'pha-queue-test-'))
import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import type { IncomingMessage, ServerResponse } from 'node:http'
import { chainMiddlewares, createPhaApi, phaApiPlugin } from '../phaApi'
import type { Middleware } from '../middleware'

let passed = 0
async function test(name: string, fn: () => Promise<void> | void) {
  await fn()
  passed++
  console.log(`ok - ${name}`)
}

function fakeReq(method: string, url: string): IncomingMessage {
  const req = new EventEmitter() as unknown as IncomingMessage & { [Symbol.asyncIterator]: () => AsyncIterator<Buffer> }
  Object.assign(req, { method, url, headers: { host: 'localhost:5180' }, socket: { localPort: 5180 } }) // a local program's request
  req[Symbol.asyncIterator] = async function* () {}
  return req
}

function fakeRes() {
  const headers: Record<string, string> = {}
  let body = ''
  let ended = false
  const res = {
    statusCode: 200,
    headersSent: false,
    setHeader: (k: string, v: string) => { headers[k.toLowerCase()] = String(v) },
    getHeader: (k: string) => headers[k.toLowerCase()],
    writeHead: (s: number, h?: Record<string, string>) => { res.statusCode = s; Object.entries(h ?? {}).forEach(([k, v]) => res.setHeader(k, v)) },
    end: (chunk?: string) => { body += chunk ?? ''; ended = true; res.headersSent = true },
  }
  return { res: res as unknown as ServerResponse, headers, get body() { return body }, get ended() { return ended } }
}

/** Runs one request through ``handle``; resolves when it is answered or falls through. */
function run(handle: Middleware, method: string, url: string) {
  const r = fakeRes()
  return new Promise<{ answered: boolean; fellThrough: boolean; err?: unknown; status: number; body: string }>((resolve) => {
    const poll = setInterval(() => {
      if (r.ended) { clearInterval(poll); resolve({ answered: true, fellThrough: false, status: (r.res as unknown as { statusCode: number }).statusCode, body: r.body }) }
    }, 5)
    void handle(fakeReq(method, url), r.res, (err?: unknown) => {
      clearInterval(poll)
      resolve({ answered: false, fellThrough: true, err, status: 0, body: '' })
    })
  })
}

async function main() {
  await test('chain: handlers run in order; the first that answers stops the chain', async () => {
    const seen: string[] = []
    const h = (name: string, answer: boolean): Middleware => (_req, res, next) => {
      seen.push(name)
      if (answer) res.end('by ' + name)
      else next()
    }
    const r = await run(chainMiddlewares([h('a', false), h('b', true), h('c', true)]), 'GET', '/x')
    assert.deepEqual(seen, ['a', 'b'])
    assert.equal(r.body, 'by b')
  })

  await test('chain: nobody answers -> falls through to the outer next() exactly once', async () => {
    let calls = 0
    const chain = chainMiddlewares([(_q, _s, n) => n(), (_q, _s, n) => n()])
    await new Promise<void>((resolve) => chain(fakeReq('GET', '/'), fakeRes().res, (err) => { calls++; assert.equal(err, undefined); resolve() }))
    assert.equal(calls, 1)
  })

  await test('chain: next(err) and a synchronous throw skip the rest and reach the outer next(err); falsy err does not', async () => {
    const later: string[] = []
    const tail: Middleware = (_q, res) => { later.push('tail'); res.end() }
    const boom = new Error('boom')
    const r1 = await run(chainMiddlewares([(_q, _s, n) => n(boom), tail]), 'GET', '/')
    assert.equal(r1.err, boom)
    const r2 = await run(chainMiddlewares([() => { throw boom }, tail]), 'GET', '/')
    assert.equal(r2.err, boom)
    assert.deepEqual(later, [])
    const r3 = await run(chainMiddlewares([(_q, _s, n) => n(null), tail]), 'GET', '/')
    assert.equal(r3.answered, true, 'next(null) continues, like connect')
  })

  await test('createPhaApi mounts every API (answers without data, master.db or network) and passes the rest on', async () => {
    const api = createPhaApi({ subsonicCreds: { username: 'u-test', password: 'p-test' }, pythonWorkers: 'off' })
    const status = await run(api.handle, 'GET', '/api/bandcamp-proxy/subsonic/status')
    assert.deepEqual([status.status, JSON.parse(status.body)], [200, { configured: true }])
    assert.ok(!status.body.includes('u-test') && !status.body.includes('p-test'))
    const analysis = await run(api.handle, 'GET', '/api/pha-analysis/status?runId=nope')
    assert.deepEqual([analysis.status, JSON.parse(analysis.body)], [404, { error: 'unknown_runId' }])
    const tracks = await run(api.handle, 'GET', '/api/tracks/by-path')
    assert.deepEqual([tracks.status, JSON.parse(tracks.body)], [400, { error: 'missing_path' }])
    const review = await run(api.handle, 'GET', '/api/rekordbox-review/not-a-route')
    assert.equal(review.status, 405)
    for (const url of ['/api/nope', '/app.html', '/rekordbox-data/x.json']) {
      assert.equal((await run(api.handle, 'GET', url)).fellThrough, true, url)
    }
    await api.close()
    await api.close()
  })

  await test('without credentials Subsonic reports "not configured" (the default, like before)', async () => {
    const api = createPhaApi({ pythonWorkers: 'off' })
    const r = await run(api.handle, 'GET', '/api/bandcamp-proxy/subsonic/status')
    assert.deepEqual(JSON.parse(r.body), { configured: false })
    await api.close()
  })

  await test('phaApiPlugin: mounts one handler per server and closes with it (httpServer close + closeBundle)', async () => {
    const plugin = phaApiPlugin({ pythonWorkers: 'off' })
    const used: unknown[] = []
    const httpServer = new EventEmitter()
    ;(plugin.configureServer as unknown as (s: unknown) => void)({ httpServer, middlewares: { use: (h: unknown) => used.push(h) } })
    assert.equal(used.length, 1)
    httpServer.emit('close')
    await (plugin.closeBundle as unknown as () => Promise<void>)()
  })

  console.log(`\n${passed} passed`)
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
