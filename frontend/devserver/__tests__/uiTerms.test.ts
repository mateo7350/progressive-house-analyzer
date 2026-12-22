// Words the screens do not use (UX audit, 2026-12-16): one vocabulary («track», «beat», «compás», «forma de onda»), no
// internal jargon, nothing that sends the person to a terminal. Reads every sentence of src/ with the lint
// toolchain's TypeScript (the app's own has no JS API). Comments and identifiers are not looked at.
import assert from 'node:assert/strict'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'

const FRONTEND = process.cwd()
// the lint toolchain's TypeScript has no types here, hence the untyped calls
/* eslint-disable @typescript-eslint/no-require-imports, @typescript-eslint/no-explicit-any, @typescript-eslint/no-unsafe-assignment, @typescript-eslint/no-unsafe-member-access */
const ts = require(join(FRONTEND, 'tools', 'lint', 'node_modules', 'typescript'))

const FORBIDDEN = [
  /\btemas?\b/i, /\bpulsos\b/i, /· pulso\b/i, /\bwaveform\b/i, /\boverview\b/i, /\bworkers?\b/i, /dev server/i,
  /Mix Trainer/i, /\bAnalyze\b/, /\bClick\b/, /GAME OVER/, /confirm-write|desde la terminal/i, /fingerprint/i,
  /biblioteca (vieja|nueva)/i,
  // 2026-12-21 (mate): internal words and the old colour code do not reach the screen
  /\b(?!PHA_PORT\b)[A-Z][A-Z0-9]*_[A-Z0-9_]+\b=?/, // a constant's name (MIN_POOL=4) is not a word; PHA_PORT is the setting the person is told to change
  /aprobaci[oó]n|aprobar/i, /\bvigentes?\b/i, /\bHARM\b/, /Bloque [A-Z]\b/, /\b(melod[ií]a|ritmo)\b.*\b(color|c[oó]digo)\b|\b(color|c[oó]digo)\b.*\b(melod[ií]a|ritmo)\b/i,
]

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name)
    if (statSync(p).isDirectory()) walk(p, out)
    else if (/\.tsx?$/.test(name)) out.push(p)
  }
  return out
}

/** The sentences of one file: JSX text and string literals with a space between words (a lone word is a key, a class or
 *  a path); web addresses are dropped, they are not the app's words. */
function sentences(file: string): Array<{ line: number; text: string }> {
  const sf = ts.createSourceFile(file, readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true, file.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS)
  const out: Array<{ line: number; text: string }> = []
  const visit = (n: any): void => {
    const isText = ts.isJsxText(n) || ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)
      || ts.isTemplateHead(n) || ts.isTemplateMiddle(n) || ts.isTemplateTail(n)
    if (isText && !ts.isImportDeclaration(n.parent)) {
      const text = String(n.text).replace(/(https?:)?\/\/?[\w.-]+\/\S*/g, '').replace(/\s+/g, ' ').trim()
      if (/\p{L}{2,}\S* \S*\p{L}{2,}/u.test(text)) out.push({ line: sf.getLineAndCharacterOfPosition(n.getStart(sf)).line + 1, text })
    }
    ts.forEachChild(n, visit)
  }
  visit(sf)
  return out
}

const files = walk(join(FRONTEND, 'src'))
const all = files.flatMap((f) => sentences(f).map((s) => ({ ...s, file: f.slice(FRONTEND.length + 1) })))
assert.ok(all.length > 300, `only ${all.length} sentences read: the scan is broken`)
const found = all.filter((s) => FORBIDDEN.some((re) => re.test(s.text))).map((s) => `${s.file}:${s.line}  ${s.text}`)
assert.deepEqual(found, [], 'words the screens do not use')
console.log('uiTerms.test: OK')
