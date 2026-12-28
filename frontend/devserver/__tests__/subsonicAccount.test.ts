// The Bandcamp account typed in Ajustes: it reads back exactly as typed on the next start, the other lines of
// .env.local are kept, and no answer carries it. INVENTED values and a temp folder only: no network.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { Readable } from 'node:stream'
import type { IncomingMessage, ServerResponse } from 'node:http'
import { saveSubsonicAccount } from '../subsonicAccount'
import { createBandcampProxyApi } from '../bandcampProxyPlugin'
import { loadEnvLikeVite } from '../../server/envFile'

const read = (dir: string) => {
  const env = loadEnvLikeVite('production', dir, {})
  return { user: env.BANDCAMP_SUBSONIC_USERNAME, pass: env.BANDCAMP_SUBSONIC_PASSWORD, other: env.PHA_PYTHON_WORKERS }
}

function post(handle: ReturnType<typeof createBandcampProxyApi>, url: string, body?: unknown): Promise<{ status: number; text: string }> {
  const payload = body === undefined ? [] : [Buffer.from(JSON.stringify(body))]
  const req = Object.assign(Readable.from(payload), { method: body === undefined ? 'GET' : 'POST', url, headers: {} }) as unknown as IncomingMessage
  return new Promise((done, fail) => {
    const res = { statusCode: 200, setHeader: () => {}, end: (text: string) => done({ status: res.statusCode, text }) }
    void handle(req, res as unknown as ServerResponse, () => fail(new Error(`no route for ${url}`)))
  })
}

void test('the account is read back as typed, odd characters included, and the other settings stay', () => {
  const dir = mkdtempSync(join(tmpdir(), 'pha-account-'))
  try {
    writeFileSync(join(dir, '.env.local'), '# mine\r\nPHA_PYTHON_WORKERS=on\r\nBANDCAMP_SUBSONIC_USERNAME=old\r\nBANDCAMP_SUBSONIC_PASSWORD=old\r\n')
    for (const pass of ['simple123', 'with space # and $HOME ${X} =', "it's \"quoted\"", 'back\\slash$']) {
      assert.equal(saveSubsonicAccount(dir, 'fake-user', pass), 'ok', pass)
      assert.deepEqual(read(dir), { user: 'fake-user', pass, other: 'on' })
    }
    const text = readFileSync(join(dir, '.env.local'), 'utf-8')
    assert.match(text, /^# mine\r\nPHA_PYTHON_WORKERS=on\r\n/)
    assert.equal(text.match(/BANDCAMP_SUBSONIC_/g)?.length, 2, 'the old lines are replaced, not added to')
    assert.equal(existsSync(join(dir, '.env.local.tmp')), false)
    // what cannot be written back as it is changes nothing
    for (const bad of ['', 'two\nlines', `'"\``, 'x'.repeat(201)]) assert.equal(saveSubsonicAccount(dir, 'fake-user', bad), 'invalid_value', JSON.stringify(bad))
    assert.equal(readFileSync(join(dir, '.env.local'), 'utf-8'), text)
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

void test('the route saves it, uses it at once and never answers with it', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'pha-account-'))
  try {
    const creds = { username: '', password: '' }
    const api = createBandcampProxyApi(creds, {}, dir)
    const status = '/api/bandcamp-proxy/subsonic/status'
    assert.equal((await post(api, status)).text, '{"configured":false}')
    assert.equal((await post(api, '/api/bandcamp-proxy/subsonic/account', { username: 'fake-user', password: '' })).status, 400)
    assert.equal(existsSync(join(dir, '.env.local')), false)
    const saved = await post(api, '/api/bandcamp-proxy/subsonic/account', { username: ' fake-user ', password: 'FAKEPASS_q93z' })
    assert.equal(saved.status, 200)
    assert.equal(saved.text, '{"configured":true}')
    assert.deepEqual(creds, { username: 'fake-user', password: 'FAKEPASS_q93z' })
    assert.equal((await post(api, status)).text, '{"configured":true}')
    assert.deepEqual(read(dir), { user: 'fake-user', pass: 'FAKEPASS_q93z', other: undefined })
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})
