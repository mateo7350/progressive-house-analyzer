// Tests for pythonWorker.ts (the manager of the one long-lived Python process). Uses FAKE Python workers written to
// temp folders - never review_api.py, data/ or master.db:
//   - "real" fakes run the REAL scripts/rekordbox_writers/review_worker.py loop with a fake review_api module whose
//     commands hang, crash, print or sleep on demand (so stdout isolation, the ready line and the parent watchdog
//     are the real ones);
//   - "raw" fakes speak the protocol by hand to misbehave in ways the real loop cannot (garbage, wrong id, stray
//     text on stdout, ignoring stdin EOF).
// They run under .venv-rekordbox-audit's python.exe, i.e. through the Windows venv launcher (launcher + real child).
// Same manual runner convention as the other devserver tests (run from frontend/):
//
//   npx tsc devserver/__tests__/pythonWorker.test.ts --outDir <tmpdir> --rootDir . --module commonjs --target es2020 \
//     --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/devserver/__tests__/pythonWorker.test.js
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import {
  DEFAULT_MAX_REQUESTS, DEFAULT_MEMORY_CAP_MB, PythonWorkerManager, WORKER_ALLOWED_COMMANDS, defaultMeasureMemoryMb,
  pythonWorkersEnabled, type PythonWorkerOptions, type RunPython,
} from '../pythonWorker'

const REPO = join(process.cwd(), '..')
const PYTHON = join(REPO, '.venv-rekordbox-audit', 'Scripts', 'python.exe')
const WRITERS = join(REPO, 'scripts', 'rekordbox_writers')
const TMP = mkdtempSync(join(tmpdir(), 'pyworker-'))

const REAL_FAKE = join(TMP, 'real_fake_worker.py')
writeFileSync(REAL_FAKE, `
import os, sys, time, types
sys.path.insert(0, ${JSON.stringify(WRITERS)})
fake = types.ModuleType("review_api")
class ApiError(Exception):
    pass
def status(payload):
    return {"ok": True, "via": "worker", "pid": os.getpid()}
def slow(payload):
    time.sleep(payload.get("sleep", 0))
    return {"ok": True, "via": "worker", "slept": payload.get("sleep", 0)}
def preview(payload):
    do = payload.get("do")
    if do == "hang":
        time.sleep(3600)
    if do == "crash":
        os._exit(3)
    if do == "print":
        print("a stray print inside a command")
        os.write(1, b"a C-level write to fd 1\\n")
    return {"ok": True, "via": "worker", "did": do}
fake.ApiError = ApiError
fake.COMMANDS = {"status": status, "review-list": slow, "preview": preview}
fake._reset_plans_cache = lambda: None
sys.modules["review_api"] = fake
import review_worker
sys.exit(review_worker.main())
`)

const RAW_FAKE = join(TMP, 'raw_fake_worker.py')
writeFileSync(RAW_FAKE, `
import json, os, sys, time
mode = os.environ.get("FAKE_MODE", "")
out = sys.stdout
out.write(json.dumps({"id": None, "ready": True, "pid": os.getpid()}) + "\\n"); out.flush()
for raw in sys.stdin:
    msg = json.loads(raw)
    if mode == "garbage":
        out.write("this is not json\\n")
    elif mode == "wrong-id":
        out.write(json.dumps({"id": msg["id"] + 1000, "result": {"ok": True}}) + "\\n")
    elif mode == "stray":
        out.write("hello from a print that escaped\\n")
        out.write(json.dumps({"id": msg["id"], "result": {"ok": True, "via": "worker"}}) + "\\n")
    else:
        out.write(json.dumps({"id": msg["id"], "result": {"ok": True, "via": "worker"}}) + "\\n")
    out.flush()
if mode == "ignore-eof":
    while True:
        time.sleep(1)
`)

let passed = 0
let skipped = 0
async function test(name: string, fn: () => Promise<void> | void) {
  await fn()
  passed++
  console.log(`ok - ${name}`)
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

function alive(pid: number | null | undefined): boolean {
  if (!pid) return false
  try {
    process.kill(pid, 0)
    return true
  } catch {
    return false
  }
}

async function waitFor(cond: () => boolean, ms: number, what: string) {
  const end = Date.now() + ms
  while (!cond()) {
    if (Date.now() > end) throw new Error(`timed out waiting for: ${what}`)
    await sleep(25)
  }
}

interface Harness {
  m: PythonWorkerManager
  fallbackCalls: string[]
  warnings: string[]
  infos: string[]
}

function makeManager(opts: Partial<PythonWorkerOptions> & { raw?: string } = {}): Harness {
  const fallbackCalls: string[] = []
  const warnings: string[] = []
  const infos: string[] = []
  const fallback: RunPython = async (command) => {
    fallbackCalls.push(command)
    return { ok: true, via: 'fallback', command }
  }
  const { raw, ...rest } = opts
  const m = new PythonWorkerManager({
    python: PYTHON,
    script: raw !== undefined ? RAW_FAKE : REAL_FAKE,
    cwd: TMP,
    env: { ...process.env, FAKE_MODE: raw ?? '' },
    fallback,
    log: { info: (s) => infos.push(s), warn: (s) => warnings.push(s) },
    ...rest,
  })
  return { m, fallbackCalls, warnings, infos }
}

async function ready(h: Harness) {
  h.m.start()
  await waitFor(() => h.m.stats().ready, 30_000, 'worker ready')
  return { launcher: h.m.stats().launcherPid!, real: h.m.stats().realPid! }
}

async function goneSoon(pids: number[], ms = 8_000) {
  await waitFor(() => pids.every((p) => !alive(p)), ms, `processes ${pids.join(', ')} gone`)
}

async function main() {
  await test('the switch PHA_PYTHON_WORKERS is off unless it is exactly "on"', () => {
    assert.equal(pythonWorkersEnabled({}), false)
    for (const v of ['', 'off', '0', '1', 'true', 'yes', 'onn']) assert.equal(pythonWorkersEnabled({ PHA_PYTHON_WORKERS: v }), false, v)
    assert.equal(pythonWorkersEnabled({ PHA_PYTHON_WORKERS: 'on' }), true)
    assert.equal(pythonWorkersEnabled({ PHA_PYTHON_WORKERS: ' ON ' }), true)
  })

  await test('the Node whitelist is exactly the Python whitelist of review_worker.py', () => {
    const src = readFileSync(join(WRITERS, 'review_worker.py'), 'utf-8')
    const block = src.match(/ALLOWED_COMMANDS = frozenset\(\{([\s\S]*?)\}\)/)
    assert.ok(block)
    const py = [...block[1]!.matchAll(/"([a-z0-9-]+)"/g)].map((x) => x[1]).sort()
    assert.deepEqual([...WORKER_ALLOWED_COMMANDS].sort(), py)
  })

  await test('proposed defaults: memory cap 2 GB, recycle after 5000 requests', () => {
    assert.equal(DEFAULT_MEMORY_CAP_MB, 2048)
    assert.equal(DEFAULT_MAX_REQUESTS, 5000)
  })

  if (!existsSync(PYTHON)) {
    skipped++
    console.log(`skip - ${PYTHON} not found: process tests not run`)
    console.log(`\n${passed} passed, ${skipped} skipped`)
    return
  }

  await test('write / delete / decision / vocal-answer (and more) are refused BEFORE reaching any process', async () => {
    const h = makeManager()
    const writes: [string, Record<string, unknown>][] = [
      ['write', { key: '1' }], ['delete', { key: '1' }], ['delete-batch', { keys: ['1'] }], ['decision', { key: '1' }],
      ['vocal-answer', { contentId: '1' }], ['vocal-answer-batch', {}], ['vocal-policy', { rule: 'x' }],
      ['forget', { key: '1' }], ['library-add', {}], ['anything-else', {}],
    ]
    for (const [command, payload] of writes) {
      await assert.rejects(h.m.run(command, payload), /COMMAND_NOT_ALLOWED/, command)
    }
    assert.equal(h.m.stats().starts, 0, 'no process was even started')
    assert.deepEqual(h.fallbackCalls, [], 'plan B was not used either')
    assert.equal(h.m.stats().refused, writes.length)
    await h.m.shutdown()
  })

  await test('normal use: a ready worker answers; the real interpreter is a separate child of the launcher', async () => {
    const h = makeManager()
    const pids = await ready(h)
    const r = await h.m.run('status', {})
    assert.equal(r.via, 'worker')
    assert.equal(r.pid, pids.real)
    if (process.platform === 'win32') assert.notEqual(pids.real, pids.launcher, 'venv launcher + real child')
    assert.ok(alive(pids.launcher) && alive(pids.real))
    assert.deepEqual(h.fallbackCalls, [])
    await h.m.shutdown()
    assert.ok(!alive(pids.launcher) && !alive(pids.real), 'shutdown killed the whole tree')
  })

  await test('the first request (worker not ready yet) is answered by plan B, never queued', async () => {
    const h = makeManager()
    const r = await h.m.run('status', {})
    assert.equal(r.via, 'fallback')
    assert.equal(h.m.stats().starts, 1, 'but it started the worker')
    await waitFor(() => h.m.stats().ready, 30_000, 'ready')
    assert.equal((await h.m.run('status', {})).via, 'worker')
    await h.m.shutdown()
  })

  await test('busy worker: a request never waits behind a slow review-list (plan B answers at once)', async () => {
    const h = makeManager()
    await ready(h)
    const t0 = Date.now()
    const slow = h.m.run('review-list', { sleep: 3 })
    await sleep(100)
    assert.equal(h.m.stats().busy, true)
    const quick = await h.m.run('status', {})
    const quickMs = Date.now() - t0
    assert.equal(quick.via, 'fallback')
    assert.ok(quickMs < 1000, `answered in ${quickMs} ms`)
    const r = await slow
    assert.equal(r.via, 'worker')
    assert.ok(Date.now() - t0 >= 2900)
    assert.equal((await h.m.run('status', {})).via, 'worker', 'free again')
    await h.m.shutdown()
  })

  await test('slow but within its limit: review-list gets the long timeout, not the short one', async () => {
    const h = makeManager({ timeoutMs: 1000, longTimeoutMs: 8000 })
    await ready(h)
    const r = await h.m.run('review-list', { sleep: 2 })
    assert.equal(r.via, 'worker')
    assert.equal(h.m.stats().failures, 0)
    await h.m.shutdown()
  })

  await test('hung worker: timeout kills the whole tree and retries the request once in plan B', async () => {
    const h = makeManager({ timeoutMs: 1500 })
    const pids = await ready(h)
    const t0 = Date.now()
    const r = await h.m.run('preview', { do: 'hang' })
    const ms = Date.now() - t0
    assert.equal(r.via, 'fallback')
    assert.ok(ms >= 1400 && ms < 5000, `took ${ms} ms`)
    assert.deepEqual(h.fallbackCalls, ['preview'])
    assert.equal(h.m.stats().failures, 1)
    assert.match(h.warnings.join('\n'), /tiempo límite/)
    await goneSoon([pids.launcher, pids.real])
    await h.m.shutdown()
  })

  await test('crashing worker: the request is retried in plan B; the next request starts a new worker', async () => {
    const h = makeManager()
    const first = await ready(h)
    const r = await h.m.run('preview', { do: 'crash' })
    assert.equal(r.via, 'fallback')
    assert.equal(h.m.stats().failures, 1)
    await goneSoon([first.launcher, first.real])
    assert.equal((await h.m.run('status', {})).via, 'fallback', 'no worker at that moment')
    await waitFor(() => h.m.stats().ready, 30_000, 'new worker ready')
    const again = await h.m.run('status', {})
    assert.equal(again.via, 'worker')
    assert.notEqual(again.pid, first.real)
    assert.equal(h.m.stats().starts, 2)
    await h.m.shutdown()
  })

  await test('garbage on stdout: discarded, tree killed, request retried in plan B', async () => {
    const h = makeManager({ raw: 'garbage' })
    const pids = await ready(h)
    const r = await h.m.run('status', {})
    assert.equal(r.via, 'fallback')
    assert.match(h.warnings.join('\n'), /no es JSON/)
    await goneSoon([pids.launcher, pids.real])
    await h.m.shutdown()
  })

  await test('a response whose id matches no pending request: discarded, retried in plan B', async () => {
    const h = makeManager({ raw: 'wrong-id' })
    const pids = await ready(h)
    const r = await h.m.run('status', {})
    assert.equal(r.via, 'fallback')
    assert.match(h.warnings.join('\n'), /no corresponde a un pedido pendiente/)
    await goneSoon([pids.launcher, pids.real])
    await h.m.shutdown()
  })

  await test('loose text that reaches stdout: discarded, retried in plan B', async () => {
    const h = makeManager({ raw: 'stray' })
    const pids = await ready(h)
    const r = await h.m.run('status', {})
    assert.equal(r.via, 'fallback')
    assert.match(h.warnings.join('\n'), /hello from a print/)
    await goneSoon([pids.launcher, pids.real])
    await h.m.shutdown()
  })

  await test('prints inside a command of the REAL worker loop never reach the protocol (served normally)', async () => {
    const h = makeManager()
    await ready(h)
    const r = await h.m.run('preview', { do: 'print' })
    assert.deepEqual(r, { ok: true, via: 'worker', did: 'print' })
    assert.equal(h.m.stats().failures, 0)
    await sleep(200)
    assert.match(h.infos.join('\n'), /a stray print inside a command/, 'it went to stderr, logged')
    await h.m.shutdown()
  })

  await test('3 failures in 5 minutes: plan B for the rest of the session, with a console warning', async () => {
    const h = makeManager()
    for (let i = 0; i < 3; i++) {
      await ready(h)
      assert.equal((await h.m.run('preview', { do: 'crash' })).via, 'fallback')
    }
    assert.equal(h.m.stats().disabled, true)
    assert.match(h.warnings.join('\n'), /3 fallas en 5 minutos.*resto de la sesión/)
    const starts = h.m.stats().starts
    for (let i = 0; i < 3; i++) assert.equal((await h.m.run('status', {})).via, 'fallback')
    h.m.start()
    assert.equal(h.m.stats().starts, starts, 'never started again')
    await h.m.shutdown()
  })

  await test('failures spread over more than 5 minutes do not disable it', async () => {
    let clock = 0
    const h = makeManager({ now: () => clock })
    for (let i = 0; i < 4; i++) {
      await ready(h)
      await h.m.run('preview', { do: 'crash' })
      clock += 3 * 60_000 // every 3 min: never 3 within 5 min
    }
    assert.equal(h.m.stats().failures, 4)
    assert.equal(h.m.stats().disabled, false)
    await ready(h)
    assert.equal((await h.m.run('status', {})).via, 'worker')
    await h.m.shutdown()
  })

  await test('recycled after the maximum number of requests (old tree gone, new worker serves)', async () => {
    const h = makeManager({ maxRequests: 3 })
    const first = await ready(h)
    for (let i = 0; i < 3; i++) assert.equal((await h.m.run('status', {})).via, 'worker')
    assert.equal(h.m.stats().recycles, 1)
    assert.match(h.infos.join('\n'), /reinicio planificado \(3 pedidos atendidos\)/)
    await goneSoon([first.launcher, first.real])
    await waitFor(() => h.m.stats().ready, 30_000, 'new worker ready')
    const r = await h.m.run('status', {})
    assert.equal(r.via, 'worker')
    assert.notEqual(r.pid, first.real)
    assert.equal(h.m.stats().failures, 0, 'a planned recycle is not a failure')
    await h.m.shutdown()
  })

  await test('recycled above the memory cap, not below it', async () => {
    const reported: number[] = []
    let mb = 985 // the measured normal plateau
    const h = makeManager({ memoryCheckIntervalMs: 0, measureMemoryMb: async (pid) => { reported.push(pid); return mb } })
    const first = await ready(h)
    await h.m.run('status', {})
    await sleep(100)
    assert.equal(h.m.stats().recycles, 0)
    assert.equal(reported[0], first.real, 'it measures the real interpreter, not the launcher')
    mb = 2500
    await h.m.run('status', {})
    await waitFor(() => h.m.stats().recycles === 1, 5000, 'memory recycle')
    assert.match(h.infos.join('\n'), /memoria 2500 MB > tope 2048 MB/)
    await goneSoon([first.launcher, first.real])
    await h.m.shutdown()
  })

  await test('the default memory reader measures a real process (the worker interpreter)', async () => {
    const h = makeManager()
    const pids = await ready(h)
    const real = await defaultMeasureMemoryMb(pids.real)
    assert.ok(real !== null && real > 3 && real < 1000, `real interpreter ${real} MB`)
    assert.equal(await defaultMeasureMemoryMb(999_999_999), null)
    await h.m.shutdown()
  })

  await test('a change to a watched .py file restarts the worker (no stale code)', async () => {
    const codeDir = mkdtempSync(join(TMP, 'code-'))
    writeFileSync(join(codeDir, 'module.py'), 'X = 1\n')
    const h = makeManager({ watchDirs: [codeDir], watchIntervalMs: 0 })
    const first = await ready(h)
    assert.equal((await h.m.run('status', {})).via, 'worker')
    writeFileSync(join(codeDir, 'module.py'), 'X = 22\n')
    assert.equal((await h.m.run('status', {})).via, 'fallback', 'answered by fresh code while it restarts')
    assert.match(h.infos.join('\n'), /cambió el código Python/)
    await goneSoon([first.launcher, first.real])
    await waitFor(() => h.m.stats().ready, 30_000, 'new worker ready')
    const r = await h.m.run('status', {})
    assert.equal(r.via, 'worker')
    assert.notEqual(r.pid, first.real)
    await h.m.shutdown()
  })

  await test('shutdown of a worker that ignores stdin EOF: waits the grace period, then kills the whole tree', async () => {
    const h = makeManager({ raw: 'ignore-eof', shutdownGraceMs: 2000 })
    const pids = await ready(h)
    const t0 = Date.now()
    await h.m.shutdown()
    const ms = Date.now() - t0
    assert.ok(ms >= 1900, `waited ${ms} ms`)
    await goneSoon([pids.launcher, pids.real], 3000)
    assert.equal((await h.m.run('status', {})).via, 'fallback', 'after shutdown only plan B')
  })

  const managerJs = join(__dirname, '..', 'pythonWorker.js')
  function nodeChild(script: string) {
    const file = join(TMP, `child-${Date.now()}.cjs`)
    writeFileSync(file, script)
    const child = spawn(process.execPath, [file], { stdio: ['ignore', 'pipe', 'inherit'] })
    const pids = new Promise<{ launcher: number; real: number }>((resolve, reject) => {
      let buf = ''
      child.stdout!.on('data', (c) => {
        buf += String(c)
        if (buf.includes('\n')) resolve(JSON.parse(buf.split('\n')[0]!))
      })
      child.on('exit', () => reject(new Error('child exited before reporting pids')))
    })
    return { child, pids }
  }
  const childPrelude = (script: string, mode: string) => `
const { PythonWorkerManager } = require(${JSON.stringify(managerJs)})
const m = new PythonWorkerManager({ python: ${JSON.stringify(PYTHON)}, script: ${JSON.stringify(script)}, cwd: ${JSON.stringify(TMP)},
  env: { ...process.env, FAKE_MODE: ${JSON.stringify(mode)} }, fallback: async () => ({}), log: { info() {}, warn() {} } })
m.start()
const t = setInterval(() => {
  const s = m.stats()
  if (s.ready) { clearInterval(t); process.stdout.write(JSON.stringify({ launcher: s.launcherPid, real: s.realPid }) + '\\n'); after() }
}, 20)
`

  await test('orphans: killing Node abruptly leaves no worker python.exe (neither launcher nor child)', async () => {
    const { child, pids } = nodeChild(childPrelude(REAL_FAKE, '') + 'function after() { setInterval(() => {}, 1000) }\n')
    const p = await pids
    if (process.platform === 'win32') assert.notEqual(p.launcher, p.real)
    assert.ok(alive(p.launcher) && alive(p.real))
    child.kill('SIGKILL') // TerminateProcess on Windows: no Node exit handler runs
    const t0 = Date.now()
    await goneSoon([p.launcher, p.real], 10_000)
    console.log(`    (both gone ${Date.now() - t0} ms after Node was killed)`)
  })

  await test('Node exiting normally kills the tree synchronously, even a worker that ignores EOF', async () => {
    const { child, pids } = nodeChild(childPrelude(RAW_FAKE, 'ignore-eof') + 'function after() { process.exit(0) }\n')
    const p = await pids
    await new Promise((r) => child.on('exit', r))
    await goneSoon([p.launcher, p.real], 3000)
  })

  console.log(`\n${passed} passed, ${skipped} skipped`)
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
