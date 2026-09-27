// DOWNLOAD PLAYLISTS ("tandas") - PHA's own .m3u8 playlists, plus the one
// "active" playlist every new Discover download is appended to.
//
// Sources of truth (no second one is introduced):
//   - which playlist is active: `activeDownloadPlaylist` in pha-config.json
//     (localConfig.ts - the same file Settings already persists to);
//   - what a playlist contains: the .m3u8 file itself. Nothing else caches
//     its entries.
// Playlist files live in <configDir>/playlists (frontend/.local/playlists by
// default; gitignored like the rest of .local). They hold absolute paths to
// the real downloaded audio files, so Rekordbox can import them later
// (File > Import > Import Playlist). This module NEVER touches Rekordbox's
// master.db or any Rekordbox data.
//
// A playlist's id is its file base name ("PHA - Septiembre 2026" for
// "PHA - Septiembre 2026.m3u8"); the name shown in the UI is the same.
import { existsSync, mkdirSync, readdirSync, readFileSync, renameSync, statSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { DEFAULT_CONFIG_DIR, readLocalConfig, writeLocalConfig } from './localConfig'

const PLAYLIST_EXT = '.m3u8'
const HEADER = '#EXTM3U'
const MAX_NAME_LENGTH = 100
const WINDOWS_RESERVED = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i

export type PlaylistErrorCode = 'invalid_name' | 'already_exists' | 'not_found'

export class PlaylistError extends Error {
  code: PlaylistErrorCode
  constructor(code: PlaylistErrorCode, message: string) {
    super(message)
    this.code = code
  }
}

export interface PlaylistInfo {
  id: string
  name: string
  trackCount: number
}

export type AddResult =
  | { status: 'added'; playlist: PlaylistInfo }
  | { status: 'duplicate'; playlist: PlaylistInfo }
  | { status: 'no_active_playlist' }

export function playlistsDir(configDir: string = DEFAULT_CONFIG_DIR): string {
  return join(configDir, 'playlists')
}

function playlistPath(configDir: string, id: string): string {
  return join(playlistsDir(configDir), `${id}${PLAYLIST_EXT}`)
}

/** Filesystem-safe playlist name: strips characters invalid in Windows file
 * names and control characters, collapses whitespace. Returns '' when
 * nothing usable is left. */
export function sanitizePlaylistName(raw: string): string {
  return raw
    .replace(/[<>:"/\\|?*\x00-\x1f]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/[. ]+$/, '')
    .slice(0, MAX_NAME_LENGTH)
    .trim()
}

/** Normalised form used only to compare paths for duplicates (Windows paths
 * are case-insensitive; slashes may differ). */
function pathKey(p: string): string {
  const abs = resolve(p)
  return process.platform === 'win32' ? abs.toLowerCase() : abs
}

/** Audio file paths in a .m3u8, in order (comment/#EXT lines skipped). */
export function readPlaylistEntries(filePath: string): string[] {
  if (!existsSync(filePath)) return []
  return readFileSync(filePath, 'utf-8')
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l !== '' && !l.startsWith('#'))
}

function infoFor(configDir: string, id: string): PlaylistInfo {
  return { id, name: id, trackCount: readPlaylistEntries(playlistPath(configDir, id)).length }
}

export function listPlaylists(configDir: string = DEFAULT_CONFIG_DIR): PlaylistInfo[] {
  const dir = playlistsDir(configDir)
  if (!existsSync(dir)) return []
  return readdirSync(dir)
    .filter((f) => f.toLowerCase().endsWith(PLAYLIST_EXT))
    .map((f) => ({ id: f.slice(0, -PLAYLIST_EXT.length), mtime: statSync(join(dir, f)).mtimeMs }))
    .sort((a, b) => b.mtime - a.mtime || a.id.localeCompare(b.id))
    .map((p) => infoFor(configDir, p.id))
}

/** The active playlist, or null when none is set - or when the configured
 * one no longer exists on disk (never resurrected or recreated silently). */
export function getActivePlaylist(configDir: string = DEFAULT_CONFIG_DIR): PlaylistInfo | null {
  const id = readLocalConfig(configDir).activeDownloadPlaylist
  if (!id || !existsSync(playlistPath(configDir, id))) return null
  return infoFor(configDir, id)
}

/** Creates an empty .m3u8 and makes it the active playlist. */
export function createPlaylist(configDir: string, rawName: string): PlaylistInfo {
  const name = sanitizePlaylistName(rawName)
  if (!name || WINDOWS_RESERVED.test(name)) throw new PlaylistError('invalid_name', 'Playlist name is empty or not allowed.')
  const target = playlistPath(configDir, name)
  // Case-insensitive collision check, so "pha" and "PHA" can't both exist on
  // a case-insensitive filesystem.
  if (listPlaylists(configDir).some((p) => p.id.toLowerCase() === name.toLowerCase())) {
    throw new PlaylistError('already_exists', `A playlist named "${name}" already exists.`)
  }
  mkdirSync(playlistsDir(configDir), { recursive: true })
  writeFileSync(target, `${HEADER}\n`, 'utf-8')
  writeLocalConfig({ activeDownloadPlaylist: name }, configDir)
  return infoFor(configDir, name)
}

/** Selects an existing playlist as active, or null for "no active playlist".
 * Only ids that exist in the playlists folder are accepted (no arbitrary
 * paths). Never touches any playlist's contents. */
export function setActivePlaylist(configDir: string, id: string | null): PlaylistInfo | null {
  if (id == null || id === '') {
    writeLocalConfig({ activeDownloadPlaylist: '' }, configDir)
    return null
  }
  if (!listPlaylists(configDir).some((p) => p.id === id)) throw new PlaylistError('not_found', `Playlist "${id}" does not exist.`)
  writeLocalConfig({ activeDownloadPlaylist: id }, configDir)
  return infoFor(configDir, id)
}

/** Appends a downloaded file to the ACTIVE playlist. No-op (status
 * 'no_active_playlist') when there is none; no-op (status 'duplicate') when
 * the file is already in it. Only ever writes to the active playlist. */
export function addToActivePlaylist(configDir: string, audioPath: string, label?: string): AddResult {
  const active = getActivePlaylist(configDir)
  if (!active) return { status: 'no_active_playlist' }
  const file = playlistPath(configDir, active.id)
  const existing = readPlaylistEntries(file)
  const key = pathKey(audioPath)
  if (existing.some((p) => pathKey(p) === key)) return { status: 'duplicate', playlist: active }

  const current = readFileSync(file, 'utf-8')
  const base = current.startsWith(HEADER) ? current : `${HEADER}\n${current}`
  const lines: string[] = []
  const cleanLabel = label?.replace(/[\r\n]+/g, ' ').trim()
  if (cleanLabel) lines.push(`#EXTINF:-1,${cleanLabel}`)
  lines.push(resolve(audioPath))
  const next = `${base.endsWith('\n') ? base : `${base}\n`}${lines.join('\n')}\n`
  // Write-then-rename so an interrupted write can't leave a half-written playlist.
  const tmp = `${file}.tmp`
  writeFileSync(tmp, next, 'utf-8')
  renameSync(tmp, file)
  return { status: 'added', playlist: infoFor(configDir, active.id) }
}

export type RecordResult = AddResult | { status: 'error'; error: string }

/** What the download routes call after a file is safely on disk. A playlist
 * problem (unwritable file, ...) is reported, never thrown: it must not turn
 * a successful download into a failed one. */
export function recordDownload(configDir: string, audioPath: string, label?: string): RecordResult {
  try {
    return addToActivePlaylist(configDir, audioPath, label)
  } catch (err) {
    console.warn(`[download-playlist] could not add ${audioPath}: ${String(err)}`)
    return { status: 'error', error: String(err) }
  }
}
