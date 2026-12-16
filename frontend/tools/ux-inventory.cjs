// UX audit inventory, generated from the source (2026-12-16). Read-only: writes JSON to output/ux_audit/.
//   node tools/ux-inventory.cjs        (from frontend/)
// Uses the lint toolchain's TypeScript (6.x): the app's TypeScript 7 has no JS API.
const fs = require('node:fs')
const path = require('node:path')
const ts = require('./lint/node_modules/typescript')

const FRONT = path.resolve(__dirname, '..')
const OUT = path.resolve(FRONT, '..', 'output', 'ux_audit')
const rel = (f) => path.relative(FRONT, f).replace(/\\/g, '/')

function walk(dir, keep, out = []) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (['node_modules', 'fixtures', 'dist', 'dist-server'].includes(e.name)) continue
    const p = path.join(dir, e.name)
    if (e.isDirectory()) walk(p, keep, out); else if (keep(p)) out.push(p)
  }
  return out
}
const sources = ['src', 'devserver', 'server', 'e2e'].flatMap((d) => walk(path.join(FRONT, d), (p) => /\.tsx?$/.test(p)))
  .concat(path.join(FRONT, 'vite.config.ts'))
const isTest = (f) => /(^|\/)(__tests__|e2e)\//.test(rel(f))
const parsed = new Map(sources.map((f) => [f, ts.createSourceFile(f, fs.readFileSync(f, 'utf8'), ts.ScriptTarget.Latest, true, f.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS)]))

// ---------- import graph ----------
function resolve(from, spec) {
  if (!spec.startsWith('.')) return null
  const base = path.resolve(path.dirname(from), spec)
  return [base, `${base}.ts`, `${base}.tsx`, path.join(base, 'index.ts'), path.join(base, 'index.tsx')].find((c) => parsed.has(c)) ?? null
}
const imports = new Map() // file -> [{ to, names: [..] | '*' }]
for (const [f, sf] of parsed) {
  const list = []
  const visit = (n) => {
    if ((ts.isImportDeclaration(n) || ts.isExportDeclaration(n)) && n.moduleSpecifier) {
      const to = resolve(f, n.moduleSpecifier.text)
      if (to) {
        const clause = ts.isImportDeclaration(n) ? n.importClause : null
        let names = '*'
        if (clause) {
          names = clause.name ? ['default'] : []
          const b = clause.namedBindings
          if (b && ts.isNamedImports(b)) names.push(...b.elements.map((e) => (e.propertyName ?? e.name).text))
          else if (b) names = '*'
        } else if (ts.isExportDeclaration(n) && n.exportClause && ts.isNamedExports(n.exportClause)) names = n.exportClause.elements.map((e) => (e.propertyName ?? e.name).text)
        list.push({ to, names })
      }
    }
    if (ts.isCallExpression(n) && n.expression.kind === ts.SyntaxKind.ImportKeyword && ts.isStringLiteral(n.arguments[0])) {
      const to = resolve(f, n.arguments[0].text)
      if (to) list.push({ to, names: '*' })
    }
    ts.forEachChild(n, visit)
  }
  visit(sf)
  imports.set(f, list)
}
function reach(roots) {
  const seen = new Set()
  const stack = roots.filter((r) => parsed.has(r))
  while (stack.length) {
    const f = stack.pop()
    if (seen.has(f)) continue
    seen.add(f)
    for (const i of imports.get(f)) stack.push(i.to)
  }
  return seen
}
const at = (p) => path.join(FRONT, p)
const product = reach([at('src/app/app-main.tsx'), at('vite.config.ts'), at('server/phaServer.ts')])
const testOnly = reach(sources.filter(isTest))
const deadModules = sources.filter((f) => !isTest(f) && !product.has(f) && !f.endsWith('.d.ts')).map((f) => ({ file: rel(f), usedByTests: testOnly.has(f) }))

// ---------- exports nobody imports ----------
const used = new Map() // file -> { prod:Set, test:Set }
for (const [f, list] of imports) {
  for (const { to, names } of list) {
    const u = used.get(to) ?? { prod: new Set(), test: new Set() }
    for (const n of names === '*' ? ['*'] : names) u[isTest(f) ? 'test' : 'prod'].add(n)
    used.set(to, u)
  }
}
const unusedExports = []
for (const [f, sf] of parsed) {
  if (isTest(f) || !product.has(f) || f.endsWith('vite.config.ts')) continue
  const u = used.get(f) ?? { prod: new Set(), test: new Set() }
  for (const st of sf.statements) {
    if (!(ts.canHaveModifiers(st) && ts.getModifiers(st)?.some((m) => m.kind === ts.SyntaxKind.ExportKeyword))) continue
    const isDefault = ts.getModifiers(st).some((m) => m.kind === ts.SyntaxKind.DefaultKeyword)
    const names = isDefault ? ['default'] : ts.isVariableStatement(st) ? st.declarationList.declarations.map((d) => d.name.getText(sf)) : st.name ? [st.name.text] : []
    const typeOnly = ts.isInterfaceDeclaration(st) || ts.isTypeAliasDeclaration(st)
    for (const name of names) {
      if (u.prod.has(name) || u.prod.has('*') || typeOnly) continue
      // referenced again inside its own file = only the `export` keyword is extra, not the code
      const inFile = (sf.text.match(new RegExp(`\\b${isDefault ? (st.name?.text ?? 'default') : name}\\b`, 'g')) ?? []).length > 1
      unusedExports.push({ file: rel(f), name, inFile, usedByTests: u.test.has(name) || u.test.has('*') })
    }
  }
}

// ---------- screens: which nav section reaches each component file ----------
const SCREENS = {
  Biblioteca: 'src/library/LibraryView.tsx', Descubrir: 'src/discover/DiscoverView.tsx', Preparar: 'src/prepare/PrepareView.tsx',
  Ajustes: 'src/settings/SettingsView.tsx', Entrenamiento: 'src/mix-trainer/MixTrainerApp.tsx',
}
const screenFiles = Object.fromEntries(Object.entries(SCREENS).map(([s, p]) => [s, reach([at(p)])]))
const screensOf = (f) => {
  const s = Object.keys(SCREENS).filter((k) => screenFiles[k].has(f))
  return s.length ? s : ['Marco (menú y barras)']
}

// ---------- controls, visible texts, endpoints ----------
const EVENT = /^on(Click|Change|Input|Submit|KeyDown|PointerDown|MouseDown|DoubleClick|Drop|Wheel)$/
const NATIVE = new Set(['button', 'input', 'select', 'textarea', 'a'])
const TEXT_ATTR = new Set(['title', 'placeholder', 'aria-label', 'alt', 'label', 'subtitle', 'description', 'hint', 'message', 'confirmLabel', 'emptyText'])
const controls = []
const texts = []
const calls = []
const lineOf = (sf, n) => sf.getLineAndCharacterOfPosition(n.getStart(sf)).line + 1
const squash = (s) => s.replace(/\s+/g, ' ').trim()
const wordy = (s) => /\p{L}{2,}/u.test(s)

function labelOf(sf, node) {
  const out = []
  const visit = (n) => {
    if (ts.isJsxText(n)) { if (squash(n.text)) out.push(squash(n.text)) }
    else if (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)) { if (wordy(n.text) || /[^\w\s]/.test(n.text)) out.push(squash(n.text)) }
    else if (ts.isTemplateExpression(n)) out.push(squash(n.getText(sf).slice(1, -1)))
    else if (ts.isJsxExpression(n) && n.expression && (ts.isIdentifier(n.expression) || ts.isPropertyAccessExpression(n.expression))) out.push(`{${n.expression.getText(sf)}}`)
    else if (!ts.isJsxAttribute(n)) ts.forEachChild(n, visit)
  }
  if (ts.isJsxElement(node)) node.children.forEach(visit)
  return squash(out.join(' ')).slice(0, 90)
}

for (const [f, sf] of parsed) {
  if (isTest(f) || !product.has(f)) continue
  const front = rel(f).startsWith('src/')
  const visit = (n) => {
    if (front && (ts.isJsxElement(n) || ts.isJsxSelfClosingElement(n))) {
      const open = ts.isJsxElement(n) ? n.openingElement : n
      const tag = open.tagName.getText(sf)
      const attrs = {}
      for (const a of open.attributes.properties) {
        if (!ts.isJsxAttribute(a)) continue
        const v = a.initializer
        attrs[a.name.getText(sf)] = !v ? 'true' : ts.isStringLiteral(v) ? v.text : squash(v.getText(sf).slice(1, -1))
      }
      const events = Object.keys(attrs).filter((k) => EVENT.test(k))
      const intrinsic = /^[a-z]/.test(tag)
      // native controls, and any plain element that reacts to the pointer or keyboard
      if (intrinsic && (NATIVE.has(tag) || events.length)) {
        const label = labelOf(sf, n) || attrs['aria-label'] || attrs.title || attrs.placeholder || ''
        controls.push({
          file: rel(f), line: lineOf(sf, n), screens: screensOf(f), tag, type: attrs.type, label: squash(label).slice(0, 90),
          handler: events.map((e) => `${e}=${attrs[e].slice(0, 60)}`).join(' '), data: Object.keys(attrs).filter((k) => k.startsWith('data-')),
          disabled: attrs.disabled?.slice(0, 60), href: attrs.href,
        })
      }
    }
    if (front) {
      let text = null
      if (ts.isJsxText(n)) text = n.text
      else if ((ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n) || ts.isTemplateHead(n) || ts.isTemplateMiddle(n) || ts.isTemplateTail(n))) {
        const p = n.parent
        const isImport = ts.isImportDeclaration(p) || ts.isExportDeclaration(p) || ts.isLiteralTypeNode(p)
        const attr = ts.isJsxAttribute(p) ? p.name.getText(sf) : null
        // a sentence (has a space and starts like prose, or has Spanish marks) or a text-bearing attribute
        if (!isImport && (attr ? TEXT_ATTR.has(attr) : /[¿¡áéíóúñ«»…]|^\p{Lu}\p{Ll}+|\p{Ll}{2,} \p{Ll}{2,}/u.test(n.text) && !/^[\w.-]+\(|px|solid |rgba?\(|oklch|ease|^var\(|^\d/.test(n.text))) text = n.text
      }
      if (text && wordy(text)) texts.push({ file: rel(f), line: lineOf(sf, n), screens: screensOf(f), text: squash(text) })
    }
    if (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n) || ts.isTemplateExpression(n)) {
      const raw = ts.isTemplateExpression(n) ? n.head.text + n.templateSpans.map((s) => `*${s.literal.text}`).join('') : n.text
      const m = /^\/(api|subsonic-proxy|library-api)[\w\-/*.]*/.exec(raw)
      if (m) calls.push({ file: rel(f), line: lineOf(sf, n), path: m[0].replace(/\*+$/, ''), side: front ? 'front' : 'server' })
    }
    ts.forEachChild(n, visit)
  }
  visit(sf)
}

// which controls have something in the tests that names them
const e2e = sources.filter((f) => rel(f).startsWith('e2e/')).map((f) => fs.readFileSync(f, 'utf8')).join('\n')
for (const c of controls) {
  const words = c.label.replace(/\{[^}]*\}/g, '').split('·')[0].trim()
  c.namedInE2E = c.data.some((d) => e2e.includes(d)) || (words.length >= 4 && e2e.includes(words.slice(0, 24)))
}

fs.mkdirSync(OUT, { recursive: true })
const write = (name, value) => fs.writeFileSync(path.join(OUT, name), JSON.stringify(value, null, 1))
write('controls.json', controls)
write('texts.json', texts)
write('endpoints.json', calls)
write('dead_ts.json', { deadModules, unusedExports })
console.log(JSON.stringify({ files: sources.filter((f) => !isTest(f)).length, controls: controls.length, controlsNamedInE2E: controls.filter((c) => c.namedInE2E).length, texts: texts.length, endpointRefs: calls.length, deadModules: deadModules.length, unusedExports: unusedExports.length }))
