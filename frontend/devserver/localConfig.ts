// Minimal real config persistence for the one setting the Subsonic
// download flow actually needs server-side: newOfficialLibraryPath.
// Stored as a small local JSON file, gitignored (frontend/.local/), never
// inside the repo's tracked tree. The other Settings fields (Rekordbox DB
// path, cache path) stay UI-only/mock for now - not needed by this turn's
// scope, not touched here.
import { readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs'
import { join } from 'node:path'

const CONFIG_DIR = join(process.cwd(), '.local')
const CONFIG_PATH = join(CONFIG_DIR, 'pha-config.json')

export interface LocalConfig {
  newOfficialLibraryPath: string
}

const DEFAULTS: LocalConfig = { newOfficialLibraryPath: '' }

export function readLocalConfig(): LocalConfig {
  try {
    if (!existsSync(CONFIG_PATH)) return { ...DEFAULTS }
    const raw = readFileSync(CONFIG_PATH, 'utf-8')
    return { ...DEFAULTS, ...JSON.parse(raw) }
  } catch {
    return { ...DEFAULTS }
  }
}

export function writeLocalConfig(patch: Partial<LocalConfig>): LocalConfig {
  const next = { ...readLocalConfig(), ...patch }
  if (!existsSync(CONFIG_DIR)) mkdirSync(CONFIG_DIR, { recursive: true })
  writeFileSync(CONFIG_PATH, JSON.stringify(next, null, 2), 'utf-8')
  return next
}
