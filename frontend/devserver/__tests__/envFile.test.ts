// server/envFile.ts must give exactly what Vite's loadEnv(mode, dir, '') gives. Compared on invented tricky files in a
// temp folder, and on the real frontend/.env files - for those only key names and "same / different" are ever
// printed, never a value (they hold the Bandcamp credentials). Run from frontend/ (same runner convention):
//
//   npx tsc devserver/__tests__/envFile.test.ts --outDir <tmpdir> --rootDir . --module commonjs --target es2022 \
//     --esModuleInterop --skipLibCheck --ignoreConfig --types node
//   node <tmpdir>/devserver/__tests__/envFile.test.js
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { loadEnvLikeVite } from '../../server/envFile'

let passed = 0
async function test(name: string, fn: () => Promise<void> | void) {
  await fn()
  passed++
  console.log(`ok - ${name}`)
}

// Vite is ESM-only: a real dynamic import (tsc would turn a plain import() into require()).
const esmImport = new Function('u', 'return import(u)') as (u: string) => Promise<{ loadEnv: (m: string, d: string, p: string) => Record<string, string> }>

/** Which keys differ - never the values. */
function diffKeys(a: Record<string, string>, b: Record<string, string>): string[] {
  return [...new Set([...Object.keys(a), ...Object.keys(b)])].filter((k) => a[k] !== b[k]).sort()
}

async function main() {
  const vite = await esmImport(pathToFileURL(join(process.cwd(), 'node_modules', 'vite', 'dist', 'node', 'index.js')).href)

  await test('invented tricky .env files: identical to Vite for every mode', () => {
    const dir = mkdtempSync(join(tmpdir(), 'pha-envfile-'))
    writeFileSync(join(dir, '.env'), [
      '# comment', 'PLAIN=1', 'SPACED = with spaces  ', 'DQ="double # not a comment"', "SQ='single ${PLAIN}'", 'BT=`back tick`',
      'HASH=value # trailing comment', 'EXPAND=${PLAIN}-x', 'EXPAND2=$PLAIN$PLAIN', 'DEF=${MISSING:-fallback}', 'DEF2=${MISSING-fb2}',
      'ALT=${PLAIN:+alt}', 'ESC=\\$notvar', 'MULTI="line1\\nline2"', 'export EXPORTED=yes', 'EMPTY=', 'CHAIN=${EXPAND}/end',
      'SELF=${SELF}', 'PHA_ENVFILE_TEST_FROM_ENV=file-value', 'OVERRIDDEN=from-env-file',
    ].join('\n'))
    writeFileSync(join(dir, '.env.local'), 'OVERRIDDEN=from-local\nLOCAL_ONLY=l\r\nCRLF=crlf-value\r\n')
    writeFileSync(join(dir, '.env.production'), 'MODE_FILE=prod\nPLAIN=2')
    writeFileSync(join(dir, '.env.production.local'), 'MODE_LOCAL=prod-local')
    writeFileSync(join(dir, '.env.development'), 'MODE_FILE=dev')
    process.env.PHA_ENVFILE_TEST_FROM_ENV = 'process-wins'
    try {
      for (const mode of ['production', 'development', 'test']) {
        const ours = loadEnvLikeVite(mode, dir)
        const theirs = vite.loadEnv(mode, dir, '')
        assert.deepEqual(diffKeys(ours, theirs), [], `mode ${mode}`)
      }
      assert.equal(loadEnvLikeVite('production', dir).PHA_ENVFILE_TEST_FROM_ENV, 'process-wins')
      assert.equal(loadEnvLikeVite('production', dir).OVERRIDDEN, 'from-local')
      assert.equal(loadEnvLikeVite('production', dir).PLAIN, '2')
    } finally {
      delete process.env.PHA_ENVFILE_TEST_FROM_ENV
      rmSync(dir, { recursive: true, force: true })
    }
    assert.throws(() => loadEnvLikeVite('local', dir))
  })

  await test('the real frontend/.env files: identical to Vite (only key names are ever printed)', () => {
    for (const mode of ['production', 'development']) {
      const ours = loadEnvLikeVite(mode, process.cwd())
      const theirs = vite.loadEnv(mode, process.cwd(), '')
      const differing = diffKeys(ours, theirs)
      assert.deepEqual(differing, [], `mode ${mode}: keys that differ: ${differing.join(', ')}`)
      const wanted = ['BANDCAMP_SUBSONIC_USERNAME', 'BANDCAMP_SUBSONIC_PASSWORD', 'PHA_PYTHON_WORKERS'].filter((k) => k in theirs)
      console.log(`    ${mode}: ${Object.keys(theirs).length} claves, todas iguales; de las que usa PHA están: ${wanted.join(', ') || '(ninguna)'}`)
    }
  })

  console.log(`\n${passed} passed`)
}

main().catch((err) => {
  // never let an assertion message print a value: they only ever name keys
  console.error(err instanceof Error ? err.message : 'error')
  process.exit(1)
})
