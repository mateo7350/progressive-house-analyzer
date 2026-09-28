// Tests for the wiring of the long-lived Python worker into the review plugin (createReviewPythonRunner in
// pythonWorker.ts, used by rekordboxReviewPlugin.ts). Spies only - no Python is ever spawned (the real start/stop of
// processes is covered by pythonWorker.test.ts and by the Vite end-to-end check). Same manual runner convention
// (run from frontend/):
//
//   npx tsc devserver/__tests__/reviewPythonRunner.test.ts --outDir <tmpdir> --rootDir . --module commonjs \
//     --target es2020 --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/devserver/__tests__/reviewPythonRunner.test.js
import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { REVIEW_BASE, createReviewHandler } from '../reviewGuards'
import { WORKER_ALLOWED_COMMANDS, createReviewPythonRunner, type RunPython, type WorkerManagerLike } from '../pythonWorker'
import { activeReviewRunner, createReviewRunner, rekordboxReviewPlugin } from '../rekordboxReviewPlugin'

let passed = 0
async function test(name: string, fn: () => Promise<void> | void) {
  await fn()
  passed++
  console.log(`ok - ${name}`)
}

function spies() {
  const spawnCalls: string[] = []
  const managerCalls: string[] = []
  let created = 0
  let started = 0
  let shutdowns = 0
  const spawnRun: RunPython = async (command) => {
    spawnCalls.push(command)
    return { ok: true, via: 'spawn', key: 'k1', tracks: [] }
  }
  const createManager = (fallback: RunPython): WorkerManagerLike => {
    created++
    assert.equal(fallback, spawnRun, "the manager's plan B is exactly today's spawn runner")
    return {
      run: async (command) => {
        managerCalls.push(command)
        return { ok: true, via: 'worker', key: 'k1', tracks: [] }
      },
      start: () => { started++ },
      shutdown: async () => { shutdowns++ },
    }
  }
  return { spawnRun, createManager, spawnCalls, managerCalls, counts: () => ({ created, started, shutdowns }) }
}

// Every POST route of reviewGuards' handler that writes something, with a body that passes its validation.
const WRITE_ROUTES: [string, Record<string, unknown>, string][] = [
  ['decision', { action: 'save', key: 'k1', decision: { status: 'approved', phase_offset_beats: 0 } }, 'decision'],
  ['decision', { action: 'approve_clean' }, 'decision'],
  ['vocal-answer', { contentId: '123', quadrature: 1, respuesta: 'si' }, 'vocal-answer'],
  ['vocal-undo', { contentId: '123', quadrature: 1 }, 'vocal-undo'],
  ['vocal-batch-answer', { contentId: '123', quadratures: [1, 2], respuesta: 'si' }, 'vocal-batch-answer'],
  ['vocal-batch-undo', { contentId: '123', quadratures: [1, 2] }, 'vocal-batch-undo'],
  ['vocal-policy', { rule: 'v2' }, 'vocal-policy'],
  ['library-create', { name: 'Nueva' }, 'library-create'],
  ['library-rename', { id: 'lib1', name: 'Otra' }, 'library-rename'],
  ['library-delete', { id: 'lib1' }, 'library-delete'],
  ['library-assign', { keys: ['k1'], libraryId: 'lib1' }, 'library-assign'],
  ['forget-track', { key: 'k1' }, 'forget-track'],
  ['forget-batch', { keys: ['k1'] }, 'forget-batch'],
  ['vocal-mark-beat', { key: 'k1', ms: 1000 }, 'vocal-mark-beat'],
  ['delete', { key: 'k1', confirm: true }, 'delete'],
  ['delete-batch', { keys: ['k1'], confirm: true }, 'delete-batch'],
]

async function main() {
  await test('switch off (variable missing, empty, "off", "1"...): no manager is ever created, runPython IS the spawn runner', async () => {
    for (const env of [{}, { PHA_PYTHON_WORKERS: '' }, { PHA_PYTHON_WORKERS: 'off' }, { PHA_PYTHON_WORKERS: '1' }, { PHA_PYTHON_WORKERS: 'true' }]) {
      const s = spies()
      const runner = createReviewPythonRunner({ spawnRun: s.spawnRun, createManager: s.createManager, env })
      assert.equal(runner.manager, null)
      assert.equal(runner.runPython, s.spawnRun, 'the very same function as today')
      for (const c of [...WORKER_ALLOWED_COMMANDS, 'write', 'decision']) await runner.runPython(c, {})
      assert.deepEqual(s.counts(), { created: 0, started: 0, shutdowns: 0 })
      assert.equal(s.managerCalls.length, 0)
      await runner.close()
    }
  })

  await test('the real plugin with the variable missing: no long-lived process, today\'s runner', () => {
    const saved = process.env.PHA_PYTHON_WORKERS
    delete process.env.PHA_PYTHON_WORKERS
    try {
      assert.equal(createReviewRunner().manager, null)
      assert.equal(activeReviewRunner().manager, null, 'module default before any server')
    } finally {
      if (saved !== undefined) process.env.PHA_PYTHON_WORKERS = saved
    }
  })

  await test('switch on: whitelisted reads go to the manager, which is started once', async () => {
    const s = spies()
    const quiet = { info() {}, warn() {} }
    const runner = createReviewPythonRunner({ spawnRun: s.spawnRun, createManager: s.createManager, env: { PHA_PYTHON_WORKERS: 'on' }, log: quiet })
    assert.deepEqual(s.counts(), { created: 1, started: 1, shutdowns: 0 })
    for (const c of WORKER_ALLOWED_COMMANDS) await runner.runPython(c, {})
    assert.deepEqual(s.managerCalls.sort(), [...WORKER_ALLOWED_COMMANDS].sort())
    assert.deepEqual(s.spawnCalls, [])
    await runner.close()
    await runner.close()
    assert.equal(s.counts().shutdowns, 1, 'close is idempotent')
  })

  await test('switch on: every write command goes the usual way and never reaches the manager', async () => {
    const s = spies()
    const runner = createReviewPythonRunner({ spawnRun: s.spawnRun, createManager: s.createManager, env: { PHA_PYTHON_WORKERS: 'on' }, log: { info() {}, warn() {} } })
    const writes = ['write', 'delete', 'delete-batch', 'decision', 'vocal-answer', 'vocal-undo', 'vocal-batch-answer', 'vocal-batch-undo',
      'library-create', 'library-rename', 'library-delete', 'library-assign', 'forget-track', 'forget-batch', 'vocal-mark-beat', 'unknown']
    for (const c of writes) await runner.runPython(c, { key: 'k1' })
    await runner.runPython('vocal-policy', { rule: 'v1' }) // saving the policy is a write
    assert.deepEqual(s.managerCalls, [])
    assert.deepEqual(s.spawnCalls, [...writes, 'vocal-policy'])
    await runner.close()
  })

  await test('switch on, through the real HTTP handler: every write route uses the spawn runner, reads use the manager', async () => {
    const s = spies()
    const runner = createReviewPythonRunner({ spawnRun: s.spawnRun, createManager: s.createManager, env: { PHA_PYTHON_WORKERS: 'on' }, log: { info() {}, warn() {} } })
    const handler = createReviewHandler({ runPython: runner.runPython })
    for (const [route, body, command] of WRITE_ROUTES) {
      const before = s.spawnCalls.length
      const out = await handler.handle('POST', `${REVIEW_BASE}/${route}`, new URLSearchParams(), body)
      assert.equal(out?.status, 200, `${route}: ${JSON.stringify(out?.body)}`)
      assert.deepEqual(s.spawnCalls.slice(before), [command], route)
    }
    // write itself: the guard needs a fresh preview hash first; the preview is a read (manager), the write is not.
    await handler.handle('POST', `${REVIEW_BASE}/preview`, new URLSearchParams(), { key: 'k1' })
    const w = await handler.handle('POST', `${REVIEW_BASE}/write`, new URLSearchParams(), { keys: ['k1'], previewHashes: { k1: undefined }, confirm: true })
    assert.ok(w)
    assert.ok(!s.managerCalls.includes('write'))
    assert.ok(s.managerCalls.every((c) => WORKER_ALLOWED_COMMANDS.has(c)), s.managerCalls.join(','))
    for (const route of ['status', 'review-list', 'library-list', 'unanalyzed-tracks', 'health', 'vocal-list', 'vocal-policy']) {
      await handler.handle('GET', `${REVIEW_BASE}/${route}`, new URLSearchParams(), {})
    }
    assert.ok(['status', 'review-list', 'library-list', 'unanalyzed-tracks', 'health', 'vocal-list', 'vocal-policy', 'preview'].every((c) => s.managerCalls.includes(c)))
    await runner.close()
  })

  await test('the real plugin, variable missing: configuring the server starts no long-lived process', async () => {
    const saved = process.env.PHA_PYTHON_WORKERS
    delete process.env.PHA_PYTHON_WORKERS
    try {
      const plugin = rekordboxReviewPlugin()
      ;(plugin.configureServer as unknown as (s: unknown) => void)({ httpServer: new EventEmitter(), middlewares: { use() {} } })
      assert.equal(activeReviewRunner().manager, null)
    } finally {
      if (saved !== undefined) process.env.PHA_PYTHON_WORKERS = saved
    }
  })

  await test('plugin lifecycle: a runner per server; a Vite restart and the server closing shut each one down', async () => {
    const log: string[] = []
    let n = 0
    const makeRunner = () => {
      const id = ++n
      log.push(`create ${id}`)
      return { runPython: async () => ({ ok: true }), manager: null, close: async () => { log.push(`close ${id}`) } }
    }
    const configure = (plugin: ReturnType<typeof rekordboxReviewPlugin>, httpServer: EventEmitter) =>
      (plugin.configureServer as unknown as (s: unknown) => void)({ httpServer, middlewares: { use() {} } })
    // Vite restart = a NEW plugin instance for the new server is configured, then the old server is closed.
    const first = rekordboxReviewPlugin({ createRunner: makeRunner })
    const http1 = new EventEmitter()
    configure(first, http1)
    const second = rekordboxReviewPlugin({ createRunner: makeRunner })
    const http2 = new EventEmitter()
    configure(second, http2)
    assert.ok(log.includes('close 1'), 'the previous runner is closed as soon as the new server is configured')
    http1.emit('close')
    await (first.closeBundle as unknown as () => Promise<void>)()
    assert.ok(!log.includes('close 2'), 'closing the OLD server never touches the new runner')
    http2.emit('close')
    await (second.closeBundle as unknown as () => Promise<void>)()
    assert.ok(log.includes('close 2'))
  })

  await test('the switch value from vite.config (frontend/.env.local via loadEnv) reaches the runner unchanged', async () => {
    const seen: NodeJS.ProcessEnv[] = []
    const spyRunner = (env: NodeJS.ProcessEnv) => {
      seen.push(env)
      return { runPython: async () => ({ ok: true }), manager: null, close: async () => {} }
    }
    const configure = (plugin: ReturnType<typeof rekordboxReviewPlugin>) =>
      (plugin.configureServer as unknown as (s: unknown) => void)({ httpServer: new EventEmitter(), middlewares: { use() {} } })
    configure(rekordboxReviewPlugin({ pythonWorkers: 'on', createRunner: spyRunner }))
    configure(rekordboxReviewPlugin({ pythonWorkers: 'off', createRunner: spyRunner }))
    configure(rekordboxReviewPlugin({ createRunner: spyRunner })) // no value from the config -> process.env
    assert.deepEqual(seen[0], { PHA_PYTHON_WORKERS: 'on' })
    assert.deepEqual(seen[1], { PHA_PYTHON_WORKERS: 'off' })
    assert.equal(seen[2], process.env)
    // and createReviewRunner turns exactly those values on/off (no process is started for off)
    assert.equal(createReviewRunner({ PHA_PYTHON_WORKERS: 'off' }).manager, null)
    assert.equal(createReviewRunner({}).manager, null)
    const src = readFileSync(join(process.cwd(), 'vite.config.ts'), 'utf-8')
    assert.match(src, /phaApiPlugin\(\{ subsonicCreds: subsonicConfig, pythonWorkers: env\.PHA_PYTHON_WORKERS \}\)/, 'vite.config.ts passes the .env.local value')
  })

  console.log(`\n${passed} passed`)
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
