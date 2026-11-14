// Every /api request must come from PHA itself: the app page open in this PC's browser, or a local program.
// Other web pages open in the same browser must never reach the API - some endpoints write (Rekordbox, decisions,
// vocal answers, downloads), and a browser executes a cross-site request even when it cannot read the answer.
//
// Three checks, all on headers the page cannot forge:
//   1. Host must be localhost / 127.0.0.1 / [::1] with this server's port. Blocks DNS rebinding (a foreign site
//      whose name was pointed at 127.0.0.1: the browser still sends that site's name as Host).
//   2. Sec-Fetch-Site (sent by Edge, Chrome and Firefox on every request) must be "same-origin" or "none" (typed
//      URL / bookmark). "cross-site" and "same-site" (e.g. another app on another localhost port) are refused.
//   3. Origin, when present, must be this server's own origin. "null" (sandboxed frames, file://) is refused.
// A request with neither Sec-Fetch-Site nor Origin is not from a web page (browsers always send one of them on
// cross-site requests): it is a local program (tests, scripts) and passes, after the Host check.
// No CORS headers are ever sent, so no foreign page can read an answer either.
import type { IncomingMessage } from 'node:http'
import type { Middleware } from './middleware'

const LOCAL_HOSTNAMES = ['localhost', '127.0.0.1', '[::1]']
export const FORBIDDEN_MESSAGE_ES = 'Pedido rechazado: no viene de la app PHA abierta en esta PC.'

export type GuardVerdict = { ok: true } | { ok: false; reason: string }

/** The port this request arrived on (the server's own port). */
function localPort(req: IncomingMessage): number | undefined {
  return req.socket?.localPort
}

export function checkLocalRequest(req: IncomingMessage): GuardVerdict {
  const port = localPort(req)
  const host = String(req.headers.host ?? '').toLowerCase()
  const allowedHosts = LOCAL_HOSTNAMES.map((h) => (port === undefined ? h : `${h}:${port}`))
  if (port === 80) allowedHosts.push(...LOCAL_HOSTNAMES)
  if (!allowedHosts.includes(host)) return { ok: false, reason: `Host no local: ${host || '(vacío)'}` }
  const site = req.headers['sec-fetch-site']
  if (site !== undefined && site !== 'same-origin' && site !== 'none') return { ok: false, reason: `Sec-Fetch-Site: ${String(site)}` }
  const origin = req.headers.origin
  if (origin !== undefined) {
    const allowedOrigins = allowedHosts.map((h) => `http://${h}`)
    if (!allowedOrigins.includes(String(origin).toLowerCase())) return { ok: false, reason: `Origin: ${String(origin)}` }
  }
  return { ok: true }
}

/** Guards /api/* (anything else passes untouched) - or every path with ``allPaths`` (PHA's own server, which also
 * serves the app and the data files). A refused request gets 403 and one console line. */
export function createRequestGuard(log: (msg: string) => void = (m) => console.warn(m), options: { allPaths?: boolean } = {}): Middleware {
  return (req, res, next) => {
    const path = (req.url ?? '').split('?')[0] ?? ''
    if (!options.allPaths && !path.startsWith('/api/')) return next()
    const verdict = checkLocalRequest(req)
    if (verdict.ok) return next()
    log(`[pha-api] rechazado ${req.method ?? '?'} ${path}: ${verdict.reason}`)
    res.statusCode = 403
    res.setHeader('Content-Type', 'application/json; charset=utf-8')
    res.end(JSON.stringify({ ok: false, error: 'FORBIDDEN_ORIGIN', message: FORBIDDEN_MESSAGE_ES }))
  }
}
