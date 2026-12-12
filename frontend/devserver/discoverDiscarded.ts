// "No me interesa" (2026-10-14) - a small, dedicated, user-reversible store of Discover release URLs the user
// never wants recommended again. Deliberately NOT a taste-memory signal: scope is "exclude this one release from
// the candidate pool", never a weight fed into discoverTasteMemory.ts's already-validated scoring (see this
// round's own design doc - influencing the ranking by artist/tags was explicitly ruled out, only exact-URL
// exclusion was approved). Same key as everywhere else in Discover: sourceUrl (RecommendationResult.id).
//
// One file, not one-per-release (track_libraries.py's own reasoning: discards are few and small, every operation
// here needs to see all of them together anyway, for the "Descartados" list).
import { existsSync, readFileSync, writeFileSync, mkdirSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { REPO_ROOT } from './paths'

const STORE_PATH = join(REPO_ROOT, 'data', 'discover_discarded.json')

export interface DiscardedEntry {
  title: string
  artist: string
  discardedAt: string
}

export interface DiscardedStore {
  schemaVersion: 1
  discarded: Record<string, DiscardedEntry>
}

/** The discarded-releases store file. `undefined` means the module-level STORE_PATH, looked up at CALL time (not
 * bound as a default argument at import time) - same convention as track_libraries.py's own store_path(), so
 * tests can point this at a temp file without touching data/. */
function storePath(path?: string): string {
  return path ?? STORE_PATH
}

function emptyStore(): DiscardedStore {
  return { schemaVersion: 1, discarded: {} }
}

export function load(path?: string): DiscardedStore {
  const p = storePath(path)
  if (!existsSync(p)) return emptyStore()
  try {
    const parsed = JSON.parse(readFileSync(p, 'utf-8')) as Record<string, unknown> | null
    if (parsed && typeof parsed === 'object' && parsed.discarded) return parsed as unknown as DiscardedStore
  } catch {
    // corrupt/truncated - treated the same as "nothing discarded yet", never thrown further
  }
  return emptyStore()
}

function save(store: DiscardedStore, path?: string): void {
  const p = storePath(path)
  mkdirSync(dirname(p), { recursive: true })
  writeFileSync(p, JSON.stringify(store, null, 2), 'utf-8')
}

/** Returns just the url set - the one thing buildOnce() in discoverRecommendationsPlugin.ts actually needs, so
 * that call site never has to know this module's on-disk shape. */
export function loadDiscardedUrls(path?: string): Set<string> {
  return new Set(Object.keys(load(path).discarded))
}

export function discard(url: string, title: string, artist: string, path?: string, now: () => string = () => new Date().toISOString()): DiscardedStore {
  const store = load(path)
  store.discarded[url] = { title: title || '(untitled)', artist: artist || 'Artista desconocido', discardedAt: now() }
  save(store, path)
  return store
}

/** "Deshacer" - a url that was never discarded is a no-op, never an error (the list in the UI could be stale by
 * a few seconds; retrying/double-clicking "Deshacer" must never throw). */
export function undiscard(url: string, path?: string): DiscardedStore {
  const store = load(path)
  delete store.discarded[url]
  save(store, path)
  return store
}
