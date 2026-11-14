// Minimal real config persistence for the one setting the Subsonic
// download flow actually needs server-side: newOfficialLibraryPath.
// Stored as a small local JSON file, gitignored (frontend/.local/), never
// inside the repo's tracked tree. The other Settings fields (Rekordbox DB
// path, cache path) stay UI-only/mock for now - not needed by this turn's
// scope, not touched here.
import { readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs'
import { join } from 'node:path'

export const DEFAULT_CONFIG_DIR = join(process.cwd(), '.local')
const CONFIG_FILE = 'pha-config.json'

export interface LocalConfig {
  newOfficialLibraryPath: string
  /** Id (file base name) of the active Download Playlist, '' = none. See
   * downloadPlaylists.ts - the playlist files themselves live next to this
   * config, in <configDir>/playlists. */
  activeDownloadPlaylist: string
  /** 2026-10-07 (Discover "Fase 1"): the Rekordbox playlist a Discover import's track is meant to end up in, once
   * the (not yet implemented) "Enviar a Rekordbox" batch sender exists. Saving this NEVER creates anything in
   * Rekordbox - it is read back at import time only to stamp the Registry's discover_classification.playlist_name.
   * '' = none configured yet. */
  rekordboxTargetPlaylistName: string
  /** The existing Rekordbox FOLDER (DjmdPlaylist with Attribute=1) the target playlist would be created inside,
   * by exact name - null = root (no folder). Never validated against Rekordbox from here; purely stored. */
  rekordboxTargetFolderName: string | null
}

const DEFAULTS: LocalConfig = { newOfficialLibraryPath: '', activeDownloadPlaylist: '', rekordboxTargetPlaylistName: '', rekordboxTargetFolderName: null }

// `configDir` defaults to frontend/.local; tests pass a temp dir.
export function readLocalConfig(configDir: string = DEFAULT_CONFIG_DIR): LocalConfig {
  const CONFIG_PATH = join(configDir, CONFIG_FILE)
  try {
    if (!existsSync(CONFIG_PATH)) return { ...DEFAULTS }
    const raw = readFileSync(CONFIG_PATH, 'utf-8')
    return { ...DEFAULTS, ...(JSON.parse(raw) as Partial<LocalConfig>) }
  } catch {
    return { ...DEFAULTS }
  }
}

export function writeLocalConfig(patch: Partial<LocalConfig>, configDir: string = DEFAULT_CONFIG_DIR): LocalConfig {
  const next = { ...readLocalConfig(configDir), ...patch }
  if (!existsSync(configDir)) mkdirSync(configDir, { recursive: true })
  writeFileSync(join(configDir, CONFIG_FILE), JSON.stringify(next, null, 2), 'utf-8')
  return next
}
