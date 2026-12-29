// One rule for icons (boceto N28): size 16, line 1.75, decided in app/ui/icons.tsx and nowhere else; the big tick of
// «Listo» is the only other size. This fails if a screen imports lucide-react itself, asks an icon for a size or a
// thickness, types a sign where an icon goes, or puts the big tick somewhere else.
import assert from 'node:assert/strict'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'

const SRC = join(process.cwd(), 'src')
const ICONS = 'app/ui/icons.tsx'

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name)
    if (statSync(p).isDirectory()) walk(p, out)
    else if (/\.(tsx?|css)$/.test(name)) out.push(p)
  }
  return out
}

const files = walk(SRC).map((p) => ({ name: relative(SRC, p).split('\\').join('/'), text: readFileSync(p, 'utf8') }))
const icons = files.find((f) => f.name === ICONS)
assert.ok(icons, 'app/ui/icons.tsx exists')

// 1. only one file knows lucide
const outsiders = files.filter((f) => f.name !== ICONS && /from 'lucide-react/.test(f.text)).map((f) => f.name)
assert.deepEqual(outsiders, [], `only ${ICONS} imports lucide-react`)

// 2. the one size and the one line
assert.match(icons.text, /^const SIZE = 16$/m)
assert.match(icons.text, /^const BIG = 24$/m)
assert.match(icons.text, /^const LINE = 1\.75$/m)
assert.match(icons.text, /size=\{size\} strokeWidth=\{LINE\} absoluteStrokeWidth/)
assert.deepEqual([...icons.text.matchAll(/^export const (\w+) = icon\(\w+, BIG\)$/gm)].map((m) => m[1]), ['DoneCheck'], 'only the big tick is big')

// 3. nobody asks an icon for something else (the types forbid it too; this also catches a spread or a cast)
const exported = [...icons.text.matchAll(/^export const (\w+) = icon\(/gm)].map((m) => m[1]!)
assert.ok(exported.length >= 30)
const tag = new RegExp(`<(?:${[...exported, 'Icon', 'Chevron'].join('|')})\\b(?:[^<>]|=>)*?/?>`, 'g')
const asked = files.filter((f) => f.name !== ICONS)
  .flatMap((f) => [...f.text.matchAll(tag)].filter((m) => /\b(size|strokeWidth|absoluteStrokeWidth|width|height)=/.test(m[0])).map((m) => `${f.name}: ${m[0]}`))
assert.deepEqual(asked, [], 'an icon takes no size and no thickness')

// 4. the big tick is the one of «Listo»
const big = files.filter((f) => f.name !== ICONS && /\bDoneCheck\b/.test(f.text)).map((f) => f.name)
assert.deepEqual(big, ['prepare/WriteScreen.tsx'])

// 5. no typed sign where an icon goes. The ★ of a row and the arrow between two keys stay text.
const SIGNS = /[✕✖✓✔⚠◁▷▶❚‹›↗↓↑]/
// the separator of «Carpeta › Playlist» is punctuation between two names, not an icon
const PUNCTUATION: Record<string, RegExp> = { 'library/addToPlaylistLogic.ts': /const SEPARATOR = ' › '/g }
const typed = files.filter((f) => /\.tsx?$/.test(f.name))
  .flatMap((f) => (PUNCTUATION[f.name] ? f.text.replace(PUNCTUATION[f.name]!, '') : f.text)
    .split(/\r?\n/).map((line, i) => ({ line: line.replace(/(^|\s)\/\/.*$/, '').replace(/\{?\/\*.*?\*\/\}?/g, ''), at: `${f.name}:${i + 1}` })))
  .filter((l) => SIGNS.test(l.line)).map((l) => `${l.at}: ${l.line.trim()}`)
assert.deepEqual(typed, [], 'a sign typed on the keyboard is not an icon')

// 6. the four round marks are one drawing each, of 20 by 20, with one centre
const mark = files.find((f) => f.name === 'library/StatusMark.tsx')!.text
assert.match(mark, /viewBox="0 0 20 20" width="20" height="20"/)
assert.match(mark, /<circle cx="10" cy="10" r="9\.1"/)
for (const d of ['M6.4 10.3l2.4 2.4 4.8-5.2', 'M5.87 8.81A4.3 4.3 0 0 1 13.56 7.6', 'M11.28 6.58L13.56 7.6L14.58 5.32', 'M14.13 11.19A4.3 4.3 0 0 1 6.44 12.4',
  'M8.72 13.42L6.44 12.4L5.42 14.68', 'M8.2 7.2v5.6M11.8 7.2v5.6', 'M10 6.375v4.125M10 13.62v.01']) assert.ok(mark.includes(`'${d}'`), `the mark draws ${d}`)

console.log('icons: one size, one line, one place')
