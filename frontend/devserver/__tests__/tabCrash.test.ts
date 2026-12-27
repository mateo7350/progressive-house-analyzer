// The record of a tab that died: only a reload over a left-behind trace counts, and the server keeps one short line.
import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { createServer } from 'node:http'
import type { AddressInfo } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { diedBefore } from '../../src/app/tabCrashLog'
import { createTabCrashApi } from '../tabCrashApi'

const left = JSON.stringify({ since: 'a', lastSeen: 'b', section: 'prepare', track: '123', playing: true, heapMB: 90 })

void test('a death is a trace found after a reload, never on a new or a duplicated tab', () => {
  assert.equal(diedBefore(left, 'reload')?.track, '123')
  assert.equal(diedBefore(left, 'navigate'), null)
  assert.equal(diedBefore(left, 'back_forward'), null)
  assert.equal(diedBefore(null, 'reload'), null)
  assert.equal(diedBefore('{broken', 'reload'), null)
})

void test('the server keeps one line per report and refuses what is not one', async (t) => {
  const dir = mkdtempSync(join(tmpdir(), 'pha_tab_crash_'))
  const file = join(dir, 'tab_crashes.jsonl')
  const api = createTabCrashApi(file)
  const server = createServer((req, res) => void api(req, res, () => { res.statusCode = 404; res.end() }))
  await new Promise<void>((go) => server.listen(0, '127.0.0.1', go))
  t.after(() => { server.close(); rmSync(dir, { recursive: true, force: true }) })
  const url = `http://127.0.0.1:${(server.address() as AddressInfo).port}/api/tab-crash`
  const send = (body: string) => fetch(url, { method: 'POST', body }).then((r) => r.status)

  assert.equal(await send(left), 200)
  assert.equal(await send('not json'), 400)
  assert.equal(await send(JSON.stringify({ section: 'x'.repeat(5000) })), 400)
  const lines = readFileSync(file, 'utf8').trim().split('\n').map((l) => JSON.parse(l) as Record<string, unknown>)
  assert.equal(lines.length, 1)
  assert.deepEqual([lines[0]!.section, lines[0]!.track, lines[0]!.playing, lines[0]!.heapMB], ['prepare', '123', true, 90])
})
