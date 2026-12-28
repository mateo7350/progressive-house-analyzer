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

// <sandbox>/mock_net.json, when present, makes the fake Bandcamp answer slowly and with releases: {"delayMs": 600,
// "releases": 24, "run": "x"}. It is read on every request, so a test turns it on and off without a restart.
function slow() {
  try { return JSON.parse(fs.readFileSync(path.join(path.dirname(LOG), 'mock_net.json'), 'utf8')) } catch { return null }
}

function canned(u, opts) {
  const p = u.pathname
  if (opts?.releases && p.includes('get_web')) {
    const first = Number(u.searchParams.get('p') || 0) * opts.releases * 2 + (u.searchParams.get('s') === 'top' ? opts.releases : 0)
    const items = Array.from({ length: opts.releases }, (_, i) => ({ id: first + i, type: 'a', primary_text: `Lento ${opts.run} ${first + i}`, secondary_text: 'Artista', url_hints: { subdomain: `lento${first + i}`, slug: `disco-${opts.run}`, item_type: 'a' } }))
    return { type: 'application/json', body: JSON.stringify({ items }) }
  }
  if (opts?.releases && p.includes('/album/')) {
    const tralbum = JSON.stringify({ current: { title: `Lento ${u.host}`, minimum_price: 0 }, artist: 'Artista', trackinfo: [] }).replace(/"/g, '&quot;')
    return { type: 'text/html', body: `<html><head></head><body><div data-tralbum="${tralbum}"></div><a class="tag" href="x">progressive house</a></body></html>` }
  }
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
  const opts = slow()
  if (opts?.delayMs) await new Promise((r) => setTimeout(r, opts.delayMs))
  const c = canned(u, opts)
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
