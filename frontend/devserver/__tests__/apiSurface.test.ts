// Quality gate (2026-11-13), item 3: "every endpoint the frontend calls exists in the backend, and every endpoint the
// backend exposes is called by someone" - checked in BOTH directions by scanning the real source, so a leftover
// (like the vocal-* routes this test was written to catch) or a typo'd URL fails here instead of in the browser.
//
//   npx tsc devserver/__tests__/apiSurface.test.ts --outDir <tmpdir> --module commonjs --target es2022 \
//     --esModuleInterop --skipLibCheck --ignoreConfig --types node --strict --noUncheckedIndexedAccess
//   node <tmpdir>/devserver/__tests__/apiSurface.test.js     (run from frontend/)
import assert from 'node:assert/strict'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { PLAN_STATUSES, DUDA_KINDS } from '../../src/api/reviewSchemas'
import { classifyStatus } from '../../src/prepare/reviewLogic'

const FRONTEND = process.cwd()
const REPO = join(FRONTEND, '..')
const read = (p: string): string => readFileSync(p, 'utf-8').replace(/\r\n/g, '\n')

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    if (['node_modules', '__tests__', '.qg', 'tools', 'dist', 'dist-server', '.local'].includes(name)) continue
    const p = join(dir, name)
    if (statSync(p).isDirectory()) walk(p, out)
    else if (/\.(ts|tsx)$/.test(name)) out.push(p)
  }
  return out
}

// ---------------------------------------------------------------------------------------------------- client side
/** Every `/api/...` URL the frontend source can request, normalized: template holes -> ":p", query string dropped. */
function clientUrls(): Set<string> {
  const urls = new Set<string>()
  for (const file of walk(join(FRONTEND, 'src'))) {
    let s = read(file)
    // resolve `const NAME = '/api/..'` constants used as `${NAME}/x`
    for (const m of s.matchAll(/const (\w+) = '(\/api\/[^']*)'/g)) s = s.split(`\${${m[1]}}`).join(m[2]!)
    // a template whose LAST segment is a ternary of two literals (queue/${paused ? 'resume' : 'pause'}) -> both routes
    for (const m of s.matchAll(/`(\/api\/[\w\-/]*)\$\{[^}]*\?\s*'([\w-]+)'\s*:\s*'([\w-]+)'\s*\}`/g)) {
      urls.add(`${m[1]}${m[2]}`)
      urls.add(`${m[1]}${m[3]}`)
    }
    for (const m of s.matchAll(/(['"`])(\/api\/[^'"`\s]*)\1/g)) {
      const raw = m[2]!
      if (raw.includes('${') && /\?\s*'/.test(raw)) continue // handled above
      urls.add(raw.replace(/\$\{[^}]*\}/g, ':p').replace(/\?.*$/, '').replace(/\/+$/, ''))
    }
  }
  return urls
}

/** rekordbox-review commands the client asks for: reviewApi's call(<method>, '<cmd>...') plus literal URLs. */
function clientReviewCommands(urls: Set<string>): Set<string> {
  const cmds = new Set<string>()
  const ra = read(join(FRONTEND, 'src', 'prepare', 'reviewApi.ts'))
  for (const m of ra.matchAll(/call\([^,]+,\s*(?:'|`)([a-z0-9-]+)/g)) cmds.add(m[1]!)
  for (const u of urls) {
    const m = u.match(/^\/api\/rekordbox-review\/([a-z0-9-]+)$/)
    if (m) cmds.add(m[1]!)
  }
  return cmds
}

// ---------------------------------------------------------------------------------------------------- server side
/** Every `pathname === '/api/..'` route in the Node plugins (+ the regex-defined /api/tracks/:id/<action> ones). */
function serverRoutes(): Set<string> {
  const routes = new Set<string>()
  const files = [...walk(join(FRONTEND, 'devserver')), ...walk(join(FRONTEND, 'server'))]
  for (const file of files) {
    const s = read(file)
    for (const m of s.matchAll(/pathname (?:===|!==) (['"`])(\/api\/[^'"`]+)\1/g)) routes.add(m[2]!)
    for (const m of s.matchAll(/TRACKS_ITEM_RE = \/\^\\\/api\\\/tracks\\\/\(\[\^\/\]\+\)\\\/\(([^)]+)\)\$\//g)) {
      for (const action of m[1]!.split('|')) routes.add(`/api/tracks/:p/${action}`)
    }
  }
  return routes
}

/** Commands review_api.py exposes (the COMMANDS table). */
function pythonCommands(): Set<string> {
  const src = read(join(REPO, 'scripts', 'rekordbox_writers', 'review_api.py'))
  const start = src.indexOf('COMMANDS = {')
  assert.ok(start >= 0, 'COMMANDS table not found in review_api.py')
  const table = src.slice(start, src.indexOf('}', start))
  return new Set([...table.matchAll(/"([a-z0-9-]+)":/g)].map((m) => m[1]!))
}

/** Route names the Node review guard maps to Python (route === 'x' / safe('x')). */
function guardRoutes(): Set<string> {
  const s = read(join(FRONTEND, 'devserver', 'reviewGuards.ts'))
  return new Set([...s.matchAll(/route === '([a-z0-9-]+)'/g)].map((m) => m[1]!))
}

/** Python commands the Node side itself asks for (runPython('x', ...)). */
function nodeCalledCommands(): Set<string> {
  const out = new Set<string>()
  for (const file of walk(join(FRONTEND, 'devserver'))) {
    for (const m of read(file).matchAll(/runPython\('([a-z0-9-]+)'/g)) out.add(m[1]!)
  }
  return out
}

/** rekordbox-review routes the Node plugin serves itself (not forwarded to Python). */
const NODE_NATIVE_REVIEW_ROUTES = ['waveform', 'cue-audio', 'vocal-audio']

// ---------------------------------------------------------------------------------------------------- allowlists
// Each exception has to say WHY it is fine for the other side to be silent - an unexplained leftover fails the test.
const SERVER_ROUTES_WITHOUT_UI_CALLER: Record<string, string> = {
  '/api/pha-identity': 'identity probe used by server/phaServer.ts to tell a PHA server from a foreign program on the port',
  '/api/tracks/rekordbox-sync': 'operational route (R5 sync, docs/TRACK_REGISTRY_V1_DESIGN.md) - no button in the UI today; candidate for removal',
  '/api/tracks/send-queue/pause': 'queue control with no UI button today; candidate for removal',
  '/api/tracks/send-queue/resume': 'queue control with no UI button today; candidate for removal',
}
const HIDDEN_LIBRARIES = "PHA's own libraries are no longer shown (mate, 2026-12-12: everything is organised by Rekordbox playlists); data and command kept"
const PYTHON_COMMANDS_WITHOUT_FRONTEND_CALLER: Record<string, string> = {
  'library-list': HIDDEN_LIBRARIES,
  'library-create': HIDDEN_LIBRARIES,
  'library-rename': HIDDEN_LIBRARIES,
  'library-delete': HIDDEN_LIBRARIES,
  'library-assign': HIDDEN_LIBRARIES,
  'confirm-write-reviewed': 'the "first real write reviewed" safety gate (cmd_write limits); confirmed from the terminal, not from the UI',
  'vocal-audio-info': 'called by the Node route GET /vocal-audio (rekordboxReviewPlugin.ts) - currently a disabled stub, see its docstring',
}

let passed = 0
function test(name: string, fn: () => void): void {
  try {
    fn()
    passed++
    console.log(`ok - ${name}`)
  } catch (err) {
    console.error(`NOT OK - ${name}`)
    throw err
  }
}

const urls = clientUrls()
const routes = serverRoutes()
const pyCmds = pythonCommands()
const feCmds = clientReviewCommands(urls)
const guards = guardRoutes()
const nodeCalls = nodeCalledCommands()

test('sanity: the scanners actually found things (an empty scan would make every other check vacuous)', () => {
  assert.ok(urls.size > 40, `client URLs: ${urls.size}`)
  assert.ok(routes.size > 40, `server routes: ${routes.size}`)
  assert.ok(pyCmds.size > 15, `python commands: ${pyCmds.size}`)
  assert.ok(feCmds.size > 15, `frontend review commands: ${feCmds.size}`)
})

test('every /api URL the frontend calls is served by the backend', () => {
  const served = (u: string): boolean => {
    if (routes.has(u)) return true
    if (u === '/api/rekordbox-review' || u === '/api/rekordbox-review/:p') return true // reviewApi's `${BASE}/${path}` template, checked per command below
    const m = u.match(/^\/api\/rekordbox-review\/([a-z0-9-]+)$/)
    if (m) return guards.has(m[1]!) || NODE_NATIVE_REVIEW_ROUTES.includes(m[1]!)
    return false
  }
  const missing = [...urls].filter((u) => !served(u)).sort()
  assert.deepEqual(missing, [], `frontend calls URLs no backend route serves: ${missing.join(', ')}`)
})

test('every route the Node server exposes has a frontend caller (or a documented reason)', () => {
  const orphan = [...routes].filter((r) => !urls.has(r) && !(r in SERVER_ROUTES_WITHOUT_UI_CALLER)).sort()
  assert.deepEqual(orphan, [], `server routes nobody calls (leftovers?): ${orphan.join(', ')}`)
  const stale = Object.keys(SERVER_ROUTES_WITHOUT_UI_CALLER).filter((r) => urls.has(r))
  assert.deepEqual(stale, [], `allowlist entries that are no longer true: ${stale.join(', ')}`)
})

test('every rekordbox-review command the frontend asks for exists (Python command or Node-native route)', () => {
  const missing = [...feCmds].filter((c) => !pyCmds.has(c) && !NODE_NATIVE_REVIEW_ROUTES.includes(c)).sort()
  assert.deepEqual(missing, [], `frontend asks for commands that do not exist: ${missing.join(', ')}`)
})

test('every Python command is reachable: called by the frontend, by the Node side, or documented', () => {
  const orphan = [...pyCmds].filter((c) => !feCmds.has(c) && !nodeCalls.has(c) && !(c in PYTHON_COMMANDS_WITHOUT_FRONTEND_CALLER)).sort()
  assert.deepEqual(orphan, [], `Python commands nobody calls (leftovers?): ${orphan.join(', ')}`)
  const stale = Object.keys(PYTHON_COMMANDS_WITHOUT_FRONTEND_CALLER).filter((c) => !pyCmds.has(c) || feCmds.has(c))
  assert.deepEqual(stale, [], `allowlist entries that are no longer true: ${stale.join(', ')}`)
})

test('every command the frontend sends through the review API passes the Node guard (no route = a guaranteed 404)', () => {
  const unguarded = [...feCmds].filter((c) => !guards.has(c) && !NODE_NATIVE_REVIEW_ROUTES.includes(c)).sort()
  assert.deepEqual(unguarded, [], `commands without a Node guard route: ${unguarded.join(', ')}`)
})

test('the retired vocal-* commands are gone everywhere except the documented audio-info stub', () => {
  const retired = ['vocal-list', 'vocal-answer', 'vocal-undo', 'vocal-batch-answer', 'vocal-batch-undo', 'vocal-siblings', 'vocal-policy', 'vocal-mark-beat']
  for (const c of retired) {
    assert.ok(!pyCmds.has(c), `${c} is still a Python command`)
    assert.ok(!feCmds.has(c), `${c} is still called by the frontend`)
    assert.ok(!guards.has(c), `${c} still has a Node guard route`)
  }
})

test('the plan statuses the app knows are exactly the ones the backend can store, each classified into exactly one class', () => {
  const py = read(join(REPO, 'scripts', 'product', 'harm_plan_store_v1.py'))
  const backend = [...py.matchAll(/^(?:VIGENTE|DESACTUALIZADO|PENDIENTE|FALLO|BLOQUEADO|NO_IMPORTADO) = "([a-z_]+)"/gm)].map((m) => m[1] as string).sort()
  assert.equal(backend.length, 6, 'found the 6 status constants in harm_plan_store_v1.py')
  assert.deepEqual([...PLAN_STATUSES].sort(), backend, 'PLAN_STATUSES (frontend) must equal the statuses harm_plan_store_v1 defines')
  const classes = PLAN_STATUSES.map((s) => classifyStatus(s))
  assert.equal(classes.filter((c) => c === 'al_dia').length, 1, 'only vigente is al_dia')
  assert.equal(classifyStatus('bloqueado'), 'duda')
  assert.equal(classifyStatus('fallo'), 'error')
  assert.equal(classifyStatus('pendiente_de_reanalisis'), 'aviso_proceso')
})

test('the question kinds the app knows are the kinds the backend declares options for', () => {
  const py = read(join(REPO, 'scripts', 'product', 'review_questions_v1.py'))
  const m = /^QUESTION_KINDS = \(([^)]*)\)/m.exec(py)
  const backend = [...(m?.[1] ?? '').matchAll(/"([a-z_]+)"/g)].map((x) => x[1] as string).sort()
  assert.deepEqual([...DUDA_KINDS].sort(), backend)
})

console.log(`\n${passed} passed`)
