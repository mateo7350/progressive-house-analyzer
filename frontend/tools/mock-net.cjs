// Preloaded (node --require) into the SANDBOX server only: simulates the external network so a test run never reaches
// Bandcamp (or anything else outside this machine). Every fetch / http(s) request to a non-local host is answered with a
// small canned response and the host is appended to <sandbox>/blocked_network.log - the evidence that nothing real was hit.
const fs = require('node:fs')
const path = require('node:path')
const http = require('node:http')
const https = require('node:https')

const LOG = path.join(process.env.PHA_SANDBOX_DIR || process.cwd(), 'blocked_network.log')
const LOCAL = new Set(['localhost', '127.0.0.1', '::1', '[::1]'])
const note = (kind, host, p) => { try { fs.appendFileSync(LOG, `${new Date().toISOString()} ${kind} ${host}${p}\n`) } catch { /* best effort */ } }

function canned(u) {
  const p = u.pathname
  if (p.includes('get_web')) return { type: 'application/json', body: JSON.stringify({ items: [] }) }
  if (p.endsWith('/music') || p.includes('/album/') || p.includes('/track/')) return { type: 'text/html', body: '<html><head></head><body></body></html>' }
  return { type: 'application/json', body: '{}' }
}

const realFetch = globalThis.fetch
globalThis.fetch = async (input, init) => {
  const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
  let u
  try { u = new URL(url, 'http://localhost') } catch { return realFetch(input, init) }
  if (LOCAL.has(u.hostname)) return realFetch(input, init)
  note('fetch', u.host, u.pathname)
  const c = canned(u)
  return new Response(c.body, { status: 200, headers: { 'content-type': c.type } })
}

for (const mod of [http, https]) {
  const real = mod.request
  const wrap = (...args) => {
    const first = args[0]
    const host = typeof first === 'string' ? new URL(first).hostname : first instanceof URL ? first.hostname : (first && (first.hostname || first.host)) || 'localhost'
    if (LOCAL.has(String(host).replace(/:\d+$/, ''))) return real.apply(mod, args)
    note('request', String(host), '')
    throw new Error(`mock-net: outbound request to ${host} blocked in the test sandbox`)
  }
  mod.request = wrap
  mod.get = (...args) => { const r = wrap(...args); r.end(); return r }
}
