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
    const broken = new HarmPlanPoller({ maxRuns: 1, dataDir: dir, pythonPath: join(dir, 'no-such-python.exe') })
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
    const done = new HarmPlanPoller({ maxRuns: 1, dataDir: dir, pythonPath: process.execPath, script: fake('{ok:true,computed:["1"],failed:[],waiting:[]}'), onPlanned: (n) => (planned += n) })
    assert.deepEqual((await done.tick())?.computed, ['1'])
    assert.equal(planned, 1)
    assert.deepEqual(done.candidates(), [])
    const waiting = new HarmPlanPoller({ maxRuns: 1, dataDir: dir, pythonPath: process.execPath, script: fake('{ok:true,computed:[],failed:[],waiting:[{contentId:"1",reason:"NO_GRID"}]}') })
    await waiting.tick()
    assert.deepEqual(waiting.candidates(), ['1'])
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

void test('tick: a track that cannot get a plan yet does not hold up the others', async () => {
  const dir = sandbox({ a: track('1', 'aa'), b: track('2', 'bb') })
  try {
    voice(dir, 'aa')
    voice(dir, 'bb')
    const script = join(dir, 'fake.cjs')
    writeFileSync(script, `const id = process.argv[3]
      console.log(JSON.stringify(id === '1' ? { ok: true, computed: [], failed: [], waiting: [{ contentId: id, reason: 'NO_GRID' }] }
        : { ok: true, computed: [id], failed: [], waiting: [] }))`)
    const poller = new HarmPlanPoller({ maxRuns: 1, dataDir: dir, pythonPath: process.execPath, script })
    await poller.tick()
    assert.deepEqual(poller.candidates(), ['2', '1'])
    assert.deepEqual((await poller.tick())?.computed, ['2'])
    const crashed = new HarmPlanPoller({ maxRuns: 1, dataDir: dir, pythonPath: join(dir, 'no-such-python.exe') })
    await crashed.tick()
    assert.deepEqual(crashed.candidates(), ['2', '1'])
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

void test('tick: an analysed track PHA never imported is asked for, and gets its plan', async () => {
  const dir = sandbox({}) // added to Rekordbox by hand: no registry entry
  try {
    voice(dir, 'zz')
    writeFileSync(join(dir, 'new_library_analysis', 'zz', 'summary.json'), '{}')
    const script = join(dir, 'fake.cjs')
    writeFileSync(script, `console.log(JSON.stringify(process.argv[2] === '--list' ? { ok: true, pending: ['9'] }
      : { ok: true, computed: [process.argv[3]], failed: [], waiting: [] }))`)
    const poller = new HarmPlanPoller({ maxRuns: 1, dataDir: dir, pythonPath: process.execPath, script })
    assert.deepEqual((await poller.tick())?.computed, ['9'])
    assert.equal(await poller.tick(), null) // tried once
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

void test('an opened track goes first, recalculates its stored plan, and reports why it got none', async () => {
  const dir = sandbox({ a: track('1', 'aa') })
  try {
    voice(dir, 'aa')
    mkdirSync(join(dir, 'harm_plans'))
    writeFileSync(join(dir, 'harm_plans', '9.json'), '{}')
    const script = join(dir, 'fake.cjs')
    writeFileSync(script, `const args = process.argv.slice(2)
      if (args[0] === '--list') console.log(JSON.stringify({ ok: true, pending: [], stale: ['7'] }))
      else if (args[1] === '9' && args[2] === '--refresh') console.log(JSON.stringify({ ok: true, computed: ['9'], failed: [], waiting: [] }))
      else console.log(JSON.stringify({ ok: true, computed: [], failed: [{ contentId: args[1], reason: 'roto' }], waiting: [] }))`)
    const poller = new HarmPlanPoller({ maxRuns: 1, dataDir: dir, pythonPath: process.execPath, script })
    assert.deepEqual(poller.prioritize('9').queued, ['9', '1'])
    assert.deepEqual(poller.candidates(), ['9', '1'])
    assert.deepEqual((await poller.tick())?.computed, ['9'])
    assert.deepEqual(poller.status(), { running: [], queued: ['1'], stages: {}, batch: { done: 1, total: 2, secondsLeft: null }, finished: 1, failed: {} })
    await poller.tick() // the list is asked now: the track without a plan first, then the stale one
    assert.deepEqual(poller.status().failed, { '1': 'roto' })
    assert.deepEqual(poller.candidates(), ['7'])
    poller.prioritize('1')
    assert.deepEqual(poller.status().failed, {}, 'asked again: the old reason is gone')
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

void test('several tracks are calculated at once, an opened one is not started twice, and saved sections run it again', async () => {
  const dir = sandbox({ a: track('1', 'aa'), b: track('2', 'bb'), c: track('3', 'cc') })
  try {
    for (const t of ['aa', 'bb', 'cc']) voice(dir, t)
    const script = join(dir, 'fake.cjs')
    writeFileSync(script, `const id = process.argv[3]
      console.error('PHA_STAGE ' + JSON.stringify({ contentId: id, stage: 'leer', state: 'start' }))
      console.error('PHA_STAGE ' + JSON.stringify({ contentId: id, stage: 'leer', state: 'done', seconds: 1.5 }))
      console.error('PHA_STAGE ' + JSON.stringify({ contentId: id, stage: 'colores', state: 'start' }))
      setTimeout(() => console.log(JSON.stringify({ ok: true, computed: [id], failed: [], waiting: [] })), 1500)`)
    const poller = new HarmPlanPoller({ maxRuns: 2, dataDir: dir, pythonPath: process.execPath, script })
    const first = poller.tick()
    await new Promise((r) => setTimeout(r, 900))
    const now = poller.status()
    assert.deepEqual(now.running, ['1', '2'])
    assert.deepEqual(now.queued, ['3'])
    assert.deepEqual(now.batch, { done: 0, total: 3, secondsLeft: null })
    assert.deepEqual(now.stages['1']?.map((s) => [s.stage, s.running]), [['leer', false], ['colores', true]])
    assert.equal(now.stages['1']?.[0]?.seconds, 1.5)
    assert.deepEqual(poller.prioritize('1').queued, ['3'], 'already running: joined, not queued again')
    poller.prioritize('2', true)
    await first
    await new Promise((r) => setTimeout(r, 500))
    assert.deepEqual(poller.candidates()[0], '2', 'its sections were saved while it ran: once more, first')
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})
