// PHA's own server: replaces the Vite dev server for daily use (not wired to iniciar_pha.bat yet). It serves
//   - /api/*       the very same handlers Vite mounts (devserver/phaApi.ts), protections included;
//   - the app      from frontend/dist/ (npm run build): app.html revalidated, hashed assets/ cached for a year;
//   - data files   from frontend/public/ IN PLACE (never copied), revalidated.
// Safety: listens on 127.0.0.1 only; every request (not only /api) must pass requestGuard's same-origin checks; it
// never sends CORS headers nor answers preflights, so no other web page can use or read it.
// Start: node dist-server/server/phaServer.js [--port N] [--open]   (npm start). Port: --port, else PHA_PORT from
// frontend/.env.local, else 5173 (the address the browser already keeps the app's saved data under). If the port is
// taken: by PHA -> "already open" (and --open opens the browser there); by another program -> a clear message naming
// it (name + process id), and nothing is touched. Closing (Ctrl+C, the window, a signal): stops accepting requests,
// closes the long-lived Python process, and exits - forced after 5 s at most.
import { execFile, spawn } from 'node:child_process'
import { createServer, request as httpRequest, type Server } from 'node:http'
import { connect } from 'node:net'
import type { Socket } from 'node:net'
import { join } from 'node:path'
import type { Middleware } from '../devserver/middleware'
import { FRONTEND_DIR } from '../devserver/paths'
import { chainMiddlewares, createPhaApi, PHA_IDENTITY_PATH, type PhaApi } from '../devserver/phaApi'
import { createRequestGuard } from '../devserver/requestGuard'
import { loadEnvLikeVite } from './envFile'
import { createStaticHandler, IMMUTABLE_CACHE, REVALIDATE_CACHE } from './staticFiles'

export const DEFAULT_PORT = 5173
export const HOST = '127.0.0.1'
export const SHUTDOWN_TIMEOUT_MS = 5000

export class PortInUseError extends Error {
  constructor(readonly port: number, readonly pha: boolean, readonly owner: { pid: number; name: string } | null) {
    super(pha
      ? `La app PHA ya está abierta en el puerto ${port}.`
      : `El puerto ${port} lo está usando otro programa${owner ? `: ${owner.name} (proceso ${owner.pid})` : ''}. ` +
        'Cerralo, o elegí otro puerto con PHA_PORT en frontend/.env.local. No toqué nada.')
  }
}

/** Is something listening on ``port`` (IPv4 or IPv6 loopback - Vite listens on ::1), and is it PHA? */
export async function probePort(port: number): Promise<{ inUse: boolean; pha: boolean }> {
  for (const host of ['127.0.0.1', '::1']) {
    const open = await new Promise<boolean>((resolve) => {
      const s = connect({ host, port })
      const done = (v: boolean) => { s.destroy(); resolve(v) }
      s.setTimeout(1000, () => done(false))
      s.once('connect', () => done(true))
      s.once('error', () => done(false))
    })
    if (!open) continue
    const pha = await new Promise<boolean>((resolve) => {
      // one-off connection (no keep-alive pool): the probe never leaves a socket open on the other side
      const req = httpRequest({ host, port, path: PHA_IDENTITY_PATH, timeout: 2000, agent: false, headers: { connection: 'close' } }, (res) => {
        let body = ''
        res.setEncoding('utf8')
        res.on('data', (c) => (body += c))
        res.on('end', () => { try { resolve((JSON.parse(body) as { app?: string }).app === 'pha') } catch { resolve(false) } })
      })
      req.on('timeout', () => { req.destroy(); resolve(false) })
      req.on('error', () => resolve(false))
      req.end()
    })
    return { inUse: true, pha }
  }
  return { inUse: false, pha: false }
}

/** Which process listens on ``port`` (Windows: netstat + tasklist), or null if unknown. */
export function describePortOwner(port: number): Promise<{ pid: number; name: string } | null> {
  if (process.platform !== 'win32') return Promise.resolve(null)
  return new Promise((resolve) => {
    execFile('netstat', ['-ano', '-p', 'TCP'], { windowsHide: true }, (err, out) => {
      const netstat6 = new Promise<string>((r) => execFile('netstat', ['-ano', '-p', 'TCPv6'], { windowsHide: true }, (e, o) => r(e ? '' : String(o))))
      void netstat6.then((out6) => {
        const line = `${err ? '' : String(out)}\n${out6}`.split(/\r?\n/).find((l) => /LISTENING/i.test(l) && new RegExp(`[:\\]]${port}\\s`).test(l))
        const pid = line ? Number(line.trim().split(/\s+/).pop()) : NaN
        if (!Number.isFinite(pid)) return resolve(null)
        execFile('tasklist', ['/FI', `PID eq ${pid}`, '/FO', 'CSV', '/NH'], { windowsHide: true }, (e2, o2) => {
          const name = e2 ? '' : (String(o2).match(/^"([^"]+)"/m)?.[1] ?? '')
          resolve({ pid, name: name || 'desconocido' })
        })
      })
    })
  })
}

/** The whole request pipeline: guard (every path) -> no CORS preflights -> "/" -> API -> app -> data files -> 404. */
export function createPhaHandler(api: PhaApi, distDir: string, publicDir: string, log: (m: string) => void): Middleware {
  return chainMiddlewares([
    createRequestGuard(log, { allPaths: true }),
    (req, res, next) => {
      if (req.method !== 'OPTIONS') return next()
      res.statusCode = 405 // no preflight is ever answered: other origins get no permission of any kind
      res.setHeader('Allow', 'GET, HEAD, POST')
      res.end()
    },
    (req, res, next) => {
      if ((req.url ?? '').split('?')[0] !== '/') return next()
      res.statusCode = 302
      res.setHeader('Location', '/app.html')
      res.end()
    },
    api.handle,
    createStaticHandler(distDir, { cacheControl: (rel) => (rel.startsWith('assets/') ? IMMUTABLE_CACHE : REVALIDATE_CACHE) }),
    createStaticHandler(publicDir, { cacheControl: () => REVALIDATE_CACHE }),
  ])
}

export interface PhaServerOptions {
  port?: number
  distDir?: string
  publicDir?: string
  /** Built on demand (after the port check) from ``apiOptions`` unless given (tests). */
  api?: PhaApi
  apiOptions?: Parameters<typeof createPhaApi>[0]
  log?: (m: string) => void
}

export interface RunningPhaServer {
  port: number
  url: string
  server: Server
  /** Stops accepting requests, closes the API (the long-lived Python process); open connections are cut after 5 s. */
  close: () => Promise<void>
}

export async function startPhaServer(options: PhaServerOptions = {}): Promise<RunningPhaServer> {
  const port = options.port ?? DEFAULT_PORT
  const log = options.log ?? ((m: string) => console.log(m))
  if (port !== 0) {
    const probe = await probePort(port)
    if (probe.inUse) throw new PortInUseError(port, probe.pha, probe.pha ? null : await describePortOwner(port))
  }
  const api = options.api ?? createPhaApi({ ...options.apiOptions, mode: 'server' })
  const handler = createPhaHandler(api, options.distDir ?? join(FRONTEND_DIR, 'dist'), options.publicDir ?? join(FRONTEND_DIR, 'public'), (m) => log(m))
  const sockets = new Set<Socket>()
  const server = createServer((req, res) => {
    const setHeader = res.setHeader.bind(res)
    res.setHeader = ((name: string, value: number | string | readonly string[]) => {
      if (/^access-control-/i.test(name)) return res // never grant other origins anything
      return setHeader(name, value)
    }) as typeof res.setHeader
    void handler(req, res, (err?: unknown) => {
      if (res.headersSent) return void res.end()
      res.statusCode = err ? 500 : 404
      res.setHeader('Content-Type', 'text/plain; charset=utf-8')
      res.end(err ? 'Error interno.' : 'No encontrado.')
      if (err) log(`[pha-server] error: ${String(err)}`)
    })
  })
  server.on('connection', (s) => { sockets.add(s); s.once('close', () => sockets.delete(s)) })
  await new Promise<void>((resolve, reject) => {
    server.once('error', reject)
    server.listen({ port, host: HOST, exclusive: true }, () => { server.off('error', reject); resolve() })
  })
  const actual = (server.address() as { port: number }).port
  let closing: Promise<void> | null = null
  const close = () => (closing ??= (async () => {
    const closed = new Promise<void>((r) => server.close(() => r()))
    server.closeIdleConnections()
    const forced = new Promise<void>((r) => setTimeout(() => { for (const s of sockets) s.destroy(); r() }, SHUTDOWN_TIMEOUT_MS).unref())
    await Promise.all([Promise.race([closed, forced]), api.close()])
  })())
  return { port: actual, url: `http://localhost:${actual}/app.html`, server, close }
}

export function openBrowser(url: string): void {
  if (process.platform === 'win32') spawn('cmd', ['/c', 'start', '', url], { detached: true, stdio: 'ignore', windowsHide: true }).unref()
  else spawn(process.platform === 'darwin' ? 'open' : 'xdg-open', [url], { detached: true, stdio: 'ignore' }).unref()
}

async function main(argv: string[]): Promise<number> {
  process.chdir(FRONTEND_DIR) // devserver/localConfig.ts keeps its settings under ./.local, as under Vite
  const env = loadEnvLikeVite('production', FRONTEND_DIR)
  const argPort = argv.includes('--port') ? Number(argv[argv.indexOf('--port') + 1]) : NaN
  const port = Number.isInteger(argPort) && argPort > 0 ? argPort : Number(env.PHA_PORT) || DEFAULT_PORT
  const open = argv.includes('--open')
  let running: RunningPhaServer
  try {
    running = await startPhaServer({
      port,
      apiOptions: {
        subsonicCreds: { username: env.BANDCAMP_SUBSONIC_USERNAME || '', password: env.BANDCAMP_SUBSONIC_PASSWORD || '' },
        pythonWorkers: env.PHA_PYTHON_WORKERS,
        // 2026-10-14: same env-driven test-only override as vite.config.ts - see phaApi.ts's PhaApiOptions
        // docstring for why this exists at all. Unset by default, real production behavior.
        sendToRekordboxDbPath: env.PHA_SEND_TO_REKORDBOX_DB_PATH || undefined,
        sendToRekordboxRegistryPath: env.PHA_SEND_TO_REKORDBOX_REGISTRY_PATH || undefined,
        sendToRekordboxConfigPath: env.PHA_SEND_TO_REKORDBOX_CONFIG_PATH || undefined,
      },
    })
  } catch (err) {
    if (err instanceof PortInUseError) {
      console.log(err.message)
      if (err.pha) {
        const url = `http://localhost:${port}/app.html`
        console.log(`Abrila en ${url}`)
        if (open) openBrowser(url)
        return 0
      }
      return 1
    }
    throw err
  }
  console.log(`PHA lista en ${running.url} (solo en esta PC). Para cerrarla, cerrá esta ventana.`)
  if (open) openBrowser(running.url)
  let stopping = false
  const stop = (why: string) => {
    if (stopping) return
    stopping = true
    console.log(`Cerrando PHA (${why})...`)
    setTimeout(() => process.exit(0), SHUTDOWN_TIMEOUT_MS) // never hang: forced after 5 s
    void running.close().then(() => process.exit(0), () => process.exit(0))
  }
  for (const sig of ['SIGINT', 'SIGTERM', 'SIGHUP', 'SIGBREAK'] as const) process.on(sig, () => stop(sig))
  return -1 // keep running
}

if (require.main === module) {
  main(process.argv.slice(2)).then((code) => { if (code >= 0) process.exit(code) }, (err) => {
    console.error(`No pude iniciar PHA: ${String(err)}`)
    process.exit(1)
  })
}
