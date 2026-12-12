import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { HarmPlanPoller } from '../harmPlanPoller'

function sandbox(tracks: Record<string, unknown>) {
  const dir = mkdtempSync(join(tmpdir(), 'pha-plan-poller-'))
  writeFileSync(join(dir, 'track_registry.json'), JSON.stringify({ schemaVersion: 1, tracks }))
  return dir
}
const track = (contentId: string | null, trackId: string | null, status = 'analyzed') => ({
  rekordbox: { content_id: contentId }, analysis: { track_id: trackId }, discover_classification: { rekordbox_status: status },
})
const voice = (dir: string, trackId: string) => {
  mkdirSync(join(dir, 'new_library_analysis', trackId), { recursive: true })
  writeFileSync(join(dir, 'new_library_analysis', trackId, 'vocal_native.json'), '{"ok":true,"native":[]}')
}

void test('candidates: analyzed by PHA and by Rekordbox, in Rekordbox, and without any plan record', () => {
  const dir = sandbox({
    a: track('1', 'aa'), b: track('2', 'bb'), c: track('3', 'cc', 'sent_pending_analysis'), d: track(null, 'dd'), e: track('5', 'ee'),
  })
  try {
    for (const t of ['aa', 'bb', 'cc', 'dd']) voice(dir, t) // 'ee' has no voice analysis
    mkdirSync(join(dir, 'harm_plans'))
    writeFileSync(join(dir, 'harm_plans', '2.json'), '{}') // already has a record (a failed one counts too)
    assert.deepEqual(new HarmPlanPoller({ dataDir: dir }).candidates(), ['1'])
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

void test('tick: a run that fails as a whole is tried again; nothing to do spawns nothing', async () => {
  const dir = sandbox({ a: track('1', 'aa') })
  try {
    voice(dir, 'aa')
    const broken = new HarmPlanPoller({ dataDir: dir, pythonPath: join(dir, 'no-such-python.exe') })
    assert.equal(await broken.tick(), null)
    assert.deepEqual(broken.candidates(), ['1'])
    const empty = sandbox({})
    assert.equal(await new HarmPlanPoller({ dataDir: empty, pythonPath: join(dir, 'no-such-python.exe') }).tick(), null)
    rmSync(empty, { recursive: true, force: true })
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

void test('tick: a computed plan is reported, a track is not tried twice, a waiting one is', async () => {
  const dir = sandbox({ a: track('1', 'aa') })
  try {
    voice(dir, 'aa')
    // Node stands in for Python: it prints what harm_plan_new_v1.py would.
    const fake = (body: string) => {
      const script = join(dir, 'fake.cjs')
      writeFileSync(script, `console.log(JSON.stringify(${body}))`)
      return script
    }
    let planned = 0
    const done = new HarmPlanPoller({ dataDir: dir, pythonPath: process.execPath, script: fake('{ok:true,computed:["1"],failed:[],waiting:[]}'), onPlanned: (n) => (planned += n) })
    assert.deepEqual((await done.tick())?.computed, ['1'])
    assert.equal(planned, 1)
    assert.deepEqual(done.candidates(), [])
    const waiting = new HarmPlanPoller({ dataDir: dir, pythonPath: process.execPath, script: fake('{ok:true,computed:[],failed:[],waiting:[{contentId:"1",reason:"NO_GRID"}]}') })
    await waiting.tick()
    assert.deepEqual(waiting.candidates(), ['1'])
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})
