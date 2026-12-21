// Minimal Bandcamp Subsonic/OpenSubsonic client - server-side only (runs
// inside Vite's dev server Node process, never in the browser bundle).
//
// CONFIRMED THIS SESSION (real, unauthenticated probe requests - safe,
// standard Subsonic liveness/error behavior, no credentials guessed or
// used):
//   - Base URL: https://bandcamp.com/api/subsonic/rest/<method>.view
//   - `ping.view` responds 200 OK regardless of credentials (per the
//     Subsonic spec, ping is a liveness/version check, not an auth check):
//     {"subsonic-response":{"status":"ok","version":"1.16.1",
//      "type":"BandcampServer","serverVersion":"1.0","openSubsonic":true}}
//   - Every DATA method tried (getMusicFolders, getArtists,
//     getOpenSubsonicExtensions, getLicense) returned a bare HTTP 500 with
//     an EMPTY body when given invalid credentials - not the standard
//     Subsonic {"status":"failed","error":{...}} JSON the spec describes.
//     This client treats a non-200 response as an auth/server failure and
//     never assumes a clean JSON error body is always present.
//   - Auth scheme: standard Subsonic token auth (RFC-documented, version
//     >=1.13.0): token = md5(password + salt), salt is a random string
//     sent alongside it - the password itself is never sent in the clear.
//
// Real Subsonic method NAMES are used as-is (not invented) - see
// https://www.subsonic.org/pages/api.jsp. Which specific fields Bandcamp
// populates on getAlbumList2/getAlbum/search3/download for real data was
// NOT verified (no credentials available this session - see the "STOP"
// note in the final report). This client calls the methods exactly as the
// public Subsonic spec/OpenSubsonic defines them; if Bandcamp's real
// response shapes differ, the mapping layer (bandcampCollectionProvider.ts)
// is where that gets adjusted, not here.
import { createHash, randomBytes } from 'node:crypto'
import { T } from '../src/texts'

export interface SubsonicCredentials {
  username: string
  password: string
}

const SUBSONIC_BASE = 'https://bandcamp.com/api/subsonic/rest'
const API_VERSION = '1.16.1' // matches what Bandcamp's own ping response reported
const CLIENT_NAME = 'PHA'

export function isConfigured(creds: SubsonicCredentials): boolean {
  return !!creds.username && !!creds.password
}

function buildAuthParams(creds: SubsonicCredentials): URLSearchParams {
  const salt = randomBytes(6).toString('hex')
  const token = createHash('md5').update(creds.password + salt).digest('hex')
  return new URLSearchParams({ u: creds.username, t: token, s: salt, v: API_VERSION, c: CLIENT_NAME, f: 'json' })
}

export type SubsonicResult<T> = { ok: true; data: T } | { ok: false; error: string; status?: number }

async function callSubsonic<T = unknown>(method: string, creds: SubsonicCredentials, extraParams?: Record<string, string>): Promise<SubsonicResult<T>> {
  if (!isConfigured(creds)) return { ok: false, error: 'not_configured' }
  const params = buildAuthParams(creds)
  if (extraParams) for (const [k, v] of Object.entries(extraParams)) params.set(k, v)
  const url = `${SUBSONIC_BASE}/${method}.view?${params.toString()}`
  let res: Response
  try {
    res = await fetch(url, { headers: { 'User-Agent': 'PHA/0.1' } })
  } catch (err) {
    return { ok: false, error: `network_error: ${redact(String(err), creds)}` }
  }
  if (!res.ok) {
    // Confirmed: Bandcamp returns a bare 500 with empty body on bad auth
    // for data methods (ping alone tolerates it) - not a clean error JSON.
    return { ok: false, error: 'auth_failed_or_server_error', status: res.status }
  }
  const payload = (await res.json().catch(() => null)) as unknown
  const sub = (payload as Record<string, unknown> | null)?.['subsonic-response'] as Record<string, unknown> | undefined
  if (!sub) return { ok: false, error: 'invalid_response' }
  if (sub.status !== 'ok') {
    const err = sub.error as { message?: string } | undefined
    return { ok: false, error: err?.message ? redact(err.message, creds) : 'subsonic_error' }
  }
  return { ok: true, data: sub as T }
}

/** Error text may quote the request URL (whose query carries u=<user>, t=<token>, s=<salt>) or echo the user name:
 * blank all of it before anything leaves this module for the browser. */
export function redact(text: string, creds: SubsonicCredentials): string {
  let out = text.replace(/([?&](?:u|t|s|p)=)[^&\s"')]*/gi, '$1***')
  for (const secret of [creds.username, creds.password]) if (secret) out = out.split(secret).join('***')
  return out
}

export function ping(creds: SubsonicCredentials) {
  return callSubsonic('ping', creds)
}

/** Album-level collection listing - one call, used for the lightweight
 * "Refresh Collection" action and for owned-release matching. Song-level
 * detail (needed to actually download) is fetched on demand per album via
 * getAlbum(), not eagerly for the whole library. */
export function getAlbumList2(creds: SubsonicCredentials, size = 500) {
  return callSubsonic('getAlbumList2', creds, { type: 'alphabeticalByArtist', size: String(size) })
}

export function search3(creds: SubsonicCredentials, query: string) {
  return callSubsonic('search3', creds, { query })
}

export function getAlbum(creds: SubsonicCredentials, albumId: string) {
  return callSubsonic('getAlbum', creds, { id: albumId })
}

/** Real file, original quality/format - per the Subsonic spec, `download`
 * (unlike `stream`) never transcodes/downsamples. Returns the fetch
 * Response directly (caller streams the body to disk) - the binary is
 * never buffered fully into a JSON round-trip. */
export async function downloadSong(creds: SubsonicCredentials, songId: string): Promise<{ ok: true; response: Response } | { ok: false; error: string }> {
  if (!isConfigured(creds)) return { ok: false, error: 'not_configured' }
  const params = buildAuthParams(creds)
  params.set('id', songId)
  const url = `${SUBSONIC_BASE}/download.view?${params.toString()}`
  try {
    const res = await fetch(url, { headers: { 'User-Agent': 'PHA/0.1' } })
    if (!res.ok || !res.body) return { ok: false, error: T.server.subsonicClient.downloadFailedStatus(res.status) }
    // Subsonic reports errors (e.g. an unknown song id) with HTTP 200 and a small JSON/XML document instead of
    // audio: never hand that to the caller as a file to save.
    const type = res.headers.get('content-type') ?? ''
    if (/json|xml|text\//i.test(type)) {
      const text = await res.text().catch(() => '')
      let message = ''
      try {
        message = (JSON.parse(text) as { 'subsonic-response'?: { error?: { message?: string } } } | null)?.['subsonic-response']?.error?.message ?? ''
      } catch {
        message = /message="([^"]*)"/.exec(text)?.[1] ?? ''
      }
      return { ok: false, error: `download_rejected: ${redact(message || T.server.subsonicClient.bandcampNoDevolvioAudioPara, creds)}` }
    }
    return { ok: true, response: res }
  } catch (err) {
    return { ok: false, error: `network_error: ${redact(String(err), creds)}` }
  }
}
