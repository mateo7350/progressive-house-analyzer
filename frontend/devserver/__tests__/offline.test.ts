// Nothing is loaded from the internet: no style, script, image or font of the app points outside it.
import assert from 'node:assert/strict'
import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { dirname, join } from 'node:path'
import test from 'node:test'

const root = process.cwd()
const files = (dir: string): string[] => readdirSync(dir, { withFileTypes: true })
  .flatMap((e) => (e.isDirectory() ? files(join(dir, e.name)) : /\.(css|html|tsx?)$/.test(e.name) ? [join(dir, e.name)] : []))
const loaded = [join(root, 'app.html'), ...files(join(root, 'src'))]
// what a page fetches by itself; a link the person clicks (<a href>) is not one of these
const outside = /url\(\s*['"]?https?:|@import\s+(url\()?['"]?https?:|<(link|script|img|iframe|audio|source)\b[^>]*(href|src)=["'{`]*https?:/i

void test('no file of the app loads anything from the internet', () => {
  assert.deepEqual(loaded.filter((f) => outside.test(readFileSync(f, 'utf8'))), [])
})

void test('the typeface is inside the app, with every file its style names', () => {
  const css = join(root, 'src', 'app', 'fonts', 'manrope.css')
  const named = [...readFileSync(css, 'utf8').matchAll(/url\('([^']+)'\)/g)].map((m) => m[1]!)
  assert.ok(named.length >= 6)
  assert.deepEqual(named.filter((n) => !existsSync(join(dirname(css), n))), [])
  assert.match(readFileSync(join(root, 'src', 'app', 'app-main.tsx'), 'utf8'), /fonts\/manrope\.css/)
})
