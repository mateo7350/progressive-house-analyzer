// Local dev-only proxy for Bandcamp's public, unauthenticated endpoints.
//
// WHY THIS EXISTS (confirmed, not assumed): both
// https://bandcamp.com/api/discover/3/get_web and a plain Bandcamp
// track/album page were checked directly for an Access-Control-Allow-Origin
// header from a `http://localhost:5173` Origin - neither sends one (see
// docs/BANDCAMP_INTEGRATION_RESEARCH_V1.md §9/§11). That means a browser
// fetch() from the app would be blocked by CORS regardless of how the
// request is built - this is not a workaround for a frontend bug, it's the
// only way to reach a same-origin-restricted public endpoint from a
// localhost dev server. Node has no CORS restriction, so this plugin makes
// the request server-side and returns already-shaped JSON to the browser.
//
// Scope (deliberately minimal): two read-only passthrough/parse routes.
// Nothing here logs in, checks out, claims, or downloads anything - it only
// ever GETs public pages, exactly like a browser loading them once. This
// file is entirely separate from the Python Analyzer/legacy pipeline - it
// only runs inside Vite's own dev server process.
import type { Plugin } from 'vite'
import type { Middleware } from './middleware'
import { createWriteStream, existsSync, mkdirSync, mkdtempSync, readdirSync, rmSync, copyFileSync, statSync, writeFileSync, readFileSync } from 'node:fs'
import { join, extname, basename } from 'node:path'
import { tmpdir } from 'node:os'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import { randomUUID } from 'node:crypto'
import { Readable } from 'node:stream'
import { pipeline } from 'node:stream/promises'
import * as subsonic from './subsonicClient'
import type { SubsonicCredentials } from './subsonicClient'
import { readLocalConfig, writeLocalConfig, DEFAULT_CONFIG_DIR } from './localConfig'
import { listPlaylists, getActivePlaylist, createPlaylist, setActivePlaylist, playlistsDir, PlaylistError } from './downloadPlaylists'
import { cleanTag, stripArtistPrefix, tagDownloadedFile, finalizeDownload, validateRatingAndColor } from './downloadFinalize'
import { registerImportedTrack, ImportRegistrationConflictError } from './registryWriter'
import { REPO_ROOT } from './paths'

const ROOT = REPO_ROOT
export const TRACK_REGISTRY_PATH = join(ROOT, 'data', 'track_registry.json')

const execFileAsync = promisify(execFile)

export const BANDCAMP_ORIGIN = 'https://bandcamp.com'
export const USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'

// ---- Rate limit handling + short-lived cache for the 3 read-only upstream
// routes below (discover/tralbum/discography) ----
//
// WHY: confirmed live this session that a real Bandcamp 429 during a real
// search produced the exact same empty result a true no-match search
// would - the frontend had no way to tell them apart. Two independent,
// deliberately small mitigations, both server-side (this process only,
// no persistence):
//
// 1. One bounded retry on 429 with a short delay - not aggressive polling,
//    a single second attempt, then the real status is forwarded as-is so
//    the frontend can show "Bandcamp rate limited this request" instead of
//    silently treating it as zero results.
// 2. A short TTL in-memory cache keyed by the exact upstream URL (for the
//    tralbum route, that URL param IS the canonical Bandcamp release page
//    URL, satisfying "Key: canonical Bandcamp URL"). This is what lets a
//    repeated Search / Find Free Matches click, or the deep-search loop
//    revisiting the same seed discography, skip re-fetching metadata that
//    was already fetched a few minutes ago - it does not make the deep
//    search itself any less bounded, it just avoids paying for the same
//    request twice.
const CACHE_TTL_MS = 10 * 60 * 1000 // 10 minutes: long enough that clicking
// Search/Find Free Matches a few times in one sitting doesn't re-hit
// Bandcamp for the same URL, short enough that a real price/tag edit on
// Bandcamp's side still shows up within the same session.
const RETRY_DELAY_MS = 1200

interface CacheEntry {
  status: number
  body: string
}
const upstreamCache = new Map<string, { entry: CacheEntry; expiresAt: number }>()

export function getCached(key: string): CacheEntry | null {
  const hit = upstreamCache.get(key)
  if (!hit) return null
  if (Date.now() > hit.expiresAt) {
    upstreamCache.delete(key)
    return null
  }
  return hit.entry
}

export function setCached(key: string, entry: CacheEntry) {
  if (entry.status !== 200) return // only cache genuine successes, never 429/5xx
  upstreamCache.set(key, { entry, expiresAt: Date.now() + CACHE_TTL_MS })
}

export async function fetchWithOneRetry(url: string | URL, init?: RequestInit): Promise<Response> {
  const res = await fetch(url, init)
  if (res.status !== 429) return res
  await new Promise((r) => setTimeout(r, RETRY_DELAY_MS))
  return fetch(url, init)
}

function readJsonBody(req: import('node:http').IncomingMessage): Promise<Record<string, unknown>> {
  return new Promise((resolve, reject) => {
    let body = ''
    req.on('data', (chunk) => (body += chunk))
    req.on('end', () => {
      try {
        resolve(body ? JSON.parse(body) : {})
      } catch (err) {
        reject(err)
      }
    })
    req.on('error', reject)
  })
}

// Filesystem-safe filename - strips characters invalid on Windows/most
// filesystems, collapses whitespace, caps length. Never overwrites: if the
// resolved name already exists in the target directory, a " (2)", " (3)",
// ... suffix is appended until a free name is found.
function safeFilename(artist: string, title: string, ext: string): string {
  const clean = (s: string) =>
    s
      .replace(/[<>:"/\\|?*\x00-\x1f]/g, '')
      .trim()
      .replace(/\s+/g, ' ')
      .slice(0, 120)
  return `${clean(artist)} - ${clean(title)}.${ext.replace(/^\./, '')}`
}

function resolveNonCollidingPath(dir: string, filename: string): string {
  const dot = filename.lastIndexOf('.')
  const base = dot > 0 ? filename.slice(0, dot) : filename
  const ext = dot > 0 ? filename.slice(dot) : ''
  let candidate = join(dir, filename)
  let n = 2
  while (existsSync(candidate)) {
    candidate = join(dir, `${base} (${n})${ext}`)
    n += 1
  }
  return candidate
}

function decodeHtmlEntities(s: string): string {
  return s
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
}

export function extractDataAttr(html: string, attr: string): unknown | null {
  const re = new RegExp(`data-${attr}="([^"]*)"`)
  const m = html.match(re)
  if (!m) return null
  try {
    return JSON.parse(decodeHtmlEntities(m[1]))
  } catch {
    return null
  }
}

// Release tags (confirmed real, static HTML, no JS needed - see
// docs/BANDCAMP_DISCOVERY_RELEVANCE_RESEARCH notes from this session):
// <a class="tag" href="https://bandcamp.com/discover/<slug>?...">label text</a>
// Extracted from the SAME html already fetched for tralbum - no second request.
export function extractTags(html: string): string[] {
  const re = /<a class="tag" href="[^"]*"\s*>\s*([^<]*)<\/a>/g
  const tags: string[] = []
  let m: RegExpExecArray | null
  while ((m = re.exec(html))) {
    tags.push(decodeHtmlEntities(m[1]).trim())
  }
  return tags
}

// Discography link extraction for a band/label's own /music page - used
// only for the fixed, human-approved seed list (Simon Vuarambon, Bedrock,
// Moments), never for arbitrary crawling.
export function extractDiscographyUrls(html: string, origin: string): string[] {
  const re = /href="(\/(?:album|track)\/[^"?#]+)"/g
  const paths = new Set<string>()
  let m: RegExpExecArray | null
  while ((m = re.exec(html))) {
    paths.add(m[1])
  }
  return Array.from(paths).map((p) => origin + p)
}

// ---- Manual Bandcamp download import (FREE_NYP $0 path) ----
//
// WHY THIS EXISTS: confirmed this session that Bandcamp's own UI requires
// the user to type "0" into the name-your-price box by hand - there is no
// $0 checkout URL and no API that adds a $0 NYP release to Bandcamp
// Collection, so Subsonic (which only sees Collection) structurally cannot
// see these releases. This route lets the user hand PHA the file they
// already downloaded from Bandcamp by hand - it never touches Bandcamp
// itself.
//
// Real Bandcamp free-download format (documented Bandcamp behavior, not
// re-verified live this session since that would require completing a
// real $0 checkout): a single-track download delivers one audio file in
// the format the user picked (MP3 V0/320, FLAC, AAC, Ogg Vorbis, ALAC,
// WAV, AIFF); a multi-track release (EP/album) delivers a ZIP containing
// one audio file per track plus cover art and sometimes a text file. This
// route handles both: a direct audio file is validated and moved as-is; a
// .zip is extracted (via Windows' built-in bsdtar, confirmed on this
// machine at C:\Windows\System32\tar.exe - GNU tar from Git does NOT
// understand .zip, so the full path is used deliberately rather than
// relying on PATH order) and only files with a recognized audio extension
// are kept - artwork/text/anything else inside the zip is ignored, not
// imported.
const AUDIO_EXTS = new Set(['mp3', 'wav', 'flac', 'aac', 'm4a', 'ogg', 'oga', 'aiff', 'aif', 'alac', 'wma'])
const BSDTAR = 'C:\\Windows\\System32\\tar.exe'

function readRawBody(req: import('node:http').IncomingMessage, destPath: string): Promise<number> {
  return pipeline(req, createWriteStream(destPath)).then(() => statSync(destPath).size)
}

function listFilesRecursive(dir: string): string[] {
  const out: string[] = []
  for (const entry of readdirSync(dir, { withFileTypes: true, recursive: true } as never) as unknown as Array<{ name: string; parentPath?: string; path?: string; isFile: () => boolean }>) {
    if (!entry.isFile()) continue
    const parent = entry.parentPath ?? entry.path ?? dir
    out.push(join(parent, entry.name))
  }
  return out
}

interface ImportMetadata {
  sourceUrl: string
  title: string
  artist: string
  release: string
  pricingStatus: string
  rating: string
  color: string
  comment: string
}

function writeSidecar(audioPath: string, meta: ImportMetadata) {
  const sidecarPath = `${audioPath}.pha.json`
  writeFileSync(
    sidecarPath,
    JSON.stringify(
      {
        ...meta,
        acquisition: 'MANUAL_BANDCAMP_DOWNLOAD',
        workflowStatus: 'READY_FOR_PREPARE',
        importedAt: new Date().toISOString(),
      },
      null,
      2,
    ),
    'utf-8',
  )
  return sidecarPath
}

// ---- New Official Library scan (PREPARE ingestion) ----
//
// WHY THIS EXISTS: PREPARE needs to show tracks that were imported from
// Bandcamp (the manual $0 import flow, and future Subsonic downloads) -
// those live as real files in newOfficialLibraryPath with a `.pha.json`
// sidecar written alongside each one (see the /import route above). A
// browser can't list an arbitrary filesystem path itself, so this is a
// read-only directory scan done server-side, same pattern as every other
// filesystem-touching route in this file. It only ever reads - never
// writes, moves, or deletes anything here.
interface LibrarySidecar {
  sourceUrl?: string
  title?: string
  artist?: string
  release?: string
  pricingStatus?: string
  rating?: string
  color?: string
  comment?: string
  acquisition?: string
  workflowStatus?: string
  importedAt?: string
}

interface ScannedTrack {
  audioPath: string
  sidecarPath: string
  sidecar: LibrarySidecar
}

interface ScanInvalidEntry {
  path: string
  reason: 'missing_sidecar' | 'orphaned_sidecar' | 'invalid_json' | 'duplicate_audio_path'
}

function scanNewOfficialLibrary(libraryPath: string): { filesFound: number; tracks: ScannedTrack[]; invalid: ScanInvalidEntry[] } {
  const entries = readdirSync(libraryPath, { withFileTypes: true }).filter((e) => e.isFile())
  const filesFound = entries.length
  const byName = new Set(entries.map((e) => e.name))
  const tracks: ScannedTrack[] = []
  const invalid: ScanInvalidEntry[] = []
  const seenAudioPaths = new Set<string>()

  for (const entry of entries) {
    const name = entry.name
    if (name.endsWith('.pha.json')) {
      // Orphaned sidecar: its target audio file no longer exists (e.g. the
      // audio was moved/deleted by hand outside PHA).
      const audioName = name.slice(0, -'.pha.json'.length)
      if (!byName.has(audioName)) {
        invalid.push({ path: join(libraryPath, name), reason: 'orphaned_sidecar' })
      }
      continue
    }
    const ext = extname(name).slice(1).toLowerCase()
    if (!AUDIO_EXTS.has(ext)) continue // not audio, not a sidecar - ignore silently (e.g. stray files)

    const audioPath = join(libraryPath, name)
    const normalized = audioPath.toLowerCase()
    if (seenAudioPaths.has(normalized)) {
      invalid.push({ path: audioPath, reason: 'duplicate_audio_path' })
      continue
    }
    seenAudioPaths.add(normalized)

    const sidecarName = `${name}.pha.json`
    if (!byName.has(sidecarName)) {
      invalid.push({ path: audioPath, reason: 'missing_sidecar' })
      continue
    }
    const sidecarPath = join(libraryPath, sidecarName)
    try {
      const sidecar = JSON.parse(readFileSync(sidecarPath, 'utf-8')) as LibrarySidecar
      tracks.push({ audioPath, sidecarPath, sidecar })
    } catch {
      invalid.push({ path: sidecarPath, reason: 'invalid_json' })
    }
  }

  return { filesFound, tracks, invalid }
}

// Everything the Settings "Download Playlist" section needs in one shape.
function playlistState() {
  return { directory: playlistsDir(DEFAULT_CONFIG_DIR), playlists: listPlaylists(DEFAULT_CONFIG_DIR), active: getActivePlaylist(DEFAULT_CONFIG_DIR) }
}

/** This plugin's request handler, independent of Vite: devserver/phaApi.ts chains it with the others, for the
 * Vite dev server and for PHA's own server alike. */
export function createBandcampProxyApi(subsonicCreds: SubsonicCredentials = { username: '', password: '' }): Middleware {
  return async (req, res, next) => {
    if (!req.url) return next()
    const reqUrl = new URL(req.url, 'http://localhost')
    const sendJson = (status: number, body: unknown) => {
      res.statusCode = status
      res.setHeader('Content-Type', 'application/json')
      res.end(JSON.stringify(body))
    }

    if (reqUrl.pathname === '/api/bandcamp-proxy/discover') {
      const target = new URL('/api/discover/3/get_web', BANDCAMP_ORIGIN)
      for (const key of ['s', 'g', 'p', 'f', 'w']) {
        const v = reqUrl.searchParams.get(key)
        if (v != null) target.searchParams.set(key, v)
      }
      const cacheKey = target.toString()
      const cached = getCached(cacheKey)
      if (cached) {
        res.statusCode = cached.status
        res.setHeader('Content-Type', 'application/json')
        res.end(cached.body)
        return
      }
      try {
        const upstream = await fetchWithOneRetry(target, { headers: { 'User-Agent': USER_AGENT } })
        const body = await upstream.text()
        setCached(cacheKey, { status: upstream.status, body })
        res.statusCode = upstream.status
        res.setHeader('Content-Type', 'application/json')
        res.end(body)
      } catch (err) {
        res.statusCode = 502
        res.setHeader('Content-Type', 'application/json')
        res.end(JSON.stringify({ error: 'bandcamp_discover_fetch_failed', message: String(err) }))
      }
      return
    }

    if (reqUrl.pathname === '/api/bandcamp-proxy/tralbum') {
      const pageUrl = reqUrl.searchParams.get('url')
      if (!pageUrl || !pageUrl.includes('.bandcamp.com')) {
        res.statusCode = 400
        res.end(JSON.stringify({ error: 'invalid_or_missing_url' }))
        return
      }
      // Cache key is the canonical Bandcamp release URL itself (the
      // `url` param), as specified - this is what lets repeated
      // searches / the deep-search loop skip re-fetching the same
      // release's metadata/pricing/tags within the TTL.
      const cached = getCached(pageUrl)
      if (cached) {
        res.statusCode = cached.status
        res.setHeader('Content-Type', 'application/json')
        res.end(cached.body)
        return
      }
      try {
        const upstream = await fetchWithOneRetry(pageUrl, { headers: { 'User-Agent': USER_AGENT } })
        if (upstream.status === 429) {
          res.statusCode = 429
          res.setHeader('Content-Type', 'application/json')
          res.end(JSON.stringify({ error: 'bandcamp_rate_limited' }))
          return
        }
        const html = await upstream.text()
        const tralbum = extractDataAttr(html, 'tralbum')
        const tags = extractTags(html)
        const body = JSON.stringify({ tralbum, tags })
        setCached(pageUrl, { status: 200, body })
        res.statusCode = 200
        res.setHeader('Content-Type', 'application/json')
        res.end(body)
      } catch (err) {
        res.statusCode = 502
        res.setHeader('Content-Type', 'application/json')
        res.end(JSON.stringify({ error: 'bandcamp_tralbum_fetch_failed', message: String(err) }))
      }
      return
    }

    if (reqUrl.pathname === '/api/bandcamp-proxy/discography') {
      const bandUrl = reqUrl.searchParams.get('bandUrl')
      if (!bandUrl || !bandUrl.includes('.bandcamp.com')) {
        res.statusCode = 400
        res.end(JSON.stringify({ error: 'invalid_or_missing_bandUrl' }))
        return
      }
      const cached = getCached(bandUrl)
      if (cached) {
        res.statusCode = cached.status
        res.setHeader('Content-Type', 'application/json')
        res.end(cached.body)
        return
      }
      try {
        const origin = new URL(bandUrl).origin
        const upstream = await fetchWithOneRetry(new URL('/music', origin), { headers: { 'User-Agent': USER_AGENT } })
        if (upstream.status === 429) {
          res.statusCode = 429
          res.setHeader('Content-Type', 'application/json')
          res.end(JSON.stringify({ error: 'bandcamp_rate_limited' }))
          return
        }
        const html = await upstream.text()
        const releaseUrls = extractDiscographyUrls(html, origin)
        const body = JSON.stringify({ releaseUrls })
        setCached(bandUrl, { status: 200, body })
        res.statusCode = 200
        res.setHeader('Content-Type', 'application/json')
        res.end(body)
      } catch (err) {
        res.statusCode = 502
        res.setHeader('Content-Type', 'application/json')
        res.end(JSON.stringify({ error: 'bandcamp_discography_fetch_failed', message: String(err) }))
      }
      return
    }

    // ---- Subsonic / collection (owned music) routes ----
    // Credentials are read from server-side config (subsonicCreds,
    // loaded from frontend/.env.local via vite.config.ts) and NEVER
    // included in any response body below.

    if (reqUrl.pathname === '/api/bandcamp-proxy/subsonic/status') {
      sendJson(200, { configured: subsonic.isConfigured(subsonicCreds) })
      return
    }

    if (reqUrl.pathname === '/api/bandcamp-proxy/subsonic/ping') {
      const result = await subsonic.ping(subsonicCreds)
      sendJson(result.ok ? 200 : 502, result)
      return
    }

    if (reqUrl.pathname === '/api/bandcamp-proxy/subsonic/collection') {
      const result = await subsonic.getAlbumList2(subsonicCreds)
      if (!result.ok) {
        sendJson(502, result)
        return
      }
      const data = result.data as { albumList2?: { album?: unknown } }
      const raw = data.albumList2?.album
      const list = Array.isArray(raw) ? raw : raw ? [raw] : []
      const albums = (list as Array<Record<string, unknown>>).map((a) => ({
        id: String(a.id),
        title: String(a.name ?? a.title ?? ''),
        artist: String(a.artist ?? ''),
        songCount: Number(a.songCount ?? 0),
      }))
      sendJson(200, { albums })
      return
    }

    if (reqUrl.pathname === '/api/bandcamp-proxy/subsonic/match') {
      const artist = reqUrl.searchParams.get('artist') || ''
      const title = reqUrl.searchParams.get('title') || ''
      if (!artist && !title) {
        sendJson(400, { error: 'missing_artist_or_title' })
        return
      }
      const result = await subsonic.search3(subsonicCreds, artist || title)
      if (!result.ok) {
        sendJson(502, { status: 'UNKNOWN', ...result })
        return
      }
      const data = result.data as { searchResult3?: { album?: unknown } }
      const raw = data.searchResult3?.album
      const list = Array.isArray(raw) ? raw : raw ? [raw] : []
      const norm = (s: string) => s.trim().toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()
      const match = (list as Array<Record<string, unknown>>).find((a) => {
        const aArtist = norm(String(a.artist ?? ''))
        const aTitle = norm(String(a.name ?? a.title ?? ''))
        return (artist && aArtist === norm(artist)) || (title && aTitle === norm(title))
      })
      sendJson(200, { status: match ? 'YES' : 'NO', matchedAlbumId: match ? String(match.id) : undefined })
      return
    }

    if (reqUrl.pathname === '/api/bandcamp-proxy/subsonic/album-songs') {
      const albumId = reqUrl.searchParams.get('albumId')
      if (!albumId) {
        sendJson(400, { error: 'missing_albumId' })
        return
      }
      const result = await subsonic.getAlbum(subsonicCreds, albumId)
      if (!result.ok) {
        sendJson(502, result)
        return
      }
      const data = result.data as { album?: { song?: unknown } }
      const raw = data.album?.song
      const list = Array.isArray(raw) ? raw : raw ? [raw] : []
      const songs = (list as Array<Record<string, unknown>>).map((s) => ({
        id: String(s.id),
        title: String(s.title ?? ''),
        artist: String(s.artist ?? ''),
        album: String(s.album ?? ''),
        suffix: String(s.suffix ?? 'mp3'),
        size: Number(s.size ?? 0),
      }))
      sendJson(200, { songs })
      return
    }

    if (reqUrl.pathname === '/api/bandcamp-proxy/subsonic/download' && req.method === 'POST') {
      let body: Record<string, unknown>
      try {
        body = await readJsonBody(req)
      } catch {
        sendJson(400, { error: 'invalid_json_body' })
        return
      }
      const songId = String(body.songId ?? '')
      const artist = String(body.artist ?? 'Unknown Artist')
      const title = String(body.title ?? 'Untitled')
      const suffix = String(body.suffix ?? 'mp3')
      if (!songId) {
        sendJson(400, { error: 'missing_songId' })
        return
      }
      const { newOfficialLibraryPath } = readLocalConfig()
      if (!newOfficialLibraryPath) {
        sendJson(400, { error: 'new_official_library_path_not_configured' })
        return
      }
      try {
        if (!existsSync(newOfficialLibraryPath)) mkdirSync(newOfficialLibraryPath, { recursive: true })
      } catch (err) {
        sendJson(500, { error: `cannot_create_library_path: ${String(err)}` })
        return
      }
      const dl = await subsonic.downloadSong(subsonicCreds, songId)
      if (!dl.ok) {
        sendJson(502, dl)
        return
      }
      const filename = safeFilename(artist, title, suffix)
      const destPath = resolveNonCollidingPath(newOfficialLibraryPath, filename)
      try {
        // Node's fetch Response.body is a web ReadableStream - convert
        // to a Node stream to pipe into the file without buffering the
        // whole (potentially large, original-quality) file in memory.
        const nodeStream = Readable.fromWeb(dl.response.body as never)
        await pipeline(nodeStream, createWriteStream(destPath))
      } catch (err) {
        sendJson(500, { error: `write_failed: ${String(err)}` })
        return
      }
      // Once the file is safely on disk (downloadFinalize.ts): write
      // Artist/Title into the WAV from the Bandcamp metadata Subsonic gave
      // us for this song (never from the file name), then append it to the
      // active Download Playlist. Both are additive to the response - a
      // failure in either never fails the download.
      const { metadata, playlist } = finalizeDownload(DEFAULT_CONFIG_DIR, destPath, { artist: cleanTag(body.artist), title: cleanTag(body.title) }, `${artist} - ${title}`)
      sendJson(200, { audioPath: destPath, metadata, playlist })
      return
    }

    if (reqUrl.pathname === '/api/bandcamp-proxy/import' && req.method === 'POST') {
      const decode = (h: string | string[] | undefined) => (typeof h === 'string' ? decodeURIComponent(h) : '')
      const originalFilename = decode(req.headers['x-pha-filename'])
      // Raw Bandcamp values from Discover (meta.* below gets placeholders
      // like 'Unknown Artist' when empty - those must never become tags).
      // Some releases store the track's own title as "<artist> - <title>"
      // (the artist typed it that way on Bandcamp) - stripped once, before
      // it is used for either the filename or the WAV tag, so neither one
      // ends up with the artist twice (downloadFinalize.stripArtistPrefix).
      const rawArtist = decode(req.headers['x-pha-artist'])
      const cleanTitle = stripArtistPrefix(decode(req.headers['x-pha-title']), rawArtist)
      const tagArtist = cleanTag(rawArtist)
      const tagTitle = cleanTag(cleanTitle)
      const meta: ImportMetadata = {
        sourceUrl: decode(req.headers['x-pha-source-url']),
        title: cleanTitle || 'Untitled',
        artist: rawArtist || 'Unknown Artist',
        release: decode(req.headers['x-pha-release']),
        pricingStatus: decode(req.headers['x-pha-pricing-status']),
        rating: decode(req.headers['x-pha-rating']),
        color: decode(req.headers['x-pha-color']),
        comment: decode(req.headers['x-pha-comment']),
      }
      const ext = extname(originalFilename).slice(1).toLowerCase()
      const isZip = ext === 'zip'
      if (!isZip && !AUDIO_EXTS.has(ext)) {
        sendJson(400, { error: 'unsupported_file_type', ext })
        return
      }
      // Rating and color are mandatory for every Discover import (2026-10-07, Fase 1 point 1): the client already
      // disables "Import Downloaded File" until both are chosen - this is defense in depth, same as every other
      // server-side mirror of a client-side rule in this file, never the only check.
      const ratingColor = validateRatingAndColor(meta.rating, meta.color)
      if (!ratingColor.ok) {
        sendJson(400, { error: ratingColor.error, message: ratingColor.message })
        return
      }
      const ratingNum = ratingColor.rating
      const { newOfficialLibraryPath, rekordboxTargetPlaylistName } = readLocalConfig()
      if (!newOfficialLibraryPath) {
        sendJson(400, { error: 'new_official_library_path_not_configured' })
        return
      }
      try {
        if (!existsSync(newOfficialLibraryPath)) mkdirSync(newOfficialLibraryPath, { recursive: true })
      } catch (err) {
        sendJson(500, { error: `cannot_create_library_path: ${String(err)}` })
        return
      }

      const stagingDir = mkdtempSync(join(tmpdir(), 'pha-import-'))
      try {
        const stagedPath = join(stagingDir, `upload-${randomUUID()}.${ext || 'bin'}`)
        let size: number
        try {
          size = await readRawBody(req, stagedPath)
        } catch (err) {
          sendJson(500, { error: `upload_stream_failed: ${String(err)}` })
          return
        }
        if (size === 0) {
          sendJson(400, { error: 'empty_file' })
          return
        }

        // 2026-10-07 (Discover "Fase 2" point 2): the .m3u8 Download Playlist is no longer touched here - the
        // target Rekordbox playlist for this import is whatever Settings has saved (rekordboxTargetPlaylistName),
        // already passed into registerOne() below as discover_classification.playlist_name. Old .m3u8 files are
        // left exactly as they are (never deleted); playlists_readonly.py's grouping falls back to reading them
        // for any track that predates this change, so nothing already tracked there disappears.
        const results: Array<{
          audioPath: string
          sidecarPath: string
          registry: { registryTrackId: string; created: boolean } | { error: string }
          metadata: ReturnType<typeof tagDownloadedFile>
        }> = []

        // R4: register-on-import. Called only after the audio file AND
        // its sidecar are both already written to disk - a track that
        // never got this far (upload/extract/write failure) never gets
        // a Registry entry (docs/TRACK_REGISTRY_V1_DESIGN.md section
        // 16's "IMPORT FAILS before audio exists -> no registry entry"
        // rule). A Registry write failure here is reported per-file in
        // the response but never undoes the already-successful audio
        // import - the file and its sidecar stay exactly as written.
        async function registerOne(destPath: string): Promise<{ registryTrackId: string; created: boolean } | { error: string }> {
          try {
            const { entry, created } = await registerImportedTrack({
              sourcePlatform: 'bandcamp',
              ingestMethod: 'bandcamp_import',
              sourceUrl: meta.sourceUrl,
              currentAudioPath: destPath,
              title: meta.title || null,
              artist: meta.artist || null,
              rating: ratingNum,
              color: meta.color,
              playlistName: rekordboxTargetPlaylistName || null,
            })
            return { registryTrackId: entry.registry_track_id, created }
          } catch (err) {
            if (err instanceof ImportRegistrationConflictError) return { error: err.message }
            return { error: `registry_registration_failed: ${String(err)}` }
          }
        }

        if (isZip) {
          const extractDir = join(stagingDir, 'extracted')
          mkdirSync(extractDir, { recursive: true })
          try {
            await execFileAsync(BSDTAR, ['-xf', stagedPath, '-C', extractDir])
          } catch (err) {
            sendJson(500, { error: `zip_extract_failed: ${String(err)}` })
            return
          }
          const audioFiles = listFilesRecursive(extractDir).filter((p) => AUDIO_EXTS.has(extname(p).slice(1).toLowerCase()))
          if (audioFiles.length === 0) {
            sendJson(400, { error: 'zip_contained_no_audio_files' })
            return
          }
          const multi = audioFiles.length > 1
          for (const src of audioFiles) {
            const srcExt = extname(src).slice(1).toLowerCase()
            const trackLabel = multi ? `${meta.title} - ${basename(src, extname(src))}` : meta.title
            const filename = safeFilename(meta.artist, trackLabel, srcExt)
            const destPath = resolveNonCollidingPath(newOfficialLibraryPath, filename)
            copyFileSync(src, destPath)
            const sidecarPath = writeSidecar(destPath, meta)
            // Tag BEFORE registering, so the Registry sees the final file.
            // A multi-track zip has no per-track Bandcamp title here (file
            // names are not a source), so only the release artist is
            // written for those.
            const metadata = tagDownloadedFile(destPath, { artist: tagArtist, title: multi ? '' : tagTitle })
            results.push({ audioPath: destPath, sidecarPath, metadata, registry: await registerOne(destPath) })
          }
        } else {
          const filename = safeFilename(meta.artist, meta.title, ext)
          const destPath = resolveNonCollidingPath(newOfficialLibraryPath, filename)
          copyFileSync(stagedPath, destPath)
          const sidecarPath = writeSidecar(destPath, meta)
          const metadata = tagDownloadedFile(destPath, { artist: tagArtist, title: tagTitle })
          results.push({ audioPath: destPath, sidecarPath, metadata, registry: await registerOne(destPath) })
        }

        sendJson(200, { files: results, acquisition: 'MANUAL_BANDCAMP_DOWNLOAD', workflowStatus: 'READY_FOR_PREPARE' })
      } finally {
        try {
          rmSync(stagingDir, { recursive: true, force: true })
        } catch {
          // best-effort cleanup of the OS temp staging dir; leaving a
          // stray temp file behind is not worth failing the request over
        }
      }
      return
    }

    if (reqUrl.pathname === '/api/bandcamp-proxy/library-scan' && req.method === 'GET') {
      const { newOfficialLibraryPath } = readLocalConfig()
      if (!newOfficialLibraryPath) {
        sendJson(200, { configured: false, libraryPath: null, filesFound: 0, tracks: [], invalid: [] })
        return
      }
      if (!existsSync(newOfficialLibraryPath)) {
        // Configured but the folder doesn't exist yet (e.g. nothing
        // imported since Settings was set) - not an error, just empty.
        sendJson(200, { configured: true, libraryPath: newOfficialLibraryPath, filesFound: 0, tracks: [], invalid: [] })
        return
      }
      try {
        const scan = scanNewOfficialLibrary(newOfficialLibraryPath)
        sendJson(200, { configured: true, libraryPath: newOfficialLibraryPath, ...scan })
      } catch (err) {
        sendJson(500, { error: `library_scan_failed: ${String(err)}` })
      }
      return
    }

    // ---- Download Playlists ("tandas") - see downloadPlaylists.ts ----

    if (reqUrl.pathname === '/api/bandcamp-proxy/playlists' && req.method === 'GET') {
      sendJson(200, playlistState())
      return
    }

    if (reqUrl.pathname === '/api/bandcamp-proxy/playlists' && req.method === 'POST') {
      let body: Record<string, unknown>
      try {
        body = await readJsonBody(req)
      } catch {
        sendJson(400, { error: 'invalid_json_body' })
        return
      }
      try {
        const created = createPlaylist(DEFAULT_CONFIG_DIR, String(body.name ?? ''))
        sendJson(200, { created, ...playlistState() })
      } catch (err) {
        if (err instanceof PlaylistError) sendJson(err.code === 'already_exists' ? 409 : 400, { error: err.code, message: err.message })
        else sendJson(500, { error: `playlist_create_failed: ${String(err)}` })
      }
      return
    }

    if (reqUrl.pathname === '/api/bandcamp-proxy/playlists/active' && req.method === 'POST') {
      let body: Record<string, unknown>
      try {
        body = await readJsonBody(req)
      } catch {
        sendJson(400, { error: 'invalid_json_body' })
        return
      }
      try {
        setActivePlaylist(DEFAULT_CONFIG_DIR, typeof body.id === 'string' ? body.id : null)
        sendJson(200, playlistState())
      } catch (err) {
        if (err instanceof PlaylistError) sendJson(404, { error: err.code, message: err.message })
        else sendJson(500, { error: `playlist_select_failed: ${String(err)}` })
      }
      return
    }

    // ---- Local config (newOfficialLibraryPath only, for V1) ----

    if (reqUrl.pathname === '/api/bandcamp-proxy/config' && req.method === 'GET') {
      sendJson(200, readLocalConfig())
      return
    }

    if (reqUrl.pathname === '/api/bandcamp-proxy/config' && req.method === 'POST') {
      let body: Record<string, unknown>
      try {
        body = await readJsonBody(req)
      } catch {
        sendJson(400, { error: 'invalid_json_body' })
        return
      }
      const patch: { newOfficialLibraryPath?: string; rekordboxTargetPlaylistName?: string; rekordboxTargetFolderName?: string | null } = {}
      if (typeof body.newOfficialLibraryPath === 'string') patch.newOfficialLibraryPath = body.newOfficialLibraryPath
      if (typeof body.rekordboxTargetPlaylistName === 'string') patch.rekordboxTargetPlaylistName = body.rekordboxTargetPlaylistName
      if (typeof body.rekordboxTargetFolderName === 'string' || body.rekordboxTargetFolderName === null) patch.rekordboxTargetFolderName = body.rekordboxTargetFolderName
      sendJson(200, writeLocalConfig(patch))
      return
    }

    next()
  }
}

export function bandcampProxyPlugin(subsonicCreds: SubsonicCredentials = { username: '', password: '' }): Plugin {
  return {
    name: 'bandcamp-dev-proxy',
    configureServer(server) {
      server.middlewares.use(createBandcampProxyApi(subsonicCreds))
    },
  }
}
