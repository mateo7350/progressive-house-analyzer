// The Bandcamp/Subsonic credentials must never reach the browser: no answer of any Subsonic route (and no result of
// subsonicClient) may contain the user name, the password, or the per-request token/salt derived from them - in
// success, in every error shape, and even when a network error quotes the full request URL. INVENTED credentials
// and a fake fetch only: no network, no real credentials, nothing written.
//
// (The download route itself is exercised through subsonicClient.downloadSong: the route first reads the real local
// config and may create the library folder, which a test must not do.)
//
//   npx tsc devserver/__tests__/subsonicCredentials.test.ts --outDir <tmpdir> --rootDir . --module commonjs \
//     --target es2020 --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/devserver/__tests__/subsonicCredentials.test.js
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import type { IncomingMessage, ServerResponse } from 'node:http'
import * as subsonic from '../subsonicClient'
import { createBandcampProxyApi } from '../bandcampProxyPlugin'

const CREDS = { username: 'FAKEUSER_zq81', password: 'FAKEPASS_x72k' }
const seenUrls: string[] = []
let scenario = 'ok'

globalThis.fetch = (async (input: unknown) => {
  const url = String(input)
  seenUrls.push(url)
  if (scenario === 'network') throw new TypeError(`fetch failed: connect ECONNREFUSED while requesting ${url}`)
  if (scenario === 'http500') return new Response('', { status: 500 })
  if (scenario === 'badjson') return new Response('not json', { status: 200 })
  if (scenario === 'subsonic-error') {
    return new Response(JSON.stringify({ 'subsonic-response': { status: 'failed', error: { code: 40, message: `Wrong username or password for ${CREDS.username} (${url})` } } }), { status: 200 })
  }
  return new Response(JSON.stringify({ 'subsonic-response': { status: 'ok', albumList2: { album: [{ id: '1', name: 'A', artist: 'B' }] },
    searchResult3: { song: [{ id: '9', title: 'T', artist: 'B' }] }, album: { id: '1', song: [{ id: '9', title: 'T' }] } } }), { status: 200 })
}) as typeof fetch

function secretsSeen(): string[] {
  const out = new Set([CREDS.username, CREDS.password])
  for (const u of seenUrls) {
    const q = new URL(u).searchParams
    const t = q.get('t'), s = q.get('s')
    if (t) out.add(t)
    if (s) out.add(s)
    if (s) out.add(createHash('md5').update(CREDS.password + s).digest('hex'))
  }
  return [...out].filter((x) => x.length >= 4)
}

function call(handler: ReturnType<typeof createBandcampProxyApi>, url: string): Promise<string> {
  return new Promise((resolve) => {
    const headers: Record<string, string> = {}
    const res = { statusCode: 200, setHeader: (k: string, v: string) => { headers[k] = String(v) }, end: (b = '') => resolve(JSON.stringify(headers) + '\n' + b) }
    void handler({ url, method: 'GET', headers: { host: 'localhost:5173' } } as unknown as IncomingMessage, res as unknown as ServerResponse, () => resolve('(fell through)'))
  })
}

async function main() {
  const api = createBandcampProxyApi(CREDS)
  const routes = ['/api/bandcamp-proxy/subsonic/status', '/api/bandcamp-proxy/subsonic/ping', '/api/bandcamp-proxy/subsonic/collection',
    '/api/bandcamp-proxy/subsonic/match?artist=B&title=T', '/api/bandcamp-proxy/subsonic/album-songs?albumId=1']
  let answers = 0
  for (scenario of ['ok', 'network', 'http500', 'badjson', 'subsonic-error']) {
    const outputs: string[] = []
    for (const r of routes) outputs.push(await call(api, r))
    for (const fn of [() => subsonic.ping(CREDS), () => subsonic.getAlbumList2(CREDS), () => subsonic.search3(CREDS, 'x'), () => subsonic.getAlbum(CREDS, '1')]) {
      outputs.push(JSON.stringify(await fn()))
    }
    if (scenario !== 'ok') outputs.push(JSON.stringify(await subsonic.downloadSong(CREDS, '9'))) // a success hands the stream to the route only
    answers += outputs.length
    for (const secret of secretsSeen()) {
      for (const o of outputs) assert.ok(!o.includes(secret), `scenario ${scenario}: a credential-derived value reached an answer: ${o.slice(0, 200)}`)
    }
    if (scenario === 'network') assert.ok(outputs.some((o) => o.includes('network_error')), 'the error itself still reaches the page (without secrets)')
  }
  assert.ok(seenUrls.length > 30 && seenUrls.every((u) => u.includes('t=') && u.includes('s=')), 'the fake upstream really received authenticated URLs')
  console.log(`ok - ${answers} answers across 5 scenarios (success, network error quoting the URL, HTTP 500, bad JSON, Subsonic error echoing the user): no user name, password, token or salt in any of them`)
  assert.equal(subsonic.redact('x?u=FAKEUSER_zq81&t=abc&s=def&v=1', CREDS), 'x?u=***&t=***&s=***&v=1')
  console.log('ok - redact() blanks u/t/s/p query values and the literal user name/password')
  // download with an unknown song id: Subsonic answers HTTP 200 + an error document, never audio to save
  const reply = (body: string, type: string) => { globalThis.fetch = (async () => new Response(body, { status: 200, headers: { 'content-type': type } })) as typeof fetch }
  reply(JSON.stringify({ 'subsonic-response': { status: 'failed', error: { code: 70, message: `Song not found for ${CREDS.username}` } } }), 'application/json')
  const j = await subsonic.downloadSong(CREDS, 'nope')
  assert.equal(j.ok, false)
  assert.match((j as { error: string }).error, /^download_rejected: Song not found for \*\*\*$/)
  reply('<subsonic-response status="failed"><error code="70" message="Requested song not found"/></subsonic-response>', 'text/xml; charset=utf-8')
  const x = await subsonic.downloadSong(CREDS, 'nope')
  assert.deepEqual(x, { ok: false, error: 'download_rejected: Requested song not found' })
  reply('', 'application/json')
  assert.match((await subsonic.downloadSong(CREDS, 'nope') as { error: string }).error, /download_rejected: Bandcamp no devolvió audio/)
  reply('ID3fake-mp3-bytes', 'audio/mpeg')
  assert.equal((await subsonic.downloadSong(CREDS, '9')).ok, true, 'real audio is still handed to the caller')
  console.log('ok - an unknown song id (200 + JSON/XML/empty error) is a clear error, never a file; real audio still downloads')
  console.log('\n3 passed')
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
