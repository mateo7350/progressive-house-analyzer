// Static files for PHA's own server: the built app (frontend/dist/) and the data files served in place from
// frontend/public/ (never copied). GET/HEAD only, streamed (never loaded whole into memory), with:
// - path safety: the decoded path must stay inside the root folder (".." segments, backslashes, drive letters, NUL
//   and symlinks/junctions that lead outside are refused); hidden names (starting with ".") and directories (no
//   listings) are never served - they fall through to "not found";
// - Range (one range: "a-b", "a-", "-n") -> 206, an impossible one -> 416; several ranges or a malformed header ->
//   the whole file (allowed by RFC 9110);
// - Content-Type from the extension; ETag/Last-Modified with 304 revalidation; Cache-Control given per root.
import { createReadStream, promises as fsp } from 'node:fs'
import type { ServerResponse } from 'node:http'
import { extname, isAbsolute, relative, resolve, sep } from 'node:path'
import type { Middleware } from '../devserver/middleware'

export const CONTENT_TYPES: Record<string, string> = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.map': 'application/json; charset=utf-8',
  '.txt': 'text/plain; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
  '.gif': 'image/gif', '.webp': 'image/webp', '.ico': 'image/x-icon', '.woff': 'font/woff', '.woff2': 'font/woff2',
  '.wav': 'audio/wav', '.mp3': 'audio/mpeg', '.flac': 'audio/flac', '.ogg': 'audio/ogg', '.m4a': 'audio/mp4', '.aac': 'audio/aac',
  '.aif': 'audio/aiff', '.aiff': 'audio/aiff',
}

/** Built files carry a content hash in their name (assets/app-CVDg_Mih.js): they can be cached for a year. */
export const IMMUTABLE_CACHE = 'public, max-age=31536000, immutable'
/** Everything else: the browser may keep it, but must ask again each time (answered 304 when unchanged). */
export const REVALIDATE_CACHE = 'no-cache'

export type ByteRange = { start: number; end: number } | 'whole' | 'unsatisfiable'

export function parseByteRange(header: string | undefined, size: number): ByteRange {
  if (!header) return 'whole'
  const m = /^bytes=(\d*)-(\d*)$/.exec(header.trim())
  if (!m || (m[1] === '' && m[2] === '')) return 'whole' // malformed, or several ranges: serve the whole file
  if (m[1] === '') {
    const suffix = Number(m[2]) // "-n": the last n bytes
    if (suffix === 0 || size === 0) return 'unsatisfiable'
    return { start: Math.max(0, size - suffix), end: size - 1 }
  }
  const start = Number(m[1])
  const end = m[2] === '' ? size - 1 : Math.min(Number(m[2]), size - 1)
  if (start >= size || end < start) return 'unsatisfiable'
  return { start, end }
}

/** The file ``urlPath`` names inside ``root``, or null if it must not be served (see the rules above). */
export async function resolveSafe(root: string, urlPath: string): Promise<string | null> {
  let decoded: string
  try {
    decoded = decodeURIComponent(urlPath)
  } catch {
    return null
  }
  if (decoded.includes('\0') || decoded.includes('\\') || /^\/?[a-zA-Z]:/.test(decoded)) return null
  const parts = decoded.split('/').filter((p) => p !== '')
  if (parts.some((p) => p === '..' || p === '.' || p.startsWith('.'))) return null
  const rootAbs = resolve(root)
  const target = resolve(rootAbs, ...parts)
  const rel = relative(rootAbs, target)
  if (rel === '' || rel.startsWith('..') || isAbsolute(rel)) return null
  try {
    const [realRoot, realTarget] = await Promise.all([fsp.realpath(rootAbs), fsp.realpath(target)])
    const realRel = relative(realRoot, realTarget)
    if (realRel.startsWith('..') || isAbsolute(realRel) || realRel.split(sep).some((p) => p.startsWith('.'))) return null
    const st = await fsp.stat(realTarget)
    return st.isFile() ? realTarget : null
  } catch {
    return null
  }
}

function etagFor(size: number, mtimeMs: number): string {
  return `W/"${size.toString(16)}-${Math.floor(mtimeMs).toString(16)}"`
}

/** Serves files under ``root`` for URLs starting with ``prefix`` (default "/"); anything else, or a file that is not
 * there / not allowed, falls through to next(). */
export function createStaticHandler(root: string, options: { cacheControl: (relPath: string) => string; prefix?: string }): Middleware {
  const prefix = options.prefix ?? '/'
  return async (req, res, next) => {
    if (req.method !== 'GET' && req.method !== 'HEAD') return next()
    const urlPath = (req.url ?? '').split('?')[0] ?? ''
    if (!urlPath.startsWith(prefix)) return next()
    const file = await resolveSafe(root, urlPath.slice(prefix.length - 1))
    if (!file) return next()
    const st = await fsp.stat(file)
    const etag = etagFor(st.size, st.mtimeMs)
    const relPath = relative(resolve(root), file).split(sep).join('/')
    res.setHeader('Content-Type', CONTENT_TYPES[extname(file).toLowerCase()] ?? 'application/octet-stream')
    res.setHeader('Cache-Control', options.cacheControl(relPath))
    res.setHeader('ETag', etag)
    res.setHeader('Last-Modified', st.mtime.toUTCString())
    res.setHeader('Accept-Ranges', 'bytes')
    res.setHeader('X-Content-Type-Options', 'nosniff')
    const inm = req.headers['if-none-match']
    if (inm && inm.split(',').map((s) => s.trim()).includes(etag)) {
      res.statusCode = 304
      res.end()
      return
    }
    const range = parseByteRange(req.headers.range, st.size)
    if (range === 'unsatisfiable') {
      res.statusCode = 416
      res.setHeader('Content-Range', `bytes */${st.size}`)
      res.end()
      return
    }
    const { start, end } = range === 'whole' ? { start: 0, end: st.size - 1 } : range
    res.statusCode = range === 'whole' ? 200 : 206
    if (range !== 'whole') res.setHeader('Content-Range', `bytes ${start}-${end}/${st.size}`)
    res.setHeader('Content-Length', String(Math.max(0, end - start + 1)))
    if (req.method === 'HEAD' || st.size === 0) {
      res.end()
      return
    }
    pipeFile(file, start, end, res)
  }
}

function pipeFile(file: string, start: number, end: number, res: ServerResponse) {
  const stream = createReadStream(file, { start, end })
  stream.on('error', () => res.destroy())
  res.on('close', () => stream.destroy())
  stream.pipe(res)
}
