// What counts as a control, and the two things built on it:
//  - tools/ux-inventory.cjs and e2e list every control of the source with the same ids;
//  - in the SANDBOX server only (PHA_TRACE_CONTROLS = this file), a vite plugin marks each control with data-ctl, so
//    the browser tests can record which ones a real event reached (e2e/fixtures.ts).
// Uses the lint toolchain's TypeScript (6.x): the app's TypeScript 7 has no JS API.
const fs = require('node:fs')
const path = require('node:path')
const ts = require('./lint/node_modules/typescript')

const EVENT = /^on(Click|Change|Input|Submit|KeyDown|PointerDown|MouseDown|DoubleClick|Drop|Wheel)$/
const NATIVE = new Set(['button', 'input', 'select', 'textarea', 'a'])

const parse = (file, code) => ts.createSourceFile(file, code, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)

/** Every native control, and any plain element that reacts to the pointer or keyboard. */
function controlsIn(sf, rel) {
  const found = []
  const visit = (n) => {
    if (ts.isJsxElement(n) || ts.isJsxSelfClosingElement(n)) {
      const open = ts.isJsxElement(n) ? n.openingElement : n
      const tag = open.tagName.getText(sf)
      const attrs = {}
      for (const a of open.attributes.properties) {
        if (!ts.isJsxAttribute(a)) continue
        const v = a.initializer
        attrs[a.name.getText(sf)] = !v ? 'true' : ts.isStringLiteral(v) ? v.text : v.getText(sf).slice(1, -1).replace(/\s+/g, ' ').trim()
      }
      const events = Object.keys(attrs).filter((k) => EVENT.test(k))
      if (/^[a-z]/.test(tag) && (NATIVE.has(tag) || events.length)) {
        const pos = sf.getLineAndCharacterOfPosition(open.getStart(sf))
        found.push({ id: `${rel}:${pos.line + 1}:${pos.character + 1}`, node: n, open, tag, attrs, events, line: pos.line + 1 })
      }
    }
    ts.forEachChild(n, visit)
  }
  visit(sf)
  return found
}

function plugin() {
  return {
    name: 'pha-trace-controls',
    enforce: 'pre',
    transform(code, id) {
      const file = id.split('?')[0].replace(/\\/g, '/')
      const at = file.indexOf('/frontend/src/')
      if (at < 0 || !file.endsWith('.tsx')) return null
      let out = code
      const found = controlsIn(parse(file, code), file.slice(at + '/frontend/'.length))
      for (const c of found.sort((a, b) => b.open.tagName.end - a.open.tagName.end)) out = `${out.slice(0, c.open.tagName.end)} data-ctl="${c.id}"${out.slice(c.open.tagName.end)}`
      return { code: out, map: null }
    },
  }
}

module.exports = plugin
module.exports.controlsIn = controlsIn
module.exports.parse = parse

// `node tools/control-trace.cjs` prints the controls of src/ with what each one says and does.
if (require.main === module) {
  const front = path.resolve(__dirname, '..')
  const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(path.join(d, e.name)) : e.name.endsWith('.tsx') ? [path.join(d, e.name)] : []))
  for (const f of walk(path.join(front, 'src'))) {
    const rel = path.relative(front, f).replace(/\\/g, '/')
    const sf = parse(f, fs.readFileSync(f, 'utf8'))
    for (const c of controlsIn(sf, rel)) {
      const text = ts.isJsxElement(c.node) ? c.node.children.map((x) => x.getText(sf)).join(' ').replace(/\s+/g, ' ').trim().slice(0, 60) : ''
      console.log(`${c.id}\t<${c.tag}>\t${text || c.attrs.title || c.attrs['aria-label'] || c.attrs.placeholder || ''}\t${c.events.map((e) => `${e}=${c.attrs[e].slice(0, 50)}`).join(' ')}`)
    }
  }
}
