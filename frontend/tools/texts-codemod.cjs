// Moves the texts a person reads out of the components and into the catalog (src/texts/, 2026-12-21).
//   node tools/texts-codemod.cjs --area=prepare            dry run: what would move
//   node tools/texts-codemod.cjs --area=prepare --apply    rewrite the sources and the catalog
//   node tools/texts-codemod.cjs --file=src/app/Foo.tsx --apply
// Rules: the catalog value is exactly what the screen showed (JSX whitespace rules, entities decoded); a sentence with
// values in it becomes a function of those values; a sequence of text and {values} in one element becomes ONE sentence.
// It works from the inside out (a text inside another one's argument moves first) and repeats until nothing is left.
const fs = require('node:fs')
const path = require('node:path')
const { scanFile, sourceFiles, rel, FRONT, jsxValue, ts } = require('./text-scan.cjs')

const args = Object.fromEntries(process.argv.slice(2).map((a) => a.replace(/^--/, '').split('=')).map(([k, v]) => [k, v ?? true]))
const APPLY = !!args.apply
const TEXTS_DIR = path.join(FRONT, 'src', 'texts')

const ENTITIES = { nbsp: '\u00a0', amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", middot: '·', hellip: '…', mdash: '—', ndash: '–', laquo: '«', raquo: '»', rarr: '→', larr: '←', times: '×', bull: '•', check: '✓' }
function decode(s) {
  let bad = false
  const out = s.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (m, e) => {
    if (e[0] === '#') return String.fromCodePoint(e[1].toLowerCase() === 'x' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10))
    if (e in ENTITIES) return ENTITIES[e]
    bad = true
    return m
  })
  return bad ? null : out
}

const AREA_OF = (file) => {
  if (/^(devserver|server)\//.test(rel(file))) return 'server'
  const dir = rel(file).split('/')[1]
  return { 'mix-trainer': 'mixTrainer', 'dj-ui': 'djUi' }[dir] ?? (dir.includes('.') ? 'app' : dir)
}
const GROUP_OF = (file) => {
  const base = path.basename(file).replace(/\.tsx?$/, '')
  const game = rel(file).match(/\/(game\d+)\//)
  const name = (game ? game[1] + base.charAt(0).toUpperCase() + base.slice(1) : base).replace(/[^A-Za-z0-9]/g, '')
  return name.charAt(0).toLowerCase() + name.slice(1)
}

// ---------- catalog in memory: area -> group -> key -> { params?, src } ----------
const catalog = new Map()
function loadCatalog(area) {
  if (catalog.has(area)) return catalog.get(area)
  const groups = new Map()
  const file = path.join(TEXTS_DIR, `${area}.ts`)
  if (fs.existsSync(file)) {
    const sf = ts.createSourceFile(file, fs.readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true)
    const visit = (n) => {
      if (ts.isVariableDeclaration(n) && n.initializer && ts.isObjectLiteralExpression(n.initializer)) {
        for (const g of n.initializer.properties) {
          if (!ts.isPropertyAssignment(g) || !ts.isObjectLiteralExpression(g.initializer)) continue
          const entries = new Map()
          for (const e of g.initializer.properties) if (ts.isPropertyAssignment(e)) entries.set(e.name.getText(), { src: e.initializer.getText() })
          groups.set(g.name.getText(), entries)
        }
      }
      ts.forEachChild(n, visit)
    }
    visit(sf)
  }
  catalog.set(area, groups)
  return groups
}

const quote = (s) => `'${s.replace(/\\/g, '\\\\').replace(/'/g, "\\'").replace(/\n/g, '\\n').replace(/\r/g, '\\r').replace(/\u2028/g, '\\u2028')}'`
const tpl = (s) => `\`${s.replace(/\\/g, '\\\\').replace(/`/g, '\\`').replace(/\$\{/g, '\\${')}\``

const strip = (s) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '')
function slug(text, taken) {
  const words = strip(text).replace(/[^A-Za-z0-9 ]+/g, ' ').trim().split(/\s+/).filter(Boolean).slice(0, 5)
  let key = words.map((w, i) => (i === 0 ? w.toLowerCase() : w.charAt(0).toUpperCase() + w.slice(1).toLowerCase())).join('')
  if (!key) key = 'texto'
  if (/^\d/.test(key)) key = `t${key}`
  if (key.length > 34) key = key.slice(0, 34)
  let k = key, i = 2
  while (taken.has(k)) k = `${key}${i++}`
  return k
}

// ---------- types of the values that go into a sentence ----------
let program = null
let checker = null
const overrides = new Map() // file -> the text the program must see (the file as this run has rewritten it so far)
function typeProgram(file, src) {
  const cfgPath = path.join(FRONT, 'tsconfig.app.json')
  if (program && overrides.get(file) === src) return
  overrides.set(file, src)
  const cfg = ts.readConfigFile(cfgPath, ts.sys.readFile)
  const parsed = ts.parseJsonConfigFileContent(cfg.config, ts.sys, FRONT)
  const options = { ...parsed.options, noEmit: true }
  const host = ts.createCompilerHost(options)
  const base = host.getSourceFile.bind(host)
  host.getSourceFile = (name, lang, ...rest) => {
    const o = overrides.get(path.resolve(name))
    return o !== undefined ? ts.createSourceFile(name, o, lang, true) : base(name, lang, ...rest)
  }
  program = ts.createProgram(parsed.fileNames, options, host, program ?? undefined)
  checker = program.getTypeChecker()
}
/** The type of the value as a parameter type, or null when it is not text or a number (an element, a function...). */
function typeText(file, start, end) {
  const sf = program.getSourceFile(file)
  if (!sf) return null
  let hit = null
  const visit = (n) => {
    if (n.getStart(sf) === start && n.getEnd() === end && !ts.isExpressionStatement(n)) hit = n
    if (n.getStart(sf) <= start && n.getEnd() >= end) ts.forEachChild(n, visit)
  }
  visit(sf)
  if (!hit) return null
  const t = checker.getTypeAtLocation(hit)
  const parts = t.isUnion() ? t.types : [t]
  const set = new Set()
  for (const p of parts) {
    const f = p.flags
    if (f & ts.TypeFlags.StringLike) set.add('string')
    else if (f & ts.TypeFlags.NumberLike) set.add('number')
    else if (f & ts.TypeFlags.BooleanLike) set.add('boolean')
    else if (f & ts.TypeFlags.Undefined) set.add('undefined')
    else if (f & ts.TypeFlags.Null) set.add('null')
    else return null
  }
  return [...set].join(' | ')
}

function paramName(expr, used) {
  let base = 'valor'
  if (ts.isIdentifier(expr)) base = expr.text
  else if (ts.isPropertyAccessExpression(expr)) base = expr.name.text
  else if (ts.isElementAccessExpression(expr) && ts.isPropertyAccessExpression(expr.expression)) base = expr.expression.name.text
  else if (ts.isCallExpression(expr) && ts.isIdentifier(expr.expression)) base = expr.expression.text
  else if (ts.isNonNullExpression(expr) && ts.isPropertyAccessExpression(expr.expression)) base = expr.expression.name.text
  base = base.replace(/[^A-Za-z0-9_]/g, '') || 'valor'
  if (/^\d/.test(base) || ['default', 'class', 'new', 'delete', 'in', 'is', 'let', 'var', 'const', 'function', 'return', 'type', 'void'].includes(base)) base = `${base}_`
  let n = base, i = 2
  while (used.has(n)) n = `${base}${i++}`
  used.add(n)
  return n
}

/** One planned edit of a source file: replace [start,end) with `text`; `entry` is what goes to the catalog. */
function plan(file, src) {
  const found = scanFile(file, src)
  if (!found.length) return { edits: [], skipped: [] }
  typeProgram(file, src)
  const sf = found[0].sf
  const group = GROUP_OF(file)
  const area = AREA_OF(file)
  const edits = []
  const skipped = []
  const covered = new Set() // JsxText nodes already part of a merged sentence
  const contains = (a0, a1, n) => n.getStart(sf) >= a0 && n.getEnd() <= a1

  const stringArgs = (node) => {
    // a template or sentence with values: returns { body, params, argTexts } or null when a value cannot be moved
    return null
  }

  // 1. element children made only of text and {values}: one sentence
  const merged = []
  const visitMerge = (n) => {
    if ((ts.isJsxElement(n) || ts.isJsxFragment(n))) {
      const kids = n.children
      const textKids = kids.filter((k) => ts.isJsxText(k) && found.some((f) => f.node === k))
      const ok = kids.length > 1 && textKids.length > 0
        && kids.every((k) => (ts.isJsxText(k) || (ts.isJsxExpression(k) && k.expression && !ts.isJsxElement(k.expression) && !ts.isJsxSelfClosingElement(k.expression) && !ts.isJsxFragment(k.expression) && !(ts.isBinaryExpression(k.expression) && ['&&', '||', '??'].includes(k.expression.operatorToken.getText())) && !(ts.isConditionalExpression(k.expression) && [k.expression.whenTrue, k.expression.whenFalse].some((b) => ts.isJsxElement(b) || ts.isJsxSelfClosingElement(b) || ts.isJsxFragment(b) || ts.isParenthesizedExpression(b))))))
      if (ok && kids.some((k) => ts.isJsxExpression(k))) merged.push({ parent: n, kids })
    }
    ts.forEachChild(n, visitMerge)
  }
  visitMerge(sf)

  const candidates = found.filter((f) => !f.node.__done)
  const isInside = (node, outerStart, outerEnd) => node.getStart(sf) >= outerStart && node.getEnd() <= outerEnd

  for (const m of merged) {
    const first = m.kids[0], last = m.kids[m.kids.length - 1]
    const start = first.getStart(sf, true) === first.getFullStart() ? first.getFullStart() : first.getFullStart()
    const end = last.getEnd()
    // nested texts inside the values (not the kids' own JsxText) have to move first
    const ownText = new Set(m.kids.filter((k) => ts.isJsxText(k)))
    const inner = candidates.filter((f) => !ownText.has(f.node) && f.node.getStart(sf) >= start && f.node.getEnd() <= end)
    for (const k of ownText) covered.add(k)
    if (inner.length) { for (const k of ownText) covered.add(k); m.deferred = true; continue }
    // build the sentence
    let body = ''
    const params = []
    const argTexts = []
    const used = new Set()
    let bad = false
    for (const k of m.kids) {
      if (ts.isJsxText(k)) {
        const v = decode(jsxValue(k.text))
        if (v === null) { bad = true; break }
        body += v.replace(/\\/g, '\\\\').replace(/`/g, '\\`').replace(/\$\{/g, '\\${')
      } else {
        const e = k.expression
        if (ts.isStringLiteral(e) || ts.isNoSubstitutionTemplateLiteral(e)) { body += e.text.replace(/\\/g, '\\\\').replace(/`/g, '\\`').replace(/\$\{/g, '\\${'); continue }
        const ty = typeText(file, e.getStart(sf), e.getEnd())
        if (ty === null) { bad = 'value'; break }
        const name = paramName(e, used)
        params.push(`${name}: ${ty}`)
        argTexts.push(e.getText(sf))
        body += `\${${name}}`
      }
    }
    if (bad === 'value') { for (const k of ownText) covered.delete(k); m.fragments = true; continue }
    if (bad) { skipped.push({ line: found[0].line, why: 'unknown entity', node: first }); continue }
    if (!/\p{L}/u.test(body.replace(/\$\{[^}]*\}/g, ''))) continue
    // keep the whitespace that carries a line break outside the braces
    const raw = src.slice(start, end)
    const lead = (raw.match(/^[ \t]*\r?\n\s*/) ?? [''])[0]
    const trail = (raw.match(/\s*\r?\n[ \t]*$/) ?? [''])[0]
    edits.push({ start: start + lead.length, end: end - trail.length, kind: 'sentence', body, params, argTexts, jsx: true, group, area })
  }

  for (const f of candidates) {
    const n = f.node
    if (covered.has(n)) continue
    if (merged.some((m) => m.deferred && m.kids.some((k) => k === n))) continue
    const start = n.getStart(sf), end = n.getEnd()
    // something to move first inside this text? (a value that is itself a text)
    if (candidates.some((o) => o !== f && o.node.getStart(sf) >= start && o.node.getEnd() <= end && o.node.getStart(sf) !== start)) continue
    if (f.kind === 'jsx') {
      const v = decode(jsxValue(n.text))
      if (v === null) { skipped.push({ line: f.line, why: 'unknown entity', node: n }); continue }
      const raw = src.slice(n.getFullStart(), n.getEnd())
      const lead = (raw.match(/^[ \t]*\r?\n\s*/) ?? [''])[0]
      const trail = (raw.match(/\s*\r?\n[ \t]*$/) ?? [''])[0]
      edits.push({ start: n.getFullStart() + lead.length, end: n.getEnd() - trail.length, kind: 'text', value: v, jsx: true, group, area })
    } else if (ts.isTemplateExpression(n)) {
      const used = new Set()
      const params = []
      const argTexts = []
      let body = n.head.text.replace(/\\/g, '\\\\').replace(/`/g, '\\`').replace(/\$\{/g, '\\${')
      for (const span of n.templateSpans) {
        const e = span.expression
        const name = paramName(e, used)
        params.push(`${name}: ${typeText(file, e.getStart(sf), e.getEnd()) ?? 'string | number'}`)
        argTexts.push(e.getText(sf))
        body += `\${${name}}` + span.literal.text.replace(/\\/g, '\\\\').replace(/`/g, '\\`').replace(/\$\{/g, '\\${')
      }
      edits.push({ start, end, kind: 'sentence', body, params, argTexts, jsx: ts.isJsxAttribute(n.parent) || false, attr: ts.isJsxAttribute(n.parent), group, area })
    } else {
      edits.push({ start, end, kind: 'text', value: n.text, jsx: false, attr: ts.isJsxAttribute(n.parent), group, area })
    }
  }
  // edits must not overlap: the outer one waits for the next pass
  edits.sort((a, b) => a.start - b.start)
  const clean = []
  for (const e of edits) {
    const prev = clean[clean.length - 1]
    if (prev && e.start < prev.end) continue
    clean.push(e)
  }
  return { edits: clean, skipped }
}

function register(edit, file) {
  const groups = loadCatalog(edit.area)
  if (!groups.has(edit.group)) groups.set(edit.group, new Map())
  const entries = groups.get(edit.group)
  const src = edit.kind === 'text' ? quote(edit.value) : `(${edit.params.join(', ')}) => ${'`'}${edit.body}${'`'}`
  for (const [k, v] of entries) if (v.src === src) return k
  const key = slug(edit.kind === 'text' ? edit.value : edit.body.replace(/\$\{[^}]*\}/g, ' '), entries)
  entries.set(key, { src })
  return key
}

function importLine(file) {
  const to = path.relative(path.dirname(file), path.join(FRONT, 'src', 'texts')).replace(/\\/g, '/')
  return `import { T } from '${to.startsWith('.') ? to : `./${to}`}'`
}

function apply(file) {
  let src = fs.readFileSync(file, 'utf8')
  const eol = src.includes('\r\n') ? '\r\n' : '\n'
  let total = 0
  const skippedAll = []
  for (let pass = 0; pass < 12; pass++) {
    const { edits, skipped } = plan(file, src)
    skippedAll.push(...skipped)
    if (!edits.length) break
    for (const e of edits.slice().reverse()) {
      const key = register(e, file)
      const ref = e.kind === 'text' ? `T.${e.area}.${e.group}.${key}` : `T.${e.area}.${e.group}.${key}(${e.argTexts.join(', ')})`
      const inJsxBraces = e.jsx && !e.attr
      const isAttrString = e.attr && src[e.start] === '"' || e.attr && src[e.start] === "'"
      const text = inJsxBraces || isAttrString ? `{${ref}}` : ref
      src = src.slice(0, e.start) + text + src.slice(e.end)
      total++
    }
  }
  if (total && !/import \{ T \} from '[^']*texts'/.test(src)) {
    const imports = [...src.matchAll(/^import [^\n]*\n/gm)]
    const lastEnd = imports.length ? imports[imports.length - 1].index + imports[imports.length - 1][0].length : 0
    // multi-line imports: take the end of the last import statement
    const sf = ts.createSourceFile(file, src, ts.ScriptTarget.Latest, true)
    let at = 0
    sf.forEachChild((c) => { if (ts.isImportDeclaration(c)) at = Math.max(at, c.getEnd()) })
    const insertAt = at ? at : lastEnd
    src = src.slice(0, insertAt) + (at ? eol : '') + importLine(file) + (at ? '' : eol) + src.slice(insertAt)
  }
  return { src, total, skipped: skippedAll }
}

function writeCatalog(area) {
  const groups = catalog.get(area)
  if (!groups) return
  const lines = [`// The words the ${area} screens show (generated by tools/texts-codemod.cjs, then edited by hand: this file is the source).`,
    `// A text is changed HERE; a component never carries its own words. tools/text-scan.cjs and the test «loose texts» enforce it.`, '',
    `export const ${area}Texts = {`]
  for (const [g, entries] of groups) {
    if (!entries.size) continue
    lines.push(`  ${g}: {`)
    for (const [k, v] of entries) lines.push(`    ${k}: ${v.src},`)
    lines.push('  },')
  }
  lines.push('}', '')
  fs.mkdirSync(TEXTS_DIR, { recursive: true })
  fs.writeFileSync(path.join(TEXTS_DIR, `${area}.ts`), lines.join('\n'), 'utf8')
}

function writeIndex() {
  const areas = fs.readdirSync(TEXTS_DIR).filter((f) => f.endsWith('Texts.ts') === false && f.endsWith('.ts') && f !== 'index.ts').map((f) => f.replace(/\.ts$/, '')).sort()
  const lines = ['// The one catalog of the app\'s words. `T.<screen>.<file>.<text>`.', ...areas.map((a) => `import { ${a}Texts } from './${a}'`), '',
    'export const T = {', ...areas.map((a) => `  ${a}: ${a}Texts,`), '}', '']
  fs.writeFileSync(path.join(TEXTS_DIR, 'index.ts'), lines.join('\n'), 'utf8')
}

const wanted = sourceFiles().filter((f) => (args.file ? rel(f) === args.file : args.area ? AREA_OF(f) === args.area : false))
if (!wanted.length) { console.error('nothing selected: --area=<dir under src> or --file=src/...'); process.exit(2) }
const areas = new Set(wanted.map(AREA_OF))
// two files of one area with the same base name would share a group
const seen = new Map()
for (const f of wanted) { const g = `${AREA_OF(f)}.${GROUP_OF(f)}`; if (seen.has(g)) { console.error('group name clash:', g, rel(f), rel(seen.get(g))); process.exit(2) } seen.set(g, f) }
for (const a of areas) loadCatalog(a)
let moved = 0
for (const f of wanted) {
  const r = apply(f)
  moved += r.total
  if (r.total || r.skipped.length) console.log(`${String(r.total).padStart(4)}  ${rel(f)}${r.skipped.length ? `   (${r.skipped.length} left for hand: ${r.skipped.map((s) => s.line).join(',')})` : ''}`)
  if (APPLY && r.total) fs.writeFileSync(f, r.src, 'utf8')
}
if (APPLY) { for (const a of areas) writeCatalog(a); writeIndex() }
console.log(`${moved} texts ${APPLY ? 'moved to' : 'would move to'} the catalog`)
