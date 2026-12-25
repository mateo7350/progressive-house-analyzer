// The two palettes: text is readable in both modes, and no interface colour is written anywhere but theme.ts.
//   npm test -- theme
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { PALETTES, colors, themeBootScript, themeCss, type ColorName } from '../../src/app/theme'

const luminance = (hex: string): number => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!
}
const contrast = (a: string, b: string): number => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi! + 0.05) / (lo! + 0.05)
}

// text on every surface it is written on: at least 4.5:1, in both modes
const surfaces: ColorName[] = ['bg', 'card', 'raised', 'selected', 'overlay', 'hover']
for (const [mode, p] of Object.entries(PALETTES)) {
  for (const text of ['text', 'textDim', 'textFaint'] as const) {
    for (const surface of surfaces) {
      const ratio = contrast(p[text], p[surface])
      assert.ok(ratio >= 4.5, `${mode}: ${text} on ${surface} is ${ratio.toFixed(2)}:1`)
    }
  }
  for (const fill of ['lime', 'limeHover'] as const) assert.ok(contrast(p.onLime, p[fill]) >= 4.5, `${mode}: text on ${fill}`)
}

// the same names in both modes, and a variable for each
assert.deepEqual(Object.keys(PALETTES.light).sort(), Object.keys(PALETTES.dark).sort())
for (const name of Object.keys(PALETTES.dark)) {
  assert.equal(colors[name as ColorName], `var(--pha-${name})`)
  assert.ok(themeCss().includes(`--pha-${name}:`), name)
}
assert.ok(themeBootScript.includes("'light'"), 'the saved mode is applied before the first paint')

// no interface colour outside theme.ts. Allowed: the waveform drawing code and the cue colours of the games.
const SRC = resolve(process.cwd(), 'src')
const ALLOWED = [/^dj-ui\//, /^discover\/PreviewWaveform\.tsx$/, /^mix-trainer\/shared\/colorSystem\.ts$/, /^app\/theme\.ts$/]
const LITERAL = /['"`(\s]#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b|\brgba?\(\s*\d|\boklch\(\s*[\d.]|\bhsla?\(\s*\d/
const found: string[] = []
const walk = (dir: string): void => {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, e.name)
    if (e.isDirectory()) { walk(full); continue }
    if (!/\.(ts|tsx|css)$/.test(e.name)) continue
    const name = full.slice(SRC.length + 1).replace(/\\/g, '/')
    if (ALLOWED.some((a) => a.test(name))) continue
    readFileSync(full, 'utf8').split(/\r?\n/).forEach((line, i) => {
      const code = line.replace(/\/\/.*$/, '').replace(/\/\*.*?\*\//g, '')
      if (LITERAL.test(code)) found.push(`${name}:${i + 1}: ${code.trim().slice(0, 100)}`)
    })
  }
}
walk(SRC)
assert.deepEqual(found, [], `colours written outside theme.ts:\n${found.join('\n')}`)

// What is filled with lime is written in onLime (light text on lime cannot be read in the dark mode), and no choice
// between two colours has the same one on both sides (that is how right and wrong once looked the same).
const bad: string[] = []
const check = (dir: string): void => {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, e.name)
    if (e.isDirectory()) { check(full); continue }
    if (!/\.tsx$/.test(e.name)) continue
    const lines = readFileSync(full, 'utf8').split(/\r?\n/)
    lines.forEach((line, i) => {
      if (/\?\s*(colors\.\w+)\s*:\s*\1(?![\w.])/.test(line)) bad.push(`${e.name}:${i + 1}: same colour on both sides`)
      if (!/\b(background|bg)\b[^,}]*colors\.lime(Hover)?\b/.test(line) || line.includes('height:')) return
      // the colour of the same style: on this line, else just below, else the line above
      const around = [line, lines.slice(i + 1, i + 4).join(' '), lines[i - 1] ?? '']
      const text = around.map((part) => /(?<![\w-])color:\s*([^,}]+)/.exec(part)).find(Boolean)
      if (text && !text[1]!.includes('onLime')) bad.push(`${e.name}:${i + 1}: text on lime is ${text[1]!.trim()}`)
    })
  }
}
check(SRC)
assert.deepEqual(bad, [], bad.join('\n'))

console.log('theme: OK')
