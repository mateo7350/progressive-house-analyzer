// `npm test`: compiles every devserver/__tests__/*.test.ts (strict, same flags as the project) into a scratch
// folder under node_modules/.cache and runs each file in its own node process with a timeout. Replaces the
// per-test "manual runner" recipe in each test's header comment. Exit code 1 if any file fails.
const { spawnSync } = require('node:child_process')
const fs = require('node:fs')
const path = require('node:path')

const FRONTEND = path.resolve(__dirname, '..')
const OUT = path.join(FRONTEND, 'node_modules', '.cache', 'pha-tests')
const TESTS = path.join(FRONTEND, 'devserver', '__tests__')
const only = process.argv.slice(2) // optional name filters: `npm test -- reviewGuards`
const TIMEOUT_MS = 170_000

const files = fs.readdirSync(TESTS).filter((f) => f.endsWith('.test.ts') && (only.length === 0 || only.some((o) => f.includes(o)))).sort()
if (files.length === 0) { console.error('no test files matched'); process.exit(1) }

fs.rmSync(OUT, { recursive: true, force: true })
fs.mkdirSync(OUT, { recursive: true })
fs.writeFileSync(path.join(OUT, 'package.json'), '{"type":"commonjs"}')

const tsc = path.join(FRONTEND, 'node_modules', 'typescript', 'bin', 'tsc')
const compile = spawnSync(process.execPath, [
  tsc, ...files.map((f) => path.join('devserver', '__tests__', f)),
  '--outDir', OUT, '--module', 'commonjs', '--target', 'es2022', '--esModuleInterop', '--skipLibCheck', '--ignoreConfig',
  '--types', 'node', '--strict', '--noUncheckedIndexedAccess',
], { cwd: FRONTEND, encoding: 'utf8' })
if (compile.status !== 0) { console.error(compile.stdout + compile.stderr); console.error('TypeScript compile of the tests failed'); process.exit(1) }

// the compiled layout depends on the common root of the inputs: find each compiled file by name
const compiled = new Map()
const walk = (d) => { for (const e of fs.readdirSync(d, { withFileTypes: true })) { const p = path.join(d, e.name); if (e.isDirectory()) walk(p); else if (e.name.endsWith('.test.js')) compiled.set(e.name, p) } }
walk(OUT)

// Real data is out of reach of every test process and of whatever it starts (tools/guard-real-data.cjs, tools/pyguard);
// Rekordbox resolves to an empty folder and PHA_TEST_RUN keeps the Python side off data/ even if a script asks for it.
const REPO = path.resolve(FRONTEND, '..')
const protectedRoots = [path.join(REPO, 'data'), path.join(REPO, 'output'), path.join(FRONTEND, '.local')]
if (process.env.APPDATA) protectedRoots.push(path.join(process.env.APPDATA, 'Pioneer'))
const emptyAppData = fs.mkdtempSync(path.join(require('node:os').tmpdir(), 'pha-test-appdata-'))
const guard = path.join(FRONTEND, 'tools', 'guard-real-data.cjs').replace(/\\/g, '/')
const testEnv = {
  ...process.env,
  PHA_TEST_RUN: '1',
  PHA_PROTECTED_ROOTS: JSON.stringify(protectedRoots),
  APPDATA: emptyAppData,
  PYTHONPATH: [path.join(FRONTEND, 'tools', 'pyguard'), process.env.PYTHONPATH].filter(Boolean).join(path.delimiter),
  NODE_OPTIONS: [process.env.NODE_OPTIONS, `--require "${guard}"`].filter(Boolean).join(' '),
}

let failed = 0
for (const f of files) {
  const js = compiled.get(f.replace(/\.ts$/, '.js'))
  if (!js) { console.log(`FAIL ${f}: compiled file not found`); failed++; continue }
  const started = Date.now()
  const r = spawnSync(process.execPath, [js], { cwd: FRONTEND, encoding: 'utf8', timeout: TIMEOUT_MS, env: testEnv })
  const secs = ((Date.now() - started) / 1000).toFixed(1)
  if (r.status === 0) console.log(`ok   ${f} (${secs}s)`)
  else {
    failed++
    console.log(`FAIL ${f} (${secs}s, exit ${r.status}${r.error ? `, ${r.error.message}` : ''})`)
    console.log(((r.stdout || '') + (r.stderr || '')).split('\n').filter((l) => !l.startsWith('ok ')).slice(0, 25).join('\n'))
  }
}
fs.rmSync(emptyAppData, { recursive: true, force: true })
console.log(`\n${files.length - failed}/${files.length} test files passed`)
process.exit(failed ? 1 : 0)
