// `npm test` runs every file behind tools/guard-real-data.cjs: neither this process nor a Python one it starts can
// change the real project data. This is the check that the barrier is really up.
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import { join, resolve } from 'node:path'

const REPO = resolve(process.cwd(), '..')
const TARGET = join(REPO, 'data', '_guard_probe.json')
const PYTHON = join(REPO, '.venv', 'Scripts', 'python.exe')

async function main(): Promise<void> {
  assert.equal(process.env.PHA_TEST_RUN, '1', 'run it with `npm test`: without the runner there is no barrier')
  assert.ok(!String(process.env.APPDATA).endsWith('Roaming'), 'Rekordbox resolves to an empty folder')

  const child = spawnSync(process.execPath, ['-e', `try { require('node:fs').writeFileSync(${JSON.stringify(TARGET)}, '{}') } catch {}`], { encoding: 'utf8' })
  assert.equal(child.status, 1, 'a write refused and swallowed still fails the process')
  assert.match(child.stderr, /guard-real-data/)
  assert.ok(!existsSync(TARGET))

  if (existsSync(PYTHON)) {
    const py = spawnSync(PYTHON, ['-c', `open(${JSON.stringify(TARGET)}, 'w')`], { encoding: 'utf8' })
    assert.notEqual(py.status, 0, 'a Python process started by a test cannot write there either')
    assert.match(py.stderr, /guard-real-data/)
    const paths = spawnSync(PYTHON, ['-c', `import os,sys; sys.path.insert(0, ${JSON.stringify(join(REPO, 'scripts', 'product'))}); os.environ['PHA_REAL_DATA_ACCESS']='1'; import pha_data_paths_v1 as p; print(p.HUMAN_DECISIONS_DIR)`], { encoding: 'utf8' })
    assert.ok(!paths.stdout.includes(join(REPO, 'data')), 'asking for real data inside a test run does not get it')
  }
  assert.ok(!existsSync(TARGET))
  console.log('ok guard')
}

void main()
