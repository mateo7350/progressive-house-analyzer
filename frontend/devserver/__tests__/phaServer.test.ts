// Tests for PHA's own server (server/phaServer.ts + server/staticFiles.ts) on temp folders: static files, cache,
// Range/416, simulated attacks (.., encoded .., backslashes, hidden files, listings, other sites, preflights), no CORS
// ever, 127.0.0.1 only, the identity endpoint, port already taken (by another program / by PHA / on ::1), and the
// 5-second forced close. Uses the real PHA API with the Python worker off; the /api routes exercised touch no data.
//
//   npx tsc devserver/__tests__/phaServer.test.ts --outDir <tmpdir> --rootDir . --module commonjs --target es2022 \
//     --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/devserver/__tests__/phaServer.test.js
// A test that starts createPhaApi() must never touch the REAL data/*.json queue files: point them at a temp folder (found 2026-12-09:
// every `npm run check` rewrote the real analysis_queue.json / send_to_rekordbox_queue.json).
import { mkdtempSync as __mkdtemp } from 'node:fs'
import { tmpdir as __tmpdir } from 'node:os'
import { join as __join } from 'node:path'
process.env.PHA_QUEUE_DIR = __mkdtemp(__join(__tmpdir(), 'pha-queue-test-'))
import assert from 'node:assert/strict'
import { randomBytes } from 'node:crypto'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { request, type IncomingHttpHeaders } from 'node:http'
import { createServer as createNetServer, connect } from 'node:net'
import { networkInterfaces, tmpdir } from 'node:os'
import { join } from 'node:path'
import { createPhaApi, type PhaApi } from '../phaApi'
import { PortInUseError, startPhaServer, type RunningPhaServer } from '../../server/phaServer'
import { parseByteRange } from '../../server/staticFiles'

let passed = 0
async function test(name: string, fn: () => Promise<void> | void) {
  await fn()
  passed++
  console.log(`ok - ${name}`)
}

const TMP = mkdtempSync(join(tmpdir(), 'pha-server-test-'))
process.on('exit', () => rmSync(TMP, { recursive: true, force: true })) // also when a test fails
const DIST = join(TMP, 'frontend', 'dist')
const PUBLIC = join(TMP, 'frontend', 'public')
mkdirSync(join(DIST, 'assets'), { recursive: true })
mkdirSync(join(PUBLIC, 'rekordbox-data', 'sub'), { recursive: true })
mkdirSync(join(PUBLIC, 'audio'), { recursive: true })
writeFileSync(join(DIST, 'app.html'), '<!doctype html><title>PHA</title>')
writeFileSync(join(DIST, 'assets', 'app-Abc123.js'), 'console.log(1)')
writeFileSync(join(PUBLIC, 'rekordbox-data', 't1.json'), '{"peaks":[1,2,3]}')
writeFileSync(join(PUBLIC, 'rekordbox-data', '.hidden'), 'hidden')
const AUDIO = randomBytes(200_000)
writeFileSync(join(PUBLIC, 'audio', 'test.wav'), AUDIO)
writeFileSync(join(TMP, 'frontend', '.env.local'), 'BANDCAMP_SUBSONIC_PASSWORD=NEVER_SERVE_ME')
writeFileSync(join(TMP, 'SECRET.txt'), 'NEVER_SERVE_ME')

interface Res { status: number; headers: IncomingHttpHeaders; body: Buffer }
function http(port: number, method: string, path: string, headers: Record<string, string> = {}): Promise<Res> {
  return new Promise((resolve, reject) => {
    const req = request({ host: '127.0.0.1', port, method, path, headers }, (res) => {
      const chunks: Buffer[] = []
      res.on('data', (c) => chunks.push(c))
      res.on('end', () => resolve({ status: res.statusCode ?? 0, headers: res.headers, body: Buffer.concat(chunks) }))
    })
    req.on('error', reject)
    req.end()
  })
}
const accessControl = (h: IncomingHttpHeaders) => Object.keys(h).filter((k) => k.startsWith('access-control-'))

async function start(api?: PhaApi, logs: string[] = []): Promise<RunningPhaServer> {
  return startPhaServer({ port: 0, distDir: DIST, publicDir: PUBLIC, api: api ?? createPhaApi({ pythonWorkers: 'off', mode: 'server' }), log: (m) => logs.push(m) })
}

async function freePort(): Promise<number> {
  const s = createNetServer()
  await new Promise<void>((r) => s.listen(0, '127.0.0.1', () => r()))
  const port = (s.address() as { port: number }).port
  await new Promise<void>((r) => s.close(() => r()))
  return port
}

async function main() {
  const logs: string[] = []
  const srv = await start(undefined, logs)
  const P = srv.port
  const seen: Res[] = []
  const get = async (path: string, headers: Record<string, string> = {}, method = 'GET') => { const r = await http(P, method, path, headers); seen.push(r); return r }

  await test('listens on 127.0.0.1 only (not on the network)', async () => {
    assert.equal((srv.server.address() as { address: string }).address, '127.0.0.1')
    const lan = Object.values(networkInterfaces()).flat().find((i) => i && i.family === 'IPv4' && !i.internal)
    if (!lan) return console.log('    (no network address on this PC: network check skipped)')
    const reached = await new Promise<boolean>((resolve) => {
      const s = connect({ host: lan.address, port: P })
      s.once('connect', () => { s.destroy(); resolve(true) })
      s.once('error', () => resolve(false))
    })
    assert.equal(reached, false, `reachable at ${lan.address}:${P}`)
  })

  await test('the app: app.html revalidated (ETag -> 304), hashed assets cached a year, "/" -> /app.html', async () => {
    const page = await get('/app.html')
    assert.equal(page.status, 200)
    assert.match(String(page.headers['content-type']), /^text\/html/)
    assert.equal(page.headers['cache-control'], 'no-cache')
    assert.equal((await get('/app.html', { 'if-none-match': String(page.headers.etag) })).status, 304)
    const js = await get('/assets/app-Abc123.js')
    assert.equal(js.status, 200)
    assert.match(String(js.headers['content-type']), /^text\/javascript/)
    assert.equal(js.headers['cache-control'], 'public, max-age=31536000, immutable')
    const root = await get('/')
    assert.deepEqual([root.status, root.headers.location], [302, '/app.html'])
  })

  await test('public/ served in place, revalidated, with the right types', async () => {
    const data = await get('/rekordbox-data/t1.json')
    assert.equal(data.status, 200)
    assert.equal(data.body.toString(), '{"peaks":[1,2,3]}')
    assert.match(String(data.headers['content-type']), /^application\/json/)
    assert.equal(data.headers['cache-control'], 'no-cache')
    const wav = await get('/audio/test.wav')
    assert.equal(wav.headers['content-type'], 'audio/wav')
    assert.equal(wav.body.length, AUDIO.length)
    assert.ok(wav.body.equals(AUDIO))
    assert.equal(wav.headers['accept-ranges'], 'bytes')
  })

  await test('Range: a-b, a-, -n give 206 with the exact bytes; impossible -> 416; malformed or several -> whole file; HEAD', async () => {
    const size = AUDIO.length
    const cases: [string, number, number][] = [['bytes=0-9', 0, 9], ['bytes=1000-', 1000, size - 1], ['bytes=-500', size - 500, size - 1], ['bytes=199990-999999', 199990, size - 1]]
    for (const [range, s, e] of cases) {
      const r = await get('/audio/test.wav', { range })
      assert.equal(r.status, 206, range)
      assert.equal(r.headers['content-range'], `bytes ${s}-${e}/${size}`, range)
      assert.equal(Number(r.headers['content-length']), e - s + 1, range)
      assert.ok(r.body.equals(AUDIO.subarray(s, e + 1)), range)
    }
    for (const range of ['bytes=200000-', 'bytes=999999-1000000', 'bytes=-0', 'bytes=10-5']) {
      const r = await get('/audio/test.wav', { range })
      assert.equal(r.status, 416, range)
      assert.equal(r.headers['content-range'], `bytes */${size}`, range)
    }
    for (const range of ['bytes=abc', 'items=0-1', 'bytes=0-1,5-6', 'bytes=-']) {
      const r = await get('/audio/test.wav', { range })
      assert.equal(r.status, 200, range)
      assert.equal(r.body.length, size, range)
    }
    const head = await get('/audio/test.wav', {}, 'HEAD')
    assert.deepEqual([head.status, Number(head.headers['content-length']), head.body.length], [200, size, 0])
    assert.deepEqual([parseByteRange('bytes=0-0', 0)], ['unsatisfiable'])
  })

  await test('attacks on paths: never outside the folders, never hidden files, never a listing', async () => {
    const attacks = ['/../SECRET.txt', '/../../SECRET.txt', '/%2e%2e/SECRET.txt', '/%2E%2E/%2E%2E/SECRET.txt', '/rekordbox-data/..%2f..%2f..%2fSECRET.txt',
      '/rekordbox-data/%2e%2e%5c%2e%2e%5c..%5cSECRET.txt', '/..%5c..%5cSECRET.txt', '/..\\..\\SECRET.txt', '/.env.local', '/../.env.local', '/%2e%2e/.env.local',
      '/rekordbox-data/.hidden', '/rekordbox-data/%2ehidden', '/rekordbox-data/', '/rekordbox-data', '/rekordbox-data/sub/', '/assets/', '/C:/Windows/win.ini',
      '/C%3A/Windows/win.ini', '/rekordbox-data/t1.json%00.txt', '/%', '/rekordbox-data/./t1.json', '//etc/passwd']
    for (const a of attacks) {
      const r = await get(a)
      assert.notEqual(r.status, 200, a)
      assert.ok(!r.body.toString().includes('NEVER_SERVE_ME') && !r.body.toString().includes('hidden'), a)
    }
  })

  await test('other web sites: refused for the app, the data files and the API; DNS rebinding too', async () => {
    const foreign: [string, Record<string, string>, string][] = [
      ['/app.html', { 'sec-fetch-site': 'cross-site' }, 'GET'],
      ['/rekordbox-data/t1.json', { 'sec-fetch-site': 'cross-site', 'sec-fetch-dest': 'image' }, 'GET'],
      ['/audio/test.wav', { 'sec-fetch-site': 'same-site' }, 'GET'],
      ['/api/rekordbox-review/decision', { 'sec-fetch-site': 'cross-site', origin: 'https://evil.example' }, 'POST'],
      ['/api/pha-identity', { origin: 'null' }, 'GET'],
      ['/rekordbox-data/t1.json', { host: `evil.example:${P}` }, 'GET'],
    ]
    for (const [path, headers, method] of foreign) {
      const r = await get(path, headers, method)
      assert.equal(r.status, 403, `${method} ${path} ${JSON.stringify(headers)}`)
      assert.ok(!r.body.toString().includes('peaks'))
    }
    assert.ok(logs.some((l) => l.includes('rechazado GET /rekordbox-data/t1.json')))
  })

  await test('no preflight is ever answered and no response ever carries CORS permissions', async () => {
    const pre = await get('/api/rekordbox-review/decision', { origin: 'https://evil.example', 'access-control-request-method': 'POST', 'sec-fetch-site': 'cross-site' }, 'OPTIONS')
    assert.equal(pre.status, 403)
    const same = await get('/api/rekordbox-review/decision', {}, 'OPTIONS')
    assert.equal(same.status, 405)
    for (const r of seen) assert.deepEqual(accessControl(r.headers), [], 'CORS header in a response')
  })

  await test('the app\'s own requests and local programs pass; identity says PHA; unknown -> 404', async () => {
    assert.equal((await get('/app.html', { 'sec-fetch-site': 'none' })).status, 200)
    assert.equal((await get('/rekordbox-data/t1.json', { 'sec-fetch-site': 'same-origin', 'sec-fetch-dest': 'empty' })).status, 200)
    assert.equal((await get('/audio/test.wav', { 'sec-fetch-site': 'same-origin', 'sec-fetch-dest': 'audio', range: 'bytes=0-' })).status, 206)
    const id = await get('/api/pha-identity', { host: `localhost:${P}` })
    assert.equal(id.status, 200)
    assert.deepEqual(JSON.parse(id.body.toString()), { app: 'pha', mode: 'server', pid: process.pid })
    assert.equal((await get('/nada.html')).status, 404)
    assert.equal((await get('/api/nada')).status, 404)
  })

  await test('a handler that tries to grant CORS is overruled', async () => {
    const api: PhaApi = { handle: (_q, res) => { res.setHeader('Access-Control-Allow-Origin', '*'); res.setHeader('X-Test', '1'); res.end('x') }, close: async () => {} }
    const s = await start(api)
    const r = await http(s.port, 'GET', '/api/anything')
    assert.equal(r.headers['x-test'], '1')
    assert.deepEqual(accessControl(r.headers), [])
    await s.close()
  })

  await test('port already taken by another program: clear error naming it; by PHA: "already open"; on ::1 only: also taken', async () => {
    const port = await freePort()
    const other = createNetServer()
    const otherConns = new Set<import('node:net').Socket>()
    other.on('connection', (c) => { otherConns.add(c); c.on('error', () => {}) })
    await new Promise<void>((r) => other.listen(port, '127.0.0.1', () => r()))
    await assert.rejects(startPhaServer({ port, distDir: DIST, publicDir: PUBLIC, api: createPhaApi({ pythonWorkers: 'off' }) }), (err: unknown) => {
      assert.ok(err instanceof PortInUseError)
      assert.equal(err.pha, false)
      if (process.platform === 'win32') {
        assert.equal(err.owner?.pid, process.pid)
        assert.match(err.message, new RegExp(`proceso ${process.pid}`))
        assert.match(err.message, /node/i)
      }
      assert.match(err.message, /No toqué nada/)
      return true
    })
    for (const c of otherConns) c.destroy() // a plain TCP program never answers: cut what the probe opened
    await new Promise<void>((r) => other.close(() => r()))
    const phaPort = await freePort()
    const first = await startPhaServer({ port: phaPort, distDir: DIST, publicDir: PUBLIC, api: createPhaApi({ pythonWorkers: 'off', mode: 'server' }) })
    await assert.rejects(startPhaServer({ port: phaPort, distDir: DIST, publicDir: PUBLIC, api: createPhaApi({ pythonWorkers: 'off' }) }),
      (err: unknown) => err instanceof PortInUseError && err.pha === true)
    await first.close()
    const v6Port = await freePort()
    const v6 = createNetServer()
    const v6Conns = new Set<import('node:net').Socket>()
    v6.on('connection', (c) => { v6Conns.add(c); c.on('error', () => {}) })
    const v6ok = await new Promise<boolean>((r) => { v6.once('error', () => r(false)); v6.listen(v6Port, '::1', () => r(true)) })
    if (v6ok) {
      await assert.rejects(startPhaServer({ port: v6Port, distDir: DIST, publicDir: PUBLIC, api: createPhaApi({ pythonWorkers: 'off' }) }), (err: unknown) => err instanceof PortInUseError)
      for (const c of v6Conns) c.destroy()
      await new Promise<void>((r) => v6.close(() => r()))
    }
  })

  await test('close: stops listening, closes the API, and cuts a stuck connection after 5 s', async () => {
    let apiClosed = 0
    const stuck: PhaApi = { handle: (req, _res, next) => { if (req.url === '/api/stuck') return; next() }, close: async () => { apiClosed++ } }
    const s = await start(stuck)
    const pending = http(s.port, 'GET', '/api/stuck').catch((e: unknown) => e)
    await new Promise((r) => setTimeout(r, 200))
    const t0 = Date.now()
    await s.close()
    const ms = Date.now() - t0
    assert.ok(ms >= 4500 && ms < 7000, `closed in ${ms} ms`)
    assert.equal(apiClosed, 1)
    assert.ok((await pending) instanceof Error, 'the stuck request was cut')
    const free = await new Promise<boolean>((resolve) => { const c = connect({ host: '127.0.0.1', port: s.port }); c.once('connect', () => { c.destroy(); resolve(false) }); c.once('error', () => resolve(true)) })
    assert.equal(free, true)
    const idle = await start()
    const t1 = Date.now()
    await idle.close()
    assert.ok(Date.now() - t1 < 2000, 'an idle server closes at once')
  })

  await srv.close()
  rmSync(TMP, { recursive: true, force: true })
  console.log(`\n${passed} passed`)
  // Two keep-alive client sockets from the stuck-connection test stay open after every server is closed; they are
  // the test's own HTTP clients, not a server leak, so end the process explicitly instead of waiting for them.
  process.exit(0)
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
