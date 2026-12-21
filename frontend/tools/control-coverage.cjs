// Which controls did no browser test ever touch? After a full run against a sandbox served with PHA_TRACE_CONTROLS:
//   node tools/control-coverage.cjs [frontend folder that was served, default this one]
// Ids are file:line:column, so the folder must hold the same sources the run served.
const fs = require('node:fs')
const path = require('node:path')
const { controlsIn, parse } = require('./control-trace.cjs')

const FRONT = path.resolve(__dirname, '..')
const served = path.resolve(process.argv[2] ?? FRONT)
const touched = new Set(fs.readFileSync(path.join(FRONT, 'e2e', 'controls-exercised.txt'), 'utf8').split('\n').filter(Boolean))
const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(path.join(d, e.name)) : e.name.endsWith('.tsx') ? [path.join(d, e.name)] : []))

let total = 0
const missing = []
for (const f of walk(path.join(served, 'src'))) {
  const rel = path.relative(served, f).replace(/\\/g, '/')
  const sf = parse(f, fs.readFileSync(f, 'utf8'))
  for (const c of controlsIn(sf, rel)) {
    total++
    if (!touched.has(c.id)) missing.push(`${c.id}\t<${c.tag}>\t${c.events.map((e) => `${e}=${c.attrs[e].slice(0, 60)}`).join(' ')}`)
  }
}
console.log(missing.join('\n'))
console.log(`${total - missing.length} of ${total} controls touched by a browser test`)
if (missing.length) process.exitCode = 1 // a control no browser test touches fails the check
